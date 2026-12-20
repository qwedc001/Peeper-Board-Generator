"""Shared data labels and single-line drawing primitives for board themes."""

from dataclasses import dataclass
from datetime import date, timedelta

import pixie
from easy_pixie import StyledString, hex_to_color

from peeper.config import Config
from peeper.models import BoardModel
from peeper.models.verdict import VERDICT_ALIASES
from peeper.statistics.ranking import slice_rank_data
from peeper.views import base
from peeper.views.base import RoundedRenderer


@dataclass(frozen=True)
class Row:
    rank: int
    name: str
    value: int
    unrated: bool


@dataclass(frozen=True)
class Table:
    title: str
    unit: str
    rows: list[Row]
    omitted: int
    columns: int

    @property
    def depth(self) -> int:
        return base.rank_depth(len(self.rows), self.columns)


def _table(
    title: str, data: list[dict], separate: bool, verdict: str | None = None
) -> Table:
    # Daily values include the first submission time. Cumulative counts are plain strings.
    # Keep the image bounded without letting starred accounts crowd out ranked rows.
    visible = data
    if len(data) > 100:
        slots = max(0, 100 - sum(not item.get("unrated") for item in data))
        visible = []
        for item in data:
            if item.get("unrated"):
                if not slots:
                    continue
                slots -= 1
            visible.append(item)
            if len(visible) == 100:
                break
    rows = [
        Row(
            item["rank"],
            item["user"],
            int(item[verdict][1] if verdict else item["Accepted"]),
            item.get("unrated", False),
        )
        for item in visible
    ]
    return Table(
        title,
        "次" if verdict and verdict != "Accepted" else "题",
        rows,
        len(data) - len(rows),
        base.rank_columns(len(rows), separate),
    )


class BoardView(RoundedRenderer):
    def __init__(
        self,
        config: Config,
        model: BoardModel,
        img_path: str,
        separate_columns: bool = True,
    ):
        super().__init__(config)
        self.model = model
        self.separate_columns = separate_columns
        self.name = config.get_config()["board_name"]
        self.alias = VERDICT_ALIASES[model.verdict]
        self.note = ""
        if model.fallback_at:
            self.note = f"累计排名取自次日快照 · {model.fallback_at:%Y-%m-%d %H:%M}"
        elif model.estimated:
            self.note = "累计过题数为估算值"

        cumulative = _table("累计过题", model.rankings, separate_columns)
        if model.mode == "rank":
            self.title = "过题数排行"
            self.tables = [cumulative]
            return

        period = "今日" if model.target == date.today() else "历史"
        if model.mode == "full" and model.target == date.today() - timedelta(days=1):
            period = "昨日"
        if self.alias == "AC":
            self.title = f"{period}榜单"
            self.tables = [
                _table(
                    "当日过题", model.stats.total_board, separate_columns, model.verdict
                ),
                cumulative,
            ]
        else:
            self.title = f"{period} {self.alias} 榜"
            matches = model.stats.verdict_data.get("verdicts", {}).get(model.verdict, 0)
            total = model.stats.total_submits
            self.note = f"{self.alias} · 共 {matches} 次提交"
            if total:
                self.note += f" · 占全部提交的 {matches / total:.2%}"
            self.tables = [
                _table(
                    f"{self.alias} 提交",
                    slice_rank_data(model.stats.total_board, 10),
                    separate_columns,
                    model.verdict,
                )
            ]

    @property
    def expansion(self) -> int:
        # Leave enough room for names without tripling the mobile image width.
        return (max(table.columns for table in self.tables) - 1) * 264

    @property
    def has_stars(self):
        return any(row.unrated for table in self.tables for row in table.rows)


class Canvas:
    def __init__(self, width: int, height: int, background: str | None = None):
        self.image = pixie.Image(int(width), int(height))
        if background is not None:
            self.image.fill(hex_to_color(background))
        self._paints = {}

    def right_art(self, draw, width, height, background):
        """Anchor fixed-size header artwork to the right edge of a wider board."""
        if self.image.width == width:
            draw(self)
        else:
            art = Canvas(width, height, background)
            draw(art)
            self.image.draw(art.image, pixie.translate(self.image.width - width, 0))

    def _paint(self, color):
        if color not in self._paints:
            paint = pixie.Paint(pixie.SOLID_PAINT)
            paint.color = hex_to_color(color)
            self._paints[color] = paint
        return self._paints[color]

    def rect(self, x, y, w, h, color, radius=0):
        if w <= 0 or h <= 0:
            return
        path = pixie.Path()
        if radius:
            r = min(radius, w / 2, h / 2)
            path.rounded_rect(x, y, w, h, r, r, r, r)
        else:
            path.rect(x, y, w, h)
        self.image.fill_path(path, self._paint(color))

    def circle(self, x, y, r, color):
        path = pixie.Path()
        path.circle(x, y, r)
        self.image.fill_path(path, self._paint(color))

    def line(self, x1, y1, x2, y2, color, width=1):
        path = pixie.Path()
        path.move_to(x1, y1)
        path.line_to(x2, y2)
        self.image.stroke_path(path, self._paint(color), stroke_width=width)

    def polygon(self, points, color):
        path = pixie.Path()
        path.move_to(*points[0])
        for point in points[1:]:
            path.line_to(*point)
        path.close_path()
        self.image.fill_path(path, self._paint(color))

    def number(self, x, y, value, size, color, weight="H", *, width, align="left"):
        """Fit the whole score into its slot, including the decimal and percentage sign."""
        text = str(value)
        length = StyledString("0", weight, size).font.layout_bounds(text).x
        fitted = max(1, int(size * width / length)) if length > width else size
        return self.text(
            x, y + (size - fitted) / 2, text, fitted, color, weight, align=align
        )

    def text(
        self, x, y, value, size, color, weight="M", *, width=None, align="left"
    ) -> int:
        text = " ".join(str(value).split())
        if not text:
            return 0
        font = StyledString("A", weight, int(size), font_color=hex_to_color(color)).font
        length = font.layout_bounds(text).x
        if width is not None and length > width:
            if font.layout_bounds("…").x > width:
                return 0
            lo, hi = 0, len(text)
            while hi - lo > 1:
                mid = (lo + hi) // 2
                if font.layout_bounds(text[:mid] + "…").x <= width:
                    lo = mid
                else:
                    hi = mid
            text = text[:lo] + "…"
            length = font.layout_bounds(text).x
        offset = {"left": 0, "right": length, "center": length / 2}[align]
        self.image.fill_text(font, text, pixie.translate(round(x - offset), round(y)))
        return round(length)


def wrap_lines(lines: list[str], width: int, size: int, weight: str = "M") -> list[str]:
    """Wrap explicit lines by measured glyph width, including unbroken CJK and URLs."""
    font = StyledString("A", weight, size).font
    result = []
    for value in lines:
        for text in value.splitlines():
            start = 0
            while start < len(text):
                # Grow the search interval locally, keeping long paragraphs inexpensive.
                lo, hi = start + 1, min(len(text), start + 32)
                while hi < len(text) and font.layout_bounds(text[start:hi]).x <= width:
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
