"""Theme fonts. Easy-Pixie supplies the default Na1coSans files."""

from dataclasses import dataclass
from pathlib import Path

from easy_pixie import StyledString

from peeper.views import typography

_ROOT = Path(__file__).resolve().parents[1] / "fonts"
SOURCE_HAN_SERIF_CN = "SourceHanSerifCN"
RESOURCE_HAN_ROUNDED_CN = "ResourceHanRoundedCN"


@dataclass(frozen=True)
class Font:
    name: str = "Na1coSans"

    def _path(self, weight):
        if self.name == "Na1coSans":
            return None
        style = "Heavy" if weight in ("H", "B") else "Medium"
        ext = "otf" if self.name == SOURCE_HAN_SERIF_CN else "ttf"
        return str(_ROOT / self.name / f"{self.name}-{style}.{ext}")

    def brush(self, weight, size):
        return StyledString("", weight, size, custom_font_path=self._path(weight)).font

    def layout(self, text, weight, size):
        return typography.Line(text, self.brush(weight, size))

    def fit(self, text, weight, size, width, **options):
        line = typography.fit(self.brush(weight, size), text, width, **options)
        return line, int(line.font.size)

    def styled(self, text, weight, size, **options):
        return typography.TextBlock(
            text, weight, size, custom_font_path=self._path(weight), **options
        )

    def wrap_lines(self, lines, width, size, weight="M"):
        font = self.brush(weight, size)
        return [
            line.text
            for value in lines
            if value
            for line in typography.wrap(font, value, width)
        ]

    def wrap_items(self, items, width, size, weight="M", *, separator=" "):
        font = self.brush(weight, size)
        rows = []
        current = ""
        for item in items:
            value = typography.fit(font, item, width).text
            candidate = current + separator + value if current else value
            if current and font.layout_bounds(candidate).x > width:
                rows.append(current)
                current = value
            else:
                current = candidate
        if current:
            rows.append(current)
        return rows


DEFAULT = Font()
