from datetime import datetime

import pixie

from peeper.views.canvas import BoardView, Canvas
from peeper.views.footer import CompactLayout, Footer

from . import FONTS
from .sections import (
    CORNER_RADIUS,
    GUTTER,
    INK,
    MARGIN,
    MUTED,
    PAPER,
    RED,
    ROW,
    RULE,
    WIDTH,
    _checkers,
    _rule,
    _sprinter,
)


class PressView(BoardView):
    corner_radius = CORNER_RADIUS

    def _masthead(self, c):
        _rule(c, 32)
        _sprinter(c, MARGIN, 70)
        if self.expansion:
            for i in range(3):
                c.rect(
                    800, 124 + i * 18, self.expansion - 30, 6, RED if i == 1 else INK
                )
        c.number(254, 59, self.title, 124, INK, width=516)
        c.rect(self.right - 346, 78, 3, 134, INK)
        day = self.model.target
        c.text(self.right, 76, day.strftime("%Y.%m.%d"), 51, INK, "H", align="right")
        weekday = "一二三四五六日"[day.weekday()]
        c.text(self.right, 157, f"星期{weekday}", 33, INK, "B", align="right")
        c.rect(MARGIN, 248, self.span, 3, INK)
        c.text(MARGIN, 263, self.name, 37, INK, "B", width=self.span - 130)
        _checkers(c, self.right - 96, 271)
        if self.model.stats:
            _rule(c, 326)

    def _daily(self, c, stats):
        summary = [
            ("提交总数", str(stats.total_submits)),
            ("提交人数", str(stats.users_submitted)),
            ("通过率", f"{stats.ac_rate:.2%}" if stats.total_submits else "—"),
            ("平均分", f"{stats.avg_score:.2f}" if stats.total_submits else "—"),
        ]
        for i, (label, value) in enumerate(summary):
            x = MARGIN + i * self.span / 4
            if i:
                c.rect(x, 371, 2, 103, RULE)
            mid = x + self.span / 8
            c.number(mid, 357, value, 55, INK, "H", width=248, align="center")
            c.text(mid, 437, label, 30, MUTED, "B", align="center")
        c.rect(MARGIN, 507, self.span, 3, INK)
        c.rect(self.width // 2, 538, 2, 244, RULE)
        first = stats.first_ac
        accepted = bool(stats.verdict_data.get("verdicts", {}).get("Accepted"))
        c.polygon([(54, 539), (234, 539), (213, 590), (54, 590)], RED)
        c.text(69, 542, "最速 AC", 33, PAPER, "H")
        if accepted:
            clock = datetime.fromtimestamp(first.at).strftime("%H:%M:%S")
            c.text(MARGIN + self.half, 539, clock, 38, RED, "B", align="right")
        c.text(
            MARGIN,
            600,
            first.user.name if accepted else "暂无通过",
            57,
            INK,
            "H",
            width=self.half,
        )
        c.text(
            MARGIN,
            689,
            first.problem_name if accepted else "—",
            35,
            INK,
            width=self.half,
        )
        c.text(self.half + MARGIN + GUTTER, 538, "分时提交量", 36, INK, "H")
        counts = [stats.hourly_data.get(str(hour), (0, 0))[1] for hour in range(24)]
        peak = max(counts)
        if peak:
            c.text(self.right, 542, f"峰值 {peak} 次", 30, MUTED, "B", align="right")
        left = self.right - self.half
        for y in (610, 666, 722):
            c.rect(left, y, self.half, 2, RULE if y < 722 else INK)
        step = self.half / 24
        for hour, count in enumerate(counts):
            if count:
                h = max(4, round(112 * count / peak))
                c.rect(
                    left + hour * step + 3,
                    722 - h,
                    step - 6,
                    h,
                    RED if count == peak else INK,
                )
        for hour in range(0, 25, 6):
            align = "left" if hour == 0 else "right" if hour == 24 else "center"
            c.text(left + hour * step, 734, f"{hour:02d}", 28, MUTED, "M", align=align)
        c.rect(MARGIN, 808, self.span, 2, RULE)
        title, users = stats.popular_problem
        c.text(MARGIN, 828, "热门题目", 34, INK, "H")
        c.text(
            MARGIN + 180,
            828,
            title if users else "暂无提交",
            34,
            INK,
            width=self.span - 420,
        )
        if users:
            c.text(self.right, 828, f"{users} 人提交", 34, INK, "B", align="right")

    def _column(self, c, x, y, width, table, rows, continued):
        c.rect(x, y, width, 7, INK)
        title = table.title + ("（续）" if continued else "")
        size = 36 if width < self.span else 42
        c.text(x, y + 19, title, size, INK, "H", width=width - 106)
        c.text(x + width, y + 24, table.unit, 30, MUTED, "B", width=95, align="right")
        c.rect(x, y + 88, width, 3, INK)
        top = y + 91
        if not rows:
            c.text(x, top + 9, "暂无记录", 34, MUTED)
        for i, row in enumerate(rows):
            y0 = top + i * ROW
            if i:
                c.rect(x, y0, width, 1, RULE)
            leader = row.rank == 1 and not row.unrated
            color, weight = (RED, "H") if leader else (INK, "M")
            rank = "*" if row.unrated else f"{row.rank:02d}"
            c.text(x, y0 + 9, rank, 35, color, "H", width=73)
            value_width = c.number(
                x + width,
                y0 + 7,
                str(row.value),
                38,
                color,
                "H",
                width=width // 4,
                align="right",
            )
            c.text(
                x + 86,
                y0 + 9,
                row.name,
                35,
                color,
                weight,
                width=width - 108 - value_width,
            )

    def _layout(self):
        tables = self.tables
        if (
            self.separate_columns
            and len(tables) == 2
            and all(t.columns == 1 for t in tables)
        ):
            a, b = (len(table.rows) for table in tables)
            if max(a, b) <= min(a, b) * 1.5 + 2:
                yield [(table, table.rows, False) for table in tables]
                return
        for table in tables:
            yield [
                (table, table.rows[i * table.depth : (i + 1) * table.depth], i > 0)
                for i in range(table.columns)
            ]

    def _render_content(self) -> pixie.Image:
        self.width = WIDTH + self.expansion
        self.right = self.width - MARGIN
        self.span = self.right - MARGIN
        self.half = (self.span - GUTTER) // 2
        groups = list(self._layout())
        top = 902 if self.model.stats else 326
        heights = [
            91
            + ROW * max(1, *(len(rows) for _, rows, _ in group))
            + (52 if any(table.omitted for table, _, _ in group) else 0)
            + 34
            for group in groups
        ]
        footer = Footer.board(
            self.config,
            self.model.snapshot_at,
            CompactLayout(
                self.span, INK, MUTED, RED,
                note=self.note, stars=self.has_stars, fonts=FONTS,
            ),
        )
        height = top + sum(heights) + footer.height
        c = Canvas(self.width, height, PAPER, fonts=FONTS)
        self._masthead(c)
        if self.model.stats:
            self._daily(c, self.model.stats)
        for group, height in zip(groups, heights, strict=True):
            width = (self.span - (len(group) - 1) * GUTTER) // len(group)
            for i, (table, rows, continued) in enumerate(group):
                x = MARGIN + i * (width + GUTTER)
                if i:
                    c.rect(x - GUTTER // 2, top, 2, height - 34, RULE)
                self._column(c, x, top, width, table, rows, continued)
                if table.omitted and (i == len(group) - 1 or not group[i + 1][2]):
                    c.text(
                        x,
                        top + height - 80,
                        f"另有 {table.omitted} 条记录未列出",
                        29,
                        MUTED,
                    )
            top += height
        _rule(c, top)
        footer.draw(c, MARGIN, top)
        return c.image
