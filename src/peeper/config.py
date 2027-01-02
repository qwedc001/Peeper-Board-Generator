import json
import os
from hashlib import sha256
from pathlib import Path

from peeper.errors import ErrorCode, PeeperError


class Configs:
    def __init__(self, configs_path: str, *, work_dir: str | Path | None = None):
        # 配置只是输入；工作目录由调用方显式指定，CLI 默认使用当前目录。
        self.work_dir = os.path.abspath(work_dir if work_dir is not None else os.getcwd())
        with open(configs_path, 'r', encoding='utf-8') as config_file:
            self.json_configs = json.loads(config_file.read())
        source = Path(configs_path).resolve()
        default = (Path(self.work_dir) / "config.json").resolve()
        self.configs = []
        for config in self.json_configs:
            self.configs.append(Config(self.work_dir, config, source=None if source == default else source))

    def get_configs(self):
        return self.configs


class Config:
    def __init__(self, work_dir: str, json_cfg: dict, *, source: Path | None = None):
        self.source = source
        self.work_dir = work_dir
        self.jsonCfg = json_cfg
        self.jsonCfg.setdefault('show_unrated', True)
        if 'url' in self.jsonCfg and not self.jsonCfg['url'].endswith('/'):
            self.jsonCfg['url'] = self.jsonCfg['url'] + '/'

    def get_config(self):
        return self.jsonCfg

    def set_config(self, key, value):
        self.jsonCfg[key] = value

    def input_path(self, name: str) -> Path | None:
        """解析用户显式指定的素材路径；相对路径以工作目录为基准。"""
        value = self.jsonCfg.get(name)
        if value is None:
            return None
        if not isinstance(value, str) or not value.strip():
            raise PeeperError(ErrorCode.INVALID_ARGUMENT, f"配置项 {name} 应为非空路径字符串")
        path = Path(value)
        return path if path.is_absolute() else Path(self.work_dir) / path

    @property
    def handler(self):
        return self.jsonCfg['handler']

    @property
    def board_dir(self) -> Path:
        root = Path(self.work_dir) / "data"
        if self.source is None:
            return root
        identity = [str(self.source), self.handler, self.jsonCfg.get("url")]
        namespace = sha256(json.dumps(identity).encode()).hexdigest()
        return root / ".boards" / namespace

    @property
    def board_id(self) -> str:
        value = self.jsonCfg["id"]
        if not isinstance(value, str) or not value.strip() or "/" in value or "\\" in value:
            raise ValueError("榜单 id 必须是非空字符串，不能包含路径分隔符")
        return value
