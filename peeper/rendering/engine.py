"""一个渲染线程独占一个 Takumi 实例，复用字体和有限的资源缓存。"""

from math import atan2, ceil
from pathlib import Path

from takumi_py import FontResource, MeasuredNode, Renderer

_FONT_DIR = Path(__file__).resolve().parents[1] / "fonts"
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
            path = _FONT_DIR / filename
            if not path.is_file():
                hint = "，请执行 git submodule update --init" if family == "Na1coSans" else ""
                raise FileNotFoundError(f"缺少 {path.name}{hint}")
            self._renderer.register_font(FontResource(path.read_bytes(), name=family, weight=weight))
        self._family = family

    def measure(self, html: str, width: int | None = None) -> MeasuredNode:
        return self._renderer.measure_html(html, width=width, height=None, lang="zh-CN")

    def render(self, html: str, width: int, *, inset: int = 0) -> bytes:
        """同一份 HTML 只解析一次。在分配位图前检查画布尺寸。"""
        if not 0 < width <= _MAX_PIXELS:
            raise ValueError("图片宽度无效")
        doc = self._renderer.compile_html(html)
        styles = doc.stylesheets
        height = self._renderer.measure_compiled(
            doc.node, stylesheets=styles, width=width, height=None, lang="zh-CN"
        ).height
        if not 0 < width * ceil(height) <= _MAX_PIXELS:
            raise ValueError("图片尺寸无效或过大")

        # 背景对角线从内容区左上角指向右下角，两侧透明留白不参与计算。
        if "var(--diagonal" in html:
            angle = atan2(width - 2 * inset, 2 * inset - height)
            rule = self._renderer.compile_stylesheet(f":root {{ --diagonal: {angle}rad; }}")
            styles = (*styles, rule)
        return self._renderer.render_compiled(
            doc.node, stylesheets=styles, width=width, height=None, lang="zh-CN", format="png"
        )
