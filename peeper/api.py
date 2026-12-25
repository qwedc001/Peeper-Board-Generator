"""Public entry points for the CLI and Python callers."""

from datetime import date, timedelta
from pathlib import Path

import pixie

from .config import Config
from .errors import ErrorCode, PeeperError, wrap_errors
from .models import DailyJson, UserCardInfo
from .models.verdict import ALIAS_MAP
from .registry import get_handler, get_view
from .statistics.board import build_board
from .views import RENDER_LOCK
from .views.user_card_layout import UserCardLayout


def _validate_target(target: date) -> None:
    if type(target) is not date:
        raise PeeperError(ErrorCode.INVALID_ARGUMENT, "target 应为 datetime.date")


def get_daily(config: Config, target: date, *, cache_only: bool = False) -> DailyJson:
    _validate_target(target)
    if type(cache_only) is not bool:
        raise PeeperError(ErrorCode.INVALID_ARGUMENT, "cache_only 应为布尔值")
    with wrap_errors(ErrorCode.SOURCE, "获取平台数据失败"), get_handler(config) as handler:
        return handler.get_daily(target, cache_only=cache_only)


def _logo(config: Config) -> str:
    return str(Path(config.work_dir) / "data" / "logo.png")


def render_daily(
    daily: DailyJson,
    config: Config,
    *,
    target: date,
    mode: str = "now",
    verdict: str = "Accepted",
    limit: int = 10,
    theme: str | None = None,
    separate_columns: bool = True,
) -> pixie.Image:
    """Render an in-memory snapshot without creating a platform handler."""
    _validate_target(target)
    if not isinstance(daily, DailyJson):
        raise PeeperError(ErrorCode.INVALID_ARGUMENT, "daily 应为 DailyJson")
    return _generate(
        config,
        target,
        mode,
        daily=daily,
        verdict=verdict,
        limit=limit,
        theme=theme,
        separate_columns=separate_columns,
    )


def _generate(
    config: Config,
    target: date,
    mode: str,
    *,
    daily: DailyJson | None = None,
    cache_only=False,
    verdict="Accepted",
    limit=10,
    theme=None,
    separate_columns=True,
) -> pixie.Image:
    # Validate before an OJ can refresh remote statistics.
    if type(limit) is not int:
        raise PeeperError(ErrorCode.INVALID_ARGUMENT, "排名上限应为整数")
    if mode not in ("now", "rank", "full"):
        raise PeeperError(ErrorCode.INVALID_ARGUMENT, f"未知榜单类型 {mode}")
    view = get_view(theme or config.get_config().get("theme", "misc"), "rank" if mode == "rank" else "daily")
    if not isinstance(verdict, str):
        raise PeeperError(ErrorCode.INVALID_ARGUMENT, "verdict 应为字符串")
    verdict = ALIAS_MAP.get(verdict, verdict)
    if verdict not in ALIAS_MAP.values() or (mode != "now" and verdict != "Accepted"):
        raise PeeperError(ErrorCode.INVALID_ARGUMENT, f"该榜单不支持 {verdict}")
    if daily is None:
        daily = get_daily(config, target, cache_only=cache_only)
    with wrap_errors(ErrorCode.INTERNAL, "整理榜单数据失败"):
        model = build_board(
            daily, target, mode, verdict, max(5, min(100, limit)), config.get_config()["show_unrated"]
        )
    with RENDER_LOCK, wrap_errors(ErrorCode.RENDER, "渲染榜单失败"):
        return view(config, model, _logo(config), separate_columns=separate_columns).render()


def generate_now(
    config: Config, *, verdict: str = "Accepted", theme: str | None = None, separate_columns: bool = True
) -> pixie.Image:
    return _generate(
        config, date.today(), "now", verdict=verdict, theme=theme, separate_columns=separate_columns
    )


def generate_full(
    config: Config, *, target: date | None = None, theme: str | None = None, separate_columns: bool = True
) -> pixie.Image:
    day = target if target is not None else date.today() - timedelta(days=1)
    return _generate(
        config, day, "full", cache_only=target is not None, theme=theme, separate_columns=separate_columns
    )


def generate_rank(
    config: Config, *, limit: int = 10, theme: str | None = None, separate_columns: bool = True
) -> pixie.Image:
    return _generate(
        config, date.today(), "rank", limit=limit, theme=theme, separate_columns=separate_columns
    )


def generate_user_card(
    config: Config, *, uid: str | None = None, name: str | None = None, theme: str | None = None
) -> pixie.Image:
    query = uid if uid is not None else name
    if (uid is not None and name is not None) or not isinstance(query, str) or not query.strip():
        raise PeeperError(ErrorCode.INVALID_ARGUMENT, "请指定 UID 或用户名中的一项")
    view = get_view(theme or config.get_config().get("theme", "misc"), "user")
    with wrap_errors(ErrorCode.SOURCE, "获取平台数据失败"), get_handler(config) as handler:
        info = handler.get_user(uid=uid, name=name)
    if info is None:
        info = UserCardInfo(
            config.handler,
            "用户不存在",
            missing=True,
            timeline=[f"未找到用户 {uid or name}"],
            data_source=config.get_config().get("board_name", config.handler),
        )
    with wrap_errors(ErrorCode.RENDER, "渲染名片失败"):
        with RENDER_LOCK:
            layout = view(config, info, _logo(config))
        if isinstance(layout, UserCardLayout):
            layout.load_images()
        with RENDER_LOCK:
            return layout.render()
