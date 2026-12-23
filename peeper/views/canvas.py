"""Shared data labels and single-line drawing primitives for board themes."""

from dataclasses import dataclass
from functools import cached_property

import pixie
from easy_pixie import hex_to_color

from peeper.config import Config
from peeper.models import BoardModel
from peeper.models.verdict import VERDICT_ALIASES
from peeper.statistics.ranking import slice_rank_data
from peeper.views import base
from peeper.views.base import RoundedRenderer
from peeper.views.folding import Omitted, fold_rows
from peeper.views.fonts import DEFAULT, Font
from peeper.views.highlights import board_title, day_label


@dataclass(frozen=True)
class Row:
    rank: int
    name: str
    value: int
    unrated: bool


@dataclass(frozen=True)
class Table:
    title: str
    rows: list[Row | Omitted]
    omitted: int
    columns: int

    @cached_property
    def maximum(self) -> int:
        return max((row.value for row in self.rows if isinstance(row, Row)), default=0)

    def progress(self, row: Row, width: float) -> float:
        """Scale every column against the same visible table."""
        return width * max(0, row.value) / max(1, self.maximum)

    @property
    def depth(self) -> int:
        return base.rank_depth(len(self.rows), self.columns)


def _table(
    title: str,
    data: list[dict],
    separate: bool,
    verdict: str | None = None,
    limit: int = -1,
) -> Table:
    # Daily values include the first submission time. Cumulative counts are plain strings.
    rows = [
        Row(
            item["rank"],
            item["user"],
            int(item[verdict][1] if verdict else item["Accepted"]),
            item.get("unrated", False),
        )
        for item in data
    ]
    folded = fold_rows(rows, limit)
    # Keep the image bounded without letting starred accounts crowd out ranked rows.
    rated = sum(isinstance(row, Row) and not row.unrated for row in folded)
    slots = max(0, 100 - rated)
    visible = []
    omitted = len(rows)
    for row in folded:
        if isinstance(row, Omitted) or row.unrated:
            if not slots:
                continue
            slots -= 1
        visible.append(row)
        omitted -= row.count if isinstance(row, Omitted) else 1
        if len(visible) == 100:
            break
    return Table(
        title,
        visible,
        omitted,
        base.rank_columns(len(visible), separate),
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
        self.img_path = img_path
        self.separate_columns = separate_columns
        self.name = config.get_config()["board_name"]
        self.alias = VERDICT_ALIASES[model.verdict]
        self.note = ""
        if model.fallback_at:
            self.note = f"累计排名取自次日快照 · {model.fallback_at:%Y-%m-%d %H:%M}"
        elif model.estimated:
            self.note = "累计过题数为估算值"

        cumulative = _table(
            "题数排名", model.rankings, separate_columns, limit=model.limit
        )
        self.title = board_title(model, self.alias)
        if model.mode == "rank":
            self.tables = [cumulative]
            return

        if self.alias == "AC":
            self.tables = [
                _table(
                    f"{day_label(model)} OJ 总榜"
                    if model.mode == "full"
                    else "今日过题数",
                    model.stats.total_board,
                    separate_columns,
                    model.verdict,
                ),
                cumulative,
            ]
        else:
            matches = model.stats.verdict_data.get("verdicts", {}).get(model.verdict, 0)
            total = model.stats.total_submits
            self.note = f"{self.alias} · 共 {matches} 次提交"
            if total:
                self.note += f" · 占全部提交的 {matches / total:.2%}"
            self.tables = [
                _table(
                    f"{self.alias} 排行榜",
                    slice_rank_data(model.stats.total_board, 10),
                    separate_columns,
                    model.verdict,
                    limit=10,
                )
            ]

    @property
    def expansion(self) -> int:
        # Leave enough room for names without tripling the mobile image width.
        return (max(table.columns for table in self.tables) - 1) * 264

    @property
    def has_stars(self):
        return any(
            row.unrated
            for table in self.tables
            for row in table.rows
            if isinstance(row, Row)
        )


class Canvas:
    def __init__(
        self,
        width: int,
        height: int,
        background: str | None = None,
        *,
        fonts: Font = DEFAULT,
    ):
        self.fonts = fonts
        self.image = pixie.Image(int(width), int(height))
        if background is not None:
            self.image.fill(hex_to_color(background))
        self._paints = {}

    def right_art(self, draw, width, height, background, *, inset=0, top=0, scale=1):
        """Anchor fixed-size header artwork to the right edge of a wider board."""
        if self.image.width == width and not inset and not top and scale == 1:
            draw(self)
        else:
            art = Canvas(width, height, background, fonts=self.fonts)
            draw(art)
            image = art.image
            if scale != 1:
                image = image.resize(round(width * scale), round(height * scale))
            self.image.draw(
                image, pixie.translate(self.image.width - inset - image.width, top)
            )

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

    def rank_bar(
        self, table: Table, row: Row, x, y, width, height, color, *, rounded=True
    ):
        length = table.progress(row, width)
        if length > 0:
            radius = base.rank_bar_radius(length, height) if rounded else 0
            self.rect(x, y, length, height, color, radius)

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

    def top_label(self, x, top, value, size, color, weight="H", *, width):
        """Place ink at the top guide and return its bottom for the next line."""
        line, _ = self.fonts.fit(value, weight, size, width, number=True)
        start, end = line.ink_bounds()
        y = top - round(start)
        self._paint_line(line, x, y, color, "left")
        return y + round(end)

    def centered_label(
        self, x, center_y, value, size, color, weight="H", *, width, align="left"
    ):
        """Center the visible ink vertically."""
        line, _ = self.fonts.fit(value, weight, size, width, number=True)
        top, bottom = line.ink_bounds()
        return self._paint_line(
            line, x, round(center_y - (top + bottom) / 2), color, align
        )

    def number(self, x, y, value, size, color, weight="H", *, width, align="left"):
        """Fit the whole score into its slot, including the decimal and percentage sign."""
        text = " ".join(str(value).split())
        line, fitted = self.fonts.fit(text, weight, size, width, number=True)
        return self._paint_line(line, x, y + (size - fitted) / 2, color, align)

    def text(
        self, x, y, value, size, color, weight="M", *, width=None, align="left"
    ) -> int:
        text = " ".join(str(value).split())
        if not text:
            return 0
        line, _ = self.fonts.fit(text, weight, int(size), width)
        return self._paint_line(line, x, y, color, align)

    def _paint_line(self, line, x, y, color, align):
        width = line.width
        offset = {"left": 0, "center": 0.5, "right": 1}[align] * width
        line.draw(self.image, x - offset, y, hex_to_color(color))
        return round(width)


wrap_lines = DEFAULT.wrap_lines
