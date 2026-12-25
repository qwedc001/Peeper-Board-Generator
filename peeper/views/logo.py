"""榜单和名片共用的本地标志加载与 XML 标志绘制。"""

from functools import lru_cache
from pathlib import Path

from easy_pixie import apply_tint, hex_to_color, load_img, template

from . import ROOT


@lru_cache(maxsize=32)
def _local_logo(path, modified):
    return load_img(str(path))


def logo_image(path, side, font, color=None):
    if path and Path(path).is_file():
        image = _local_logo(path, Path(path).stat().st_mtime_ns)
        if isinstance(color, str):
            color = hex_to_color(color)
        return apply_tint(image, color) if color else image
    if font.typeface.has_glyph(ord("一")):
        stroke = font.typeset("一").compute_bounds().h
    else:
        stroke = font.typeset("I").compute_bounds().w
    return template(ROOT / "components/logo.xml").render(
        "Logo", {"stroke": stroke, "radius": stroke / 2, "color": color or "#000"}, width=side, height=side
    )
