"""单进程内共享，同一个实例的各线程共用锁。"""

import os
from contextlib import contextmanager
from copy import deepcopy
from datetime import date
from threading import Lock

from peeper.errors import ErrorCode, PeeperError, wrap_errors
from peeper.models.base.daily import DailySnapshot, validate_snapshot_ranking
from peeper.utils.lock import timeout_seconds

from .base import BaseStorage, BoardKey, InstanceKey


class MemoryStorage(BaseStorage):
    def __init__(self):
        self._pid = os.getpid()
        self._guard = Lock()
        self._locks = {}
        self._snapshots = {}
        self._states = {}

    def _check_process(self):
        if self._pid != os.getpid():
            raise PeeperError(ErrorCode.LOCK_IO, "fork 后请在子进程重新创建 MemoryStorage")

    def read_snapshot(self, board: BoardKey, day: date) -> DailySnapshot | None:
        self._check_process()
        with self._guard:
            snapshot = self._snapshots.get((board, day))
        return deepcopy(snapshot)

    def write_snapshot(self, board: BoardKey, snapshot: DailySnapshot) -> None:
        self._check_process()
        with wrap_errors(ErrorCode.CACHE_IO, "保存榜单快照失败"):
            value = deepcopy(snapshot)
            for row in value.rankings:
                validate_snapshot_ranking(row.accepted, row.rank, row.unrated)
        with self._guard:
            self._snapshots[board, snapshot.day] = value

    def read_state(self, key: InstanceKey) -> dict | None:
        self._check_process()
        with self._guard:
            state = self._states.get(key)
        return deepcopy(state)

    def write_state(self, key: InstanceKey, state: dict) -> None:
        self._check_process()
        value = deepcopy(state)
        with self._guard:
            self._states[key] = value

    @contextmanager
    def lock(self, key: BoardKey | InstanceKey, *, timeout: float):
        self._check_process()
        with self._guard:
            mutex = self._locks.setdefault(key, Lock())
        if not mutex.acquire(timeout=timeout_seconds(timeout)):
            raise PeeperError(ErrorCode.LOCK_TIMEOUT, "等待内存锁超时")
        try:
            yield
        finally:
            mutex.release()
