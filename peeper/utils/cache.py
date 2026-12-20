import json
import os
import re
from datetime import datetime, timedelta
from pathlib import Path

from peeper.config import Config
from peeper.errors import ErrorCode, PeeperError, wrap_errors
from peeper.models import DailyJson

from .date import get_date_string
from .storage import atomic_json


def get_daily_json_path(config: Config, is_yesterday: bool, date_string: str | None = None) -> str:
    date_string = date_string or get_date_string(is_yesterday)
    json_file = f"{config.board_id}-{date_string}.json"
    return str(config.board_dir / json_file)


def get_cache_modified_time(file_path: str) -> datetime | None:
    """读取缓存文件的修改时间，文件不存在时返回 None"""
    if not os.path.exists(file_path):
        return None
    return datetime.fromtimestamp(os.stat(file_path).st_mtime)


def get_cache_fresh_time(file_path: str, tolerance_hours: float = 4) -> datetime | None:
    """检查榜单缓存文件的修改时间，是否落在「该文件所记录日期结束（次日 0 点）」前后
    tolerance_hours 之内。

    缓存文件中的 ranking 是抓取那一刻的实时快照，只有恰好在所记录日期结束前后写入的
    文件，其 ranking 才足够贴近「该日结束」的榜单，可用于绘制该日榜单。
    日期取自文件名（{id}-YYYY-MM-DD.json）：只看 mtime 的话，一份历史缓存若在别的日子
    0 点附近被重写，就会被误判为新鲜。
    新鲜则返回文件的修改时间，否则返回 None。
    """
    return fresh_time(file_path, get_cache_modified_time(file_path), tolerance_hours)


def fresh_time(file_path: str, modified: datetime | None, tolerance_hours: float = 4) -> datetime | None:
    date_match = re.search(r"(\d{4}-\d{2}-\d{2})\.json$", file_path)
    if modified is None or date_match is None:
        return None
    midnight = datetime.strptime(date_match.group(1), "%Y-%m-%d") + timedelta(days=1)
    return modified if abs(modified - midnight) <= timedelta(hours=tolerance_hours) else None


def load_json(config: Config, is_yesterday: bool, date_string: str | None = None) -> DailyJson:
    return load_snapshot(config, is_yesterday, date_string)[0]


def load_snapshot(config: Config, is_yesterday: bool, date_string: str | None = None) -> tuple[DailyJson, float]:
    """Read bytes and mtime from one open file, even if its name is replaced."""
    path = get_daily_json_path(config, is_yesterday, date_string)
    with wrap_errors(ErrorCode.CACHE_IO, "读取榜单缓存失败"):
        try:
            with open(path, encoding="utf-8") as f:
                return DailyJson.from_json(json.load(f)), os.fstat(f.fileno()).st_mtime
        except FileNotFoundError as exc:
            raise PeeperError(ErrorCode.CACHE_MISS, f"缺少榜单缓存 {os.path.basename(path)}") from exc


def save_json(config: Config, data: DailyJson, is_yesterday: bool = False):
    atomic_json(
        Path(get_daily_json_path(config, is_yesterday)),
        {"submissions": data.submissions, "rankings": data.rankings},
    )
