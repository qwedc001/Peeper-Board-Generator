import datetime
import difflib
import logging
import re
from collections import defaultdict
from dataclasses import replace
from decimal import Decimal
from itertools import chain

import requests

from peeper.config import Config
from peeper.errors import ErrorCode, PeeperError, wrap_errors
from peeper.handlers.base import BasicHandler
from peeper.handlers.hydro.ranking import exclusion_rules, fetch_rankings, is_unrated_user, parse_uid
from peeper.handlers.hydro.submission import (
    PartialSubmissions,
    fetch_recent_submissions,
    fetch_submissions,
    submission_limits,
)
from peeper.handlers.hydro.user import fetch_user
from peeper.models import DailyJson, DailySnapshot, RankingData, SubmissionCoverage, SubmissionData, UserProfileData
from peeper.models.base.daily import local_day_bounds
from peeper.statistics.ranking import best_rankings_by_uid, display_names
from peeper.utils import get_site_icon_url
from peeper.utils.lock import timeout_seconds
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


def validate_hydro_snapshot(snapshot: DailySnapshot) -> DailySnapshot:
    # 通用快照允许任意字符串 UID，Hydro 的排除规则要求它能表示整数。
    with wrap_errors(ErrorCode.CACHE_IO, "Hydro 快照中的用户、名次或提交时间无效"):
        for ranking in snapshot.rankings:
            parse_uid(ranking.uid)
            if not ranking.rank.isdecimal() or int(ranking.rank) < 1:
                raise ValueError("名次无效")
        start, end = snapshot.day_start.timestamp(), snapshot.day_end.timestamp()
        if any(not start <= row.at < end for row in snapshot.submissions):
            raise ValueError("提交不属于当前业务日")
        # 手动导入的提交也需要遵循平台的统计口径。
        submissions = [
            row for row in snapshot.submissions
            if parse_uid(row.user.uid) >= 0 and row.verdict != "Cancelled"
        ]
    if len(submissions) != len(snapshot.submissions):
        return replace(snapshot, submissions=submissions)
    return snapshot


