"""一次出图共享一份只读输入，昂贵的属性按需计算且仅在本实例缓存。"""

from dataclasses import dataclass, field
from datetime import date, timedelta
from functools import cached_property
from typing import Literal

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

from .ranking import RankingTable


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

    @cached_property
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

    @cached_property
    def hourly(self) -> tuple[Hour, ...]:
        return analyze_hourly(self.data.submissions)

    @cached_property
    def peak_hour(self) -> Hour | None:
        peak = max(self.hourly, key=lambda item: (item.total, item.hour))
        return peak if peak.total else None

    @cached_property
    def first_ac(self) -> SubmissionData | None:
        return get_first_ac(self.data.submissions)

    @cached_property
    def popular_problem(self) -> PopularProblem | None:
        return get_most_popular_problem(self.data.submissions)

    @cached_property
    def _by_uid(self):
        return best_rankings_by_uid(self.data.rankings)

    @cached_property
    def names(self) -> dict[str, DisplayName]:
        return display_names(self.data.submissions, self._by_uid.values())

    @cached_property
    def _daily_rows(self) -> list[RankingRow]:
        return rank_submissions(self.data.submissions, self.verdict, self.names)

    @property
    def champion(self) -> RankingRow | None:
        return self._daily_rows[0] if self._daily_rows else None

    @property
    def tied_first(self) -> bool:
        return len(self._daily_rows) > 1 and self._daily_rows[1].rank == 1

    @cached_property
    def leaders(self) -> RankingTable:
        return RankingTable.build(self._daily_rows, self.separate_columns, limit=5)

    @cached_property
    def daily_ranking(self) -> RankingTable | None:
        if self.mode == "rank":
            return None
        limit = None if self.verdict == "Accepted" else 10
        return RankingTable.build(self._daily_rows, self.separate_columns, limit)

    @cached_property
    def cumulative_ranking(self) -> RankingTable | None:
        if self.verdict != "Accepted":
            return None
        limit = {"now": 5, "full": 10, "rank": self.limit}[self.mode]
        rows = rank_cumulative(self._by_uid.values(), self.names, limit, self.show_unrated)
        return RankingTable.build(rows, self.separate_columns, limit)

    @property
    def columns(self) -> int:
        return max(t.columns for t in (self.daily_ranking, self.cumulative_ranking) if t is not None)

    @property
    def note(self) -> str:
        if self.data.fallback_at:
            return (
                f"{self.day}榜单数据过时，累计排名取自次日本地缓存（{self.data.fallback_at:%Y-%m-%d %H:%M}）"
            )
        if self.data.estimated and self.cumulative_ranking and self.cumulative_ranking.rows:
            return "累计过题数为估算值，重复通过往日已 AC 的题目可能被再次计入。"
        return ""
