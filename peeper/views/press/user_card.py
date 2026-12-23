"""赛点晨报 · 人物专刊。"""

import pixie

from peeper.views.canvas import Canvas
from peeper.views.card import CardView
from peeper.views.footer import CompactLayout, Footer, FooterSpacing

from . import FONTS
from .sections import (
    CORNER_RADIUS,
    FRAME,
    INK,
    MARGIN,
    MUTED,
    PAPER,
    RED,
    RIGHT,
    RULE,
    SPAN,
    WIDTH,
    _checkers,
    _rule,
    _sprinter,
)

PORTRAIT = 274
BYLINE = MARGIN + PORTRAIT + 52


class PressCard(CardView):
    icon_size = 46
    icon_weight = "B"
    icon_fonts = FONTS
    corner_radius = CORNER_RADIUS
    frame = FRAME

    def _header(self, c):
        _rule(c, MARGIN)
        _sprinter(c, MARGIN, MARGIN + 26)
        c.label(MARGIN + 200, 163, "选手名片", 124, INK, width=516, center=True)
        c.rect(800, 94, 3, 134, INK)
        c.text(RIGHT, 81, "人物专刊", 68, INK, "H", align="right")
        _checkers(c, RIGHT - 96, 185)
        c.text(RIGHT - 272, 181, "PEEPER", 36, INK, "H")
        c.rect(MARGIN, 253, SPAN, 3, INK)
        self.picture(c, self.icon, MARGIN, 266, self.icon_size)
        x = MARGIN + 62
        platform, source = self.info.platform_name, self.info.data_source
        if platform and source and platform != source:
            c.text(RIGHT, 265, platform, 35, INK, "B", width=330, align="right")
            c.text(x, 265, source, 35, INK, "B", width=RIGHT - x - 360)
        else:
            c.text(x, 265, source or platform, 35, INK, "B", width=RIGHT - x)
        _rule(c, 328)

    def _portrait(self, c, top):
        x = MARGIN
        c.rect(x, top, PORTRAIT, PORTRAIT, INK)
        if self.avatar is not None:
            c.rect(x + 4, top + 4, PORTRAIT - 8, PORTRAIT - 8, PAPER)
            self.picture(c, self.avatar, x + 12, top + 12, PORTRAIT - 24)
        else:
            mid = x + PORTRAIT / 2
            c.circle(mid, top + 130, 97, RED)
            initial = (
                "?"
                if self.info.handle == "用户不存在"
                else self.info.handle.strip()[:1]
            )
            c.text(mid, top + 48, initial or "?", 126, PAPER, "H", align="center")
        # Clipped corner of a photo held in the print frame.
        y = top + PORTRAIT
        c.polygon([(x, y - 63), (x + 63, y), (x, y)], RED)
        c.line(x, y - 72, x + 72, y, PAPER, 5)

    def _profile(self, c, lines, scores, height):
        self._portrait(c, 382 + (height - PORTRAIT) // 2)
        y = 382 + (height - self._type_height(lines, scores)) // 2
        c.text(BYLINE, y, self.info.handle, 80, INK, "H", width=RIGHT - BYLINE)
        y += 109
        for line in lines:
            c.text(BYLINE, y, line, 34, MUTED)
            y += 49
        if scores:
            c.rect(BYLINE, y + 13, RIGHT - BYLINE, 2, RULE)
            for i, (label, value) in enumerate(scores):
                x = BYLINE + i * 400
                c.text(x, y + 48, label, 31, INK, "B")
                gap = 122 if label == "Rating" else 86
                c.number(
                    x + gap, y + 28, value, 57, RED, width=min(370, RIGHT - x) - gap
                )

    @staticmethod
    def _type_height(lines, scores):
        return 109 + len(lines) * 49 + (106 if scores else 0)

    def _metrics(self, c, top):
        for start in range(0, len(self.info.metrics), 4):
            metrics = self.info.metrics[start : start + 4]
            c.rect(MARGIN, top, SPAN, 3, INK)
            slot = SPAN / len(metrics)
            for i, (label, value) in enumerate(metrics):
                x = MARGIN + slot * i
                if i:
                    c.rect(x, top + 31, 2, 100, RULE)
                c.number(
                    x + slot / 2,
                    top + 16,
                    value,
                    54,
                    INK,
                    width=slot - 20,
                    align="center",
                )
                c.text(
                    x + slot / 2,
                    top + 93,
                    label,
                    30,
                    MUTED,
                    "B",
                    width=slot - 20,
                    align="center",
                )
            top += 160
        return top

    def _render_content(self) -> pixie.Image:
        info = self.info
        lines = FONTS.wrap_lines(info.timeline, RIGHT - BYLINE, 34)
        scores = [
            (k, v) for k, v in (("Rating", info.rating), ("排名", info.rank)) if v
        ]
        profile_height = max(PORTRAIT, self._type_height(lines, scores))
        sections = [(part.title, part.lines) for part in info.sections]
        if info.social:
            sections.append(("联系方式", info.social))
        blocks = [(title, FONTS.wrap_lines(body, SPAN, 34)) for title, body in sections]
        top = 382 + profile_height + 40
        height = top + (len(info.metrics) + 3) // 4 * 160
        height += sum(123 + len(body) * 54 for _, body in blocks)
        footer = Footer.card(
            self.info,
            CompactLayout(
                SPAN,
                INK,
                MUTED,
                RED,
                fonts=FONTS,
                spacing=FooterSpacing(bottom=FRAME.vertical + 27),
            ),
        )
        c = Canvas(WIDTH, height + footer.height, PAPER, fonts=FONTS)
        self._header(c)
        self._profile(c, lines, scores, profile_height)
        top = self._metrics(c, top)
        for index, (title, body) in enumerate(blocks, 1):
            c.rect(MARGIN, top, SPAN, 5, INK)
            y = top + 22
            c.polygon(
                [
                    (MARGIN, y),
                    (MARGIN + 101, y),
                    (MARGIN + 77, y + 55),
                    (MARGIN, y + 55),
                ],
                RED,
            )
            c.number(
                MARGIN + 38, y + 2, f"{index:02d}", 37, PAPER, width=68, align="center"
            )
            c.text(176, y, title, 40, INK, "H", width=RIGHT - 176)
            top += 96
            for line in body:
                c.text(MARGIN, top, line, 34, INK)
                top += 54
            top += 27
        _rule(c, top)
        footer.draw(c, MARGIN, top)
        return c.image
