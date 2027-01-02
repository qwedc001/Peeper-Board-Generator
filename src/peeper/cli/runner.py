"""命令行执行。参数解析完成后才创建工作目录、锁和日志。"""

import logging
import os
import sys
import traceback
from contextlib import ExitStack, contextmanager
from datetime import date
from pathlib import Path
from tempfile import NamedTemporaryFile
from time import perf_counter

import peeper
from peeper.config import Config, Configs
from peeper.constants import VERSION_INFO
from peeper.errors import PeeperError
from peeper.utils.lock import file_mutex

from .parser import YESTERDAY, build_parser, parse_args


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
    with publication(Path(directory) / "last_traceback.log") as tmp:
        tmp.write_text(message, encoding="utf-8")


def generate(config: Config, args):
    options = {"separate_columns": args.separate_cols, "theme": args.theme}
    if args.full is not None:
        target = None if args.full is YESTERDAY else date.fromisoformat(args.full)
        return peeper.generate_full(config, target=target, **options)
    if args.now:
        return peeper.generate_now(config, verdict=args.verdict or "AC", **options)
    if args.rank is not None:
        return peeper.generate_rank(config, limit=args.rank, **options)
    return peeper.generate_user_card(config, uid=args.query_uid, name=args.query_name, theme=args.theme)


@contextmanager
def _logging(directory: Path, args):
    logger = logging.getLogger()
    formatter = logging.Formatter("%(asctime)s - %(levelname)s - %(message)s")
    with ExitStack() as stack:
        stack.callback(logger.setLevel, logger.level)
        logger.setLevel(logging.DEBUG if args.verbose else logging.INFO)
        handlers = [logging.StreamHandler(sys.stderr), logging.FileHandler(directory / "info.log", encoding="utf-8")]
        for handler in handlers:
            stack.callback(handler.close)
            handler.setFormatter(formatter)
            logger.addHandler(handler)
            stack.callback(logger.removeHandler, handler)
        yield logger


def _version(args) -> int:
    version = f"Peeper-Board-Generator {VERSION_INFO}"
    print(version)
    if args.output:
        try:
            with publication(Path(args.output)) as tmp:
                tmp.write_text(version, encoding="utf-8")
        except OSError as exc:
            print(f"无法写入版本文件：{exc}", file=sys.stderr)
            return 1
    return 0


def _execute(directory: Path, args, logger: logging.Logger) -> int:
    write_status(directory, "running")
    try:
        configs = Configs(args.config, work_dir=Path.cwd()).get_configs()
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
        return 0
    except Exception:
        logger.exception("执行失败")
        write_status(directory, traceback.format_exc())
        return 1


def _run(args) -> int:
    with ExitStack() as stack:
        if args.request_dir is not None:
            directory = Path(args.request_dir)
            try:
                directory.mkdir(mode=0o700, parents=True, exist_ok=False)
            except (OSError, PeeperError) as exc:
                print(f"无法独占输出目录，请使用新的 --request-dir 路径。{exc}", file=sys.stderr)
                return 1
        else:
            directory = Path.cwd()
            try:
                stack.enter_context(file_mutex(directory / "data/.locks/cli.lock", 0))
            except (OSError, PeeperError) as exc:
                print(f"无法独占输出目录，请使用新的 --request-dir 路径。{exc}", file=sys.stderr)
                return 1
        with _logging(directory, args) as logger:
            return _execute(directory, args, logger)


def main(argv=None) -> int:
    """同时服务 ``peeper`` 控制台命令和 ``python -m peeper``。"""
    parser = build_parser()
    try:
        args = parse_args(parser, argv)
    except SystemExit as exc:
        code = exc.code
        if code is None:
            return 0
        return code if isinstance(code, int) else 1
    if args.version:
        return _version(args)
    return _run(args)
