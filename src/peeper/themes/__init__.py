"""入口由模板文件声明。Python 绑定只能由应用显式注册。"""

from collections.abc import Iterable
from pathlib import Path

from peeper.errors import ErrorCode, PeeperError

from .base import BaseTheme, RenderContext, ResolvedView, TemplateView, ViewModel
from .horizon import HorizonTheme
from .misc import MiscTheme

ROOT = Path(__file__).resolve().parent
_DEFAULT = BaseTheme()
_BINDINGS = {"misc": MiscTheme(), "horizon": HorizonTheme()}
_ENTRIES = {"board.html": ("daily", "rank"), "user_card.html": ("user",)}


def register_theme(name: str, theme: BaseTheme) -> None:
    """在启动时为模板目录绑定 Python 实现，不从目录动态加载任何代码。"""
    if name in _BINDINGS:
        raise ValueError(f"主题 {name} 已注册")
    if not isinstance(theme, BaseTheme):
        raise TypeError("主题应为 BaseTheme 实例")
    _BINDINGS[name] = theme


def entries_from_paths(paths: Iterable[str]) -> dict[str, dict[str, str]]:
    themes = {}
    for path in sorted(paths):
        folder, _, name = path.partition("/")
        if not folder or folder.startswith(("_", ".")) or folder == "shared":
            continue
        for kind in _ENTRIES.get(name, ()):
            themes.setdefault(folder, {})[kind] = path
    return themes


def discover_themes(root: Path) -> dict[str, dict[str, str]]:
    return entries_from_paths(path.relative_to(root).as_posix() for path in root.glob("*/*.html") if path.is_file())


THEMES = discover_themes(ROOT)


def resolve_template(template: str) -> ResolvedView:
    name = template.partition("/")[0]
    return ResolvedView(name=name, template=template, theme=_BINDINGS.get(name, _DEFAULT))


def get_view(theme: str, name: str, *, entries=None) -> ResolvedView:
    available = THEMES if entries is None else entries
    if theme not in available:
        raise PeeperError(ErrorCode.UNKNOWN_THEME, f"未注册的主题 {theme}")
    path = available[theme].get(name) or available.get("misc", {}).get(name)
    if not path:
        raise PeeperError(ErrorCode.UNKNOWN_VIEW, f"未注册的视图 {name}")
    return resolve_template(path)


__all__ = [
    "BaseTheme", "RenderContext", "ResolvedView", "TemplateView", "ViewModel",
    "discover_themes", "entries_from_paths", "get_view", "register_theme",
]
