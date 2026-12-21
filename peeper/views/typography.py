"""Measure and paint the same positioned runs for canvases and text blocks."""

import re
from dataclasses import dataclass
from typing import TYPE_CHECKING

import pixie
from easy_pixie import decode_color_object

if TYPE_CHECKING:
    from peeper.views.fonts import FontFamily

# Keep numbers independent of adjacent spaces, words and CJK units.
_TOKENS = re.compile(r"[0-9]+(?:[.:][0-9]+)*%?|[A-Za-z]+|\s+|.", re.DOTALL)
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

    def draw(self, image: pixie.Image, x, y, color: pixie.Color) -> None:
        # A Pixie Font has mutable paint and size. Only cache its typeface.
        for run in self.runs:
            font = run.face.new_font()
            font.size = run.size
            font.paint.color = color
            image.fill_text(
                font, run.text, pixie.translate(round(x + run.x), y + run.y)
            )


def _latin_metrics(token: str, weight: str, size: int) -> tuple[int, int]:
    # Align the optical centres of Outfit capitals/digits and Sarasa ideographs.
    number = token[0].isdigit() or token[0] in ".%:+-"
    if number:
        scale = 1.18 if weight == "H" else 1.14
    elif token == "_":
        scale = 0.90
    else:
        scale = {"H": 1.19, "B": 1.15}.get(weight, 1.125)
    pixels = max(1, round(size * scale))
    centre = 0.658 if number else 0.65
    offset = round(centre * size - (0.645 if weight == "H" else 0.65) * pixels)
    if token == "_":
        offset += round(size * 0.18)
    return pixels, offset


def _tracking(token: str, size: int) -> float:
    # Long percentages and identifiers have less room between digits.
    if len(token) > 6 and token.endswith("%"):
        return -0.029 * size
    if len(token) >= 6 and token.isdecimal():
        return 0.001 * size
    return 0.036 * size


def layout(family: "FontFamily", text: str, weight: str, size: int) -> Line:
    primary = family.face(weight)
    if family.latin is None:
        font = primary.new_font()
        font.size = size
        dy = round(size - primary.ascent() * font.scale())
        return Line(
            text, font.layout_bounds(text).x, (Run(text, primary, size, 0, dy),)
        )

    latin = family.latin.face(weight)
    runs = []
    x = 0.0
    for match in _TOKENS.finditer(text):
        token = match.group()
        if token.isspace():
            x += round(size * 0.24 * len(token))
            continue
        western = (token.isascii() or token in "·…©") and latin is not primary
        if western and all(latin.has_glyph(ord(ch)) for ch in token):
            face = latin
            pixels, dy = _latin_metrics(token, weight, size)
        else:
            face = primary
            pixels, dy = size, round(0.055 * size)
        font = face.new_font()
        font.size = pixels
        if weight == "H" and token[0].isdigit() and face is not primary:
            gap = _tracking(token, size)
            for index, char in enumerate(token):
                if index:
                    x += gap
                runs.append(Run(char, face, pixels, x, dy))
                x += font.layout_bounds(char).x
            # Tighten the join between a long ID and its following underscore.
            if (
                len(token) >= 6
                and token.isdecimal()
                and text.startswith("_", match.end())
            ):
                x -= 0.035 * size
        else:
            advance = font.layout_bounds(token).x
            # Centre the separator within its own fixed advance.
            pad = (size * 0.68 - advance) / 2 if token == "·" else 0
            runs.append(Run(token, face, pixels, x + pad, dy))
            x += advance + 2 * pad
    return Line(text, round(x), tuple(runs))


def _prefix(family, text, start, width, size, weight, suffix=""):
    """Find a fitting prefix without measuring the entire remaining paragraph."""
    lo, hi = start, min(len(text), start + 32)
    best = family.layout(suffix, weight, size)
    while True:
        candidate = family.layout(text[start:hi] + suffix, weight, size)
        if candidate.width > width:
            hi -= 1
            break
        lo, best = hi, candidate
        if hi == len(text):
            return lo, best
        hi = min(len(text), start + 2 * (hi - start))
    while lo < hi:
        mid = (lo + hi + 1) // 2
        candidate = family.layout(text[start:mid] + suffix, weight, size)
        if candidate.width > width:
            hi = mid - 1
        else:
            lo, best = mid, candidate
    return lo, best


def _middle_ellipsis(family, text, width, size, weight, prefix_length):
    """Keep both ends of an identifier, giving the suffix the odd character."""
    best = family.layout("…", weight, size)
    if best.width > width:
        return Line("", 0, ())
    # The retained left half cannot exceed the measured prefix.
    lo, hi = 0, min(len(text) - 1, 2 * prefix_length + 1)
    while lo < hi:
        count = (lo + hi + 1) // 2
        left = count // 2
        label = text[:left] + "…" + text[-(count - left) :]
        trial = family.layout(label, weight, size)
        if trial.width > width:
            hi = count - 1
        else:
            lo, best = count, trial
    return best


def wrap(family, text, width, size, weight, *, max_lines=None, middle_ellipsis=False):
    """Keep Latin words intact where possible and split oversized tokens."""
    start = 0
    while start < len(text):
        if max_lines == 1:
            yield fit(
                family,
                text[start:],
                weight,
                size,
                width,
                middle_ellipsis=middle_ellipsis,
            )[0]
            return
        if max_lines is not None:
            max_lines -= 1
        end, line = _prefix(family, text, start, width, size, weight)
        if end == start:
            end += 1
            line = family.layout(text[start:end], weight, size)
        if family.latin and end < len(text):
            if _WORD.match(text, end):
                cut = end
                while cut > start and _WORD.match(text, cut - 1):
                    cut -= 1
                if cut > start:
                    end = cut
            line = family.layout(text[start:end].rstrip(), weight, size)
            while end < len(text) and text[end].isspace():
                end += 1
        yield line
        start = end


def fit(
    family,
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
        return family.layout(text, weight, size), size
    if number:
        # Recheck actual advances at each size. Tracking and hinting are nonlinear.
        while True:
            end, line = _prefix(family, text, 0, width, size, weight)
            if end == len(text):
                return line, size
            if size <= min_size:
                return Line("", 0, ()), size
            size -= 1
    end, line = _prefix(family, text, 0, width, size, weight)
    if end == len(text):
        return line, size
    if middle_ellipsis:
        return _middle_ellipsis(family, text, width, size, weight, end), size
    _, line = _prefix(family, text, 0, width, size, weight, "…")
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
    family,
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
            family, text, weight, size, max_width, number=True, min_size=min_size
        )
    if max_lines is not None:
        # Bounded labels use the same whitespace rules as Canvas.text.
        text = " ".join(text.split())
    rows = []
    for paragraph in text.split("\n"):
        if paragraph:
            rows.extend(
                wrap(
                    family,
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
