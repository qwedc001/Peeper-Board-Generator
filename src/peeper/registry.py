from .errors import ErrorCode, PeeperError
from .handlers import BasicHandler
from .handlers.hydro import HydroHandler
from .themes import THEMES, discover_themes, get_view, register_theme

HANDLERS: dict[str, type[BasicHandler]] = {"Hydro": HydroHandler}


def handler_class(name: str) -> type[BasicHandler]:
    if not isinstance(name, str) or not name.strip():
        raise PeeperError(ErrorCode.INVALID_ARGUMENT, "取数需要指定 handler")
    if name not in HANDLERS:
        raise PeeperError(ErrorCode.UNKNOWN_HANDLER, f"未注册的 OJ 平台 {name}")
    return HANDLERS[name]


def get_handler(config) -> BasicHandler:
    return handler_class(config.handler)(config)


__all__ = ["HANDLERS", "THEMES", "discover_themes", "get_handler", "get_view", "register_theme"]
