"""使用实际主题、字体和出图线程。模板只能引用当前工作区的内存快照。"""

from struct import unpack_from

from jinja2 import DictLoader
from jinja2.sandbox import SandboxedEnvironment

from peeper.errors import ErrorCode, PeeperError
from peeper.themes import entries_from_paths, get_view
from peeper.rendering import worker
from peeper.rendering.renderer import template_environment, template_page

from .layout import inspect_layout
from .samples import sample_input


class Sources(DictLoader):
    """记录本次真正加载的样式，包含 shared 和模板引用的片段。"""

    def __init__(self, files):
        super().__init__(files)
        self.used = []

    def get_source(self, environment, template):
        text, _, uptodate = super().get_source(environment, template)
        self.used.append(template)
        return text, template, uptodate


def theme_entries(files: dict[str, str]) -> dict:
    """返回实际入口和参数能力，包括模板缺失时的回退。"""
    entries = entries_from_paths(files)
    result = {}
    for theme in entries:
        views = {}
        for entry, kind in (("board.html", "daily"), ("user_card.html", "user")):
            try:
                view = get_view(theme, kind, entries=entries)
            except PeeperError as exc:
                if exc.code != ErrorCode.UNKNOWN_VIEW:
                    raise
                continue
            views[entry] = {"path": view.template, "options": view.options}
        result[theme] = views
    return result


def preview(files: dict[str, str], theme: str, data: dict, drafts: dict):
    if not isinstance(drafts, dict) or not all(k in files and isinstance(v, str) for k, v in drafts.items()):
        raise ValueError("草稿中有未知文件")
    if not isinstance(data, dict):
        raise TypeError("请填写一个 JSON 对象")
    kind = "user" if data.get("mode") == "card" else "rank" if data.get("mode") == "rank" else "daily"
    try:
        entry = get_view(theme, kind, entries=entries_from_paths(files))
    except PeeperError as exc:
        if exc.code == ErrorCode.UNKNOWN_THEME:
            raise ValueError(f"未知主题 {theme}") from exc
        raise ValueError(f"{theme} 没有 {kind} 入口") from exc
    model, context = sample_input(data)
    bound = entry.bind(model, context)
    sources = Sources(files | drafts)
    env = template_environment(sources, SandboxedEnvironment)
    view = env.get_template(bound.template)

    def draw(engine):
        page = template_page(view, bound.values, engine)
        html = str(page)
        width = page.canvas_width
        inset = getattr(page, "canvas_inset", 0)
        if not isinstance(width, int) or not 0 < width <= 16384:
            raise ValueError("请把 canvas_width 设为 1 到 16384 之间的整数")
        result = {"used": sources.used}

        def collect(layout, ratio, diagonal):
            result.update(inspect_layout(engine, html, layout, ratio, diagonal))

        png = engine.render(html, width, inset=inset, fit=kind != "user", on_layout=collect)
        # 长榜降采样时高度可能有小数，PNG 的 IHDR 给出实际像素数。
        result["width"], result["height"] = unpack_from(">II", png, 16)
        result["png"] = png
        return result

    return worker.run(draw)
