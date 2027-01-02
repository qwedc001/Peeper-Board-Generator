"""peeper-migrate 命令行入口。"""

import argparse
import sys
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from peeper.migration.legacy import import_data
from peeper.migration.upgrade import upgrade_boards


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
        if args.config is None:
            parser.error("--from-data 需要 --config")
        results = import_data(args.from_data, args.root, args.config, zone, args.dry_run)
    else:
        if args.config is not None:
            parser.error("--config 仅用于 --from-data")
        try:
            results = upgrade_boards(args.root, zone, args.dry_run)
        except ValueError as exc:
            parser.error(str(exc))

    failed = False
    for result in results:
        print(result.message, file=sys.stdout if result.level == "info" else sys.stderr)
        if result.level == "error":
            failed = True
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
