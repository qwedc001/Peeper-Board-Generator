from datetime import datetime

import pixie

from peeper.views.canvas import BoardView, Canvas
from peeper.views.footer import CompactLayout, Footer

from . import FONTS
from .sections import (
    CORNER_RADIUS,
    FERN,
    GOLD,
    INK,
    LEFT,
    MOSS,
    PAPER,
    RIGHT,
    ROW,
    RULE,
    RUST,
    SAGE,
    WIDTH,
    _bouquet,
    _flower,
    _leaf,
)


def _summary(c, stats):
    right_edge = c.image.width - LEFT
    span = right_edge - LEFT
    for i, (label, value) in enumerate(
        [
            ("总提交", stats.total_submits),
            ("参与人数", stats.users_submitted),
            ("AC 率", f"{stats.ac_rate:.2%}"),
            ("平均分", f"{stats.avg_score:.2f}"),
        ]
    ):
        x = LEFT + (i + 0.5) * span / 4
        if i:
            c.line(x - span / 8, 378, x - span / 8, 473, RULE, 2)
        c.number(
            x,
            368,
            str(value),
            56,
            RUST if i == 2 else INK,
            "H",
            width=240,
            align="center",
        )
        c.text(x, 448, label, 28, FERN, align="center")

    c.line(LEFT, 518, right_edge, 518, RULE, 2)
    c.text(LEFT, 548, "提交时段", 34, INK, "B")
    counts = [stats.hourly_data.get(str(i), (0, 0))[1] for i in range(24)]
    peak = max(counts)
    c.text(right_edge, 553, f"每小时最高 {peak} 次", 26, FERN, align="right")
    for i, count in enumerate(counts):
        x = LEFT + (i + 0.5) * span / 24
        if count:
            top = 724 - 104 * count / peak
            color = RUST if count == peak else MOSS
            c.line(x, 742, x, top, color, 6)
            _leaf(c, x, top + 12, 18, -19, color)
            _leaf(c, x, top + 19, -17, -15, color)
        else:
            c.circle(x, 735, 4, "#ABB798")
        if i % 3 == 0:
            c.text(x, 758, f"{i:02}:00", 22, FERN, align="center")
    c.line(LEFT, 742, right_edge, 742, FERN, 2)

    c.rect(0, 825, c.image.width, 174, "#EBEED9")
    c.line(c.image.width / 2, 859, c.image.width / 2, 965, "#CCD3B4", 2)
    first = stats.first_ac
    accepted = first.verdict == "Accepted"
    when = datetime.fromtimestamp(first.at).strftime("%H:%M:%S") if accepted else ""
    problem, users = stats.popular_problem
    for x, label, value in [
        (LEFT, f"最早通过   {when}", first.user.name if accepted else "暂无 AC"),
        (
            c.image.width / 2 + 44,
            f"热门题目   {users} 人提交",
            problem if users else "暂无提交",
        ),
    ]:
        c.text(x, 859, label, 27, FERN, width=span / 2 - 50)
        c.text(x, 906, value, 39, INK, "B", width=span / 2 - 50)


def _table(c, y, table):
    bottom = y + 139 + ROW * table.depth
    end = bottom + (58 if table.omitted else 0)
    if c is None:
        return end

    right_edge = c.image.width - LEFT
    _leaf(c, LEFT + 21, y + 91, -24, -33, MOSS)
    right_edge = c.image.width - LEFT
    _leaf(c, LEFT + 21, y + 91, 28, -42, FERN)
    c.text(LEFT + 68, y + 42, table.title, 44, INK, "H", width=690)
    c.text(
        right_edge, y + 56, f"单位  /  {table.unit}", 26, FERN, width=225, align="right"
    )
    c.line(LEFT, y + 119, right_edge, y + 119, INK, 3)
    if not table.rows:
        c.text(c.image.width / 2, y + 145, "暂无记录", 30, FERN, align="center")
    gap = 48
    width = (right_edge - LEFT - gap * (table.columns - 1)) // table.columns
    for i, row in enumerate(table.rows):
        col, index = divmod(i, table.depth)
        x = LEFT + col * (width + gap)
        if col and not index:
            c.line(x - gap / 2, y + 140, x - gap / 2, bottom - 15, RULE, 2)
        right = x + width
        top = y + 131 + index * ROW
        champion = row.rank == 1 and not row.unrated
        if index:
            c.line(x, top, right, top, RULE, 1.5)
        if champion:
            _flower(c, x + 32, top + 38, 28, "#EEC4A3")
            c.circle(x + 32, top + 38, 15, "#EEC4A3")
        color = RUST if champion else INK
        c.text(
            x + 32,
            top + 18,
            "*" if row.unrated else str(row.rank),
            29,
            color,
            "B",
            align="center",
        )
        c.text(
            x + 85,
            top + 14,
            row.name,
            33 if table.columns > 1 else 36,
            color,
            "B" if champion else "M",
            width=right - x - 204,
        )
        c.number(
            right, top + 14, str(row.value), 36, color, "B", width=110, align="right"
        )
    if table.omitted:
        c.text(
            c.image.width / 2,
            bottom + 6,
            f"另有 {table.omitted} 条记录未展示",
            26,
            FERN,
            align="center",
        )
    return end


class GardenView(BoardView):
    corner_radius = CORNER_RADIUS

    def _render_content(self) -> pixie.Image:
        start = 999 if self.model.stats else 328
        bottom = start
        for table in self.tables:
            bottom = _table(None, bottom, table)
        right_edge = RIGHT + self.expansion
        footer = Footer.board(
            self.config,
            self.model.snapshot_at,
            CompactLayout(
                right_edge - LEFT, INK, FERN, RUST,
                note=self.note, stars=self.has_stars, fonts=FONTS,
            ),
        )
        c = Canvas(
            WIDTH + self.expansion, bottom + 24 + footer.height,
            PAPER, fonts=FONTS,
        )
        c.rect(0, 0, c.image.width, 328, INK)
        c.right_art(_bouquet, WIDTH, 328, INK)
        c.text(LEFT, 46, self.name, 32, SAGE, "B", width=560 + self.expansion)
        c.text(LEFT, 104, self.title, 86, PAPER, "H", width=600)
        c.text(LEFT, 239, self.model.target.strftime("%Y.%m.%d"), 32, GOLD, "B")
        if self.model.stats:
            _summary(c, self.model.stats)
        top = start
        for table in self.tables:
            top = _table(c, top, table)
        c.line(LEFT, bottom + 24, right_edge, bottom + 24, INK, 2)
        footer.draw(c, LEFT, bottom + 24)
        return c.image
