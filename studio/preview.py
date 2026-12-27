"""使用实际主题、字体和出图线程。模板只能引用当前工作区的内存快照。"""

from functools import partial
from math import ceil
from weakref import proxy

from jinja2 import DictLoader
from jinja2.sandbox import SandboxedEnvironment

from peeper.rendering import worker
from peeper.rendering.engine import diagonal_css
from peeper.rendering.renderer import template_environment
from peeper.rendering.typography import Typography

from .samples import context


class Sources(DictLoader):
    """记录本次真正加载的样式，包含 shared 和模板引用的片段。"""

    def __init__(self, files):
        super().__init__(files)
        self.used = []

    def get_source(self, environment, template):
        text, _, uptodate = super().get_source(environment, template)
        self.used.append(template)
        return text, template, uptodate


def _bounds(node):
    """Takumi 的变换矩阵是相对于画布的。把旋转后的四角投影到坐标轴。"""
    a, b, c, d, x, y = node.transform
    w, h = node.width, node.height
    if w and h:
        left = x + min(0, a * w) + min(0, c * h)
        top = y + min(0, b * w) + min(0, d * h)
        yield [left, top, abs(a * w) + abs(c * h), abs(b * w) + abs(d * h)]
    for child in node.children:
        yield from _bounds(child)


def preview(files: dict[str, str], theme: str, data: dict, drafts: dict, *, png: bool = False):
    if not isinstance(drafts, dict) or not all(k in files and isinstance(v, str) for k, v in drafts.items()):
        raise ValueError("草稿中有未知文件")
    values = context(data)
    entry = "user_card.html" if "card" in values else "board.html"
    if f"{theme}/{entry}" not in files:
        raise ValueError(f"{theme} 没有 {entry} 入口")
    sources = Sources(files | drafts)
    env = template_environment(sources, SandboxedEnvironment)
    env.globals["pick_accent"] = lambda: "#0072FF"
    view = env.get_template(f"{theme}/{entry}")

    def draw(engine):
        page = view.make_module(dict(values, typography=partial(Typography, proxy(engine))))
        html = str(page)
        width = page.canvas_width
        inset = getattr(page, "canvas_inset", 0)
        if not isinstance(width, int) or not 0 < width <= 16384:
            raise ValueError("请把 canvas_width 设为 1 到 16384 之间的整数")
        if png:
            return engine.render(html, width, inset=inset, fit="board" in values)
        layout = engine.measure(html, width)
        height = layout.height
        return {
            "html": html,
            "width": width,
            "height": ceil(height),
            "boxes": list(_bounds(layout)),
            "diagonal": diagonal_css(width, height, inset) if "var(--diagonal" in html else "",
            "used": sources.used,
        }

    return worker.run(draw)
