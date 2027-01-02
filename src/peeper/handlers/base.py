from abc import ABC, abstractmethod
from datetime import date
from typing import Self

from peeper.config import Config
from peeper.errors import ErrorCode, PeeperError
from peeper.models import DailyJson, UserCardInfo, UserProfileData
from peeper.models.base import HandlerConfig
from peeper.storage import InstanceKey


class BasicHandler(ABC):
    config_model: type[HandlerConfig] = HandlerConfig

    def __init__(self, config: Config):
        self.config = config
        if not isinstance(config.options, self.config_model):
            raise PeeperError(ErrorCode.INVALID_ARGUMENT, f"取数需要 {self.config_model.__name__}")
        self.options = config.options

    @property
    def instance_id(self) -> str:
        return self.options.instance_id or self.options.id

    @property
    def instance_key(self) -> InstanceKey:
        return InstanceKey(handler=self.config.handler, instance_id=self.instance_id)

    def instance_lock(self):
        return self.config.storage.lock(self.instance_key, timeout=self.options.lock_timeout)

    @abstractmethod
    def get_daily(self, target: date, *, cache_only: bool = False) -> DailyJson:
        """Return a snapshot. With cache_only, never contact the platform."""

    def get_today_submissions(self) -> DailyJson:
        """非 AC 榜不需要累计排名，平台可以只读取提交。"""
        return self.get_daily(date.today())

    def get_user(self, *, uid: str | None = None, name: str | None = None) -> UserProfileData | UserCardInfo | None:
        raise PeeperError(ErrorCode.UNSUPPORTED, f"{self.config.handler} 不支持用户查询")

    def close(self):
        pass

    def __enter__(self) -> Self:
        return self

    def __exit__(self, exc_type, exc, traceback):
        self.close()
