from pathlib import Path

from .errors import ErrorCode, PeeperError
from .handlers import BasicHandler
from .handlers.hydro import HydroHandler
from .themes import ROOT

HANDLERS: dict[str, type[BasicHandler]] = {"Hydro": HydroHandler}


def discover_themes(root: Path) -> dict[str, dict[str, str]]:
    themes = {}
    for folder in sorted(root.iterdir()):
        if not folder.is_dir() or folder.name.startswith(("_", ".")) or folder.name == "shared":
            continue
        entries = {}
        if (folder / "board.html").is_file():
            entries["daily"] = entries["rank"] = f"{folder.name}/board.html"
        if (folder / "user_card.html").is_file():
            entries["user"] = f"{folder.name}/user_card.html"
        if entries:
            themes[folder.name] = entries
    return themes


THEMES = discover_themes(ROOT)


def get_handler(config) -> BasicHandler:
    if config.handler not in HANDLERS:
        raise PeeperError(ErrorCode.UNKNOWN_HANDLER, f"未注册的 OJ 平台 {config.handler}")
    return HANDLERS[config.handler](config)


def get_view(theme: str, name: str) -> str:
    if theme not in THEMES:
        raise PeeperError(ErrorCode.UNKNOWN_THEME, f"未注册的主题 {theme}")
    if name in THEMES[theme]:
        return THEMES[theme][name]
    if name in THEMES.get("misc", {}):
        return THEMES["misc"][name]
    raise PeeperError(ErrorCode.UNKNOWN_VIEW, f"未注册的视图 {name}")
