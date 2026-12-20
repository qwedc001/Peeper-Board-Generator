from .errors import ErrorCode, PeeperError
from .handlers import BasicHandler
from .handlers.hydro import HydroHandler
from .views.misc.board import MiscBoardView
from .views.misc.user_card import UserCardGenerator

HANDLERS: dict[str, type[BasicHandler]] = {"Hydro": HydroHandler}
THEMES = {"misc": {"daily": MiscBoardView, "rank": MiscBoardView, "user": UserCardGenerator}}


def get_handler(config) -> BasicHandler:
    if config.handler not in HANDLERS:
        raise PeeperError(ErrorCode.UNKNOWN_HANDLER, f"未注册的 OJ 平台 {config.handler}")
    return HANDLERS[config.handler](config)


def get_view(theme: str, name: str):
    if theme not in THEMES:
        raise PeeperError(ErrorCode.UNKNOWN_THEME, f"未注册的主题 {theme}")
    if name in THEMES[theme]:
        return THEMES[theme][name]
    if name in THEMES["misc"]:
        return THEMES["misc"][name]
    raise PeeperError(ErrorCode.UNKNOWN_VIEW, f"未注册的视图 {name}")
