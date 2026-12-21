"""Project assets and optical settings for the Sarasa / Outfit pairing."""

from pathlib import Path

from easy_pixie import Font as BaseFont
from easy_pixie import FontFamily, Metrics

_ROOT = Path(__file__).resolve().parents[1] / "fonts"


class Font(BaseFont):
    def __init__(self, primary, latin=None):
        super().__init__(primary, latin, SARASA_UI_SC, align_em=latin is None)

    def line_height(self, weight, size):
        return round(size * 1.319)

    def metrics(self, token, weight, size, latin, following):
        if token.isspace():
            return Metrics(size, advance=round(size * 0.24 * len(token)))
        advance = size * 0.68 if token == "·" else None
        if not latin:
            return Metrics(size, round(size * 0.055), advance=advance)
        px, dy = self._latin_metrics(token, weight, size)
        digits = weight == "H" and token[0].isdigit()
        gap = self._tracking(token, size) if digits else 0
        adjust = (
            -0.035 * size
            if digits and token.isdecimal() and len(token) >= 6 and following == "_"
            else 0
        )
        return Metrics(px, dy, gap, advance, adjust)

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


def _family(name, *args, **kwargs):
    return FontFamily(name, *args, directory=_ROOT / name.replace(" ", ""), **kwargs)


OUTFIT = _family(
    "Outfit",
    # Compensate for the larger optical size of Latin body text beside Sarasa.
    "Outfit-Light.ttf",
    "Outfit-SemiBold.ttf",
    regular="Outfit-Regular.ttf",
    bold="Outfit-Regular.ttf",
)
SARASA_UI_SC = _family(
    "Sarasa UI SC",
    "SarasaUiSC-Regular.ttf",
    "SarasaUiSC-Bold.ttf",
    bold="SarasaUiSC-SemiBold.ttf",
)
SOURCE_HAN_SERIF_CN = _family(
    "Source Han Serif CN", "SourceHanSerifCN-Medium.otf", "SourceHanSerifCN-Heavy.otf"
)
RESOURCE_HAN_ROUNDED_CN = _family(
    "Resource Han Rounded CN",
    "ResourceHanRoundedCN-Medium.ttf",
    "ResourceHanRoundedCN-Heavy.ttf",
)

DEFAULT = Font(SARASA_UI_SC, OUTFIT)
