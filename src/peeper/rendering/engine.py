"""一个渲染线程独占一个 Takumi 实例，复用字体和有限的资源缓存。"""

import os
from collections.abc import Callable
from io import BytesIO
from importlib.resources import files
from math import atan2, ceil, hypot, sqrt
from pathlib import Path

from PIL import Image
from takumi_py import FontResource, ImageResource, MeasuredNode, Renderer

_FONTS = {
    "Na1coSans": {
        400: "na1co-sans/ttf/Na1coSans-Regular.ttf",
        500: "na1co-sans/ttf/Na1coSans-Medium.ttf",
        700: "na1co-sans/ttf/Na1coSans-Bold.ttf",
        900: "na1co-sans/ttf/Na1coSans-Black.ttf",
    },
    "SourceHanSerifCN": {
        500: "SourceHanSerifCN/SourceHanSerifCN-Medium.otf",
        900: "SourceHanSerifCN/SourceHanSerifCN-Heavy.otf",
    },
    "ResourceHanRoundedCN": {
        500: "ResourceHanRoundedCN/ResourceHanRoundedCN-Medium.ttf",
        900: "ResourceHanRoundedCN/ResourceHanRoundedCN-Heavy.ttf",
    },
}
_MAX_PIXELS = 64_000_000
_png_pid: int | None = None


def diagonal_css(width: int, height: float, inset: int) -> str:
    """背景对角线从内容区左上角指向右下角，两侧透明留白不参与计算。"""
    w, h = width - 2 * inset, height - 2 * inset
    length = hypot(w, h)
    # 对角线两侧最远的角距轴线各为 w*h/length。额外留出两像素供抗锯齿采样。
    span = 2 * w * h / length + 4 if length else 0
    return (
        f":root {{ --diagonal: {atan2(w, -h)}rad; "
        f"--diagonal-length: {length}px; --diagonal-span: {span}px; }}"
    )


class Engine:
    def __init__(self):
        self._renderer = Renderer(load_default_fonts=False, cache_max_bytes=16 * 1024 * 1024)
        self._family = None

    def select_font(self, family: str) -> None:
        """同一时间只保留当前字体族。连续使用同一字体的请求共用字形缓存。"""
        if self._family == family:
            return
        faces = _FONTS[family]
        self._renderer.clear_fonts()
        self._family = None
        for weight, filename in faces.items():
            path = files("peeper") / "assets" / "fonts" / filename
            if not path.is_file():
                hint = "，请执行 git submodule update --init" if family == "Na1coSans" else ""
                raise FileNotFoundError(f"缺少 {Path(filename).name}{hint}")
            self._renderer.register_font(FontResource(path.read_bytes(), name=family, weight=weight))
        self._family = family

    def measure(self, html: str, width: int | None = None, *, ratio: float = 1.0) -> MeasuredNode:
        return self._renderer.measure_html(
            html, width=width, height=None, device_pixel_ratio=ratio, lang="zh-CN"
        )

    def text_mask(self, html: str) -> bytes:
        """只取文字的透明度通道，比较当前字体实际绘出的字形。"""
        rgba = self._renderer.render_html(html, width=None, height=None, lang="zh-CN", format="raw")
        return rgba[3::4]

    def svg_pixels(self, data: bytes, width: int, height: int, *, has_text: bool) -> bytes:
        """矢量素材单独栅格化，不能将下载的标记拼入榜单或名片。"""
        if has_text:
            # 素材先于模板处理。固定使用仓库随附的字体，避免冷启动缺字或继承上一主题的字体。
            self.select_font("ResourceHanRoundedCN")
        return self._renderer.render_html(
            f'<img src="icon" width="{width}" height="{height}">',
            images=(ImageResource("icon", data, cache="none"),),
            width=width,
            height=height,
            format="raw",
        )

    def render(
        self,
        html: str,
        width: int,
        *,
        inset: int = 0,
        fit: bool = False,
        on_layout: Callable[[MeasuredNode, float, str], None] | None = None,
    ) -> bytes:
        """同一份 HTML 只解析一次。在分配位图前检查画布尺寸。"""
        if not 0 < width <= _MAX_PIXELS:
            raise ValueError("图片宽度无效")
        doc = self._renderer.compile_html(html)
        styles = doc.stylesheets
        layout = self._renderer.measure_compiled(
            doc.node, stylesheets=styles, width=width, height=None, lang="zh-CN"
        )
        height = layout.height
        diagonal = ""
        if "var(--diagonal" in html:
            diagonal = diagonal_css(width, height, inset)
            rule = self._renderer.compile_stylesheet(diagonal)
            styles = (*styles, rule)

        # 长榜保留全部排版行，只降低输出像素密度。取整后再次测量，确认没有超过预算。
        ratio = 1.0
        pixels = width * ceil(height)
        if fit and pixels > _MAX_PIXELS:
            # 为缩放后的高度向上取整预留一行。
            scaled = int(width * sqrt((_MAX_PIXELS - width) / pixels))
            if scaled < 1:
                raise ValueError("图片尺寸无效或过大")
            ratio, width = scaled / width, scaled
        # 编辑器要拿到实际出图时的坐标，包括补入对角线样式和长榜缩放后的布局。
        if ratio != 1 or (on_layout and diagonal):
            layout = self._renderer.measure_compiled(
                doc.node, stylesheets=styles, width=width, height=None, device_pixel_ratio=ratio, lang="zh-CN"
            )
        if not 0 < width * ceil(layout.height) <= _MAX_PIXELS:
            raise ValueError("图片尺寸无效或过大")
        if on_layout:
            on_layout(layout, ratio, diagonal)
        del layout
        # Takumi 的原生 PNG 编码线程池在进程内共享，重建 Renderer 也无法在 fork 后恢复它。
        # 仅在继承了已使用过的编码器时改用 Pillow，像素仍由 Takumi 绘制。
        global _png_pid
        pid = os.getpid()
        if _png_pid is None:
            _png_pid = pid
        native = _png_pid == pid
        data = self._renderer.render_compiled(
            doc.node,
            stylesheets=styles,
            width=width,
            height=None,
            device_pixel_ratio=ratio,
            lang="zh-CN",
            format="png" if native else "raw",
        )
        if native:
            return data
        size = (width, len(data) // (4 * width))
        with Image.frombuffer("RGBA", size, data, "raw", "RGBA", 0, 1) as image:
            output = BytesIO()
            image.save(output, format="PNG", compress_level=1)
            return output.getvalue()
