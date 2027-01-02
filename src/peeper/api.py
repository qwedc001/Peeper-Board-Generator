"""Public entry points for the CLI and Python callers."""

from datetime import date, timedelta

from .config import Config
from .errors import ErrorCode, PeeperError, wrap_errors
from .models import DailyJson, UserCardInfo, UserProfileData
from .models.base.verdict import ALIAS_MAP
from .models.view import BoardViewDataModel, UserCardViewDataModel
from .storage import BaseStorage
from .registry import get_handler, get_view
from .rendering.renderer import RenderedImage, render, validate_config


def _validate_target(target: date) -> None:
    if type(target) is not date:
        raise PeeperError(ErrorCode.INVALID_ARGUMENT, "target 应为 datetime.date")


def _theme(config: Config, override: str | None) -> str:
    theme = config.get_config().get("theme", "misc") if override is None else override
    if not isinstance(theme, str) or not theme.strip():
        raise PeeperError(ErrorCode.INVALID_ARGUMENT, "theme 应为非空字符串")
    return theme


def get_daily(config: Config, target: date, *, cache_only: bool = False, storage: BaseStorage | None = None) -> DailyJson:
    if storage is not None:
        config = config.copy(storage=storage)
    _validate_target(target)
    if type(cache_only) is not bool:
        raise PeeperError(ErrorCode.INVALID_ARGUMENT, "cache_only 应为布尔值")
    with wrap_errors(ErrorCode.SOURCE, "获取平台数据失败"), get_handler(config.for_request()) as handler:
        return handler.get_daily(target, cache_only=cache_only)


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
) -> RenderedImage:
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
) -> RenderedImage:
    # Validate before an OJ can refresh remote statistics.
    name = config.get_config().get("board_name")
    if not isinstance(name, str) or not name.strip():
        raise PeeperError(ErrorCode.INVALID_ARGUMENT, "board_name 应为非空字符串")
    if type(config.get_config()["show_unrated"]) is not bool:
        raise PeeperError(ErrorCode.INVALID_ARGUMENT, "show_unrated 应为布尔值")
    if type(limit) is not int:
        raise PeeperError(ErrorCode.INVALID_ARGUMENT, "排名上限应为整数")
    if type(separate_columns) is not bool:
        raise PeeperError(ErrorCode.INVALID_ARGUMENT, "separate_columns 应为布尔值")
    if mode not in ("now", "rank", "full"):
        raise PeeperError(ErrorCode.INVALID_ARGUMENT, f"未知榜单类型 {mode}")
    view = get_view(_theme(config, theme), "rank" if mode == "rank" else "daily")
    if not isinstance(verdict, str):
        raise PeeperError(ErrorCode.INVALID_ARGUMENT, "verdict 应为字符串")
    verdict = ALIAS_MAP.get(verdict, verdict)
    if verdict not in ALIAS_MAP.values() or (mode != "now" and verdict != "Accepted"):
        raise PeeperError(ErrorCode.INVALID_ARGUMENT, f"该榜单不支持 {verdict}")
    validate_config(config)
    if daily is None:
        if verdict == "Accepted":
            daily = get_daily(config, target, cache_only=cache_only)
        else:
            with wrap_errors(ErrorCode.SOURCE, "获取当日提交失败"), get_handler(config.for_request()) as handler:
                daily = handler.get_today_submissions()
    model = BoardViewDataModel(
        daily,
        target,
        mode,
        verdict,
        max(5, min(100, limit)),
        show_unrated=config.get_config()["show_unrated"],
        separate_columns=separate_columns,
    )
    with wrap_errors(ErrorCode.RENDER, "渲染榜单失败"):
        return render(view, config, model)


def generate_now(
    config: Config, *, verdict: str = "Accepted", theme: str | None = None, separate_columns: bool = True,
    storage: BaseStorage | None = None,
) -> RenderedImage:
    if storage is not None:
        config = config.copy(storage=storage)
    return _generate(
        config, date.today(), "now", verdict=verdict, theme=theme, separate_columns=separate_columns
    )


def generate_full(
    config: Config, *, target: date | None = None, theme: str | None = None, separate_columns: bool = True,
    storage: BaseStorage | None = None,
) -> RenderedImage:
    if storage is not None:
        config = config.copy(storage=storage)
    day = target if target is not None else date.today() - timedelta(days=1)
    return _generate(
        config, day, "full", cache_only=target is not None, theme=theme, separate_columns=separate_columns
    )


def generate_rank(
    config: Config, *, limit: int = 10, theme: str | None = None, separate_columns: bool = True,
    storage: BaseStorage | None = None,
) -> RenderedImage:
    if storage is not None:
        config = config.copy(storage=storage)
    return _generate(
        config, date.today(), "rank", limit=limit, theme=theme, separate_columns=separate_columns
    )


def generate_user_card(
    config: Config, *, uid: str | None = None, name: str | None = None, theme: str | None = None,
    storage: BaseStorage | None = None,
) -> RenderedImage:
    if storage is not None:
        config = config.copy(storage=storage)
    query = uid if uid is not None else name
    if (uid is not None and name is not None) or not isinstance(query, str) or not query.strip():
        raise PeeperError(ErrorCode.INVALID_ARGUMENT, "请指定 UID 或用户名中的一项")
    view = get_view(_theme(config, theme), "user")
    validate_config(config)
    with wrap_errors(ErrorCode.SOURCE, "获取平台数据失败"), get_handler(config.for_request()) as handler:
        info = handler.get_user(uid=uid, name=name)
    if info is None:
        info = UserCardInfo(
            config.handler,
            "用户不存在",
            missing=True,
            timeline=[f"未找到用户 {uid or name}"],
            data_source=config.get_config().get("board_name", config.handler),
        )
    return _render_card(view, config, info)


def render_user_card(
    profile: UserProfileData | UserCardInfo, config: Config, *, theme: str | None = None
) -> RenderedImage:
    """直接用内存中的用户资料出图，头像和站点标志仍按需获取。"""
    if not isinstance(profile, (UserProfileData, UserCardInfo)):
        raise PeeperError(ErrorCode.INVALID_ARGUMENT, "用户资料类型无效")
    view = get_view(_theme(config, theme), "user")
    return _render_card(view, config, profile)


def _render_card(view: str, config: Config, profile: UserProfileData | UserCardInfo) -> RenderedImage:
    model = UserCardViewDataModel(profile) if isinstance(profile, UserProfileData) else profile
    validate_config(config)
    with wrap_errors(ErrorCode.RENDER, "渲染名片失败"):
        return render(view, config, model)
