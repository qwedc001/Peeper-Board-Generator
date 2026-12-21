from itertools import pairwise
from pathlib import Path

import pixie
from easy_pixie import hex_to_color

from peeper.views.base import CONTENT_MARGIN, draw_title_logo
from peeper.views.canvas import BoardView, Canvas
from peeper.views.folding import Omitted
from peeper.views.footer import CompactLayout, Footer, FooterSpacing
from peeper.views.highlights import highlights, spotlight

from .sections import (
    AMBER,
    CORNER_RADIUS,
    FRAME,
    INK,
    MARGIN,
    MINT,
    MUTED,
    PANEL,
    ROW,
    RULE,
    SPAN,
    WHITE,
    WIDTH,
    draw_skyline,
)

_TOTAL = "#7EA6DA"
_PANEL_TOP = 266
_CHART_TOP = _PANEL_TOP + 195
_PANEL_BOTTOM = _CHART_TOP + 249
_FEATURE_TOP = _PANEL_BOTTOM + 68
_DETAILS_TOP = _FEATURE_TOP + 146


def _curves(totals, passed):
    """Sample two monotone cubic curves without crossing between hourly samples."""
    series = totals, passed
    slopes = []
    for values in series:
        delta = [b - a for a, b in pairwise(values)]
        slopes.append(
            [0]
            + [2 * a * b / (a + b) if a * b > 0 else 0 for a, b in pairwise(delta)]
            + [0]
        )
    # Keep the two inner Bézier controls ordered on both sides of each knot.
    for i, (total, accepted) in enumerate(zip(*series, strict=True)):
        if abs(slopes[0][i] - slopes[1][i]) > 3 * (total - accepted):
            slopes[0][i] = slopes[1][i] = 0

    def samples(values, tangent):
        yield values[0]
        for i, (a, b) in enumerate(pairwise(values)):
            for j in range(1, 17):
                u = j / 16
                v = 1 - u
                yield (
                    a * (1 + 2 * u) * v * v
                    + b * (1 + 2 * v) * u * u
                    + u * v * (v * tangent[i] - u * tangent[i + 1])
                )

    return [
        list(samples(values, slope))
        for values, slope in zip(series, slopes, strict=True)
    ]


def _plot(c, xs, totals, passed, peak):
    # Local layer bounds include room for the stroke on each side.
    width = xs[-1] - xs[0]
    layer = pixie.Image(int(width) + 20, 136)

    def y(count):
        return 122 - 112 * count / peak

    def path(points):
        curve = pixie.Path()
        curve.move_to(10, y(points[0]))
        for i, value in enumerate(points[1:], 1):
            curve.line_to(10 + width * i / (len(points) - 1), y(value))
        return curve

    curves = _curves(totals, passed)
    styles = [(totals, _TOTAL, 0.40, 5.5, 8), (passed, MINT, 0.32, 3.5, 6)]
    for points, (values, color, opacity, _, _) in zip(curves, styles, strict=True):
        if not max(values):
            continue
        area = path(points)
        area.line_to(10 + width, 122)
        area.line_to(10, 122)
        area.close_path()
        fill = pixie.Paint(pixie.LINEAR_GRADIENT_PAINT)
        rgb = pixie.parse_color(color)
        for stop, h, alpha in [(0, y(max(values)), opacity), (1, 122, 0)]:
            fill.gradient_handle_positions.append(pixie.Vector2(0, h))
            fill.gradient_stops.append(
                pixie.ColorStop(pixie.Color(rgb.r, rgb.g, rgb.b, alpha), stop)
            )
        layer.fill_path(area, fill)
    for points, (_, color, _, stroke, _) in zip(curves, styles, strict=True):
        layer.stroke_path(path(points), c._paint(color), stroke_width=stroke)
    c.image.draw(layer, pixie.translate(xs[0] - 10, _CHART_TOP + 57))
    for values, color, _, _, radius in styles:
        highest = max(values)
        if highest:
            x, top = xs[values.index(highest)], _CHART_TOP + 57 + y(highest)
            c.circle(x, top, radius, color)
            c.circle(x, top, radius / 2, PANEL)


def _hourly_chart(c, hourly_data):
    """Plot hourly counts on a shared axis, including hours without submissions."""
    left, right = MARGIN + 38, c.image.width - MARGIN - 38
    hourly = [hourly_data.get(str(hour), (0, 0)) for hour in range(24)]
    totals = [total for _, total in hourly]
    passed = [round(rate * total) for rate, total in hourly]
    peak = max(totals)
    top = _CHART_TOP
    c.text(left, top, "分时提交", 31, WHITE, "B")
    if peak:
        c.text(left + 166, top + 5, f"峰值 {peak} 次", 26, MUTED)
    for x, color, label in [
        (right - 320, _TOTAL, "总提交"),
        (right - 118, MINT, "通过"),
    ]:
        c.line(x, top + 20, x + 36, top + 20, color, 4)
        c.circle(x + 18, top + 20, 5, color)
        c.text(x + 48, top + 1, label, 27, MUTED)

    xs = [left + (right - left) * hour / 23 for hour in range(24)]
    for hour in (*range(0, 24, 3), 23):
        c.text(xs[hour], top + 192, f"{hour:02d}", 26, MUTED, align="center")
    if not peak:
        c.text(c.image.width / 2, top + 93, "暂无提交", 32, MUTED, align="center")
        return
    for y in (top + 67, top + 123, top + 179):
        c.line(left, y, right, y, RULE, 2)

    _plot(c, xs, totals, passed, peak)


