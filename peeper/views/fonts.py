"""Theme-local type choices shared by measurement, wrapping and painting."""

import logging
from dataclasses import dataclass
from pathlib import Path

import pixie
from easy_pixie import StyledString

_ROOT = Path(__file__).resolve().parents[1] / "fonts"


@dataclass(frozen=True)
class FontFamily:
    body: Path | None = None
    heading: Path | None = None

    def styled(self, text: str, weight: str, size: int, **kwargs) -> StyledString:
        """Use easy-pixie's typeface cache, never share mutable font instances."""
        path = self.heading if weight in ("H", "B") else self.body
        if path is not None:
            try:
                return StyledString(
                    text, weight, size, custom_font_path=str(path), **kwargs
                )
            except (OSError, pixie.PixieError):
                logging.getLogger(__name__).warning(
                    "字体 %s 加载失败，使用默认字体", path
                )
        return StyledString(text, weight, size, **kwargs)

    def font(self, weight: str, size: int) -> pixie.Font:
        return self.styled("A", weight, size).font

    @staticmethod
    def baseline_offset(font: pixie.Font) -> int:
        # Theme coordinates assume the default font's ascent of one em.
        return round(font.size - font.typeface.ascent() * font.scale())

    def wrap_lines(
        self, lines: list[str], width: int, size: int, weight: str = "M"
    ) -> list[str]:
        """Wrap explicit lines by measured glyph width, including unbroken CJK and URLs."""
        font = self.font(weight, size)
        result = []
        for value in lines:
            for text in value.splitlines():
                start = 0
                while start < len(text):
                    # Grow the search interval locally, keeping long paragraphs inexpensive.
                    lo, hi = start + 1, min(len(text), start + 32)
                    while (
                        hi < len(text) and font.layout_bounds(text[start:hi]).x <= width
                    ):
                        lo, hi = hi, min(len(text), start + 2 * (hi - start))
                    while lo < hi:
                        mid = (lo + hi + 1) // 2
                        if font.layout_bounds(text[start:mid]).x <= width:
                            lo = mid
                        else:
                            hi = mid - 1
                    result.append(text[start:lo])
                    start = lo
        return result


DEFAULT = FontFamily()
SERIF = FontFamily(_ROOT / "serif/Medium.otf", _ROOT / "serif/Heavy.otf")
ROUNDED = FontFamily(_ROOT / "rounded/Medium.ttf", _ROOT / "rounded/Heavy.ttf")
