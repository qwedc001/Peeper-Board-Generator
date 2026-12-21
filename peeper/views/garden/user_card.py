"""苔庭 — individual profiles from the same botanical field journal."""

from math import ceil

import pixie

from peeper.views.canvas import Canvas
from peeper.views.card import CardView
from peeper.views.footer import CompactLayout, Footer, FooterSpacing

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
    RULE,
    RUST,
    SAGE,
    TOP,
    WIDTH,
    _bouquet,
    _flower,
    _leaf,
)

BODY = RIGHT - LEFT
HEADER = 328


def _metrics(c, y, items):
    cell = BODY / len(items)
    for i, (label, value) in enumerate(items):
        x = LEFT + i * cell
        if i:
            c.line(x, y + 12, x, y + 107, RULE, 2)
        c.number(
            x + cell / 2,
            y,
            value,
            54,
            RUST if i == 0 else INK,
            width=cell - 20,
            align="center",
        )
        c.text(x + cell / 2, y + 75, label, 28, FERN, width=cell - 20, align="center")


class GardenCard(CardView):
    corner_radius = CORNER_RADIUS
    frame = FRAME

    def _header(self, c):
        info = self.info
        c.rect(0, 0, WIDTH, HEADER, INK)
        _bouquet(c)
        if self.avatar is not None:
            c.circle(882, TOP + 113, 113, INK)
            c.circle(882, TOP + 113, 109, PAPER)
            self.picture(c, self.avatar, 780, TOP + 11, 204, radius=102)
            _flower(c, 968, TOP + 190, 42, "#F07750")
        offset = 56 if self.icon else 0
        if self.icon is not None:
            c.rect(LEFT, TOP, 40, 40, PAPER, 9)
            self.picture(c, self.icon, LEFT + 3, TOP + 3, 34, radius=7)
        c.text(
            LEFT + offset,
            TOP if self.icon else TOP - 6,
            info.platform_name or "选手名片",
            30,
            SAGE,
            "B",
            width=592 - offset,
        )
        badges = []
        if info.rating:
            badges.append(f"Rating   {info.rating}")
        if info.rank:
            badges.append(f"排名   {info.rank}")
        c.text(LEFT, 104 if badges else 126, info.handle, 80, PAPER, "H", width=592)
        if badges:
            c.number(LEFT, 232, "    ·    ".join(badges), 34, GOLD, "B", width=590)

    def _render_content(self) -> pixie.Image:
        info = self.info
        notes = []
        for items in (info.timeline, info.social):
            if items:
                notes.extend(FONTS.wrap_lines(["  ·  ".join(items)], BODY, 30))
        # Balance short final rows of measurements, e.g. 5 values become 3 + 2.
        rows = ceil(len(info.metrics) / 4)
        details = []
        height = HEADER + (56 + 48 * len(notes) if notes else 0) + rows * 147
        for section in info.sections:
            paragraphs = [
                FONTS.wrap_lines([line], BODY - 65, 31) for line in section.lines
            ]
            paragraphs = [p for p in paragraphs if p]
            if paragraphs:
                details.append((section.title, paragraphs))
                height += 114 + sum(48 * len(p) + 17 for p in paragraphs)
        footer = Footer.card(
            self.info,
            CompactLayout(
                BODY,
                INK,
                FERN,
                RUST,
                fonts=FONTS,
                spacing=FooterSpacing(bottom=FRAME.vertical + 27),
            ),
        )
        c = Canvas(WIDTH, height + 32 + footer.height, PAPER, fonts=FONTS)
        self._header(c)
        y = HEADER
        if notes:
            c.rect(0, y, WIDTH, 56 + 48 * len(notes), "#EBEED9")
            y += 28
            for line in notes:
                c.text(LEFT, y + 4, line, 30, FERN)
                y += 48
            y += 28

        start = 0
        for i in range(rows):
            end = start + ceil((len(info.metrics) - start) / (rows - i))
            if i:
                c.line(LEFT, y + 14, RIGHT, y + 14, RULE, 2)
            _metrics(c, y + 32, info.metrics[start:end])
            start = end
            y += 147

        for title, paragraphs in details:
            _leaf(c, LEFT + 21, y + 88, -24, -33, MOSS)
            _leaf(c, LEFT + 21, y + 88, 28, -42, FERN)
            c.text(LEFT + 68, y + 39, title, 42, INK, "H", width=BODY - 68)
            y += 114
            for index, paragraph in enumerate(paragraphs):
                if index + 1 < len(paragraphs):
                    c.line(
                        LEFT + 21,
                        y + 22,
                        LEFT + 21,
                        y + 39 + len(paragraph) * 48,
                        SAGE,
                        3,
                    )
                c.circle(LEFT + 21, y + 22, 11, PAPER)
                c.circle(LEFT + 21, y + 22, 7, RUST if index == 0 else MOSS)
                for line in paragraph:
                    c.text(LEFT + 65, y, line, 31, INK)
                    y += 48
                y += 17

        c.line(LEFT, y + 32, RIGHT, y + 32, INK, 2)
        footer.draw(c, LEFT, y + 32)
        return c.image
