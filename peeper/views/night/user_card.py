"""夜航 · race credentials and a timeline of recent activity."""

from math import cos, radians, sin

import pixie

from peeper.views.base import CONTENT_MARGIN
from peeper.views.canvas import Canvas, wrap_lines
from peeper.views.card import CardView
from peeper.views.footer import CompactLayout, Footer, FooterSpacing

from .sections import (
    AMBER,
    CORNER_RADIUS,
    FRAME,
    INK,
    MARGIN,
    MINT,
    MUTED,
    PANEL,
    RULE,
    SPAN,
    WHITE,
    WIDTH,
    draw_skyline,
)


def _instruments(c, top, values, featured):
    width = SPAN / len(values)
    c.rect(MARGIN, top, SPAN, 141, PANEL, 18)
    for i, (label, value) in enumerate(values):
        x = MARGIN + width * i
        if i:
            c.rect(x, top + 27, 2, 87, RULE)
        color = (
            AMBER if featured else MINT if "AC" in label or "通过" in label else WHITE
        )
        if len(values) == 1:
            c.text(x + 29, top + 46, label, 35, MUTED, width=465)
            c.number(
                x + width - 29, top + 35, value, 52, color, width=521, align="right"
            )
        else:
            c.text(x + 29, top + 15, label, 29, MUTED, width=width - 58)
            c.number(x + 27, top + 55, value, 52, color, width=width - 55)


class NightCard(CardView):
    icon_size = 66
    icon_weight = "M"
    corner_radius = CORNER_RADIUS
    frame = FRAME

    def _header(self, c):
        draw_skyline(c)
        for i in range(24):
            c.rect(
                MARGIN + i * 15,
                CONTENT_MARGIN,
                4,
                24 if i % 4 == 0 else 12,
                MINT if i % 4 == 0 else MUTED,
            )
        c.text(MARGIN - 3, 105, "选手名片", 74, WHITE, "H")
        c.rect(MARGIN, 226, 76, 76, WHITE, 14)
        self.picture(c, self.icon, MARGIN + 5, 231, self.icon_size, 10)
        x = MARGIN + 96
        name = self.info.data_source or self.info.platform_name
        show_platform = self.info.platform_name and name != self.info.platform_name
        c.text(x, 219 if show_platform else 240, name, 28, MUTED, "M", width=560 - x)
        if show_platform:
            c.text(x, 265, self.info.platform_name, 27, MUTED, width=560 - x)

    def _portrait(self, c, y):
        x = MARGIN + 124
        c.circle(x, y, 125, PANEL)
        for i in range(48):
            a = radians(90 + i * 7.5)
            r = 110 if i % 4 else 104
            color = AMBER if i in (31, 32, 33) else MINT if i % 4 == 0 else "#40677F"
            c.line(
                x + r * cos(a),
                y + r * sin(a),
                x + 120 * cos(a),
                y + 120 * sin(a),
                color,
                4,
            )
        c.circle(x, y, 97, RULE)
        if self.avatar is not None:
            self.picture(c, self.avatar, x - 96, y - 96, 192, 96)
        else:
            initial = self.info.handle.strip()[:1]
            if self.info.handle == "用户不存在" or not initial:
                initial = "?"
            c.text(x, y - 65, initial, 100, WHITE, "H", align="center", width=144)

    def _render_content(self) -> pixie.Image:
        info = self.info
        profile = wrap_lines(info.timeline, 800, 31)
        contacts = wrap_lines(info.social, 800, 31)
        block = 93 + 45 * (len(profile) + len(contacts))
        y = 357 + max(250, block) + 38
        gauges = []
        if info.rating:
            gauges.append(("Rating", info.rating))
        if info.rank:
            gauges.append(("排名", info.rank))
        panels = []
        if gauges:
            panels.append((y, gauges, True))
            y += 157
        for i in range(0, len(info.metrics), 4):
            panels.append((y, info.metrics[i : i + 4], False))
            y += 157
        sections = []
        for section in info.sections:
            recent = section.title == "最近提交"
            top = y
            rows = []
            if section.title:
                y += 83
            for line in section.lines:
                lines = wrap_lines([line], SPAN - 55 if recent else SPAN, 34)
                if not lines:
                    continue
                rows.append((y, lines, line))
                y += len(lines) * 50 + (20 if recent else 4)
            sections.append((top, section.title, recent, rows))
            y += 28
        footer = Footer.card(
            self.info,
            CompactLayout(
                SPAN,
                WHITE,
                MUTED,
                MINT,
                spacing=FooterSpacing(bottom=FRAME.vertical + 27),
            ),
        )
        c = Canvas(WIDTH, y + footer.height, INK)
        self._header(c)
        self._portrait(c, 482)
        top = 357 + max(0, (250 - block) // 2)
        c.text(MARGIN + 276, top, info.handle, 63, WHITE, "H", width=800)
        top += 93
        for lines, color in [(profile, MUTED), (contacts, MINT)]:
            for line in lines:
                c.text(MARGIN + 276, top, line, 31, color)
                top += 45

        for pos, values, featured in panels:
            _instruments(c, pos, values, featured)
        for top, title, recent, rows in sections:
            if title:
                for x in (MARGIN, MARGIN + 19):
                    c.polygon(
                        [
                            (x, top + 56),
                            (x + 11, top + 19),
                            (x + 23, top + 19),
                            (x + 12, top + 56),
                        ],
                        MINT,
                    )
                c.text(MARGIN + 60, top + 7, title, 43, WHITE, "H", width=SPAN - 60)
            if recent and rows:
                c.rect(MARGIN + 15, rows[0][0] + 23, 3, rows[-1][0] - rows[0][0], RULE)
            for row_y, lines, line in rows:
                if recent:
                    color = MINT if " · Accepted · " in line else MUTED
                    c.circle(MARGIN + 16, row_y + 23, 16, INK)
                    c.circle(MARGIN + 16, row_y + 23, 10, color)
                for j, item in enumerate(lines):
                    c.text(
                        MARGIN + (55 if recent else 0), row_y + j * 50, item, 34, WHITE
                    )
        c.rect(MARGIN, y, SPAN, 2, RULE)
        footer.draw(c, MARGIN, y)
        return c.image
