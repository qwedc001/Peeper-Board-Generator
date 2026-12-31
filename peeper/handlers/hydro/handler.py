import datetime
import difflib
import logging
import re
from collections import defaultdict
from decimal import Decimal
from itertools import chain

import requests

from peeper.config import Config
from peeper.errors import ErrorCode, PeeperError
from peeper.handlers.base import BasicHandler
from peeper.handlers.hydro.ranking import fetch_rankings, is_unrated_user
from peeper.handlers.hydro.submission import fetch_recent_submissions, fetch_submissions
from peeper.handlers.hydro.user import fetch_user
from peeper.models import DailyJson, RankingData, SubmissionData, UserProfileData
from peeper.statistics.ranking import best_rankings_by_uid, display_names
from peeper.utils import get_site_icon_url, save_json
from peeper.utils.cache import (
    fresh_time,
    get_cache_modified_time,
    get_daily_json_path,
    load_snapshot,
)
from peeper.utils.lock import file_mutex, resource_key, timeout_seconds
from peeper.utils.text import matches_label, visible_name

from .client import login
from .refresh import SCRIPTS, HydroRefresh, site_url, validate_scripts

logger = logging.getLogger(__name__)


def _uid_by_name(daily: DailyJson, name: str) -> str | None:
    """保留当日用过的名称。精确和近似匹配都必须能确定唯一的 UID。"""
    candidates = defaultdict(set)
    for row in chain(daily.submissions, daily.rankings):
        candidates[row.user.name].add(row.user.uid)
    query = visible_name(name, for_lookup=True)
    suffix = re.search(r"\(UID ([^)]+)\)\**$", query)
    # 原名本身也可能以 “(UID n)” 结尾，先用整串查询，再合并拆出后缀后的命中。
    uids = set()
    for candidate, matches in candidates.items():
        if matches_label(candidate, query):
            uids.update(matches)
    # 姓名和 UID 在模板中是独立元素，复制时中间可能没有空格。核对姓名和完整后缀。
    if suffix:
        rankings = best_rankings_by_uid(daily.rankings)
        labels = display_names(daily.submissions, rankings.values())
        label = labels.get(suffix[1])
        if label and suffix[0] == label.uid_suffix.strip():
            shown = query[: suffix.start()].rstrip()
            if matches_label(label.name, shown):
                uids.add(label.uid)
    # 不把缺失的展示名模糊匹配到另一个相似的用户。
    if not uids and (suffix or "…" in query):
        return None
    if not uids:
        # 保留 get_close_matches 的阈值和方向，合并所有最高分名称对应的 UID。
        matcher = difflib.SequenceMatcher(b=name)
        best = 0.4
        for candidate, matches in candidates.items():
            matcher.set_seq1(candidate)
            if matcher.real_quick_ratio() < best or matcher.quick_ratio() < best:
                continue
            score = matcher.ratio()
            if score > best:
                best = score
                uids.clear()
            if score == best:
                uids.update(matches)
    if len(uids) > 1:
        raise PeeperError(ErrorCode.INVALID_ARGUMENT, "名称匹配到多个用户，请使用 UID 查询")
    return next(iter(uids), None)