def _telemetry(c, stats, feature):
    extra = c.image.width - WIDTH
    span = SPAN + extra
    c.rect(MARGIN, _PANEL_TOP, span, _PANEL_BOTTOM - _PANEL_TOP, PANEL, 20)
    measurements = [
        ("提交总数", str(stats.total_submits)),
        ("提交人数", str(stats.users_submitted)),
        ("通过率", f"{stats.ac_rate:.2%}"),
        ("平均分", f"{stats.avg_score:.2f}"),
    ]
    for i, (label, value) in enumerate(measurements):
        x = MARGIN + span * (i + 0.5) / 4
        c.text(x, _PANEL_TOP + 26, label, 28, MUTED, align="center")
        c.number(
            x,
            _PANEL_TOP + 65,
            value,
            56,
            MINT if i == 2 else WHITE,
            "H",
            width=span / 4 - 32,
            align="center",
        )
        if i:
            c.rect(x - span / 8, _PANEL_TOP + 34, 2, 91, RULE)

    _hourly_chart(c, stats.hourly_data)
    title, users = stats.popular_problem
    for x, label, detail, value in [
        (MARGIN, feature.label, feature.detail, feature.name),
        (
            MARGIN + span / 2 + 20,
            feature.popular,
            f"{users} 人提交" if users else "",
            title or "暂无题目",
        ),
    ]:
        right = x + span / 2 - 20
        label_width = c.text(x, _FEATURE_TOP, label, 28, AMBER, "B")
        c.text(
            x + label_width + 20,
            _FEATURE_TOP,
            detail,
            28,
            MUTED,
            width=right - x - label_width - 20,
        )
        c.text(x, _FEATURE_TOP + 47, value, 40, WHITE, "B", width=right - x)


def _table(c, y, table, accent):
    span = c.image.width - 2 * MARGIN
    split = table.columns > 1
    # Two clipped strokes are the timing gate used at the start of each race.
    for x in (MARGIN, MARGIN + 19):
        c.polygon(
            [(x, y + 47), (x + 11, y + 10), (x + 23, y + 10), (x + 12, y + 47)], accent
        )
    c.text(MARGIN + 60, y - 2, table.title, 44, WHITE, "H", width=span - 60)
    y += 79
    if not table.rows:
        c.rect(MARGIN, y, span, ROW, PANEL, 10)
        c.text(c.image.width / 2, y + 17, "暂无排名", 32, MUTED, align="center")
        return
    width = (span - (table.columns - 1) * 40) // table.columns
    for i, row in enumerate(table.rows):
        col, index = divmod(i, table.depth)
        left = MARGIN + col * (width + 40)
        top = y + index * ROW
        if isinstance(row, Omitted):
            c.text(
                left + width / 2,
                top + (ROW - 40) / 2,
                f"… 省略 {row.count} 人 …",
                28,
                MUTED,
                align="center",
            )
            continue
        leader = row.rank == 1 and not row.unrated
        color = AMBER if leader else MUTED if row.unrated else accent
        baseline = top + ROW - 4
        c.rect(left, baseline, width, 4, "#1B2C42")
        c.rank_bar(
            table,
            row,
            left,
            baseline,
            width,
            4,
            "#BD8748" if leader else "#30786E",
            rounded=False,
        )
        rank = "*" if row.unrated else f"{row.rank:02d}"
        c.text(left + 45, top + 17, rank, 32, color, "B", width=80, align="center")
        right = left + width
        c.text(
            left + 93,
            top + 13,
            row.name,
            35 if split else 38,
            WHITE if not row.unrated else MUTED,
            "B" if leader else "M",
            width=width - 250,
        )
        c.number(
            right, top + 12, str(row.value), 39, color, "H", width=126, align="right"
        )


class NightView(BoardView):
    corner_radius = CORNER_RADIUS
    frame = FRAME

    def _render_content(self) -> pixie.Image:
        y = _DETAILS_TOP + 16 if self.model.stats is not None else _PANEL_TOP
        span = SPAN + self.expansion
        details = highlights(self.model, span)
        y += details.height
        layouts = []
        for table in self.tables:
            layouts.append((y, table))
            y += 79 + ROW * table.depth
            y += (54 if table.omitted else 0) + 52

        footer = Footer.board(
            self.config,
            self.model.snapshot_at,
            CompactLayout(
                span,
                WHITE,
                MUTED,
                MINT,
                note=self.note,
                spacing=FooterSpacing(bottom=FRAME.vertical + 27),
            ),
        )
        c = Canvas(WIDTH + self.expansion, y + footer.height, INK)
        draw_skyline(c, scale=0.58)
        title_x = MARGIN - 4
        if self.img_path and Path(self.img_path).is_file():
            logo = self.load_img_resource(self.img_path, hex_to_color(WHITE))
            draw_title_logo(c.image, logo, MARGIN - 24, CONTENT_MARGIN - 22, 81)
            title_x += 104
        bottom = c.top_label(title_x, CONTENT_MARGIN, self.title, 81, WHITE, width=550)
        label = self.model.target.strftime("%Y.%m.%d") + "  ·  " + self.name
        c.text(MARGIN, bottom + 26, label, 26, MUTED, width=550 + self.expansion)
        if self.model.stats is not None:
            _telemetry(c, self.model.stats, spotlight(self.model))
            details.draw(c, MARGIN, _DETAILS_TOP, MINT, MUTED)
        for i, (top, table) in enumerate(layouts):
            accent = AMBER if self.alias != "AC" and i == 0 else MINT
            _table(c, top, table, accent)
            if table.omitted:
                bottom = top + 79 + ROW * table.depth
                c.text(
                    MARGIN + span,
                    bottom + 10,
                    f"另有 {table.omitted} 条未显示",
                    29,
                    MUTED,
                    align="right",
                )
        c.rect(MARGIN, y - 8, span, 2, RULE)
        footer.draw(c, MARGIN, y)
        return c.image
