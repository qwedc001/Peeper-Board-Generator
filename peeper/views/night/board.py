from datetime import datetime

import pixie

from peeper.views.canvas import BoardView, Canvas
from peeper.views.footer import CompactLayout, Footer

from .sections import (
    AMBER,
    CORNER_RADIUS,
    INK,
    MARGIN,
    MINT,
    MUTED,
    PANEL,
    ROW,
    RULE,
    SPAN,
    WHITE,
    WIDTH,
    _skyline,
)


def _telemetry(c, stats):
    extra = c.image.width - WIDTH
    span = SPAN + extra
    c.rect(MARGIN, 344, span, 412, PANEL, 20)
    measurements = [
        ("提交总数", str(stats.total_submits)),
        ("提交人数", str(stats.users_submitted)),
        ("通过率", f"{stats.ac_rate:.2%}"),
        ("平均分", f"{stats.avg_score:.2f}"),
    ]
    for i, (label, value) in enumerate(measurements):
        x = 98 + (264 + extra / 4) * i
        c.text(x, 370, label, 28, MUTED)
        c.number(x - 2, 409, value, 56, MINT if i == 2 else WHITE, "H", width=232)
        if i:
            c.rect(x - 32, 378, 2, 91, RULE)

    hourly = [stats.hourly_data.get(str(hour), (0, 0)) for hour in range(24)]
    peak = max(total for rate, total in hourly)
    c.text(98, 507, "分时提交", 31, WHITE, "B")
    if peak:
        c.text(264, 512, f"峰值 {peak} 次", 26, MUTED)
    for x, color, label in [
        (805 + extra, "#5279A2", "未通过"),
        (995 + extra, MINT, "通过"),
    ]:
        c.rect(x, 521, 20, 13, color)
        c.text(x + 30, 508, label, 27, MUTED)
    for y in (574, 630, 686):
        c.rect(98, y, 1004 + extra, 2, RULE)
    for h, (rate, total) in enumerate(hourly):
        x = 117 + h * (42 + extra / 23)
        if total:
            height = max(3, round(112 * total / peak))
            c.rect(x - 13, 686 - height, 26, height, "#5279A2")
            if rate:
                accepted = max(2, round(height * rate))
                c.rect(x - 13, 686 - accepted, 26, accepted, MINT)
        if h % 3 == 0 or h == 23:
            c.text(x, 699, f"{h:02d}", 26, MUTED, align="center")
    if not peak:
        c.text(c.image.width / 2, 600, "暂无提交", 32, MUTED, align="center")

    first = stats.first_ac
    title, users = stats.popular_problem
    has_ac = first.verdict == "Accepted"
    stamp = datetime.fromtimestamp(first.at).strftime("%H:%M:%S") if has_ac else ""
    for x, label, detail, value in [
        (MARGIN, "最早通过", stamp, first.user.name if has_ac else "暂无通过"),
        (
            625 + extra / 2,
            "热门题目",
            f"{users} 人提交" if users else "",
            title or "暂无题目",
        ),
    ]:
        c.rect(x, 796, 5, 94, AMBER)
        c.text(x + 25, 788, label, 28, AMBER, "B")
        c.text(x + 170, 788, detail, 28, MUTED, width=330)
        c.text(x + 25, 835, value, 40, WHITE, "B", width=482 + extra / 2)


def _table(c, y, table, accent):
    span = c.image.width - 2 * MARGIN
    split = table.columns > 1
    # Two clipped strokes are the timing gate used at the start of each race.
    for x in (MARGIN, MARGIN + 19):
        c.polygon(
            [(x, y + 47), (x + 11, y + 10), (x + 23, y + 10), (x + 12, y + 47)], accent
        )
    c.text(MARGIN + 60, y - 2, table.title, 44, WHITE, "H", width=720)
    c.text(
        MARGIN + span,
        y + 12,
        "单位 · " + table.unit,
        28,
        MUTED,
        align="right",
        width=280,
    )
    y += 79
    if not table.rows:
        c.rect(MARGIN, y, span, ROW, PANEL, 10)
        c.text(c.image.width / 2, y + 17, "暂无排名", 32, MUTED, align="center")
        return
    maximum = max(1, max(r.value for r in table.rows))
    width = (span - (table.columns - 1) * 40) // table.columns
    for i, row in enumerate(table.rows):
        col, index = divmod(i, table.depth)
        left = MARGIN + col * (width + 40)
        top = y + index * ROW
        leader = row.rank == 1 and not row.unrated
        color = AMBER if leader else MUTED if row.unrated else accent
        if leader:
            c.rect(left, top, width, ROW - 4, "#2C2930", 10)
        else:
            c.rect(left, top + ROW - 3, width, 2, "#1B2C42")
        rank = "*" if row.unrated else f"{row.rank:02d}"
        c.text(left + 45, top + 17, rank, 32, color, "B", width=80, align="center")
        right = left + width - 18
        c.text(
            left + 93,
            top + 13,
            row.name,
            35 if split else 38,
            WHITE if not row.unrated else MUTED,
            "B" if leader else "M",
            width=width - (250 if split else 539),
        )
        c.number(
            right, top + 12, str(row.value), 39, color, "H", width=126, align="right"
        )
        if not split:
            start = right - 397
            c.rect(start, top + 34, 258, 9, RULE)
            if row.value > 0:
                c.rect(start, top + 34, max(3, 258 * row.value / maximum), 9, color)
            for j in range(1, 12):
                c.rect(start + 21.5 * j, top + 34, 3, 9, "#2C2930" if leader else INK)


class NightView(BoardView):
    corner_radius = CORNER_RADIUS

    def _render_content(self) -> pixie.Image:
        y = 950 if self.model.stats is not None else 362
        span = SPAN + self.expansion
        layouts = []
        for table in self.tables:
            layouts.append((y, table))
            y += 79 + ROW * table.depth
            y += (54 if table.omitted else 0) + 52

        footer = Footer.board(
            self.config,
            self.model.snapshot_at,
            CompactLayout(
                span, WHITE, MUTED, MINT, note=self.note, stars=self.has_stars
            ),
        )
        c = Canvas(WIDTH + self.expansion, y + footer.height, INK)
        c.right_art(_skyline, WIDTH, 328, INK)
        c.text(
            MARGIN, 43, self.model.target.strftime("%Y  /  %m  /  %d"), 31, MINT, "B"
        )
        c.text(MARGIN - 4, 106, self.title, 81, WHITE, "H", width=575)
        c.text(MARGIN, 237, self.name, 39, WHITE, "B", width=525 + self.expansion)
        if self.model.stats is not None:
            _telemetry(c, self.model.stats)
        for i, (top, table) in enumerate(layouts):
            accent = AMBER if self.alias != "AC" and i == 0 else MINT
            _table(c, top, table, accent)
            if table.omitted:
                bottom = top + 79 + ROW * table.depth
                c.text(
                    MARGIN + span,
                    bottom + 10,
                    f"另有 {table.omitted} 条未显示",
                    29,
                    MUTED,
                    align="right",
                )
        c.rect(MARGIN, y - 8, span, 2, RULE)
        footer.draw(c, MARGIN, y)
        return c.image
