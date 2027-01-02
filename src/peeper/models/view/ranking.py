"""排名展示规则。所有列共用同一个可见范围和比例尺。"""

from functools import cached_property
from itertools import groupby
from math import ceil

from peeper.models.base.model import Model
from peeper.statistics.ranking import RankingRow

STAR_ROW_BUDGET = 100


class Omitted(Model, frozen=True):
    count: int
    value: float
    unrated: bool


def _fold_ties(rows: list[RankingRow], limit: int | None):
    # 星标不占名次，也不能把一组并列拆成若干小组而绕过折叠。
    for rank, group in groupby(rows, key=lambda row: row.rank):
        block = list(group)
        rated = sum(not row.unrated for row in block)
        if rated <= (4 if rank == limit else 5):
            yield from block
            continue
        # 截止位保留前四人，其他长并列保留首尾各两人。星标仍按原顺序显示。
        head = 4 if rank == limit else 2
        hidden = rated - 4
        index = 0
        for row in block:
            if row.unrated:
                yield row
                continue
            index += 1
            if index <= head or index > head + hidden:
                yield row
            elif index == head + 1:
                yield Omitted(count=hidden, value=row.value, unrated=False)


def _fold(rows: list[RankingRow], limit: int | None):
    for unrated, group in groupby(_fold_ties(rows, limit), key=lambda row: row.unrated):
        if not unrated:
            yield from group
            continue
        block = list(group)
        if len(block) <= 5:
            yield from block
            continue
        yield from block[:2]
        # 星标用户分数可能不同，虚线位于两侧可见分值之间。
        yield Omitted(count=len(block) - 4, value=(block[1].value + block[-2].value) / 2, unrated=True)
        yield from block[-2:]


class RankingTable(Model, frozen=True):
    rows: tuple[RankingRow | Omitted, ...]
    columns: int
    omitted: int = 0
    limit: int | None = None

    @classmethod
    def build(cls, rows: list[RankingRow], separate: bool, limit: int | None = None):
        if limit is not None:
            rows = [r for r in rows if r.rank <= limit]
        folded = list(_fold(rows, limit))
        if limit is not None and len(folded) > STAR_ROW_BUDGET:
            # 名次上限不是行数上限。只限制额外的星标行，保留截止名次的并列和折叠提示。
            spare = max(0, STAR_ROW_BUDGET - sum(not row.unrated for row in folded))
            visible = []
            for row in folded:
                if row.unrated:
                    if not spare:
                        continue
                    spare -= 1
                visible.append(row)
            folded = visible
        hidden = len(rows) - sum(r.count if isinstance(r, Omitted) else 1 for r in folded)
        columns = min(3, 1 + len(folded) // 15) if separate else 1
        return cls(rows=tuple(folded), columns=columns, omitted=hidden, limit=limit)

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
