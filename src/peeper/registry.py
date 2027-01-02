from .errors import ErrorCode, PeeperError
from .handlers import BasicHandler
from .handlers.hydro import HydroHandler
from .themes import THEMES, discover_themes, get_view, register_theme

HANDLERS: dict[str, type[BasicHandler]] = {"Hydro": HydroHandler}


def get_handler(config) -> BasicHandler:
    if config.handler not in HANDLERS:
        raise PeeperError(ErrorCode.UNKNOWN_HANDLER, f"未注册的 OJ 平台 {config.handler}")
    return HANDLERS[config.handler](config)


__all__ = ["HANDLERS", "THEMES", "discover_themes", "get_handler", "get_view", "register_theme"]
