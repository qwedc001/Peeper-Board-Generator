"""跨后端的身份与原子读写契约。组合操作由调用方按榜单、实例顺序加锁。"""

from abc import ABC, abstractmethod
from contextlib import AbstractContextManager
from datetime import date

from peeper.models.base.daily import DailySnapshot
from peeper.models.base.model import Model


class BoardKey(Model, frozen=True):
    handler: str
    url: str
    board_id: str
    namespace: str = ""


class InstanceKey(Model, frozen=True):
    handler: str
    instance_id: str


class BaseStorage(ABC):
    """读取返回独立副本，缺失返回 None。状态只允许 JSON 数据。"""

    @abstractmethod
    def read_snapshot(self, board: BoardKey, day: date) -> DailySnapshot | None: ...

    @abstractmethod
    def write_snapshot(self, board: BoardKey, snapshot: DailySnapshot) -> None: ...

    @abstractmethod
    def read_state(self, key: InstanceKey) -> dict | None: ...

    @abstractmethod
    def write_state(self, key: InstanceKey, state: dict) -> None: ...

    @abstractmethod
    def lock(self, key: BoardKey | InstanceKey, *, timeout: float) -> AbstractContextManager[None]: ...
