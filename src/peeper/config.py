from __future__ import annotations

import json
from pathlib import Path
from typing import TYPE_CHECKING, TypeVar
from urllib.parse import urlsplit

from pydantic import ValidationError

from peeper.errors import ErrorCode, PeeperError
from peeper.models.base.config import HandlerConfig, Options, RenderConfig

if TYPE_CHECKING:
    from peeper.storage import BaseStorage, BoardKey


def site_parts(url: str) -> tuple[str, str]:
    """榜单与实例共用站点地址规则，返回规范化的源和不带尾斜杠的路径。"""
    parts = urlsplit(url)
    if (
        parts.scheme not in ("http", "https")
        or not parts.hostname
        or parts.port == 0
        or parts.username is not None
        or parts.query
        or parts.fragment
        or "\\" in url
    ):
        raise ValueError("站点地址无效")
    host = parts.netloc.lower().removesuffix(":443" if parts.scheme == "https" else ":80")
    return f"{parts.scheme}://{host}", parts.path.rstrip("/")


T = TypeVar("T", bound=Options)


def _parse(model: type[T], data: dict) -> T:
    try:
        return model.model_validate(data)
    except ValidationError as exc:
        error = exc.errors(include_input=False)[0]
        field = ".".join(map(str, error["loc"])) or model.__name__
        raise PeeperError(ErrorCode.INVALID_ARGUMENT, f"配置项 {field} 无效：{error['msg']}") from exc


class Configs:
    """一次加载的所有榜单共享存储。配置路径不参与榜单身份。"""

    def __init__(
        self, configs_path: str | Path, *, storage: BaseStorage | None = None, asset_root: str | Path | None = None
    ):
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
    """绑定校验后的配置与运行资源，离线渲染无需平台或存储。"""

    def __init__(
        self,
        source: dict | HandlerConfig | RenderConfig,
        *,
        render: RenderConfig | None = None,
        session=None,
        storage: BaseStorage | None = None,
        asset_root: str | Path | None = None,
    ):
        from peeper.storage import MemoryStorage

        if render is not None and not (isinstance(source, HandlerConfig) and isinstance(render, RenderConfig)):
            raise PeeperError(ErrorCode.INVALID_ARGUMENT, "render 需要与平台配置配合使用，类型为 RenderConfig")
        self.options: HandlerConfig | None = None
        if isinstance(source, HandlerConfig):
            self.options = source
            self.render = render or RenderConfig()
        elif isinstance(source, RenderConfig):
            self.render = source
        elif isinstance(source, dict) and "handler" in source:
            from peeper.registry import handler_class

            model = handler_class(source["handler"]).config_model
            self.options = _parse(model, {k: v for k, v in source.items() if k not in RenderConfig.model_fields})
            self.render = _parse(RenderConfig, {k: v for k, v in source.items() if k in RenderConfig.model_fields})
        else:
            self.render = _parse(RenderConfig, source)
        self.session = session
        self.asset_root = Path(asset_root).resolve() if asset_root is not None else Path.cwd()
        self._shared = storage is not None
        self.storage = MemoryStorage() if self.options and storage is None else storage

    def for_request(self, storage: BaseStorage | None = None) -> Config:
        """裸函数调用只继承显式注入的存储。"""
        if self.options is None:
            raise PeeperError(ErrorCode.INVALID_ARGUMENT, "取数需要指定 handler")
        if storage is self.storage or (storage is None and self._shared):
            return self
        return self.copy(storage=storage)

    def copy(self, *, storage: BaseStorage | None) -> Config:
        return Config(
            self.options or self.render,
            render=self.render if self.options else None,
            session=self.session,
            storage=storage,
            asset_root=self.asset_root,
        )

    @property
    def board_key(self) -> BoardKey:
        from peeper.storage import BoardKey

        url = getattr(self.options, "url", "")
        if url:
            origin, path = site_parts(url)
            url = f"{origin}{path}/"
        return BoardKey(handler=self.handler, url=url, board_id=self.board_id, namespace=self.options.namespace)

    def input_path(self, name: str) -> Path | None:
        value = getattr(self.render, name)
        return self.asset_root / value if value is not None else None

    @property
    def handler(self) -> str:
        if self.options is None:
            raise PeeperError(ErrorCode.INVALID_ARGUMENT, "取数需要指定 handler")
        return self.options.handler

    @property
    def board_id(self) -> str:
        if self.options is None:
            raise PeeperError(ErrorCode.INVALID_ARGUMENT, "榜单需要指定 id 和 handler")
        return self.options.id
