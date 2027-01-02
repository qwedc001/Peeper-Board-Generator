"""一个文件对应一个榜单日或一份实例状态，路径不含调用方的 URL 和标识。"""

import json
from datetime import date
from pathlib import Path

from peeper.errors import ErrorCode, wrap_errors
from peeper.models.base.daily import DailySnapshot
from peeper.utils.lock import file_mutex, resource_key
from peeper.utils.storage import atomic_json

from .base import BaseStorage, BoardKey, InstanceKey

SNAPSHOT_VERSION = 2


def _identifier(key: BoardKey | InstanceKey) -> str:
    # 存储路径属于既有文件格式，不能随模型的字段增减而变化。
    if isinstance(key, BoardKey):
        kind, parts = "board", (key.handler, key.url, key.board_id, key.namespace)
    else:
        kind, parts = "instance", (key.handler, key.instance_id)
    return resource_key(kind, json.dumps(parts, separators=(",", ":")))


def _read(path: Path, *, version: int) -> dict | None:
    try:
        with path.open(encoding="utf-8") as stream:
            record = json.load(stream)
    except FileNotFoundError:
        return None
    if type(record["version"]) is not int or record["version"] != version or not isinstance(record["value"], dict):
        raise ValueError("未知的数据文件格式")
    return record["value"]


class FileStorage(BaseStorage):
    def __init__(self, root: str | Path):
        self.root = Path(root).resolve()

    def snapshot_path(self, board: BoardKey, day: date) -> Path:
        return self.root / "boards" / _identifier(board) / (day.isoformat() + ".json")

    def state_path(self, key: InstanceKey) -> Path:
        return self.root / "instances" / (_identifier(key) + ".json")

    def read_snapshot(self, board: BoardKey, day: date) -> DailySnapshot | None:
        with wrap_errors(ErrorCode.CACHE_IO, "读取榜单快照失败"):
            value = _read(self.snapshot_path(board, day), version=SNAPSHOT_VERSION)
            if value is None:
                return None
            snapshot = DailySnapshot.from_json(value)
            if snapshot.day != day:
                raise ValueError("快照日期不匹配")
            return snapshot

    def write_snapshot(self, board: BoardKey, snapshot: DailySnapshot) -> None:
        with wrap_errors(ErrorCode.CACHE_IO, "保存榜单快照失败"):
            atomic_json(self.snapshot_path(board, snapshot.day), {
                "version": SNAPSHOT_VERSION, "value": snapshot.to_json(),
            })

    def read_state(self, key: InstanceKey) -> dict | None:
        with wrap_errors(ErrorCode.CACHE_IO, "读取实例状态失败"):
            return _read(self.state_path(key), version=1)

    def write_state(self, key: InstanceKey, state: dict) -> None:
        atomic_json(self.state_path(key), {"version": 1, "value": state})

    def lock(self, key: BoardKey | InstanceKey, *, timeout: float):
        return file_mutex(self.root / ".locks" / (_identifier(key) + ".lock"), timeout)
