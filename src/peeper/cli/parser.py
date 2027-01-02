"""命令行参数定义。导入和解析都不会创建日志、锁或目录。"""

import argparse
import sys
from pathlib import Path

from peeper.errors import PeeperError
from peeper.models.base.verdict import ALIAS_MAP
from peeper.registry import THEMES
from peeper.rendering.renderer import png_path
from peeper.utils import format_date_string

YESTERDAY = object()


class Parser(argparse.ArgumentParser):
    """参数错误只写入 stderr，不产生任何文件。"""

    def error(self, message):
        self.print_usage(sys.stderr)
        self.exit(2, f"{self.prog}: error: {message}\n")


def parse_full_date(value: str) -> str:
    """解析 --full 的可选日期参数，非法日期作为参数错误报出"""
    if not value:
        return value
    try:
        return format_date_string(value)
    except ValueError:
        raise argparse.ArgumentTypeError(f"日期格式应为 YYYY-MM-DD，得到 {value!r}")


def directory(value: str) -> Path:
    if not value.strip():
        raise argparse.ArgumentTypeError("目录不能为空")
    return Path(value)


def build_parser() -> Parser:
    parser = Parser(
        prog="peeper",
        description="Peeper-Board-Generator OJ榜单图片生成器",
        allow_abbrev=False,
    )
    required_para = parser.add_mutually_exclusive_group(required=True)
    required_para.add_argument("--version", action="store_true", help="版本号信息")
    required_para.add_argument(
        "--full",
        nargs="?",
        const=YESTERDAY,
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
        help="生成当前过题数榜单，可附加查询上限 (正整数，默认 10，按 5 至 100 取值)",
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
        default=str(Path.cwd() / "config.json"),
    )
    parser.add_argument("--filestore", type=directory, metavar="DIR", help="将快照和刷新记录保存到指定目录，默认只用内存")
    parser.add_argument("--refetch-ranking", action="store_true", help="重读 Hydro 累计排名页，复用当日已完成的管理脚本")
    parser.add_argument("--request-dir", type=directory, help="独占新建目录，隔离本次图片和日志")
    parser.add_argument("--verbose", action="store_true", help="显示更详细的日志")
    return parser


def parse_args(parser: Parser, argv=None) -> argparse.Namespace:
    args = parser.parse_args(argv)
    if args.rank is not None and args.rank <= 0:
        parser.error("--rank 的排名上限应为正整数")
    if not args.config.strip():
        parser.error("--config 不能为空")
    if args.request_dir and args.output is not None:
        parser.error("--request-dir 与 --output 不能同时使用")
    if args.full == "":
        parser.error("--full 的日期不能为空，生成昨日榜单请省略日期")
    if args.id is not None and not args.id.strip():
        parser.error("--id 不能为空，生成全部榜单请省略 --id")
    for flag, query in (("--query_uid", args.query_uid), ("--query_name", args.query_name)):
        if query is not None and not query.strip():
            parser.error(f"{flag} 不能为空")
    if not args.version and args.output is not None:
        try:
            args.output = png_path(args.output)
        except PeeperError as exc:
            parser.error(exc.message)
    if args.verdict and not args.now:
        parser.error("--verdict 仅支持 --now")
    if args.refetch_ranking and not (args.rank is not None or (args.now and args.verdict in (None, "AC"))):
        parser.error("--refetch-ranking 仅支持 --rank 或今日 AC 榜")
    return args
