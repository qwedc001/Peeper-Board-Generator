"""离线导入旧 data/ 或升级 FileStorage 的榜单文件。普通取榜路径不执行迁移。"""

import argparse
import json
import os
import stat
import sys
from datetime import date, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from peeper.errors import PeeperError
from peeper.models.base.daily import DailySnapshot, SubmissionCoverage
from peeper.storage.file import SNAPSHOT_VERSION
from peeper.utils.lock import file_mutex
from peeper.utils.storage import atomic_json


def _timestamp(value: str) -> datetime:
    stamp = datetime.fromisoformat(value)
    if stamp.utcoffset() is None:
        raise ValueError("时间缺少时区")
    return stamp


def upgrade_v1(value: dict, zone: ZoneInfo | None = None) -> dict:
    """保留原始提交和排名。只根据 v1 明确记录的覆盖范围判断完整性。"""
    data = value["data"]
    for key in ("incomplete", "estimated", "stale"):
        if type(data[key]) is not bool:
            raise ValueError(f"{key} 应为布尔值")
    if data["estimated"] or data["stale"]:
        raise ValueError("无法将估算或滞后的排名当作原始排名")
    day = date.fromisoformat(value["day"])
    if "day_start" not in value and "day_end" not in value:
        if zone is None:
            raise ValueError("旧快照缺少日界，请指定原业务时区 --timezone")
        start = datetime.combine(day, time.min, zone)
        end = datetime.combine(day + timedelta(days=1), time.min, zone)
    else:
        start, end = _timestamp(value["day_start"]), _timestamp(value["day_end"])

    lower, upper = start.timestamp(), end.timestamp()
    if any(not lower <= row["at"] < upper for row in data["submissions"]):
        raise ValueError("提交时间超出业务日，请检查日界和原业务时区")

    captured = _timestamp(value["captured_at"])
    for key in ("ranking_started_at", "ranking_cutoff"):
        if value[key] is not None and _timestamp(value[key]) > captured:
            raise ValueError(f"{key} 晚于采集时间")
    through = value["submissions_through"]
    if through is not None:
        through = _timestamp(through)
    if data["incomplete"] or through is None:
        coverage = SubmissionCoverage.PARTIAL
    elif through >= end:
        coverage = SubmissionCoverage.COMPLETE
    else:
        coverage = SubmissionCoverage.CURRENT

    return {
        "day": value["day"], "day_start": start.isoformat(), "day_end": end.isoformat(),
        "captured_at": value["captured_at"], "refresh_batch": value["refresh_batch"],
        "submissions": data["submissions"], "rankings": data["rankings"], "coverage": coverage.value,
    }


def _backup(path: Path, original: bytes, dry_run: bool):
    backup = path.with_suffix(".v1.bak")
    if backup.is_symlink() or backup.exists():
        if backup.is_symlink() or not backup.is_file() or backup.read_bytes() != original:
            raise ValueError(f"已有不同的备份 {backup.name}")
        return  # 上次已备份，但原子替换失败。
    if dry_run:
        return
    stream = open(backup, "xb", opener=lambda name, flags: os.open(name, flags, 0o600))
    try:
        with stream:
            stream.write(original)
            stream.flush()
            os.fsync(stream.fileno())
    except OSError:
        backup.unlink(missing_ok=True)
        raise


def _migrate(path: Path, zone: ZoneInfo | None, dry_run: bool) -> str:
    if path.is_symlink() or not path.is_file():
        raise ValueError("只支持普通文件")
    original = path.read_bytes()
    record = json.loads(original)
    version = record["version"]
    if type(version) is not int or version not in (1, SNAPSHOT_VERSION):
        raise ValueError("未知的榜单版本")
    value = upgrade_v1(record["value"], zone) if version == 1 else record["value"]
    snapshot = DailySnapshot.from_json(value)
    if path.stem != snapshot.day.isoformat():
        raise ValueError("文件名与业务日不符")
    if version == SNAPSHOT_VERSION:
        return "已是 v2"
    _backup(path, original, dry_run)
    if dry_run:
        return "待升级"
    atomic_json(path, {"version": SNAPSHOT_VERSION, "value": value})
    return "已升级"


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="离线导入旧 data/ 或升级 FileStorage 榜单 v1 → v2")
    parser.add_argument("root", type=Path, help="传给 --filestore 的根目录")
    parser.add_argument("--from-data", type=Path, metavar="DIR", help="从旧 data/ 或 data/.boards/<摘要> 只读导入")
    parser.add_argument("--config", type=Path, help="旧榜单对应的 Hydro 配置文件")
    parser.add_argument("--dry-run", action="store_true", help="只检查，不写文件")
    parser.add_argument("--timezone", help="原业务时区，例如 Asia/Shanghai。导入 data/ 默认使用本地时区")
    args = parser.parse_args(argv)
    try:
        zone = ZoneInfo(args.timezone) if args.timezone else None
    except (ZoneInfoNotFoundError, ValueError):
        parser.error("无法读取指定的时区，请检查名称和本机时区数据库")

    if args.from_data is not None:
        from .legacy import import_data

        if args.config is None:
            parser.error("--from-data 需要 --config")
        return import_data(args.from_data, args.root, args.config, zone, args.dry_run)
    if args.config is not None:
        parser.error("--config 仅用于 --from-data")
    boards = args.root / "boards"
    if boards.is_symlink() or not boards.is_dir():
        parser.error("根目录下缺少普通 boards 目录")
    failed = 0
    try:
        entries = sorted(boards.iterdir())
    except OSError as exc:
        print(f"无法读取目录  {boards}  {exc}", file=sys.stderr)
        return 1
    for board in entries:
        try:
            if not stat.S_ISDIR(board.lstat().st_mode):
                continue
            paths = sorted(path for path in board.iterdir() if path.match("????-??-??.json"))
        except OSError as exc:
            failed += 1
            print(f"无法读取目录  {board}  {exc}", file=sys.stderr)
            continue
        for path in paths:
            try:
                if args.dry_run:
                    status = _migrate(path, zone, True)
                else:
                    with file_mutex(args.root / ".locks" / f"{board.name}.lock", timeout=0):
                        status = _migrate(path, zone, False)
                print(f"{status}  {path}")
            except (OSError, ValueError, KeyError, TypeError, OverflowError, RecursionError, PeeperError) as exc:
                failed += 1
                print(f"未升级  {path}  {exc}", file=sys.stderr)
    return int(bool(failed))


if __name__ == "__main__":
    sys.exit(main())
