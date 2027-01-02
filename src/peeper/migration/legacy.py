"""只读导入 2.0.0 的 data/。文件修改时间不能证明排名采集时间。"""

import json
import re
from collections.abc import Iterator
from contextlib import nullcontext
from datetime import date, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from peeper.config import Configs
from peeper.handlers.hydro.handler import HydroHandler, validate_hydro_snapshot
from peeper.handlers.hydro.refresh import SCRIPTS, _validate_state, site_url
from peeper.models.base.daily import (
    DailyJson,
    DailySnapshot,
    SubmissionCoverage,
    local_day_bounds,
)
from peeper.storage import FileStorage
from peeper.utils.lock import resource_key

from . import MIGRATION_ERRORS, MigrationResult

_DATE_FILE = re.compile(r"(.+)-(\d{4}-\d{2}-\d{2})\.json")


def _read(path: Path) -> dict:
    if path.is_symlink() or not path.is_file():
        raise ValueError("只支持普通文件")
    data = json.loads(path.read_bytes())
    if not isinstance(data, dict):
        raise ValueError("旧文件应为 JSON 对象")
    return data


def _snapshot(path: Path, day: date, zone: ZoneInfo | None) -> DailySnapshot:
    data = DailyJson.from_json(_read(path))
    # 旧版今日榜可能已叠加增量。没有原始采集时刻，不能再当成 Hydro 基线。
    if zone is None:
        start, end = local_day_bounds(day)
    else:
        start = datetime.combine(day, time.min, zone)
        end = datetime.combine(day + timedelta(days=1), time.min, zone)
    snapshot = DailySnapshot(
        day=day,
        submissions=data.submissions,
        rankings=data.rankings,
        captured_at=None,
        coverage=SubmissionCoverage.PARTIAL,
        day_start=start,
        day_end=end,
    )
    snapshot.to_json()  # 旧模型允许缺省字段，预检查时也要验证转换后的 v2 格式。
    return validate_hydro_snapshot(snapshot)


def _refresh_state(data_dir: Path, handler: HydroHandler) -> dict:
    """沿用旧版的实例键和优先级。进行中的任务没有来源地址，不能猜测所属域。"""
    key = resource_key("Hydro", handler.instance_id)
    path = data_dir / ".refresh" / f"{key}.json"
    older = data_dir / "reload_cache.json"
    state = {}
    if path.exists():
        state = _read(path)
    elif handler.instance_id == site_url(handler.url) and older.exists():
        for url, scripts in _read(older).items():
            if site_url(url) != handler.instance_id:
                continue
            if not isinstance(scripts, dict):
                raise ValueError("刷新时间记录格式错误")
            for name in SCRIPTS:
                if name in scripts and (name not in state or scripts[name] > state[name]["completed_at"]):
                    state[name] = {"status": "completed", "completed_at": scripts[name]}
    _validate_state(state)
    return state


def _import_state(store, handler, data_dir, dry_run):
    state = _refresh_state(data_dir, handler)
    if not state:
        return
    key = handler.instance_key
    with nullcontext() if dry_run else store.lock(key, timeout=0):
        existing = store.read_state(key)
        if existing is not None and existing != state:
            raise ValueError("目标已有不同的刷新记录，请核对后再导入")
        if existing is None and not dry_run:
            store.write_state(key, state)
    status = "已检查刷新记录" if dry_run else "已保留刷新记录"
    yield MigrationResult(message=f"{status} {store.state_path(key)}")
    for script, entry in state.items():
        if entry.get("status") in ("running", "unknown"):
            yield MigrationResult(
                level="warning", message=f"{script} 状态为 {entry['status']}，在线取榜前请核对原站任务和来源地址"
            )


def import_data(
    source: Path, root: Path, config: Path, zone: ZoneInfo | None, dry_run: bool
) -> Iterator[MigrationResult]:
    store = FileStorage(root)
    data_dir = source.parent.parent if source.parent.name == ".boards" else source
    try:
        if source.is_symlink() or not source.is_dir():
            raise ValueError("请指定旧 data 目录或其中的 .boards/<摘要> 目录")
        if store.root.exists() and not store.root.is_dir():
            raise ValueError("目标存储必须是目录")
        if store.root.is_relative_to(data_dir.resolve()):
            raise ValueError("请将目标存储放在旧 data 目录以外")
        boards = {}
        for cfg in Configs(config).get_configs():
            if cfg.handler != "Hydro" or cfg.board_id in boards:
                raise ValueError("配置中需要唯一的 Hydro 榜单 id")
            boards[cfg.board_id] = HydroHandler(cfg)
        files = sorted(source.iterdir())
    except MIGRATION_ERRORS as exc:
        yield MigrationResult(level="error", message=f"无法导入 {source}  {exc}")
        return

    matched = 0
    instances = set()
    for path in files:
        if path.name == ".boards":
            yield MigrationResult(level="warning", message="自定义配置的缓存请分别指定 data/.boards/<摘要> 和对应配置")
        match = _DATE_FILE.fullmatch(path.name)
        if not match:
            continue
        board_id, stamp = match.groups()
        if board_id not in boards:
            yield MigrationResult(level="warning", message=f"配置中没有对应榜单，跳过 {path}")
            continue
        matched += 1
        handler = boards[board_id]
        try:
            key = handler.config.board_key
            item = _snapshot(path, date.fromisoformat(stamp), zone)
            if handler.instance_key not in instances:
                yield from _import_state(store, handler, data_dir, dry_run)
                instances.add(handler.instance_key)
            with nullcontext() if dry_run else store.lock(key, timeout=0):
                existing = store.read_snapshot(key, item.day)
                if existing is not None and existing != item:
                    raise ValueError("目标已有不同榜单，保留原文件")
                if existing is None and not dry_run:
                    store.write_snapshot(key, item)
            if existing is not None:
                yield MigrationResult(message=f"已导入 {path}")
            else:
                status = "待导入" if dry_run else "已导入"
                yield MigrationResult(message=f"{status} {path} → {store.snapshot_path(key, item.day)}")
        except MIGRATION_ERRORS as exc:
            yield MigrationResult(level="error", message=f"未导入 {path}  {exc}")
    if not matched:
        yield MigrationResult(level="error", message="未找到匹配的 <id>-YYYY-MM-DD.json，请核对配置和旧榜单目录")
