"""Misc 榜单与名片共用的 uiGradients 色库。编号沿用原始文件顺序。"""

import json
import random
import re
from functools import cache
from pathlib import Path
from typing import NamedTuple


class Gradient(NamedTuple):
    name: str
    colors: tuple[str, ...]


@cache
def gradients() -> tuple[Gradient, ...]:
    path = Path(__file__).with_name("ui-gradient.json")
    items = json.loads(path.read_text(encoding="utf-8"))
    return tuple(
        Gradient(f"#{index} {item['name']}", tuple(item["colors"])) for index, item in enumerate(items, 1)
    )


def pick_gradient(rng: random.Random | None = None) -> Gradient:
    source = random if rng is None else rng
    gradient = source.choice(gradients())
    if source.randrange(2):
        return Gradient(gradient.name, gradient.colors[::-1])
    return gradient


def _is_vivid(color: str) -> bool:
    r, g, b = bytes.fromhex(color[1:])
    brightness = (0.299 * r + 0.587 * g + 0.114 * b) / 255
    peak = max(r, g, b)
    return brightness < 0.8 and peak > 0 and (peak - min(r, g, b)) / peak >= 0.15


def pick_accent(rng: random.Random | None = None) -> str:
    """按组抽取，保留旧版的亮度、饱和度阈值和重试上限。"""
    source = random if rng is None else rng
    for _ in range(12):
        vivid = [color for color in pick_gradient(rng).colors if _is_vivid(color)]
        if vivid:
            return source.choice(vivid)
    return "#2F80ED"


def normalize_accent(value: str) -> str:
    """旧名片接受带或不带 # 的 RGB、RGBA 及其简写。只向 CSS 传递十六进制值。"""
    if not isinstance(value, str):
        return ""
    digits = value.removeprefix("#")
    if len(digits) not in (3, 4, 6, 8) or not re.fullmatch(r"[0-9a-fA-F]+", digits):
        return ""
    if len(digits) <= 4:
        digits = "".join(c * 2 for c in digits)
    return "#" + digits
