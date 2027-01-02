"""一次出图共享一份只读输入，昂贵的属性按需计算且仅在本实例缓存。"""

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from functools import cached_property
from typing import Literal

from peeper.errors import ErrorCode, wrap_errors
from peeper.models.base import DailyJson, SubmissionData
from peeper.models.base.verdict import ALIAS_MAP, VERDICT_ALIASES
from peeper.statistics.ranking import (
    DisplayName,
    RankingRow,
    best_rankings_by_uid,
    display_names,
    rank_cumulative,
    rank_submissions,
)
from peeper.statistics.submission import (
    Hour,
    PopularProblem,
    SubmissionSummary,
    analyze_hourly,
    get_first_ac,
    get_most_popular_problem,
    summarize,
)

from .fields import verdict_percentage
from .ranking import RankingTable


def _statistic(getter):
    """统计在模板读取时才执行，数据错误仍沿用公开 API 的 INTERNAL 错误码。"""
    return cached_property(wrap_errors(ErrorCode.INTERNAL, "整理榜单数据失败")(getter))


@wrap_errors(ErrorCode.INTERNAL, "整理榜单数据失败")
def submission_clock(at: int) -> str:
    return datetime.fromtimestamp(at).strftime("%H:%M:%S")


@dataclass(frozen=True)
class BoardFeature:
    label: str
    user: DisplayName | None
    detail: str


@dataclass(frozen=True)
class DetailName:
    user: DisplayName
    suffix: str = ""


DetailRow = tuple[str, Sequence[str | DetailName]]


