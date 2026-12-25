"""按主题请求生成渐变色。单次绑定内的装饰与图标共用同一主色。"""

import random

import easy_pixie
from easy_pixie import (
    GradientColor,
    change_alpha,
    darken_color,
    hex_to_color,
    lighten_color,
)


def board_palette():
    gradient = easy_pixie.pick_gradient_color()
    color = darken_color(hex_to_color(gradient.color_list[0]), 0.3)
    return {"gradient": gradient, "accent": color, "muted": change_alpha(color, 136)}


def _is_vivid(hex_str: str) -> bool:
    color = hex_to_color(hex_str)
    max_channel, min_channel = max(color.r, color.g, color.b), min(color.r, color.g, color.b)
    return (
        0.299 * color.r + 0.587 * color.g + 0.114 * color.b < 0.8
        and max_channel > 0
        and (max_channel - min_channel) / max_channel >= 0.15
    )


def _pick_theme_color() -> tuple[str, str]:
    """随机取一个足够鲜艳的渐变色作为主题色"""
    for _ in range(12):
        picked = easy_pixie.pick_gradient_color()
        vivid_colors = [color for color in picked.color_list if isinstance(color, str) and _is_vivid(color)]
        if vivid_colors:
            return random.choice(vivid_colors), picked.name
    return "#2F80ED", "Fallback"


def card_palette(accent_color):
    base, palette = _pick_theme_color()
    accent = hex_to_color(accent_color or base)
    color = darken_color(accent, 0.32)
    return {
        "gradient": GradientColor(["#fcfcfc", lighten_color(accent, 0.3)], [0.0, 1.0], palette),
        "accent": color,
        "ring": change_alpha(accent, 88),
        "bar": change_alpha(accent, 108),
        "panel": change_alpha(accent, 36),
        "pill": change_alpha(accent, 48),
        "rank_ink": darken_color(accent, 0.5),
    }