class HydroHandler(BasicHandler):
    def __init__(self, config: Config):
        super().__init__(config.copy())
        self._session = None
        cfg = self.config.get_config()
        self.url = cfg["url"]
        self.refetch_ranking = cfg.get("refetch_ranking", False)
        if type(self.refetch_ranking) is not bool:
            raise PeeperError(ErrorCode.INVALID_ARGUMENT, "refetch_ranking 应为布尔值")
        if "instance_id" in cfg:
            instance = cfg["instance_id"]
            if not isinstance(instance, str) or not instance.strip():
                raise PeeperError(ErrorCode.INVALID_ARGUMENT, "instance_id 应为非空字符串")
        site_url(self.url)  # 配置可在构造后修改，请求前再次验证。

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

    def get_today_submissions(self) -> DailyJson:
        submission_limits(self.config)
        day = datetime.date.today()
        self.begin_session()
        rows = fetch_submissions(self.config, False)
        self._check_day(day)
        return DailyJson(list(rows), [], incomplete=isinstance(rows, PartialSubmissions))

    def _read_snapshot(self, day: datetime.date) -> DailySnapshot | None:
        snapshot = self.config.storage.read_snapshot(self.config.board_key, day)
        # 采集时间可能落在下一日，不能据其时区推测提交的业务日。
        if snapshot is None or snapshot.day != day:
            return None
        if (snapshot.day_start, snapshot.day_end) != local_day_bounds(day):
            return None
        observed = snapshot.captured_at
        if observed and observed.astimezone().date() not in (day, snapshot.day_end.date()):
            return None
        return validate_hydro_snapshot(snapshot)

    def get_daily(self, target: datetime.date, *, cache_only: bool = False) -> DailyJson:
        exclusion_rules(self.config)
        day = datetime.date.today()
        if not cache_only and target in (day, day - datetime.timedelta(days=1)):
            submission_limits(self.config)
            self._refresh(day, retry_yesterday=target != day)
        snapshot = self._read_snapshot(target)
        if snapshot is None or (target == day and snapshot.captured_at and snapshot.captured_at >= snapshot.day_end):
            raise PeeperError(ErrorCode.CACHE_MISS, f"缺少 {target} 的榜单快照")

        # 历史排名已归档。今日分页截断时可能漏掉截止点前的 AC，无法可靠去重。
        daily = snapshot.to_daily()
        if target == day and snapshot.captured_at and not daily.incomplete:
            daily.rankings, daily.estimated = self._calculate_ranking(
                daily.submissions, daily, snapshot.captured_at.timestamp(),
            )
        else:
            daily.rankings = self.calculate_ranking([], daily, 0)
        return daily

    @staticmethod
    def _check_day(day: datetime.date):
        if day != datetime.date.today():
            raise PeeperError(ErrorCode.SOURCE, "刷新期间日期发生变化，请重新获取榜单")

    def _refresh(self, day: datetime.date, *, retry_yesterday: bool):
        storage, key = self.config.storage, self.config.board_key
        # 先锁本榜两日数据，再锁 Hydro 实例。直到排名发布都不能让另一个域发起刷新。
        with storage.lock(key, timeout=self.config.get_config().get("lock_timeout", 660)):
            self._check_day(day)
            # 在登录和远端刷新前检查将要替换的两份快照。损坏时保留原文件。
            previous = self._read_snapshot(day - datetime.timedelta(days=1))
            current = self._read_snapshot(day)
            self._begin_refresh()
            with self.instance_lock():
                batch = HydroRefresh(self).ensure_locked()
                self._check_day(day)
                # 昨日已归档、今日提交抓取失败时，也能复用同批次排名。
                observed = [
                    item for item in (previous, current)
                    if item and item.captured_at and item.captured_at.astimezone().date() == day
                ]
                cached = next((item for item in reversed(observed) if item.refresh_batch == batch), None)
                if cached and not self.refetch_ranking:
                    base = cached
                else:
                    rankings = fetch_rankings(self.config)
                    self._check_day(day)
                    base = DailySnapshot(day, [], rankings, datetime.datetime.now().astimezone(), refresh_batch=batch)

                # 归档固定首次次日排名，换批次、重读和补抓都不能用较晚的观测覆盖它。
                first = observed[0] if observed else base
                self._archive_yesterday(day, previous, first, retry=retry_yesterday or not cached)
                if base is not cached and base is not first:
                    # 新排名尚未落在任何快照，持有实例锁直到今日发布。
                    self._publish_today(day, base)
                    return
            self._publish_today(day, base)

    def _publish_today(self, day: datetime.date, base: DailySnapshot):
        rows = fetch_submissions(self.config, False)
        self._check_day(day)
        coverage = SubmissionCoverage.PARTIAL if isinstance(rows, PartialSubmissions) else SubmissionCoverage.CURRENT
        self.config.storage.write_snapshot(self.config.board_key, DailySnapshot(
            day, list(rows), base.rankings, base.captured_at, coverage, refresh_batch=base.refresh_batch,
        ))

    def _archive_yesterday(
        self, day: datetime.date, previous: DailySnapshot | None, first: DailySnapshot, *, retry: bool,
    ):
        if previous and previous.coverage == SubmissionCoverage.COMPLETE:
            if previous is first:
                return
            submissions = previous.submissions
            coverage = SubmissionCoverage.COMPLETE
        else:
            # 当日截断的记录到次日必须补抓。归档后仍有缺口，按需重试昨日榜。
            if previous is first and previous.coverage == SubmissionCoverage.PARTIAL and not retry:
                return
            rows = fetch_submissions(self.config, True)
            partial = isinstance(rows, PartialSubmissions)
            coverage = SubmissionCoverage.PARTIAL if partial else SubmissionCoverage.COMPLETE
            # 新提交可能把昨日记录挤到更深的页面，截断重试不应丢失更多记录。
            submissions = list(rows)
            if partial and previous and len(previous.submissions) > len(submissions):
                submissions = previous.submissions
        self._check_day(day)
        self.config.storage.write_snapshot(self.config.board_key, DailySnapshot(
            day - datetime.timedelta(days=1), submissions, first.rankings, first.captured_at,
            coverage, refresh_batch=first.refresh_batch,
        ))

    def login(self, credentials: dict) -> requests.Session:
        return login(self.url, credentials)

    def calculate_ranking(
        self, submissions: list[SubmissionData], prior: DailyJson, cutoff: float,
    ) -> list[RankingData]:
        return self._calculate_ranking(submissions, prior, cutoff)[0]

    def _calculate_ranking(
        self, submissions: list[SubmissionData], prior: DailyJson, cutoff: float,
    ) -> tuple[list[RankingData], bool]:
        """同时记录是否实际补入了 AC，重复提交和重新排序都不算估算。"""
        added = False
        exclude_uid, exclude_time = exclusion_rules(self.config)
        # 每个 UID 只复制一次，随后修改副本，保留原始快照。
        ranking_by_uid = {uid: replace(row) for uid, row in best_rankings_by_uid(prior.rankings).items()}
        # 至少能排除今日截止点之前已经过掉的题。更早历史未知，结果仍然是估算。
        solved = {
            (row.user.uid, row.problem_key) for row in submissions
            if row.at <= cutoff and row.verdict == "Accepted"
        }
        for submission in submissions:
            if submission.at <= cutoff or submission.verdict != "Accepted" or parse_uid(submission.user.uid) < 0:
                continue
            key = submission.user.uid, submission.problem_key
            if key in solved:
                continue  # 排除同一道题重复ac
            solved.add(key)
            uid = submission.user.uid
            if uid not in ranking_by_uid:
                ranking_by_uid[uid] = RankingData(submission.user, "0", "", False)
            rank = ranking_by_uid[uid]
            rank.accepted = str(int(rank.accepted) + 1)
            added = True

        ranking = sorted(ranking_by_uid.values(), key=lambda row: int(row.accepted), reverse=True)
        for position, row in enumerate(ranking, 1):
            row.rank = str(position)
            row.unrated = is_unrated_user(row.uid, row.user.register_at, exclude_uid, exclude_time)
        return ranking, added

    def get_user(self, *, uid: str | None = None, name: str | None = None) -> UserProfileData | None:
        if uid is not None:
            try:
                parse_uid(uid)
            except (TypeError, ValueError) as exc:
                raise PeeperError(ErrorCode.INVALID_ARGUMENT, "Hydro UID 应为整数") from exc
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
            data_source=self.config.get_config().get("board_name", self.config.handler),
            logo_url=get_site_icon_url(self.config),
            solved=int(solved[1]) if solved else None,
            rating=Decimal(rating[1]) if rating else None,
            rank=int(rank[1]) if rank else None,
            submissions=tuple(row for row in daily.submissions if row.user.uid == uid),
            recent_submissions=tuple(recent),
        )
