"""一个渲染线程独占一个 Takumi 实例，复用字体和有限的资源缓存。"""

from math import atan2, ceil
from pathlib import Path

from takumi_py import FontResource, MeasuredNode, Renderer

_FONT_DIR = Path(__file__).resolve().parents[1] / "fonts/na1co-sans/ttf"
_WEIGHTS = {400: "Regular", 500: "Medium", 700: "Bold", 900: "Black"}
_MAX_PIXELS = 64_000_000


class Engine:
    def __init__(self):
        self._renderer = Renderer(load_default_fonts=False, cache_max_bytes=16 * 1024 * 1024)
        # 依次读取，避免在 Python 中同时持有全部字重的 TTF 字节。
        for weight, face in _WEIGHTS.items():
            path = _FONT_DIR / f"Na1coSans-{face}.ttf"
            if not path.is_file():
                raise FileNotFoundError(f"缺少 {path.name}，请执行 git submodule update --init")
            self._renderer.register_font(FontResource(path.read_bytes(), name="Na1coSans", weight=weight))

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
