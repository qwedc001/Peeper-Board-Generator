"""使用实际主题、字体和出图线程。模板只能引用当前工作区的内存快照。"""

from datetime import time
from struct import unpack_from

from jinja2 import DictLoader
from jinja2.sandbox import SandboxedEnvironment

from peeper.rendering import worker
from peeper.rendering.renderer import template_environment, template_page

from .layout import inspect_layout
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


def theme_entries(files: dict[str, str]) -> dict[str, dict[str, str]]:
    """按当前文件快照发现入口，让文件选择器和出图使用同一套 Misc 回退。"""
    entries = {}
    for path in files:
        folder, _, name = path.partition("/")
        if folder != "shared" and name in ("board.html", "user_card.html"):
            entries.setdefault(folder, {})[name] = path
    defaults = entries.get("misc", {})
    return {name: defaults | paths for name, paths in entries.items()}


def preview(files: dict[str, str], theme: str, data: dict, drafts: dict):
    if not isinstance(drafts, dict) or not all(k in files and isinstance(v, str) for k, v in drafts.items()):
        raise ValueError("草稿中有未知文件")
    if not isinstance(data, dict):
        raise TypeError("请填写一个 JSON 对象")
    entry = "user_card.html" if data.get("mode") == "card" else "board.html"
    entries = theme_entries(files)
    if theme not in entries:
        raise ValueError(f"未知主题 {theme}")
    if entry not in entries[theme]:
        raise ValueError(f"{theme} 没有 {entry} 入口")
    path = entries[theme][entry]
    values = context(data, misc=path.startswith("misc/"))
    if path.startswith("horizon/") and "sky_time" in data:
        values["sky_time"] = time.fromisoformat(data["sky_time"])
    sources = Sources(files | drafts)
    env = template_environment(sources, SandboxedEnvironment)
    env.globals["pick_accent"] = lambda: "#0072FF"
    view = env.get_template(path)

    def draw(engine):
        page = template_page(view, values, engine)
        html = str(page)
        width = page.canvas_width
        inset = getattr(page, "canvas_inset", 0)
        if not isinstance(width, int) or not 0 < width <= 16384:
            raise ValueError("请把 canvas_width 设为 1 到 16384 之间的整数")
        result = {"used": sources.used}

        def collect(layout, ratio, diagonal):
            result.update(inspect_layout(engine, html, layout, ratio, diagonal))

        png = engine.render(html, width, inset=inset, fit="board" in values, on_layout=collect)
        # 长榜降采样时高度可能有小数，PNG 的 IHDR 给出实际像素数。
        result["width"], result["height"] = unpack_from(">II", png, 16)
        result["png"] = png
        return result

    return worker.run(draw)
