"""Bundled typefaces and per-theme font choices."""

import logging
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import pixie

from peeper.views import typography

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
    name: str
    body: str
    heading: str
    light: str | None = None
    regular: str | None = None
    bold: str | None = None
    latin: "FontFamily | None" = None

    def path(self, weight: str) -> Path:
        filename = {
            "L": self.light or self.body,
            "R": self.regular or self.body,
            "M": self.body,
            "B": self.bold or self.heading,
            "H": self.heading,
        }[weight]
        return _ROOT / self.name.replace(" ", "") / filename

    def face(self, weight: str) -> pixie.Typeface:
        """Keep fallback local, including when a particular weight is missing."""
        for family, key in ((self, weight), (DEFAULT, weight), (DEFAULT, "M")):
            face = _load(family.path(key))
            if face is not None:
                return face
        raise FileNotFoundError(f"无法加载默认字体 {DEFAULT.path('M')}")

    def layout(self, text: str, weight: str, size: int) -> typography.Line:
        return typography.layout(self, text, weight, size)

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
    "Outfit-Regular.ttf",
    "Outfit-SemiBold.ttf",
    light="Outfit-Light.ttf",
    bold="Outfit-Medium.ttf",
)
SARASA_UI_SC = FontFamily(
    "Sarasa UI SC",
    "SarasaUiSC-Regular.ttf",
    "SarasaUiSC-Bold.ttf",
    bold="SarasaUiSC-SemiBold.ttf",
    latin=OUTFIT,
)
DEFAULT = SARASA_UI_SC
SOURCE_HAN_SERIF_CN = FontFamily(
    "Source Han Serif CN", "SourceHanSerifCN-Medium.otf", "SourceHanSerifCN-Heavy.otf"
)
RESOURCE_HAN_ROUNDED_CN = FontFamily(
    "Resource Han Rounded CN",
    "ResourceHanRoundedCN-Medium.ttf",
    "ResourceHanRoundedCN-Heavy.ttf",
)
