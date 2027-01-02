"""持有存储的同步客户端。任务调度仍交给 aio 或 submit。"""

from datetime import date

from . import api
from .config import Config
from .models import DailyJson, UserCardInfo, UserProfileData
from .rendering.renderer import RenderedImage
from .storage import BaseStorage, MemoryStorage


class Peeper:
    """每个客户端默认拥有独立内存。显式传 storage 可以跨客户端共享。"""

    def __init__(self, config: Config | dict, *, storage: BaseStorage | None = None):
        self.storage = MemoryStorage() if storage is None else storage
        self.config = (config.copy(storage=self.storage) if isinstance(config, Config)
                       else Config(config, storage=self.storage))

    def get_daily(self, target: date, *, cache_only: bool = False) -> DailyJson:
        return api.get_daily(self.config, target, cache_only=cache_only)

    def generate_now(self, *, verdict="Accepted", theme=None, separate_columns=True) -> RenderedImage:
        return api.generate_now(self.config, verdict=verdict, theme=theme, separate_columns=separate_columns)

    def generate_full(self, *, target=None, theme=None, separate_columns=True) -> RenderedImage:
        return api.generate_full(self.config, target=target, theme=theme, separate_columns=separate_columns)

    def generate_rank(self, *, limit=10, theme=None, separate_columns=True) -> RenderedImage:
        return api.generate_rank(self.config, limit=limit, theme=theme, separate_columns=separate_columns)

    def generate_user_card(self, *, uid=None, name=None, theme=None) -> RenderedImage:
        return api.generate_user_card(self.config, uid=uid, name=name, theme=theme)

    def render_daily(self, daily: DailyJson, *, target: date, mode="now", verdict="Accepted",
                     limit=10, theme=None, separate_columns=True) -> RenderedImage:
        return api.render_daily(daily, self.config, target=target, mode=mode, verdict=verdict,
                                limit=limit, theme=theme, separate_columns=separate_columns)

    def render_user_card(self, profile: UserProfileData | UserCardInfo, *, theme=None) -> RenderedImage:
        return api.render_user_card(profile, self.config, theme=theme)
