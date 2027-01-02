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
from peeper.handlers.hydro.ranking import exclusion_rules, fetch_rankings, is_unrated_user
from peeper.handlers.hydro.submission import (
    PartialSubmissions,
    fetch_recent_submissions,
    fetch_submissions,
    submission_limits,
)
from peeper.handlers.hydro.user import fetch_user
from peeper.models import DailyJson, DailySnapshot, RankingData, SubmissionData, UserProfileData
from peeper.models.base.daily import local_day_bounds
from peeper.statistics.ranking import best_rankings_by_uid, display_names
from peeper.utils import get_site_icon_url
from peeper.utils.lock import timeout_seconds
from peeper.utils.text import matches_label, visible_name

from .client import login
from .refresh import SCRIPTS, HydroRefresh, site_url, validate_scripts

logger = logging.getLogger(__name__)


def _near_midnight(snapshot: DailySnapshot, end: datetime.datetime) -> bool:
    return not snapshot.data.estimated and abs(snapshot.captured_at - end) <= datetime.timedelta(hours=4)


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
        # 通用快照允许任意字符串 UID，Hydro 的排除规则要求它能表示整数。
        with wrap_errors(ErrorCode.CACHE_IO, "Hydro 快照中的用户、名次或提交时间无效"):
            for row in chain(snapshot.data.rankings, snapshot.data.submissions):
                if not re.fullmatch(r"-?[0-9]+", row.user.uid):
                    raise ValueError("UID 无效")
                int(row.user.uid)
            for ranking in snapshot.data.rankings:
                if not ranking.rank.isdecimal() or int(ranking.rank) < 1:
                    raise ValueError("名次无效")
            start, end = snapshot.day_start.timestamp(), snapshot.day_end.timestamp()
            if any(not start <= row.at < end for row in snapshot.data.submissions):
                raise ValueError("提交不属于当前业务日")
        return snapshot

    def get_daily(self, target: datetime.date, *, cache_only: bool = False) -> DailyJson:
        exclusion_rules(self.config)
        day = datetime.date.today()
        if not cache_only and target in (day, day - datetime.timedelta(days=1)):
            submission_limits(self.config)
            self._refresh(day, retry_yesterday=target != day)
        # 历史回退依赖两份快照。读者不建文件锁，重读确认目标日没有在读取期间被替换。
        for _ in range(2):
            snapshot = self._read_snapshot(target)
            if snapshot is None:
                break
            if target == day:
                return self._today(snapshot)
            end = snapshot.day_end
            incomplete = snapshot.submissions_through is None or snapshot.submissions_through < end
            # 补抓时若已把次日原始观测与昨日提交一并保存，优先使用同一原子记录。
            # 后续次日文件可能已被它自己的日终数据替换。
            if (not snapshot.data.estimated and snapshot.refresh_batch
                    and snapshot.captured_at.astimezone().date() == end.date()):
                return self._history(snapshot, snapshot, incomplete, fallback=True)
            if _near_midnight(snapshot, end):
                # 手动导入的观测可能没有批次。零点之后的读数同样可能包含次日 AC。
                return self._history(snapshot, snapshot, incomplete, fallback=snapshot.captured_at > end)
            following = self._read_snapshot(target + datetime.timedelta(days=1))
            if snapshot != self._read_snapshot(target):
                continue
            if following is None or following.data.estimated:
                break
            # 次日的提交日不一定是它的排名采集日。例如次日的快照也可能是补抓。
            if following.captured_at.astimezone().date() != following.day:
                break
            return self._history(snapshot, following, incomplete, fallback=True)
        raise PeeperError(ErrorCode.CACHE_MISS, f"缺少 {target} 的榜单或所需排名快照")

    def _history(self, target, source, incomplete, *, fallback=False) -> DailyJson:
        data = target.data
        data.incomplete |= incomplete
        data.snapshot_at = None if fallback else source.captured_at
        data.fallback_at = source.captured_at if fallback else None
        data.estimated = source.data.estimated
        data.stale = source.data.stale
        # API 与今日榜均按 AC 数返回顺序编号，打星与并列由展示模型另行计算。
        data.rankings = self.calculate_ranking([], source.data, 0)
        return data

    def _today(self, snapshot: DailySnapshot) -> DailyJson:
        data = snapshot.data
        data.snapshot_at = snapshot.captured_at
        cutoff = snapshot.ranking_cutoff
        if cutoff is not None and not data.estimated and cutoff >= snapshot.day_start:
            data.rankings = self.calculate_ranking(data.submissions, data, cutoff.timestamp())
        else:
            # Hydro 只返回观测到的总数。提交时间和任务完成时间都不是统计截止点。
            data.rankings = self.calculate_ranking([], data, 0)
            data.stale = True
        data.estimated = True
        return data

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
                base, published = self._ensure_yesterday(
                    day, batch, previous, current, retry_yesterday=retry_yesterday,
                )
                if not published:
                    # 昨日保留了更好的日终观测，本次新排名要等写入今日快照才可见。
                    self._publish_today(day, base)
                    return
            self._publish_today(day, base)

    def _publish_today(self, day: datetime.date, base: DailySnapshot):
        through = datetime.datetime.now().astimezone()
        submissions = fetch_submissions(self.config, False)
        self._check_day(day)
        partial = isinstance(submissions, PartialSubmissions)
        self.config.storage.write_snapshot(self.config.board_key, replace(
            base, day=day, day_start=None, day_end=None, submissions_through=None if partial else through,
            data=DailyJson(list(submissions), base.data.rankings, incomplete=partial),
        ))

    def _ensure_yesterday(
        self, day: datetime.date, batch: str, previous: DailySnapshot | None, current: DailySnapshot | None,
        *, retry_yesterday: bool,
    ) -> tuple[DailySnapshot, bool]:
        storage, key = self.config.storage, self.config.board_key
        yesterday = day - datetime.timedelta(days=1)
        end, _ = local_day_bounds(day)
        # 昨日已保存、今日提交抓取失败时，仍可复用同一批次的原始排名。
        base = next((
            item for item in (current, previous)
            if item and not item.data.estimated and item.refresh_batch == batch
            and item.captured_at.astimezone().date() == day
        ), None)
        same_batch = base is not None
        if self.refetch_ranking:
            # 只重读平台观测，实例脚本是否需要执行仍由 ensure_locked 判断。
            base = None
        published = base is not None
        if base is None:
            started = datetime.datetime.now().astimezone()
            ranking = fetch_rankings(self.config)
            self._check_day(day)
            base = DailySnapshot(
                day, DailyJson([], ranking), datetime.datetime.now().astimezone(),
                ranking_started_at=started, refresh_batch=batch,
            )

        # 日终窗口只衡量排名的参考价值，不能证明昨天的提交已抓全。
        if (previous and not previous.data.incomplete
                and previous.submissions_through is not None and previous.submissions_through >= end):
            submissions = previous.data.submissions
            partial = False
        elif previous and previous.data.incomplete and same_batch and not retry_yesterday:
            # 同一批次已尝试补抓，今日榜不用每次重扫昨日。在线查询昨日榜时允许重新补抓。
            return base, published
        else:
            rows = fetch_submissions(self.config, True)
            partial = isinstance(rows, PartialSubmissions)
            submissions = list(rows)
            # 新提交会把昨日记录挤到更深的页面。截断的重试不能用更少的行覆盖旧观测。
            # 提交模型不含稳定记录 ID，不能拼接两次结果，否则可能重复统计。
            if partial and previous and len(previous.data.submissions) > len(submissions):
                submissions = previous.data.submissions
        best = base
        if previous and not previous.data.estimated and (
            (previous.refresh_batch == batch and previous.captured_at == base.captured_at)
            # 同一天多次读取时保留最早的次日回退，不把午后的新增 AC 带回昨日。
            or (previous.refresh_batch and end <= previous.captured_at <= base.captured_at)
            # 日终前的实测优先于次日补抓，后者可能已包含新一天的 AC。
            or (_near_midnight(previous, end) and previous.captured_at <= base.captured_at)
        ):
            best = previous
        self._check_day(day)
        if best is not previous or submissions is not previous.data.submissions:
            storage.write_snapshot(key, replace(
                best, day=yesterday, day_start=None, day_end=None, submissions_through=None if partial else end,
                data=DailyJson(submissions, best.data.rankings, incomplete=partial),
            ))
        return base, published or best is base

    def login(self, credentials: dict) -> requests.Session:
        return login(self.url, credentials)

    def _rankings(self, prior: DailyJson) -> list[RankingData]:
        exclude_uid, exclude_time = exclusion_rules(self.config)
        return [
            replace(row, unrated=is_unrated_user(row.uid, row.user.register_at, exclude_uid, exclude_time))
            for row in best_rankings_by_uid(prior.rankings).values()
        ]

    def calculate_ranking(
        self, submissions: list[SubmissionData], prior: DailyJson, cutoff: float,
    ) -> list[RankingData]:
        ranking_by_uid = best_rankings_by_uid(self._rankings(prior))
        exclude_uid, exclude_time = exclusion_rules(self.config)
        # 至少能排除今日截止点之前已经过掉的题。更早历史未知，结果仍然是估算。
        solved = {
            (row.user.uid, row.problem_key) for row in submissions
            if row.at <= cutoff and row.verdict == "Accepted"
        }
        for submission in submissions:
            if submission.at <= cutoff or submission.verdict != "Accepted":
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
            data_source=self.config.get_config().get("board_name", self.config.handler),
            logo_url=get_site_icon_url(self.config),
            solved=int(solved[1]) if solved else None,
            rating=Decimal(rating[1]) if rating else None,
            rank=int(rank[1]) if rank else None,
            submissions=tuple(row for row in daily.submissions if row.user.uid == uid),
            recent_submissions=tuple(recent),
        )
