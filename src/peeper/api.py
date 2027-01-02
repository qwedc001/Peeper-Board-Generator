"""Public entry points for the CLI and Python callers."""

from datetime import date, timedelta

from .config import Config
from .errors import ErrorCode, PeeperError, wrap_errors
from .models import DailyJson, UserCardInfo, UserProfileData
from .models.base import HandlerConfig, RenderConfig
from .models.base.verdict import ALIAS_MAP
from .models.view import BoardViewDataModel, UserCardViewDataModel
from .registry import get_handler, get_view
from .rendering.renderer import RenderedImage, render, validate_config
from .storage import BaseStorage


def _validate_target(target: date) -> None:
    if type(target) is not date:
        raise PeeperError(ErrorCode.INVALID_ARGUMENT, "target 应为 datetime.date")


def _theme(config: Config, override: str | None) -> str:
    theme = config.render.theme if override is None else override
    if not isinstance(theme, str) or not theme.strip():
        raise PeeperError(ErrorCode.INVALID_ARGUMENT, "theme 应为非空字符串")
    return theme


def get_daily(config: Config | HandlerConfig, target: date, *, cache_only: bool = False, storage: BaseStorage | None = None) -> DailyJson:
    _validate_target(target)
    if isinstance(config, HandlerConfig):
        config = Config(config)
    if type(cache_only) is not bool:
        raise PeeperError(ErrorCode.INVALID_ARGUMENT, "cache_only 应为布尔值")
    with wrap_errors(ErrorCode.SOURCE, "获取平台数据失败"), get_handler(config.for_request(storage)) as handler:
        return handler.get_daily(target, cache_only=cache_only)


def render_daily(
    daily: DailyJson,
    config: Config | RenderConfig,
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
    if isinstance(config, RenderConfig):
        config = Config(config)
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
    storage: BaseStorage | None = None,
    cache_only=False,
    verdict="Accepted",
    limit=10,
    theme=None,
    separate_columns=True,
) -> RenderedImage:
    # Validate before an OJ can refresh remote statistics.
    if not config.render.board_name:
        raise PeeperError(ErrorCode.INVALID_ARGUMENT, "board_name 应为非空字符串")
    if type(limit) is not int or limit <= 0:
        raise PeeperError(ErrorCode.INVALID_ARGUMENT, "排名上限应为正整数")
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
            daily = get_daily(config, target, cache_only=cache_only, storage=storage)
        else:
            with wrap_errors(ErrorCode.SOURCE, "获取当日提交失败"), get_handler(config.for_request(storage)) as handler:
                daily = handler.get_today_submissions()
    model = BoardViewDataModel(
        data=daily,
        target=target,
        mode=mode,
        verdict=verdict,
        limit=max(5, min(100, limit)),
        show_unrated=config.render.show_unrated,
        separate_columns=separate_columns,
    )
    with wrap_errors(ErrorCode.RENDER, "渲染榜单失败"):
        return render(view, config, model)


def generate_now(
    config: Config, *, verdict: str = "Accepted", theme: str | None = None, separate_columns: bool = True,
    storage: BaseStorage | None = None,
) -> RenderedImage:
    return _generate(
        config, date.today(), "now", storage=storage,
        verdict=verdict, theme=theme, separate_columns=separate_columns
    )


def generate_full(
    config: Config, *, target: date | None = None, theme: str | None = None, separate_columns: bool = True,
    storage: BaseStorage | None = None,
) -> RenderedImage:
    day = target if target is not None else date.today() - timedelta(days=1)
    return _generate(
        config, day, "full", storage=storage,
        cache_only=target is not None, theme=theme, separate_columns=separate_columns
    )


def generate_rank(
    config: Config, *, limit: int = 10, theme: str | None = None, separate_columns: bool = True,
    storage: BaseStorage | None = None,
) -> RenderedImage:
    return _generate(
        config, date.today(), "rank", storage=storage,
        limit=limit, theme=theme, separate_columns=separate_columns
    )


def generate_user_card(
    config: Config, *, uid: str | None = None, name: str | None = None, theme: str | None = None,
    storage: BaseStorage | None = None,
) -> RenderedImage:
    query = uid if uid is not None else name
    if (uid is not None and name is not None) or not isinstance(query, str) or not query.strip():
        raise PeeperError(ErrorCode.INVALID_ARGUMENT, "请指定 UID 或用户名中的一项")
    view = get_view(_theme(config, theme), "user")
    validate_config(config)
    with wrap_errors(ErrorCode.SOURCE, "获取平台数据失败"), get_handler(config.for_request(storage)) as handler:
        info = handler.get_user(uid=uid, name=name)
    if info is None:
        info = UserCardInfo(
            platform_name=config.handler,
            handle="用户不存在",
            missing=True,
            timeline=[f"未找到用户 {uid or name}"],
            data_source=config.render.board_name or config.handler,
        )
    return _render_card(view, config, info)


def render_user_card(
    profile: UserProfileData | UserCardInfo, config: Config | RenderConfig, *, theme: str | None = None
) -> RenderedImage:
    """直接用内存中的用户资料出图，头像和站点标志仍按需获取。"""
    if isinstance(config, RenderConfig):
        config = Config(config)
    if not isinstance(profile, (UserProfileData, UserCardInfo)):
        raise PeeperError(ErrorCode.INVALID_ARGUMENT, "用户资料类型无效")
    view = get_view(_theme(config, theme), "user")
    return _render_card(view, config, profile)


def _render_card(view: str, config: Config, profile: UserProfileData | UserCardInfo) -> RenderedImage:
    model = UserCardViewDataModel(data=profile) if isinstance(profile, UserProfileData) else profile
    validate_config(config)
    with wrap_errors(ErrorCode.RENDER, "渲染名片失败"):
        return render(view, config, model)
