from __future__ import annotations

import json
from pathlib import Path
from typing import TYPE_CHECKING
from urllib.parse import urlsplit

from peeper.errors import ErrorCode, PeeperError

if TYPE_CHECKING:
    from peeper.storage import BaseStorage, BoardKey


def site_parts(url: str) -> tuple[str, str]:
    """榜单与实例共用站点地址规则，返回规范化的源和不带尾斜杠的路径。"""
    parts = urlsplit(url)
    if (parts.scheme not in ("http", "https") or not parts.hostname or parts.username is not None
            or parts.query or parts.fragment or "\\" in url):
        raise PeeperError(ErrorCode.INVALID_ARGUMENT, "站点地址无效")
    host = parts.netloc.lower().removesuffix(":443" if parts.scheme == "https" else ":80")
    return f"{parts.scheme}://{host}", parts.path.rstrip("/")


class Configs:
    """一次加载的所有榜单共享存储。配置路径不参与榜单身份。"""

    def __init__(self, configs_path: str | Path, *, storage: BaseStorage | None = None,
                 asset_root: str | Path | None = None):
        from peeper.storage import MemoryStorage

        with Path(configs_path).open(encoding="utf-8") as stream:
            items = json.load(stream)
        if not isinstance(items, list) or not all(isinstance(item, dict) for item in items):
            raise PeeperError(ErrorCode.INVALID_ARGUMENT, "配置应为榜单对象数组")
        self.storage = MemoryStorage() if storage is None else storage
        self.configs = [Config(item, storage=self.storage, asset_root=asset_root) for item in items]

    def get_configs(self) -> list[Config]:
        return self.configs


class Config:
    def __init__(self, json_cfg: dict, *, storage: BaseStorage | None = None,
                 asset_root: str | Path | None = None):
        from peeper.storage import MemoryStorage

        self.jsonCfg = json_cfg.copy()
        self.jsonCfg.setdefault("show_unrated", True)
        self._configured_storage = storage
        self._storage = MemoryStorage() if storage is None else storage
        self.asset_root = Path(asset_root).resolve() if asset_root is not None else Path.cwd()
        if self.jsonCfg.get("url"):
            self.jsonCfg["url"] = self.jsonCfg["url"].rstrip("/") + "/"

    def for_request(self, storage: BaseStorage | None = None) -> Config:
        """函数调用只继承显式注入的存储，避免裸配置变成长期缓存。"""
        return Config(self.jsonCfg, storage=self._configured_storage if storage is None else storage,
                      asset_root=self.asset_root)

    def copy(self, *, storage: BaseStorage | None = None) -> Config:
        return Config(self.jsonCfg, storage=self.storage if storage is None else storage, asset_root=self.asset_root)

    @property
    def storage(self) -> BaseStorage:
        return self._storage

    @property
    def board_key(self) -> BoardKey:
        from peeper.storage import BoardKey

        url = self.jsonCfg.get("url", "")
        if url:
            origin, path = site_parts(url)
            url = f"{origin}{path}/"
        namespace = self.jsonCfg.get("namespace", "")
        if not isinstance(namespace, str):
            raise PeeperError(ErrorCode.INVALID_ARGUMENT, "namespace 应为字符串")
        return BoardKey(self.handler, url, self.board_id, namespace)

    def get_config(self):
        return self.jsonCfg

    def set_config(self, key, value):
        self.jsonCfg[key] = value

    def input_path(self, name: str) -> Path | None:
        value = self.jsonCfg.get(name)
        if value is None:
            return None
        if not isinstance(value, str) or not value.strip():
            raise PeeperError(ErrorCode.INVALID_ARGUMENT, f"配置项 {name} 应为非空路径字符串")
        return self.asset_root / value

    @property
    def handler(self):
        return self.jsonCfg["handler"]

    @property
    def board_id(self) -> str:
        value = self.jsonCfg["id"]
        if not isinstance(value, str) or not value.strip() or "/" in value or "\\" in value:
            raise ValueError("榜单 id 必须是非空字符串，不能包含路径分隔符")
        return value