@dataclass(frozen=True)
class BoardViewDataModel:
    data: DailyJson
    target: date
    mode: Literal["now", "full", "rank"] = "now"
    verdict: str = "Accepted"
    limit: int = 10
    show_unrated: bool = True
    separate_columns: bool = True
    today: date = field(default_factory=date.today)

    @property
    def day(self) -> str:
        if self.mode == "now":
            return "今日"
        return "昨日" if self.target == self.today - timedelta(days=1) else "当日"

    @property
    def alias(self) -> str:
        return VERDICT_ALIASES[self.verdict]

    @property
    def title(self) -> str:
        if self.mode == "rank":
            return "当前题数排名"
        if self.mode == "full":
            return ("昨日" if self.day == "昨日" else "往期") + "卷王天梯榜"
        return f"今日当前{'提交' if self.alias == 'AC' else self.alias}榜单"

    @_statistic
    def summary(self) -> SubmissionSummary:
        return summarize(self.data.submissions)

    @property
    def breakdown(self) -> list[str]:
        counts = self.summary.verdicts
        parts = [f"{counts[name]}{alias}" for alias, name in ALIAS_MAP.items() if name in counts]
        other = sum(count for name, count in counts.items() if name not in VERDICT_ALIASES)
        if other:
            parts.append(f"{other}其他")
        return parts

    @_statistic
    def hourly(self) -> tuple[Hour, ...]:
        return analyze_hourly(self.data.submissions)

    @cached_property
    def peak_hour(self) -> Hour | None:
        peak = max(self.hourly, key=lambda item: (item.total, item.hour))
        return peak if peak.total else None

    @_statistic
    def first_ac(self) -> SubmissionData | None:
        return get_first_ac(self.data.submissions)

    @_statistic
    def popular_problem(self) -> PopularProblem | None:
        return get_most_popular_problem(self.data.submissions)

    @_statistic
    def _by_uid(self):
        return best_rankings_by_uid(self.data.rankings)

    @_statistic
    def names(self) -> dict[str, DisplayName]:
        return display_names(self.data.submissions, self._by_uid.values())

    @_statistic
    def _daily_rows(self) -> list[RankingRow]:
        return rank_submissions(self.data.submissions, self.verdict, self.names)

    @property
    def champion(self) -> RankingRow | None:
        return self._daily_rows[0] if self._daily_rows else None

    @property
    def tied_first(self) -> bool:
        return len(self._daily_rows) > 1 and self._daily_rows[1].rank == 1

    @property
    def tied_first_time(self) -> bool:
        return self.tied_first and self._daily_rows[0].first_at == self._daily_rows[1].first_at

    @cached_property
    def leaders(self) -> RankingTable:
        return RankingTable.build(self._daily_rows, self.separate_columns, limit=5)

    @cached_property
    def daily_ranking(self) -> RankingTable | None:
        if self.mode == "rank":
            return None
        limit = None if self.verdict == "Accepted" else 10
        return RankingTable.build(self._daily_rows, self.separate_columns, limit)

    @_statistic
    def cumulative_ranking(self) -> RankingTable | None:
        if self.verdict != "Accepted":
            return None
        limit = {"now": 5, "full": 10, "rank": self.limit}[self.mode]
        rows = rank_cumulative(self._by_uid.values(), self.names, limit, self.show_unrated)
        return RankingTable.build(rows, self.separate_columns, limit)

    @cached_property
    def tables(self) -> list[tuple[str, RankingTable]]:
        tables = []
        if self.daily_ranking is not None:
            title = f"{self.day} OJ 总榜" if self.mode == "full" else "今日过题数"
            if self.alias != "AC":
                title = f"{self.alias} 排行榜"
            tables.append((title, self.daily_ranking))
        if self.cumulative_ranking is not None:
            tables.append(("题数排名", self.cumulative_ranking))
        return tables

    @property
    def columns(self) -> int:
        return max(table.columns for _, table in self.tables)

    @cached_property
    def metrics(self) -> tuple[tuple[str, str], ...]:
        stats = self.summary
        return (
            ("提交总数", str(stats.total)),
            ("提交人数", str(stats.users)),
            ("通过率", verdict_percentage(stats, "Accepted")),
            ("平均分", f"{stats.average_score:.2f}" if stats.total else "—"),
        )

    @cached_property
    def verdict_metrics(self) -> tuple[tuple[str, str], ...]:
        """分类型提交榜单只展示提交总数和该类型的占比，与 Misc 保持一致。"""
        stats = self.summary
        items = [("提交总数", str(stats.total))]
        if stats.total:
            items.append((f"{self.verdict} 占比", verdict_percentage(stats, self.verdict)))
        return tuple(items)

    @cached_property
    def feature(self) -> BoardFeature:
        if self.mode == "full" and self.champion:
            return BoardFeature(f"{self.day}卷王", self.champion.user, f"过题 {self.champion.value} 道")
        first = self.first_ac
        user = self.names[first.user.uid] if first else None
        time = submission_clock(first.at) if first else ""
        return BoardFeature(f"{self.day}最速通过", user, time)

    @cached_property
    def details(self) -> list[DetailRow]:
        """摘要中的姓名保留身份，等模板知道列宽后再省略和消歧。"""
        if self.mode == "rank" or not self.summary.total:
            return []
        rows: list[DetailRow] = []
        first = self.first_ac
        if self.mode == "full" and first:
            if self.tied_first_time:
                rows.append(("卷王判定", ["并列第一 · 多人同秒首次通过"]))
            elif self.champion and self.tied_first:
                at = submission_clock(self.champion.first_at)
                rows.append(("卷王判定", [f"并列第一 · {at} 率先通过"]))
            parts: list[str | DetailName] = [
                submission_clock(first.at),
                DetailName(self.names[first.user.uid]),
                first.problem_name,
            ]
            rows.append((f"{self.day}最速通过", parts))
        elif first:
            rows.append(("首过题目", [first.problem_name]))
        peak = self.peak_hour
        if peak:
            period = f"{peak.hour:02d}:00 – {peak.hour:02d}:59"
            rows.append(("提交高峰", [period, f"{peak.total} 次提交", f"通过率 {peak.rate:.2%}"]))
        rows.append(("判题明细", self.breakdown))
        if self.mode == "full" and self.champion:
            leaders = [row for row in self._daily_rows if row.rank <= 5]
            top: list[str | DetailName] = [DetailName(row.user, f" {row.value} 题") for row in leaders[:10]]
            if len(leaders) > 10:
                top.append(f"另有 {len(leaders) - 10} 人并列")
            rows.append(("过题 Top 5", top))
        return rows

    @property
    def submission_warning(self) -> str:
        if not self.data.incomplete:
            return ""
        return "提交记录未覆盖全天" if self.mode == "full" else "提交记录可能不完整"

    def _warnings(self, *, compact: bool) -> list[str]:
        data = self.data
        notes = []
        if self.submission_warning:
            notes.append(self.submission_warning if compact else self.submission_warning + "。")
        if self.alias != "AC":
            return notes
        if data.fallback_at:
            stamp = data.fallback_at.strftime("%Y-%m-%d %H:%M")
            notes.append(
                f"累计排名取自次日快照 · {stamp}" if compact
                else f"{self.day}榜单数据过时，累计排名取自次日本地缓存（{stamp}）"
            )
        if data.stale:
            if data.snapshot_at and not data.fallback_at:
                stamp = data.snapshot_at.strftime("%H:%M")
                notes.append(f"累计排名采于 {stamp}，可能滞后" if compact else f"累计排名采于 {stamp}，平台统计可能滞后。")
            else:
                notes.append("累计排名可能滞后" if compact else "累计排名可能滞后。")
        # 今日缺少可靠截止点时仅展示观测值，不能暗示又叠加了估算增量。
        if data.estimated and not data.stale and self.cumulative_ranking and self.cumulative_ranking.rows:
            notes.append(
                "累计过题数为估算值" if compact else "累计过题数为估算值，重复通过往日已 AC 的题目可能被再次计入。"
            )
        return notes

    @property
    def short_note(self) -> str:
        notes = self._warnings(compact=True)
        if self.alias != "AC":
            count = self.summary.verdicts.get(self.verdict, 0)
            rate = self.summary.share(self.verdict)
            note = f"{self.alias} · 共 {count} 次提交"
            notes.insert(0, note if rate is None else f"{note} · 占全部提交的 {rate:.2%}")
        return " · ".join(notes)

    @property
    def note(self) -> str:
        return " ".join(self._warnings(compact=False))
