import pixie

from peeper.views.canvas import BoardView, Canvas
from peeper.views.folding import Omitted
from peeper.views.footer import CompactLayout, Footer, FooterSpacing
from peeper.views.highlights import highlights, spotlight

from . import FONTS
from .sections import (
    CORNER_RADIUS,
    FERN,
    FRAME,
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
    TOP,
    WIDTH,
    _bouquet,
    _flower,
    _leaf,
)


def _summary(c, stats, feature):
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
    if peak:
        c.text(right_edge, 553, "深色茎段为通过", 26, FERN, align="right")
    for i, count in enumerate(counts):
        x = LEFT + (i + 0.5) * span / 24
        if count:
            top = 724 - 104 * count / peak
            color = RUST if count == peak else MOSS
            c.line(x, 742, x, top, SAGE, 6)
            rate = stats.hourly_data[str(i)][0]
            if rate:
                c.line(x, 742, x, 742 - rate * (742 - top), INK, 6)
            _leaf(c, x, top + 12, 18, -19, color)
            _leaf(c, x, top + 19, -17, -15, color)
        else:
            c.circle(x, 735, 4, "#ABB798")
        if i % 3 == 0:
            c.text(x, 758, f"{i:02}:00", 22, FERN, align="center")
    c.line(LEFT, 742, right_edge, 742, FERN, 2)

    c.rect(0, 825, c.image.width, 174, "#EBEED9")
    c.line(c.image.width / 2, 859, c.image.width / 2, 965, "#CCD3B4", 2)
    problem, users = stats.popular_problem
    for x, label, value in [
        (LEFT, f"{feature.label}   {feature.detail}", feature.name),
        (
            c.image.width / 2 + 44,
            f"{feature.popular}   {users} 人提交",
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
    _leaf(c, LEFT + 21, y + 91, 28, -42, FERN)
    c.text(LEFT + 68, y + 42, table.title, 44, INK, "H", width=right_edge - LEFT - 68)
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
        if isinstance(row, Omitted):
            c.text(
                x + width / 2,
                top + (ROW - 40) / 2,
                f"… 省略 {row.count} 人 …",
                28,
                FERN,
                align="center",
            )
            continue
        champion = row.rank == 1 and not row.unrated
        if index:
            c.line(x, top, right, top, RULE, 1.5)
        if champion:
            _flower(c, x + 32, top + 38, 28, "#EEC4A3")
            c.circle(x + 32, top + 38, 15, "#EEC4A3")
        c.rank_bar(
            table,
            row,
            x + 76,
            top + 12,
            width - 76,
            52,
            "#F6DDC0" if champion else "#DEE8CD",
        )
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
            width=right - x - 214,
        )
        c.number(
            right - 10,
            top + 14,
            str(row.value),
            36,
            color,
            "B",
            width=110,
            align="right",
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
    frame = FRAME

    def _render_content(self) -> pixie.Image:
        start = 999 if self.model.stats else 328
        details = highlights(self.model, RIGHT + self.expansion - LEFT, FONTS)
        start += details.height + (22 if details.height else 0)
        bottom = start
        for table in self.tables:
            bottom = _table(None, bottom, table)
        right_edge = RIGHT + self.expansion
        footer = Footer.board(
            self.config,
            self.model.snapshot_at,
            CompactLayout(
                right_edge - LEFT,
                INK,
                FERN,
                RUST,
                note=self.note,
                fonts=FONTS,
                spacing=FooterSpacing(bottom=FRAME.vertical + 27),
            ),
        )
        c = Canvas(
            WIDTH + self.expansion,
            bottom + 24 + footer.height,
            PAPER,
            fonts=FONTS,
        )
        c.rect(0, 0, c.image.width, 328, INK)
        c.right_art(_bouquet, WIDTH, 328, INK)
        c.text(LEFT, TOP - 5, self.name, 32, SAGE, "B", width=560 + self.expansion)
        c.label(LEFT, 156, self.title, 86, PAPER, width=600, center=True)
        c.text(LEFT, 239, self.model.target.strftime("%Y.%m.%d"), 32, GOLD, "B")
        if self.model.stats:
            _summary(c, self.model.stats, spotlight(self.model))
            details.draw(c, LEFT, 1035, RUST, INK)
        top = start
        for table in self.tables:
            top = _table(c, top, table)
        c.line(LEFT, bottom + 24, right_edge, bottom + 24, INK, 2)
        footer.draw(c, LEFT, bottom + 24)
        return c.image
