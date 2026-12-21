"""Measure and paint the same positioned runs for canvases and text blocks."""

import re
from dataclasses import dataclass
from typing import TYPE_CHECKING

import pixie
from easy_pixie import decode_color_object

if TYPE_CHECKING:
    from peeper.views.fonts import Font

_WORD = re.compile(r"[A-Za-z0-9_@./:+%\-]+")
_LINE_HEIGHT = 1.319  # Preserve the existing Misc section grid.


@dataclass(frozen=True)
class Run:
    text: str
    face: pixie.Typeface
    size: int
    x: float
    y: int


@dataclass(frozen=True)
class Line:
    text: str
    width: float
    runs: tuple[Run, ...]

    def ink_bounds(self) -> tuple[float, float]:
        """Actual top and bottom of the painted glyphs, relative to the line origin."""
        bounds = []
        for run in self.runs:
            if not run.text.strip():
                continue
            font = run.face.new_font()
            font.size = run.size
            box = font.typeset(run.text).compute_bounds()
            if box.h > 0:
                bounds.append((run.y + box.y, run.y + box.y + box.h))
        if not bounds:
            return 0, 0
        return min(a for a, _ in bounds), max(b for _, b in bounds)

    def draw(self, image: pixie.Image, x, y, color: pixie.Color) -> None:
        # A Pixie Font has mutable paint and size. Only cache its typeface.
        for run in self.runs:
            font = run.face.new_font()
            font.size = run.size
            font.paint.color = color
            image.fill_text(
                font, run.text, pixie.translate(round(x + run.x), y + run.y)
            )


def _prefix(fonts, text, start, width, size, weight, suffix=""):
    """Find a fitting prefix without measuring the entire remaining paragraph."""
    lo, hi = start, min(len(text), start + 32)
    best = fonts.layout(suffix, weight, size)
    while True:
        candidate = fonts.layout(text[start:hi] + suffix, weight, size)
        if candidate.width > width:
            hi -= 1
            break
        lo, best = hi, candidate
        if hi == len(text):
            return lo, best
        hi = min(len(text), start + 2 * (hi - start))
    while lo < hi:
        mid = (lo + hi + 1) // 2
        candidate = fonts.layout(text[start:mid] + suffix, weight, size)
        if candidate.width > width:
            hi = mid - 1
        else:
            lo, best = mid, candidate
    return lo, best


def _middle_ellipsis(fonts, text, width, size, weight, prefix_length):
    """Keep both ends of an identifier, giving the suffix the odd character."""
    best = fonts.layout("…", weight, size)
    if best.width > width:
        return Line("", 0, ())
    # The retained left half cannot exceed the measured prefix.
    lo, hi = 0, min(len(text) - 1, 2 * prefix_length + 1)
    while lo < hi:
        count = (lo + hi + 1) // 2
        left = count // 2
        label = text[:left] + "…" + text[-(count - left) :]
        trial = fonts.layout(label, weight, size)
        if trial.width > width:
            hi = count - 1
        else:
            lo, best = count, trial
    return best


def wrap(fonts: "Font", text, width, size, weight, *, max_lines=None, middle_ellipsis=False):
    """Keep Latin words intact where possible and split oversized tokens."""
    start = 0
    _, latin = fonts.faces(weight)
    while start < len(text):
        if max_lines == 1:
            yield fit(
                fonts,
                text[start:],
                weight,
                size,
                width,
                middle_ellipsis=middle_ellipsis,
            )[0]
            return
        if max_lines is not None:
            max_lines -= 1
        end, line = _prefix(fonts, text, start, width, size, weight)
        if end == start:
            end += 1
            line = fonts.layout(text[start:end], weight, size)
        if latin is not None and end < len(text):
            if _WORD.match(text, end):
                cut = end
                while cut > start and _WORD.match(text, cut - 1):
                    cut -= 1
                if cut > start:
                    end = cut
            line = fonts.layout(text[start:end].rstrip(), weight, size)
            while end < len(text) and text[end].isspace():
                end += 1
        yield line
        start = end


def fit(
    fonts: "Font",
    text,
    weight,
    size,
    width,
    *,
    number=False,
    min_size=1,
    middle_ellipsis=False,
):
    if width is None:
        return fonts.layout(text, weight, size), size
    if number:
        # Recheck actual advances at each size. Tracking and hinting are nonlinear.
        while True:
            end, line = _prefix(fonts, text, 0, width, size, weight)
            if end == len(text):
                return line, size
            if size <= min_size:
                return Line("", 0, ()), size
            size -= 1
    end, line = _prefix(fonts, text, 0, width, size, weight)
    if end == len(text):
        return line, size
    if middle_ellipsis:
        return _middle_ellipsis(fonts, text, width, size, weight, end), size
    _, line = _prefix(fonts, text, 0, width, size, weight, "…")
    return (line if line.width <= width else Line("", 0, ())), size


@dataclass(frozen=True)
class TextBlock:
    content: str
    lines: tuple[Line, ...]
    color: pixie.Color
    line_height: int
    padding_bottom: int

    @property
    def height(self):
        return self.line_height * len(self.lines) + self.padding_bottom


def block(
    fonts: "Font",
    text,
    weight,
    size,
    *,
    font_color=(0, 0, 0, 255),
    max_width=1024,
    max_lines=None,
    middle_ellipsis=False,
    min_size=None,
    line_multiplier=1.0,
    padding_bottom=0,
):
    if min_size is not None:
        # At the readability limit, wrap the full value instead of dropping digits.
        _, size = fit(
            fonts, text, weight, size, max_width, number=True, min_size=min_size
        )
    if max_lines is not None:
        # Bounded labels use the same whitespace rules as Canvas.text.
        text = " ".join(text.split())
    rows = []
    for paragraph in text.split("\n"):
        if paragraph:
            rows.extend(
                wrap(
                    fonts,
                    paragraph,
                    max_width,
                    size,
                    weight,
                    max_lines=max_lines,
                    middle_ellipsis=middle_ellipsis,
                )
            )
        else:
            rows.append(Line("", 0, ()))
    height = int(round(size * _LINE_HEIGHT) * line_multiplier)
    return TextBlock(
        text, tuple(rows), decode_color_object(font_color), height, padding_bottom
    )


def calculate_width(value):
    if isinstance(value, list):
        return sum(calculate_width(item) for item in value)
    return max(line.width for line in value.lines) if value else 0


def calculate_height(value):
    if isinstance(value, list):
        return sum(calculate_height(item) for item in value)
    return value.height if value else 0


def draw_text(image, text: TextBlock, x, y):
    for index, line in enumerate(text.lines):
        line.draw(image, x, y + index * text.line_height, text.color)
    return y + text.height
