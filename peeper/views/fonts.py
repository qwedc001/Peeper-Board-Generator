"""Bundled typefaces and per-theme font choices."""

import logging
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import pixie

from peeper.views import typography

# Keep numbers independent of adjacent spaces, words and CJK units.
_TOKENS = re.compile(r"[0-9]+(?:[.:][0-9]+)*%?|[A-Za-z]+|\s+|.", re.DOTALL)
_ROOT = Path(__file__).resolve().parents[1] / "fonts"


@lru_cache(maxsize=32)
def _load(path: Path) -> pixie.Typeface | None:
    try:
        return pixie.read_typeface(str(path))
    except (OSError, pixie.PixieError):
        logging.getLogger(__name__).warning("字体加载失败：%s", path)
        return None


@dataclass(frozen=True)
class FontFamily:
    """A bundled family and its weight-to-file mapping."""

    name: str
    body: str
    heading: str
    light: str | None = None
    regular: str | None = None
    bold: str | None = None

    def path(self, weight: str) -> Path:
        filename = {
            "L": self.light or self.body,
            "R": self.regular or self.body,
            "M": self.body,
            "B": self.bold or self.heading,
            "H": self.heading,
        }[weight]
        return _ROOT / self.name.replace(" ", "") / filename


@dataclass(frozen=True)
class Font:
    """A theme's primary family and optional companion for Latin text."""

    primary: FontFamily
    latin: FontFamily | None = None

    def face(self, weight: str) -> pixie.Typeface:
        """Resolve primary weights, falling back only to bundled Sarasa files."""
        for family, key in (
            (self.primary, weight),
            (SARASA_UI_SC, weight),
            (SARASA_UI_SC, "M"),
        ):
            face = _load(family.path(key))
            if face is not None:
                return face
        raise FileNotFoundError(f"无法加载默认字体 {SARASA_UI_SC.path('M')}")

    def faces(self, weight: str) -> tuple[pixie.Typeface, pixie.Typeface | None]:
        """Use single-face layout when the companion is absent or resolves to the primary."""
        primary = self.face(weight)
        latin = _load(self.latin.path(weight)) if self.latin else None
        return primary, None if latin is primary else latin

    @staticmethod
    def use_latin(token: str, latin: pixie.Typeface) -> bool:
        """Route whole tokens so a missing glyph never splits one word across families."""
        return (token.isascii() or token in "·…©") and all(
            latin.has_glyph(ord(ch)) for ch in token
        )

    @staticmethod
    def draw(
        image: pixie.Image,
        line: typography.Line,
        x: float,
        y: float,
        color: pixie.Color,
        align: str = "left",
    ) -> int:
        """Paint an already measured line at the selected horizontal anchor."""
        offset = {"left": 0, "right": line.width, "center": line.width / 2}[align]
        line.draw(image, round(x - offset), round(y), color)
        return round(line.width)

    def fit(
        self, text: str, weight: str, size: int, width: int | None, **kwargs
    ) -> tuple[typography.Line, int]:
        return typography.fit(self, text, weight, size, width, **kwargs)

    @staticmethod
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

    @staticmethod
    def _tracking(token: str, size: int) -> float:
        # Long percentages and identifiers have less room between digits.
        if len(token) > 6 and token.endswith("%"):
            return -0.029 * size
        if len(token) >= 6 and token.isdecimal():
            return 0.001 * size
        return 0.036 * size

    def layout(self, text: str, weight: str, size: int) -> typography.Line:
        primary, latin = self.faces(weight)
        if latin is None:
            font = primary.new_font()
            font.size = size
            dy = round(size - primary.ascent() * font.scale())
            return typography.Line(
                text,
                font.layout_bounds(text).x,
                (typography.Run(text, primary, size, 0, dy),),
            )

        runs = []
        x = 0.0
        for match in _TOKENS.finditer(text):
            token = match.group()
            if token.isspace():
                x += round(size * 0.24 * len(token))
                continue
            if self.use_latin(token, latin):
                face = latin
                pixels, dy = self._latin_metrics(token, weight, size)
            else:
                face = primary
                pixels, dy = size, round(0.055 * size)
            font = face.new_font()
            font.size = pixels
            if weight == "H" and token[0].isdigit() and face is not primary:
                gap = self._tracking(token, size)
                for index, char in enumerate(token):
                    if index:
                        x += gap
                    runs.append(typography.Run(char, face, pixels, x, dy))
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
                runs.append(typography.Run(token, face, pixels, x + pad, dy))
                x += advance + 2 * pad
        return typography.Line(text, round(x), tuple(runs))

    def styled(
        self, text: str, weight: str, size: int, **kwargs
    ) -> typography.TextBlock:
        return typography.block(self, text, weight, size, **kwargs)

    def wrap_lines(
        self, lines: list[str], width: int, size: int, weight: str = "M"
    ) -> list[str]:
        return [
            row.text
            for value in lines
            for paragraph in value.splitlines()
            for row in typography.wrap(self, paragraph, width, size, weight)
        ]


OUTFIT = FontFamily(
    "Outfit",
    # Compensate for the larger optical size of Latin body text beside Sarasa.
    "Outfit-Light.ttf",
    "Outfit-SemiBold.ttf",
    regular="Outfit-Regular.ttf",
    bold="Outfit-Regular.ttf",
)
SARASA_UI_SC = FontFamily(
    "Sarasa UI SC",
    "SarasaUiSC-Regular.ttf",
    "SarasaUiSC-Bold.ttf",
    bold="SarasaUiSC-SemiBold.ttf",
)
SOURCE_HAN_SERIF_CN = FontFamily(
    "Source Han Serif CN", "SourceHanSerifCN-Medium.otf", "SourceHanSerifCN-Heavy.otf"
)
RESOURCE_HAN_ROUNDED_CN = FontFamily(
    "Resource Han Rounded CN",
    "ResourceHanRoundedCN-Medium.ttf",
    "ResourceHanRoundedCN-Heavy.ttf",
)

DEFAULT = Font(SARASA_UI_SC, OUTFIT)
