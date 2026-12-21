from dataclasses import dataclass

import pixie
from easy_pixie import (
    GradientColor,
    GradientDirection,
    Loc,
    change_alpha,
    darken_color,
    draw_gradient_rect,
    draw_img,
    draw_rect,
    hex_to_color,
    tuple_to_color,
)

from peeper.config import Config
from peeper.views import base
from peeper.views.base import (
    RenderableSection,
    Renderer,
)
from peeper.views.folding import Omitted, fold_rows
from peeper.views.fonts import DEFAULT
from peeper.views.highlights import peak_hour, verdict_counts
from peeper.views.typography import (
    calculate_height,
    calculate_width,
    draw_text,
)

_CONTENT_WIDTH = 1024
_RANK_TILE_BASE_WIDTH = 360
_RANK_TILE_STRETCH_WIDTH = 480
_RANK_TILE_HEIGHT = 52
_ELLIPSIS_SEGMENT_TARGET = 96
_ELLIPSIS_SEGMENT_GAP = 18
_HISTOGRAM_TILE_BASE_HEIGHT = 22
_HISTOGRAM_TILE_STRETCH_HEIGHT = 198
# Misc paints directly into the framed image. Its 96px headline has 16px of leading.
_SIDE_PADDING = base.RoundedRenderer.padding + base.MISC_MARGIN
_TOP_PADDING = base.RoundedRenderer.padding + base.VERTICAL_MARGIN - 16
_COLUMN_PADDING = 32
_SECTION_PADDING = 108


@dataclass
class _RankRow:
    """榜单里的一行（折叠前的原始信息）"""
    rank: int | None
    user: str
    value: int
    tile_width: float
    unrated: bool
    same_rank: bool

    @property
    def rank_text(self) -> str:
        return "*" if self.unrated else str(self.rank)


@dataclass
class _RankEllipsis:
    unrated: bool
    hidden: int
    tile_width: float


def _collapse_identical_rows(entries: list[_RankRow],
                             top_count: int) -> list[_RankRow | _RankEllipsis]:
    result = []
    folded = fold_rows(entries, top_count)
    for i, item in enumerate(folded):
        if isinstance(item, Omitted):
            previous = folded[i - 1]
            width = previous.tile_width
            if previous.unrated:
                width = (width + folded[i + 1].tile_width) / 2
            result.append(_RankEllipsis(previous.unrated, item.count, width))
        else:
            result.append(item)
    return result


class _TitleSection(RenderableSection):

    def __init__(self, config: Config, accent_color: str, img_path: str,
                 title: str, subtitle: str):
        super().__init__(config)
        accent_dark_color = darken_color(hex_to_color(accent_color), 0.3)
        accent_dark_color_tran = change_alpha(accent_dark_color, 136)
        self.img_logo = Renderer.load_img_resource(img_path, accent_dark_color)

        self.str_title = DEFAULT.styled(
            title, 'H', 96, padding_bottom=12, font_color=accent_dark_color
        )
        self.str_subtitle = DEFAULT.styled(
            subtitle, 'H', 36, font_color=accent_dark_color_tran
        )

    def render(self, img: pixie.Image, x: int, y: int) -> int:
        # Compensate for the transparent inset in the logo artwork.
        base.draw_title_logo(img, self.img_logo, x - 20, y - 8, 96)
        title_x = x + 132
        subtitle_y = draw_text(img, self.str_title, title_x, y)
        return draw_text(img, self.str_subtitle, x, subtitle_y)

    def get_height(self):
        return calculate_height([self.str_title, self.str_subtitle])


class _SimpleTextSection(RenderableSection):

    def __init__(self, config: Config, header: str, title: str, hint: str | None = None):
        super().__init__(config)
        self.str_header = DEFAULT.styled(
            header, 'B', 36, padding_bottom=16
        )
        self.str_title = DEFAULT.styled(
            str(title), 'H', 72, max_lines=2, padding_bottom=(16 if hint else 0)
        )
        self.str_hint = DEFAULT.styled(
            hint, 'M', 28, font_color=(0, 0, 0, 136)
        ) if hint else None

    def render(self, img: pixie.Image, x: int, y: int) -> int:
        current_x, current_y = x, y
        current_y = draw_text(img, self.str_header, current_x, current_y)
        current_y = draw_text(img, self.str_title, current_x, current_y)
        if self.str_hint:
            current_y = draw_text(img, self.str_hint, current_x, current_y)
        return current_y

    def get_height(self):
        return calculate_height([self.str_header, self.str_title, self.str_hint])


