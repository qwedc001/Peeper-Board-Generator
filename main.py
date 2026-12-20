import argparse
import logging
import os
import sys
import traceback
from datetime import date
from time import perf_counter

from peeper import generate_full, generate_now, generate_rank, generate_user_card
from peeper.config import Config, Configs
from peeper.constants import VERSION_INFO
from peeper.models.verdict import ALIAS_MAP
from peeper.utils import format_date_string

work_dir = os.path.dirname(__file__)


class DefaultHelpParser(argparse.ArgumentParser):
    def error(self, message):
        sys.stderr.write("error: %s\n" % message)
        self.print_help()
        sys.exit(2)


def parse_full_date(value: str) -> str:
    """解析 --full 的可选日期参数，非法日期作为参数错误报出（const='' 原样保留）"""
    if not value:
        return value
    try:
        return format_date_string(value)
    except ValueError:
        raise argparse.ArgumentTypeError(f"日期格式应为 YYYY-MM-DD，得到 {value!r}")


def generate(config: Config, args: argparse.Namespace):
    options = {"separate_columns": args.separate_cols}
    if args.full is not None:
        target = date.fromisoformat(args.full) if args.full else None
        return generate_full(config, target=target, **options)
    if args.now:
        return generate_now(config, verdict=args.verdict or "AC", **options)
    if args.rank is not None:
        return generate_rank(config, limit=args.rank, **options)
    return generate_user_card(config, uid=args.query_uid, name=args.query_name)


if __name__ == "__main__":
    logger = logging.getLogger()
    logger.setLevel(logging.INFO)

    console_handler = logging.StreamHandler(sys.stderr)
    console_handler.setFormatter(logging.Formatter("%(asctime)s - %(levelname)s - %(message)s"))
    file_handler = logging.FileHandler(os.path.join(work_dir, "info.log"), encoding="utf-8")
    file_handler.setFormatter(logging.Formatter("%(asctime)s - %(levelname)s - %(message)s"))

    logger.addHandler(console_handler)
    logger.addHandler(file_handler)

    parser = DefaultHelpParser(description="Peeper-Board-Generator OJ榜单图片生成器")
    required_para = parser.add_mutually_exclusive_group(required=True)
    required_para.add_argument("--version", action="store_true", help="版本号信息")
    required_para.add_argument(
        "--full",
        nargs="?",
        const="",
        default=None,
        type=parse_full_date,
        help="生成昨日榜单，可附加日期 (YYYY-MM-DD) 以生成往期榜单",
    )
    required_para.add_argument("--now", action="store_true", help="生成从今日0点到当前时间的榜单")
    required_para.add_argument(
        "--rank",
        nargs="?",
        const=10,
        default=None,
        type=int,
        metavar="LIMIT",
        help="生成当前过题数榜单，可附加查询上限 (默认 10，最多 100)",
    )
    required_para.add_argument("--query_uid", type=str, help="根据 uid 查询指定用户的信息，生成用户名片图片")
    required_para.add_argument(
        "--query_name", type=str, help="根据用户名查询指定用户的信息，生成用户名片图片"
    )
    parser.add_argument("--output", type=str, help="指定生成图片的路径 (包含文件名)")
    parser.add_argument("--verdict", choices=ALIAS_MAP, help="指定榜单对应 verdict (使用简写)")
    parser.add_argument("--id", type=str, help="生成指定 id 的榜单(留空则生成全部榜单)")
    parser.add_argument(
        "--separate_cols",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="是否启用分栏特性 (可用 --no-separate_cols 关闭)",
    )
    parser.add_argument("--performance_statistics", action="store_true", help="性能测试")
    parser.add_argument(
        "--config",
        type=str,
        help="指定配置文件路径",
        default=os.path.join(os.path.dirname(__file__), "config.json"),
    )
    parser.add_argument("--verbose", action="store_true", help="显示更详细的日志")

    args = parser.parse_args()
    if args.verbose:
        logger.setLevel(logging.DEBUG)
    try:
        if args.version:
            version = f"Peeper-Board-Generator {VERSION_INFO}"
            print(version)
            if args.output:
                with open(args.output, "w", encoding="utf-8") as f:
                    f.write(version)
        else:
            configs = Configs(args.config).get_configs()
            if args.id:
                configs = [config for config in configs if config.get_config()["id"] == args.id]
                if not configs:
                    raise ValueError(f"未找到榜单 {args.id}")
                configs = configs[:1]
            elif args.output:
                logging.warning("未指定榜单 id，output 参数无效")
            suffix = "user" if args.query_uid or args.query_name else "output"
            for config in configs:
                board_id = config.get_config()["id"]
                output = (args.output if args.id else None) or os.path.join(
                    work_dir, "data", f"{board_id}-{suffix}.png"
                )
                start = perf_counter()
                image = generate(config, args)
                image.write_file(output)
                if args.performance_statistics:
                    with open(os.path.join(work_dir, "performance.log"), "a", encoding="utf-8") as log:
                        log.write(f"[{board_id}] {perf_counter() - start:.3f}s\n")
                logging.info("生成图片成功，路径为 %s", output)
        with open(os.path.join(work_dir, "last_traceback.log"), "w", encoding="utf-8") as f:
            f.write("ok")
    except Exception as e:
        logging.error(e, exc_info=True)
        with open(os.path.join(work_dir, "last_traceback.log"), "w", encoding="utf-8") as f:
            traceback.print_exc(file=f)
        sys.exit(1)
