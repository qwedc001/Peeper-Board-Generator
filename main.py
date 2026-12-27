import argparse
import logging
import os
import sys
import traceback
from contextlib import ExitStack, contextmanager
from datetime import date
from pathlib import Path
from tempfile import NamedTemporaryFile
from time import perf_counter

from peeper import generate_full, generate_now, generate_rank, generate_user_card
from peeper.config import Config, Configs
from peeper.constants import VERSION_INFO
from peeper.errors import PeeperError
from peeper.models.base.verdict import ALIAS_MAP
from peeper.registry import THEMES
from peeper.rendering.renderer import png_path
from peeper.utils import format_date_string
from peeper.utils.lock import file_mutex

work_dir = os.path.dirname(__file__)
_YESTERDAY = object()


@contextmanager
def publication(path: Path):
    # Reopen by path only after closing the temporary file on Windows.
    with NamedTemporaryFile(dir=path.parent, suffix=path.suffix, delete=False) as stream:
        tmp = Path(stream.name)
    try:
        yield tmp
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def write_status(directory, message):
    with publication(directory / "last_traceback.log") as tmp:
        tmp.write_text(message, encoding="utf-8")


class DefaultHelpParser(argparse.ArgumentParser):
    def error(self, message):
        sys.stderr.write(f"error: {message}\n")
        write_status(self.directory, f"error: {message}\n")
        self.print_help()
        sys.exit(2)


def parse_full_date(value: str) -> str:
    """解析 --full 的可选日期参数，非法日期作为参数错误报出"""
    if not value:
        return value
    try:
        return format_date_string(value)
    except ValueError:
        raise argparse.ArgumentTypeError(f"日期格式应为 YYYY-MM-DD，得到 {value!r}")


def generate(config: Config, args: argparse.Namespace):
    options = {"separate_columns": args.separate_cols, "theme": args.theme}
    if args.full is not None:
        target = None if args.full is _YESTERDAY else date.fromisoformat(args.full)
        return generate_full(config, target=target, **options)
    if args.now:
        return generate_now(config, verdict=args.verdict or "AC", **options)
    if args.rank is not None:
        return generate_rank(config, limit=args.rank, **options)
    return generate_user_card(config, uid=args.query_uid, name=args.query_name, theme=args.theme)


def run(directory, request_parser):
    logger = logging.getLogger()
    logger.setLevel(logging.INFO)

    console_handler = logging.StreamHandler(sys.stderr)
    console_handler.setFormatter(logging.Formatter("%(asctime)s - %(levelname)s - %(message)s"))
    file_handler = logging.FileHandler(directory / "info.log", encoding="utf-8")
    file_handler.setFormatter(logging.Formatter("%(asctime)s - %(levelname)s - %(message)s"))

    logger.addHandler(console_handler)
    logger.addHandler(file_handler)

    parser = DefaultHelpParser(
        description="Peeper-Board-Generator OJ榜单图片生成器", parents=[request_parser], allow_abbrev=False
    )
    parser.directory = directory
    required_para = parser.add_mutually_exclusive_group(required=True)
    required_para.add_argument("--version", action="store_true", help="版本号信息")
    required_para.add_argument(
        "--full",
        nargs="?",
        const=_YESTERDAY,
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
    parser.add_argument("--output", type=str, help="指定图片输出路径（.png），或 --version 的文本输出路径")
    parser.add_argument("--theme", choices=THEMES, help="本次出图使用的主题，覆盖配置文件中的 theme")
    parser.add_argument("--verdict", choices=ALIAS_MAP, help="指定 --now 对应 verdict (使用简写)")
    parser.add_argument("--id", type=str, help="生成指定 id 的榜单(省略则生成全部榜单)")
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
    if args.request_dir and args.output is not None:
        parser.error("--request-dir 与 --output 不能同时使用")
    if args.full == "":
        parser.error("--full 的日期不能为空，生成昨日榜单请省略日期")
    if args.id is not None and not args.id.strip():
        parser.error("--id 不能为空，生成全部榜单请省略 --id")
    if not args.version and args.output is not None:
        try:
            args.output = png_path(args.output)
        except PeeperError as exc:
            parser.error(exc.message)
    if args.verdict and not args.now:
        parser.error("--verdict 仅支持 --now")
    if args.verbose:
        logger.setLevel(logging.DEBUG)
    write_status(directory, "running")
    try:
        if args.version:
            version = f"Peeper-Board-Generator {VERSION_INFO}"
            print(version)
            if args.output:
                with publication(Path(args.output)) as tmp:
                    tmp.write_text(version, encoding="utf-8")
        else:
            configs = Configs(args.config).get_configs()
            ids = [config.board_id for config in configs]
            if not ids:
                raise ValueError("配置必须包含有效的榜单 id")
            if len(set(ids)) != len(ids):
                raise ValueError("配置中的榜单 id 不能重复")
            if args.id:
                configs = [config for config in configs if config.board_id == args.id]
                if not configs:
                    raise ValueError(f"未找到榜单 {args.id}")
            elif args.output:
                logger.warning("未指定榜单 id，output 参数无效")
            suffix = "user" if args.query_uid or args.query_name else "output"
            outputs = []
            for config in configs:
                if args.id and args.output:
                    output = args.output
                else:
                    folder = directory if args.request_dir else config.board_dir
                    folder.mkdir(parents=True, exist_ok=True)
                    output = folder / f"{config.board_id}-{suffix}.png"
                    # Invalidate the entire managed batch before attempting the first board.
                    output.unlink(missing_ok=True)
                outputs.append(output)
            for config, output in zip(configs, outputs, strict=True):
                board_id = config.board_id
                start = perf_counter()
                with publication(output) as tmp:
                    image = generate(config, args)
                    image.write_file(str(tmp))
                    if tmp.stat().st_size == 0:
                        raise OSError("未生成图片")
                if args.performance_statistics:
                    with open(directory / "performance.log", "a", encoding="utf-8") as log:
                        log.write(f"[{board_id}] {perf_counter() - start:.3f}s\n")
                logger.info("生成图片成功，路径为 %s", output)
        write_status(directory, "ok")
    except Exception:
        logger.exception("执行失败")
        write_status(directory, traceback.format_exc())
        sys.exit(1)


if __name__ == "__main__":
    # Establish ownership before parsing can write errors or logging opens shared files.
    request_parser = argparse.ArgumentParser(add_help=False, allow_abbrev=False)
    request_parser.add_argument("--request-dir", type=Path, help="独占新建目录，隔离本次图片和日志")
    options, _ = request_parser.parse_known_args()
    with ExitStack() as stack:
        directory = Path(work_dir)
        try:
            if options.request_dir is None:
                stack.enter_context(file_mutex(directory / "data/.locks/cli.lock", 0))
            else:
                directory = options.request_dir
                directory.mkdir(mode=0o700, parents=True, exist_ok=False)
        except (OSError, PeeperError) as exc:
            sys.exit(f"无法独占输出目录，请使用新的 --request-dir 路径。{exc}")
        run(directory, request_parser)
