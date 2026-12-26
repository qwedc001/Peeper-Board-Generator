"""排名展示规则。所有列共用同一个可见范围和比例尺。"""

from dataclasses import dataclass
from functools import cached_property
from itertools import groupby
from math import ceil

from peeper.statistics.ranking import RankingRow

MAX_ROWS = 100


@dataclass(frozen=True)
class Omitted:
    count: int
    value: float
    unrated: bool


def _fold(rows: list[RankingRow], limit: int | None):
    for rank, group in groupby(rows, key=lambda row: None if row.unrated else row.rank):
        block = list(group)
        cutoff = rank is not None and rank == limit
        if len(block) <= (4 if cutoff else 5):
            yield from block
            continue
        yield from block[:4] if cutoff else block[:2]
        # 星标用户分数可能不同，虚线位于两侧可见分值之间。
        value = (block[1].value + block[-2].value) / 2 if rank is None else block[0].value
        yield Omitted(len(block) - 4, value, rank is None)
        if not cutoff:
            yield from block[-2:]


@dataclass(frozen=True)
class RankingTable:
    rows: tuple[RankingRow | Omitted, ...]
    columns: int
    omitted: int = 0
    limit: int | None = None

    @classmethod
    def build(cls, rows: list[RankingRow], separate: bool, limit: int | None = None):
        if limit is not None:
            rows = [r for r in rows if r.rank <= limit]
        folded = list(_fold(rows, limit))
        if len(folded) > MAX_ROWS:
            # 优先给计入排名的选手留位置，其余名额按原顺序补齐。
            rated = sum(isinstance(r, RankingRow) and not r.unrated for r in folded)
            spare = max(0, MAX_ROWS - rated)
            visible = []
            for row in folded:
                if isinstance(row, Omitted) or row.unrated:
                    if not spare:
                        continue
                    spare -= 1
                visible.append(row)
                if len(visible) == MAX_ROWS:
                    break
            folded = visible
        hidden = len(rows) - sum(r.count if isinstance(r, Omitted) else 1 for r in folded)
        columns = min(3, 1 + len(folded) // 15) if separate else 1
        return cls(tuple(folded), columns, hidden, limit)

    @cached_property
    def chunks(self):
        depth = max(1, ceil(len(self.rows) / self.columns))
        return tuple(self.rows[i : i + depth] for i in range(0, len(self.rows), depth))

    @cached_property
    def maximum(self):
        return max((row.value for row in self.rows), default=0)

    @cached_property
    def minimum(self):
        return min((row.value for row in self.rows), default=0)

    def fraction(self, row: RankingRow | Omitted) -> float:
        return (row.value - self.minimum + 1) / (self.maximum - self.minimum + 1)
