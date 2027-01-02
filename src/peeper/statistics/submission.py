"""对提交记录进行只读分析。空样本的比率和均分没有定义。"""

from collections import Counter, defaultdict
from collections.abc import Iterable, Sequence
from datetime import datetime
from typing import NamedTuple

from peeper.models.base import SubmissionData
from peeper.models.base.model import Model


class SubmissionSummary(Model, frozen=True):
    total: int
    users: int
    verdicts: dict[str, int]
    average_score: float | None

    def share(self, verdict: str) -> float | None:
        return self.verdicts.get(verdict, 0) / self.total if self.total else None

    @property
    def ac_rate(self) -> float | None:
        return self.share("Accepted")


def summarize(rows: Sequence[SubmissionData]) -> SubmissionSummary:
    counts = Counter(row.verdict for row in rows)
    users = len({row.user.uid for row in rows})
    average = sum(row.score for row in rows) / len(rows) if rows else None
    return SubmissionSummary(total=len(rows), users=users, verdicts=dict(counts), average_score=average)


def get_first_ac(rows: Sequence[SubmissionData]) -> SubmissionData | None:
    return min((r for r in reversed(rows) if r.verdict == "Accepted"), key=lambda r: r.at, default=None)


class Hour(NamedTuple):
    hour: int
    total: int
    accepted: int

    @property
    def rate(self) -> float:
        return self.accepted / self.total if self.total else 0.0


def analyze_hourly(rows: Iterable[SubmissionData]) -> tuple[Hour, ...]:
    totals = [0] * 24
    passed = [0] * 24
    for row in rows:
        hour = datetime.fromtimestamp(row.at).hour
        totals[hour] += 1
        passed[hour] += row.verdict == "Accepted"
    return tuple(Hour(h, totals[h], passed[h]) for h in range(24))


class PopularProblem(NamedTuple):
    title: str
    users: int


def get_most_popular_problem(rows: Iterable[SubmissionData]) -> PopularProblem | None:
    users = defaultdict(set)
    latest = {}
    for row in rows:
        key = row.problem_key
        users[key].add(row.user.uid)
        if key not in latest or row.at > latest[key].at:
            latest[key] = row
    if not users:
        return None
    popular = max(users, key=lambda key: len(users[key]))
    return PopularProblem(latest[popular].problem_name, len(users[popular]))
