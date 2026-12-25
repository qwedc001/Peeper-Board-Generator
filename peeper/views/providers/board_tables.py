"""榜单行、折叠、分栏与表格绑定。"""

from collections.abc import Mapping
from dataclasses import dataclass
from functools import cached_property
from itertools import groupby


@dataclass(frozen=True)
class Row:
    rank: int
    name: str
    value: int
    unrated: bool
    uid: str = ""
    name_parts: tuple[str, str] | None = None

    @property
    def handle(self):
        return self.name_parts[0] if self.name_parts else self.name

    @property
    def suffix(self):
        return self.name_parts[1].strip() if self.name_parts else ""


@dataclass(frozen=True)
class Omitted:
    count: int


def rank_rows(data, verdict: str = "Accepted") -> list[Row]:
    rows = []
    for item in data:
        # 每日排名含首次提交时间，累计排名只有题数。
        value = item[verdict]
        score = value[1] if isinstance(value, tuple) else value
        rows.append(
            Row(
                item["rank"],
                item["user"],
                int(score),
                item.get("unrated", False),
                item.get("uid", ""),
                item.get("user_parts"),
            )
        )
    return rows


def fold_rows(rows: list[Row], limit: int = -1) -> list[Row | Omitted]:
    """并列超过五人时保留首尾各两人，Top N 截止位只保留前四人。"""
    result = []
    for rank, group in groupby(rows, key=lambda row: None if row.unrated else row.rank):
        block = list(group)
        cutoff = limit > 0 and rank == limit
        if len(block) <= (4 if cutoff else 5):
            result.extend(block)
            continue
        result.extend(block[:4] if cutoff else block[:2])
        result.append(Omitted(len(block) - 4))
        if not cutoff:
            result.extend(block[-2:])
    return result


def rank_columns(row_count: int, separate_columns: bool) -> int:
    """按折叠后可见行数分栏。"""
    return min(3, 1 + row_count // 15) if separate_columns else 1


def rank_depth(row_count: int, columns: int) -> int:
    """空榜保留一行。"""
    return max(1, (row_count + columns - 1) // columns)


@dataclass(frozen=True)
class Table:
    title: str
    rows: list[Row | Omitted]
    omitted: int
    columns: int
    limit: int = -1

    @cached_property
    def maximum(self) -> int:
        return max((row.value for row in self.rows if isinstance(row, Row)), default=0)

    @cached_property
    def depth(self) -> int:
        return rank_depth(len(self.rows), self.columns)

    @cached_property
    def chunks(self):
        scale = max(1, self.maximum)
        depth = self.depth
        rows = [_rank_row(row, scale) for row in self.rows]
        return [rows[i : i + depth] for i in range(0, len(rows), depth)]


MAX_TABLE_ROWS = 100


def make_table(
    title: str,
    data: list[dict],
    separate: bool,
    verdict: str = "Accepted",
    limit: int = -1,
) -> Table:
    rows = rank_rows(data, verdict)
    folded = fold_rows(rows, limit)
    if len(folded) <= MAX_TABLE_ROWS:
        return Table(title, folded, 0, rank_columns(len(folded), separate), limit)
    # 限制图片高度，优先保留计入排名的用户。
    rated = sum(isinstance(row, Row) and not row.unrated for row in folded)
    slots = max(0, MAX_TABLE_ROWS - rated)
    visible = []
    omitted = len(rows)
    for row in folded:
        if isinstance(row, Omitted) or row.unrated:
            if not slots:
                continue
            slots -= 1
        visible.append(row)
        omitted -= row.count if isinstance(row, Omitted) else 1
        if len(visible) == MAX_TABLE_ROWS:
            break
    return Table(title, visible, omitted, rank_columns(len(visible), separate), limit)


def _rank_row(row, scale):
    if isinstance(row, Omitted):
        return {"message": f"… 省略 {row.count} 人 …"}
    leader = row.rank == 1 and not row.unrated
    return {
        "message": "",
        "rank": "*" if row.unrated else f"{row.rank:02d}",
        "data": row,
        "leader": leader,
        "normal": not (leader or row.unrated),
        "progress": max(0, row.value) / scale,
    }


class TableBinding(Mapping):
    """模板读到 columns 才生成列数据，分组与表格共用同一份列。"""

    def __init__(self, table: Table, **style):
        self._fields = {"title": table.title, "data": table, **style}

    def __getitem__(self, key):
        if key == "columns":
            return self._fields["data"].chunks
        return self._fields[key]

    def __iter__(self):
        yield from self._fields
        yield "columns"

    def __len__(self):
        return len(self._fields) + 1


def grouped_columns(tables: list[Table], separate_columns: bool):
    """将长度相近的两张短表并排，其余表格各占一行。"""
    paired = False
    if separate_columns and len(tables) == 2 and all(t.columns == 1 for t in tables):
        sizes = [len(t.rows) for t in tables]
        paired = max(sizes) <= min(sizes) * 1.5 + 2
    for group in [tables] if paired else [[t] for t in tables]:
        count = sum(t.columns for t in group)
        depth = max(t.depth for t in group)
        columns = []
        for table in group:
            # 报纸空榜也保留标题栏。
            for i, entries in enumerate(table.chunks or [[]]):
                columns.append(
                    {
                        "title": table.title + ("（续）" if i else ""),
                        "multi": count > 1,
                        "rows": entries,
                        "blanks": range(depth - max(1, len(entries))) if table.omitted else (),
                        "note": (
                            f"另有 {table.omitted} 条记录未列出"
                            if table.omitted and i == table.columns - 1
                            else ""
                        ),
                    }
                )
        yield columns
