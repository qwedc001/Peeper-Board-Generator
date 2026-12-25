import logging
from functools import partial
from xml.etree.ElementTree import ParseError

from easy_pixie import template

from .errors import ErrorCode, PeeperError
from .handlers import BasicHandler
from .handlers.hydro import HydroHandler
from .views import ROOT
from .views.board_layout import BoardLayout
from .views.user_card_layout import UserCardLayout

HANDLERS: dict[str, type[BasicHandler]] = {"Hydro": HydroHandler}


def xml_theme(path):
    entries = template(path).view_names
    views = {}
    if BoardLayout.entry in entries:
        board = partial(BoardLayout, path)
        views.update(daily=board, rank=board)
    if UserCardLayout.entry in entries:
        views["user"] = partial(UserCardLayout, path)
    return views


def discover_themes(root):
    """从本地主题目录注册同名 XML，组件目录不作为主题。"""
    themes = {}
    for path in sorted(root.glob("*/*.xml")):
        if path.parent.name != path.stem or path.stem == "components":
            continue
        try:
            views = xml_theme(path)
        except (OSError, ParseError, ValueError, KeyError, TypeError) as exc:
            logging.getLogger(__name__).warning("无法读取主题 %s (%s)", path, exc)
            continue
        if views:
            themes[path.stem] = views
    return themes


THEMES = discover_themes(ROOT)


def get_handler(config) -> BasicHandler:
    if config.handler not in HANDLERS:
        raise PeeperError(ErrorCode.UNKNOWN_HANDLER, f"未注册的 OJ 平台 {config.handler}")
    return HANDLERS[config.handler](config)


def get_view(theme: str, name: str):
    if theme not in THEMES:
        raise PeeperError(ErrorCode.UNKNOWN_THEME, f"未注册的主题 {theme}")
    if name in THEMES[theme]:
        return THEMES[theme][name]
    if name in THEMES.get("misc", {}):
        return THEMES["misc"][name]
    raise PeeperError(ErrorCode.UNKNOWN_VIEW, f"未注册的视图 {name}")
