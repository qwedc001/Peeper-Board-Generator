"""Pixel fitting for board labels and the fixed Misc section grid."""

import re
from bisect import bisect_right
from dataclasses import dataclass

import pixie
from easy_pixie import StyledString

_WORD = re.compile(r"[\w@./:+%\-]", re.ASCII)


@dataclass
class Line:
    text: str
    font: pixie.Font

    @property
    def width(self):
        return self.font.layout_bounds(self.text).x

    @property
    def offset(self):
        # Theme coordinates put the baseline one em below the line origin.
        return round(self.font.size - self.font.typeface.ascent() * self.font.scale())

    def ink_bounds(self):
        if not self.text.strip():
            return 0, 0
        box = self.font.typeset(self.text).compute_bounds()
        return self.offset + box.y, self.offset + box.y + box.h

    def align_ink(self, guide, *, center=False):
        """Align the visible top or center and return the line origin and ink bottom."""
        start, end = self.ink_bounds()
        y = round(guide - (start + end) / 2) if center else guide - round(start)
        return y, y + round(end)

    def draw(self, image, x, y, color):
        if self.text:
            self.font.paint.color = color
            image.fill_text(
                self.font, self.text, pixie.translate(round(x), round(y) + self.offset)
            )


def _longest(font, width, limit, label):
    """Binary search for the longest fitting label."""

    def measure(n):
        return font.layout_bounds(label(n)).x

    # Bound the search by the visible prefix even for very long input.
    hi = min(32, limit)
    while measure(hi) <= width:
        if hi == limit:
            return hi
        hi = min(hi * 2, limit)
    return bisect_right(range(hi), width, key=measure) - 1


def fit(font, text, width, *, number=False, min_size=1, middle_ellipsis=False):
    if width is None or font.layout_bounds(text).x <= width:
        return Line(text, font)
    if number:
        while font.size > min_size:
            font.size -= 1
            if font.layout_bounds(text).x <= width:
                return Line(text, font)
        return Line("", font)
    if font.layout_bounds("…").x > width:
        return Line("", font)

    def label(n):
        if middle_ellipsis:
            return text[: n // 2] + "…" + text[len(text) - (n + 1) // 2 :]
        return text[:n] + "…"

    return Line(label(_longest(font, width, len(text) - 1, label)), font)


def wrap(font, text, width, max_lines=None, middle_ellipsis=False):
    for part in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        start = 0
        while True:
            if max_lines == 1:
                yield fit(font, part[start:], width, middle_ellipsis=middle_ellipsis)
                return
            if max_lines is not None:
                max_lines -= 1
            count = _longest(
                font, width, len(part) - start, lambda n, s=part, i=start: s[i : i + n]
            )
            end = start + max(1, count)
            if end >= len(part):
                yield Line(part[start:], font)
                break
            # Keep closing punctuation with the preceding character when it fits.
            if count > 1 and part[end] in "，。！？；：、）》】”":
                end -= 1
            if _WORD.match(part, end):
                cut = end
                while cut > start and _WORD.match(part, cut - 1):
                    cut -= 1
                if cut > start:
                    end = cut
            yield Line(part[start:end].rstrip(), font)
            start = end
            while start < len(part) and part[start].isspace():
                start += 1
            if start == len(part):
                break


class TextBlock(StyledString):
    """Pre-wrap once so Easy-Pixie measures the exact text shown on the board."""

    def __init__(
        self,
        text,
        weight,
        size,
        *,
        max_lines=None,
        middle_ellipsis=False,
        min_size=None,
        **style,
    ):
        super().__init__("", weight, size, **style)
        if min_size is not None:
            fit(self.font, text, self.max_width, number=True, min_size=min_size)
        self.lines = tuple(
            wrap(self.font, text, self.max_width, max_lines, middle_ellipsis)
        )
        self.content = "\n".join(line.text for line in self.lines)
        self.line_height = int(round(self.font.size * 1.319) * self.line_multiplier)
        self.height = len(self.lines) * self.line_height + self.padding_bottom


def draw_text(image, text, x, y):
    for index, line in enumerate(text.lines):
        line.draw(image, x, y + index * text.line_height, text.font.paint.color)
    return y + text.height