class HydroHandler(BasicHandler):
    def __init__(self, config: Config):
        super().__init__(Config(config.work_dir, config.get_config().copy(), source=config.source))
        self._session = None
        self.url = self.config.get_config()["url"]

    @property
    def instance_id(self):
        return self.config.get_config().get("instance_id") or site_url(self.url)

    def _begin_refresh(self):
        cfg = self.config.get_config()
        timeout_seconds(cfg.get("lock_timeout", 660))
        timeout_seconds(cfg.get("refresh_timeout", 300))
        self.begin_session()

    def reload_all(self, scripts=SCRIPTS):
        scripts = validate_scripts(scripts)
        self._begin_refresh()
        with self.instance_lock():
            HydroRefresh(self).ensure_locked(scripts)

    def begin_session(self):
        if self.config.get_config().get("session") is not None:
            return
        logger.info("尝试登录获取新 Session")
        credentials = self.config.get_config()["credentials"]
        if credentials is not None:
            self._session = self.login(credentials)
            self.config.set_config("session", self._session)
            logger.info("Session 获取成功")

    def close(self):
        if self._session is not None:
            self._session.close()
            self._session = None
            self.config.get_config().pop("session", None)

    def get_daily(self, target: datetime.date, *, cache_only: bool = False) -> DailyJson:
        today = datetime.date.today()
        if not cache_only:
            if target == today:
                self.save_daily("now")
            elif target == today - datetime.timedelta(days=1):
                self.save_daily("full")

        day = target.isoformat()
        data, modified = load_snapshot(self.config, False, day)
        if target == today:
            data.estimated = True
            return data
        return self._resolve_history(target, data, modified)

    def _resolve_history(self, target: datetime.date, data: DailyJson, modified: float) -> DailyJson:
        path = get_daily_json_path(self.config, False, target.isoformat())
        data.snapshot_at = fresh_time(path, datetime.datetime.fromtimestamp(modified))
        if data.snapshot_at is None:
            following = (target + datetime.timedelta(days=1)).isoformat()
            next_day, next_modified = load_snapshot(self.config, False, following)
            data.rankings = next_day.rankings
            data.fallback_at = datetime.datetime.fromtimestamp(next_modified)
        return data

    @staticmethod
    def _check_day(day: datetime.date):
        if day != datetime.date.today():
            raise PeeperError(ErrorCode.SOURCE, "刷新期间日期发生变化，请重新获取榜单")

    def _ensure_yesterday(self, mode: str, day: datetime.date):
        path = get_daily_json_path(self.config, True)

        def usable():
            modified = get_cache_modified_time(path)
            return modified is not None and (mode == "now" or modified.date() == datetime.date.today())

        if usable():
            return
        with self.instance_lock():
            if usable():
                return
            HydroRefresh(self).ensure_locked()
            self._check_day(day)
            ranking = fetch_rankings(self.config)
            daily = DailyJson(fetch_submissions(self.config, True), ranking)
            self._check_day(day)
            save_json(self.config, daily, True)

    def save_daily(self, mode: str):
        day = datetime.date.today()
        self._begin_refresh()
        cfg = self.config.get_config()
        # One board refresh touches yesterday and today. Always lock board before instance.
        key = resource_key("board", self.config.board_id)
        path = self.config.board_dir / ".locks" / f"{key}.lock"
        with file_mutex(path, cfg.get("lock_timeout", 660)):
            self._check_day(day)
            self._ensure_yesterday(mode, day)
            today_submissions = fetch_submissions(self.config, False)
            self._check_day(day)
            ranking = self.calculate_ranking(today_submissions)
            self._check_day(day)
            save_json(self.config, DailyJson(today_submissions, ranking), False)

    def login(self, credentials: dict) -> requests.Session:
        return login(self.url, credentials)

    def calculate_ranking(self, submissions: list[SubmissionData]) -> list[RankingData]:
        logger.info("正在根据昨日排名和今日提交计算当前排名")
        yesterday, file_timestamp = load_snapshot(self.config, True)
        ranking_by_uid = best_rankings_by_uid(yesterday.rankings)

        # 获取当前配置中的排除规则
        exclude_uid: list = self.config.get_config()["exclude_uid"]
        exclude_time = datetime.datetime.strptime(
            self.config.get_config()["exclude_reg_date"], "%Y-%m-%d"
        ).timestamp()

        # 按当前配置重新判定所有用户的 unrated 状态。
        for rank in ranking_by_uid.values():
            if rank.user.register_at > 0:
                rank.unrated = is_unrated_user(
                    rank.user.uid, rank.user.register_at, exclude_uid, exclude_time
                )
            else:
                rank.unrated |= int(rank.user.uid) in exclude_uid  # fallback

        solved = set()
        for submission in submissions:
            if submission.at < file_timestamp or submission.verdict != "Accepted":
                continue
            key = submission.user.uid, submission.problem_key
            if key in solved:
                continue  # 排除同一道题重复ac
            solved.add(key)
            rank = ranking_by_uid.get(submission.user.uid)
            if rank is None:
                # 新用户不会被昨日的 ranking 收录，需要根据今日提交补建记录
                unrated = is_unrated_user(
                    submission.user.uid, submission.user.register_at, exclude_uid, exclude_time
                )
                rank = RankingData(submission.user, "0", str(len(ranking_by_uid) + 1), unrated)
                ranking_by_uid[submission.user.uid] = rank
                logger.info("检测到新用户 (UID %s)，已补入今日榜单。", submission.user.uid)
            rank.accepted = str(int(rank.accepted) + 1)
        # 根据新的 accepted 数量重新排序
        ranking = sorted(ranking_by_uid.values(), key=lambda x: int(x.accepted), reverse=True)
        for i in range(len(ranking)):
            ranking[i].rank = str(i + 1)
        return ranking

    def get_user(self, *, uid: str | None = None, name: str | None = None) -> UserProfileData | None:
        daily = self.get_daily(datetime.date.today())
        if name is not None:
            uid = _uid_by_name(daily, name)
        if uid is None:
            return None
        return self._user_info(uid, daily)

    def _user_info(self, uid: str, daily: DailyJson) -> UserProfileData | None:
        user = fetch_user(self.config, uid)
        if user is None:
            return None

        # Hydro 将这三项嵌在个人资料里的同一段文字中。
        solved = re.search(r"解决了\s*(\d+)\s*道题目", user.progress)
        rating = re.search(r"RP[:：]\s*(\d+(?:\.\d+)?)", user.progress)
        rank = re.search(r"No\.\s*(\d+)", user.progress)
        try:
            recent = fetch_recent_submissions(self.config, uid)
        except Exception as exc:  # noqa: BLE001  最近提交是可选信息，获取失败时仍生成名片。
            logger.warning("获取最近提交失败 (%s)", type(exc).__name__)
            recent = []

        return UserProfileData(
            user=user,
            platform_name=self.config.handler,
            data_source=self.config.get_config()["board_name"],
            logo_url=get_site_icon_url(self.config),
            solved=int(solved[1]) if solved else None,
            rating=Decimal(rating[1]) if rating else None,
            rank=int(rank[1]) if rank else None,
            submissions=tuple(row for row in daily.submissions if row.user.uid == uid),
            recent_submissions=tuple(recent),
        )