class _RankSection(RenderableSection):

    @staticmethod
    def _tile_alphas(unrated: bool, same_rank: bool) -> tuple[int, int, int]:
        """普通条渐变的三段黑色透明度（起点/中点/终点）"""
        return (8 if unrated else (10 if same_rank else 18),
                10 if unrated else (18 if same_rank else 28),
                12 if unrated else 32)

    @classmethod
    def _get_tile_gradient_color(cls, unrated: bool, same_rank: bool) -> GradientColor:
        color_list = [(0, 0, 0, alpha) for alpha in cls._tile_alphas(unrated, same_rank)]
        return GradientColor(color_list, [0.0, 0.5, 1.0], '')

    def _decode_rank_entries(self, rank_data: list[dict],
                             rank_key: str) -> list[_RankRow | _RankEllipsis]:
        """把切片后的 rank_data 解析成绘制条目（行 + 省略条）"""
        if len(rank_data) == 0:
            return []

        show_unrated = self.config.get_config()['show_unrated']
        max_val = int(rank_data[0][rank_key][-1]
                      if isinstance(rank_data[0][rank_key], tuple) else
                      rank_data[0][rank_key])
        min_val = int(rank_data[-1][rank_key][-1]
                      if isinstance(rank_data[-1][rank_key], tuple) else
                      rank_data[-1][rank_key])
        pre_rank = ""
        entries = []
        for top in rank_data:
            unrated = bool(top.get('unrated'))
            if unrated and not show_unrated:  # 不显示的话不画
                continue

            val = int(top[rank_key][-1] if isinstance(top[rank_key], tuple) else top[rank_key])
            current_rank = "*" if unrated else str(top['rank'])
            same_rank = current_rank == pre_rank
            if not unrated:
                pre_rank = current_rank
            tile_progress = (val - min_val + 1) / (max_val - min_val + 1)
            entries.append(_RankRow(
                rank=None if unrated else int(top['rank']),
                user=top['user'],
                value=val,
                tile_width=_RANK_TILE_BASE_WIDTH + _RANK_TILE_STRETCH_WIDTH * tile_progress,
                unrated=unrated,
                same_rank=same_rank,
            ))

        return _collapse_identical_rows(entries, self._top_count)

    def _decode_rank_data(self, rank_data: list[dict], rank_key: str) -> list[dict]:
        color_black = tuple_to_color((0, 0, 0))
        render_material = []

        entries = self._decode_rank_entries(rank_data, rank_key)
        for entry in entries:
            # 文字颜色与上下文行一致：打星行用打星透明度，并列行用正常文字色
            text_alpha = 80 if entry.unrated else 255

            if isinstance(entry, _RankEllipsis):
                render_material.append({
                    'ellipsis': True,
                    'str_rank': DEFAULT.styled(
                        "…", 'H', 64,
                        font_color=change_alpha(color_black, text_alpha)
                    ),
                    'str_uname': DEFAULT.styled(
                        f"省略 {entry.hidden} 人", 'B', 36,
                        font_color=change_alpha(color_black, text_alpha)
                    ),
                    'str_value': DEFAULT.styled('', 'H', 36, padding_bottom=32),
                    'tile_width': entry.tile_width,
                    # 条颜色与上下文对齐：打星取打星条、并列取并列条
                    'tile_gradient_color': self._get_tile_gradient_color(entry.unrated, not entry.unrated),
                })

            else:
                rank = DEFAULT.styled(
                    entry.rank_text, 'H', 64,
                    font_color=change_alpha(
                        color_black, 0 if not entry.unrated and entry.same_rank else text_alpha)
                )
                color = change_alpha(color_black, text_alpha)
                value = DEFAULT.styled(str(entry.value), 'H', 36, font_color=color, padding_bottom=32)
                # Reserve the rank, score and gaps inside a single column.
                name_width = (_CONTENT_WIDTH - _COLUMN_PADDING - 32 - 28 - 36
                              - calculate_width(rank) - calculate_width(value))
                render_material.append({
                    'str_rank': rank,
                    'str_uname': DEFAULT.styled(
                        str(entry.user), 'B', 36, max_width=name_width, max_lines=1, middle_ellipsis=True,
                        font_color=color
                    ),
                    'str_value': value,
                    'tile_width': entry.tile_width,
                    'tile_gradient_color': self._get_tile_gradient_color(
                        entry.unrated, entry.same_rank),
                })

        # The largest number need not have the widest glyphs. Shrink all bars
        # together so a wide score cannot spill into the following column.
        widest = max((calculate_width(item['str_value']) for item in render_material), default=0)
        available = _CONTENT_WIDTH - 36 - widest
        full = _RANK_TILE_BASE_WIDTH + _RANK_TILE_STRETCH_WIDTH
        if available < full:
            for item in render_material:
                item['tile_width'] *= max(1, available) / full
        return render_material

    def _draw_ellipsis_row(self, img: pixie.Image, x: int, y: int, item: dict):
        """绘制省略条：分段全圆角（圆角与普通条一致），颜色取上下文条的中间色"""
        width = item['tile_width']
        paint = pixie.Paint(pixie.SOLID_PAINT)
        paint.color = tuple_to_color(item['tile_gradient_color'].color_list[1])
        segment_count = max(3, int(width // _ELLIPSIS_SEGMENT_TARGET))
        segment_width = (width - _ELLIPSIS_SEGMENT_GAP * (segment_count - 1)) / segment_count
        for index in range(segment_count):
            draw_rect(img, paint,
                      Loc(round(x + index * (segment_width + _ELLIPSIS_SEGMENT_GAP)), y + 38,
                          round(segment_width), _RANK_TILE_HEIGHT),
                      base.rank_bar_radius(round(segment_width), _RANK_TILE_HEIGHT))

        current_x = x + 32
        draw_text(img, item['str_rank'], current_x, y + 8)
        current_x += calculate_width(item['str_rank']) + 28
        draw_text(img, item['str_uname'], current_x, y + 40)

    @staticmethod
    def _hashable_color(color: str | tuple | pixie.Color) -> str | tuple[int, ...]:
        """GradientColor 的颜色可能是不可哈希的 pixie.Color，统一转成可哈希表示"""
        if isinstance(color, str):
            return color
        if isinstance(color, pixie.Color):
            return (round(color.r * 255), round(color.g * 255),
                    round(color.b * 255), round(color.a * 255))
        return tuple(round(float(channel)) for channel in color)

    def _cache_tiles(self, tile_loc: Loc, tile_colors: GradientColor):
        """缓存相同样式的tile，不在全局缓存的原因是不同板块的tile长度很难一致"""
        tile_style = (int(tile_loc.width),
                      tuple(self._hashable_color(color) for color in tile_colors.color_list),
                      tuple(tile_colors.pos_list))
        self._tiles_cache.setdefault(tile_style, [])
        self._tiles_cache[tile_style].append((tile_loc.x, tile_loc.y))

    def _render_tiles(self, img: pixie.Image):
        for tile_style, tiles in self._tiles_cache.items():
            tile_width, color_list, pos_list = tile_style
            temp_img = pixie.Image(tile_width, _RANK_TILE_HEIGHT)
            draw_gradient_rect(temp_img, Loc(0, 0, tile_width, _RANK_TILE_HEIGHT),
                               GradientColor(list(color_list), list(pos_list), ''),
                               GradientDirection.HORIZONTAL,
                               base.rank_bar_radius(tile_width, _RANK_TILE_HEIGHT))
            for tile in tiles:
                tile_x, tile_y = tile
                draw_img(img, temp_img, Loc(tile_x, tile_y, tile_width, _RANK_TILE_HEIGHT))

    def __init__(self, config: Config, header: str, title: str,
                 rank_data: list[dict], rank_key: str = "Accepted",
                 hint: str | None = None, top_count: int = -1,
                 separate_columns: bool = True):
        super().__init__(config)
        self._separate_columns = separate_columns
        self._top_count = top_count
        self.str_header = DEFAULT.styled(
            header, "B", 36, padding_bottom=16
        )
        self.str_title = DEFAULT.styled(
            title, "H", 72, padding_bottom=(32 if hint else 16)
        )
        self.str_hint = DEFAULT.styled(
            hint, 'M', 28, font_color=(0, 0, 0, 136), padding_bottom=16
        ) if hint else None
        self.str_tops = DEFAULT.styled(
            f"Top {top_count}th", "H", 48, padding_bottom=(24 if hint else 16)
        ) if top_count != -1 else None
        self.section_render_materials = self._decode_rank_data(rank_data, rank_key)
        self._tiles_cache = {}

    def get_columns(self):
        return base.rank_columns(
            len(self.section_render_materials), self._separate_columns
        )

    def render(self, img: pixie.Image, x: int, y: int) -> int:
        current_x, current_y = x, y

        current_y = draw_text(img, self.str_header, x, current_y)
        current_y = draw_text(img, self.str_title, x, current_y)

        if self.str_tops:
            current_x += calculate_width(self.str_title) + 28
            current_y -= 102 if self.str_hint else 86
            current_y = draw_text(img, self.str_tops, current_x, current_y)
            current_x = x

        if self.str_hint:
            current_y = draw_text(img, self.str_hint, current_x, current_y)

        column_count = base.rank_depth(
            len(self.section_render_materials), self.get_columns()
        )
        start_x, max_y, start_y = current_x, current_y, current_y
        for idx, item in enumerate(self.section_render_materials):
            current_x = start_x
            if item.get('ellipsis'):
                self._draw_ellipsis_row(img, current_x, current_y, item)
                current_y = draw_text(img, item['str_value'], current_x, current_y + 40)
            else:
                self._cache_tiles(Loc(current_x, current_y + 38, item['tile_width'], 52),
                                  item['tile_gradient_color'])
                current_x += 32

                draw_text(img, item['str_rank'], current_x, current_y + 8)
                current_x += calculate_width(item['str_rank']) + 28

                draw_text(img, item['str_uname'], current_x, current_y + 40)
                current_x = max(item['tile_width'] + start_x,
                                current_x + calculate_width(item['str_uname'])) + 36

                current_y = draw_text(img, item['str_value'], current_x, current_y + 40)

            max_y = max(max_y, current_y)
            if (idx + 1) % column_count == 0:  # 分栏
                start_x += _CONTENT_WIDTH + _COLUMN_PADDING
                current_y = start_y

        current_y = max_y - 32  # 最后一项有多余底边距

        self._render_tiles(img)
        return current_y

    def get_height(self):
        height = calculate_height([self.str_header, self.str_title, self.str_tops, self.str_hint])
        if self.str_tops:
            height -= 102 if self.str_hint else 86
        column_count = base.rank_depth(
            len(self.section_render_materials), self.get_columns()
        )
        column_split = [self.section_render_materials[i:i + column_count]
                        for i in range(0, len(self.section_render_materials), column_count)]
        height += max(calculate_height([item['str_value'] for item in column]) +
                      40 * len(column) - 32
                      for column in column_split)
        return height


def _verdict_summary(users: int, counts: dict):
    # Keep each count, verdict and trailing comma together inside the gutter.
    width = _CONTENT_WIDTH - base.MISC_MARGIN
    results = verdict_counts(counts)
    row = f"收到 {users} 个人的提交"
    if results:
        row += "，其中包含"
    lines = []
    for index, result in enumerate(results):
        part = result + ("," if index + 1 < len(results) else "")
        candidate = f"{row} {part}"
        if DEFAULT.layout(candidate, "M", 28).width > width:
            lines.append(row)
            row = part
        else:
            row = candidate
    text = "\n".join([*lines, row])
    return DEFAULT.styled(
        text, "M", 28, max_width=width, font_color=(0, 0, 0, 136),
        line_multiplier=1.2 if lines else 1.0,
    )


class _SubmitDetailSection(RenderableSection):

    def __init__(self, config: Config, total_submits: int, verdict_prop: float,
                 users_submitted: int = -1, verdict_data: dict | None = None,
                 verdict_prop_title: str = "提交通过率", avg_score: float = -1):
        super().__init__(config)
        has_verdict_data = users_submitted != -1 and verdict_data is not None

        self.str_total_header = DEFAULT.styled(
            "提交总数", 'B', 36, padding_bottom=16
        )
        self.str_total_val = DEFAULT.styled(
            str(total_submits), 'H', 72, max_width=360, min_size=24
        )

        if avg_score != -1:
            ave_score_split = format(avg_score, '.2f').split('.')  # 分割小数
            self.str_avg_header = DEFAULT.styled(
                "提交平均分", 'B', 36, padding_bottom=16
            )
            self.str_avg_val_main = DEFAULT.styled(
                ave_score_split[0], 'H', 72
            )
            self.str_avg_val_suf = DEFAULT.styled(
                "." + ave_score_split[1], 'H', 72,
                font_color=(0, 0, 0, 64)
            )
        else:
            self.str_avg_header, self.str_avg_val_main, self.str_avg_val_suf = None, None, None

        verdict_prop_split = format(verdict_prop * 100, '.2f').split('.')
        self.str_prop_header = DEFAULT.styled(
            verdict_prop_title, 'B', 36, padding_bottom=16
        )
        self.str_prop_val_main = DEFAULT.styled(
            verdict_prop_split[0], 'H', 72
        )
        self.str_prop_val_suf = DEFAULT.styled(
            "." + verdict_prop_split[1], 'H', 72,
            font_color=(0, 0, 0, 64), padding_bottom=(16 if has_verdict_data else 0)
        )

        # Preserve the original spacing unless a wide metric would cross the gutter.
        widths = [
            max(calculate_width(self.str_total_header), calculate_width(self.str_total_val)),
            max(calculate_width(self.str_prop_header),
                calculate_width([self.str_prop_val_main, self.str_prop_val_suf])),
        ]
        if self.str_avg_header:
            widths.insert(1, max(calculate_width(self.str_avg_header),
                                 calculate_width([self.str_avg_val_main, self.str_avg_val_suf])))
        self._gap = min(132, max(16, (_CONTENT_WIDTH - sum(widths)) // (len(widths) - 1)))
        self._total_width = widths[0]
        self._avg_width = widths[1] if self.str_avg_header else 0

        self.str_verdict_detail = (
            _verdict_summary(users_submitted, verdict_data) if has_verdict_data else None
        )

    def render(self, img: pixie.Image, x: int, y: int) -> int:
        current_x, current_y = x, y

        current_y = draw_text(img, self.str_total_header, x, current_y)
        draw_text(img, self.str_total_val, x, current_y)
        current_x += self._total_width + self._gap
        current_y = y

        if self.str_avg_header:
            current_y = draw_text(img, self.str_avg_header, current_x, current_y)
            draw_text(img, self.str_avg_val_main, current_x, current_y)
            draw_text(img, self.str_avg_val_suf,
                      current_x + calculate_width(self.str_avg_val_main), current_y)
            current_x += self._avg_width + self._gap
            current_y = y

        current_y = draw_text(img, self.str_prop_header, current_x, current_y)
        draw_text(img, self.str_prop_val_main, current_x, current_y)
        current_y = draw_text(img, self.str_prop_val_suf,
                              current_x + calculate_width(self.str_prop_val_main), current_y)

        if self.str_verdict_detail:
            current_y = draw_text(img, self.str_verdict_detail, x, current_y)

        return current_y

    def get_height(self):
        # The percentage suffix includes the gap before the verdict breakdown.
        return calculate_height([self.str_prop_header, self.str_prop_val_suf,
                                 self.str_verdict_detail])


class _HistogramSection(RenderableSection):

    def __init__(self, config: Config, render_material: dict):
        super().__init__(config)
        self._outline_paint = pixie.Paint(pixie.SOLID_PAINT)
        self._main_tile_paint = pixie.Paint(pixie.SOLID_PAINT)
        self._sub_tile_paint = pixie.Paint(pixie.SOLID_PAINT)
        self._outline_paint.color = tuple_to_color((0, 0, 0, 32))
        self._main_tile_paint.color = tuple_to_color((0, 0, 0, 26))
        self._sub_tile_paint.color = tuple_to_color((0, 0, 0, 22))

        self.section_render_material = render_material

    def render(self, img: pixie.Image, x: int, y: int) -> int:
        current_x, current_y = x, y
        tile_full_height = _HISTOGRAM_TILE_BASE_HEIGHT + _HISTOGRAM_TILE_STRETCH_HEIGHT
        current_y += 8

        # 绘制左半边框
        draw_rect(img, self._outline_paint, Loc(current_x, current_y, 24, 4))
        draw_rect(img, self._outline_paint, Loc(current_x, current_y + 4, 4, 20))
        draw_rect(img, self._outline_paint, Loc(current_x, current_y + 260, 24, 4))
        draw_rect(img, self._outline_paint, Loc(current_x, current_y + 240, 4, 20))
        current_x += 26 - (22 + 14)

        for item in self.section_render_material:
            current_x += 22 + 14
            tile_height = (_HISTOGRAM_TILE_BASE_HEIGHT +
                           _HISTOGRAM_TILE_STRETCH_HEIGHT * item['hot_prop'])
            sub_tile_height = (_HISTOGRAM_TILE_BASE_HEIGHT +
                               _HISTOGRAM_TILE_STRETCH_HEIGHT * item['hot_prop'] * item['ac_prop'])

            draw_rect(img, self._main_tile_paint, Loc(
                current_x, current_y + 24 + tile_full_height - tile_height, 22, tile_height
            ), 22)
            draw_rect(img, self._sub_tile_paint, Loc(
                current_x, current_y + 24 + tile_full_height - sub_tile_height, 22, sub_tile_height
            ), 22)

        # 绘制右半边框
        draw_rect(img, self._outline_paint, Loc(current_x + 24, current_y, 24, 4))
        draw_rect(img, self._outline_paint, Loc(current_x + 44, current_y + 4, 4, 20))
        draw_rect(img, self._outline_paint, Loc(current_x + 24, current_y + 260, 24, 4))
        draw_rect(img, self._outline_paint, Loc(current_x + 44, current_y + 240, 4, 20))

        current_y += tile_full_height + 24 + 8
        return current_y

    def get_height(self):
        return _HISTOGRAM_TILE_BASE_HEIGHT + _HISTOGRAM_TILE_STRETCH_HEIGHT + 24 + 8 * 2


class _HourlyDistributionSection(RenderableSection):

    @classmethod
    def _pack_hourly_detail(cls, hourly_data: dict) -> dict:
        hourly_detail = {'distribution': [], 'hot_time': 0, 'hot_count': 0, 'hot_ac': 0.0}
        if len(hourly_data) == 0:
            return hourly_detail

        hour, count, rate = peak_hour(hourly_data)
        hourly_detail.update(hot_time=hour, hot_count=count, hot_ac=rate)
        for accepted, total in hourly_data.values():
            hourly_detail['distribution'].append({
                'hot_prop': total / count if count else 0,
                'ac_prop': accepted
            })
        return hourly_detail

    def __init__(self, config: Config, hourly_data: dict):
        super().__init__(config)

        hourly_detail = self._pack_hourly_detail(hourly_data)
        hourly_text = "" if len(hourly_data) == 0 else (
            f'提交高峰时段为 {hourly_detail["hot_time"]:02d}:00 - {hourly_detail["hot_time"]:02d}:59. '
            f'在 {hourly_detail["hot_count"]} 份提交中，通过率为 {hourly_detail["hot_ac"] * 100:.2f}%.')

        self.str_header = DEFAULT.styled(
            "提交时间分布", 'B', 36, padding_bottom=24
        )
        self.str_hint = DEFAULT.styled(
            hourly_text, 'M', 28, font_color=(0, 0, 0, 136)
        )
        self.section_histogram = _HistogramSection(config, hourly_detail['distribution'])

    def render(self, img: pixie.Image, x: int, y: int) -> int:
        current_x, current_y = x, y
        current_y = draw_text(img, self.str_header, current_x, current_y)

        current_y = self.section_histogram.render(img, current_x, current_y)
        current_y += 40

        current_y = draw_text(img, self.str_hint, current_x, current_y)
        return current_y

    def get_height(self):
        return (calculate_height([self.str_header, self.str_hint]) +
                self.section_histogram.get_height() + 40)
