"""命令行出图。图片目标、请求日志和榜单持久化分别指定。"""

import logging
import os
import sys
import traceback
from contextlib import ExitStack, contextmanager
from datetime import date
from pathlib import Path
from tempfile import NamedTemporaryFile
from time import perf_counter
from unicodedata import normalize

import peeper
from peeper.config import Config, Configs
from peeper.constants import VERSION_INFO
from peeper.storage import FileStorage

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


def write_status(directory: Path | None, message: str) -> None:
    if directory is None:
        return
    with publication(directory / "last_traceback.log") as tmp:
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
def _logging(args):
    logger = logging.getLogger()
    formatter = logging.Formatter("%(asctime)s - %(levelname)s - %(message)s")
    with ExitStack() as stack:
        stack.callback(logger.setLevel, logger.level)
        logger.setLevel(logging.DEBUG if args.verbose else logging.INFO)
        handlers = [logging.StreamHandler(sys.stderr)]
        if args.request_dir:
            handlers.append(logging.FileHandler(args.request_dir / "info.log", encoding="utf-8"))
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


def _path_key(path: Path) -> str:
    value = os.fspath(path)
    return normalize("NFC", value).casefold() if sys.platform == "darwin" else os.path.normcase(value)


def _jobs(args) -> list[tuple[Config, Path]]:
    """在第一次平台请求前确定所有输出，不让多个榜单写到同一路径。"""
    storage = FileStorage(args.filestore) if args.filestore else None
    # 存储会按需创建根目录及其父目录，不能让其中任何一级占用图片文件名。
    directories = set()
    if storage is not None:
        directories = {_path_key(path) for path in (storage.root, *storage.root.parents)}
    configs = Configs(args.config, storage=storage).get_configs()
    if not configs:
        raise ValueError("配置必须包含有效的榜单 id")
    if len({cfg.board_id for cfg in configs}) != len(configs):
        raise ValueError("配置中的榜单 id 不能重复")
    if args.id:
        configs = [cfg for cfg in configs if cfg.board_id == args.id]
        if not configs:
            raise ValueError(f"未找到榜单 {args.id}")
    if args.output and len(configs) != 1:
        raise ValueError("多个榜单不能共用 --output，请用 --id 选择一个榜单")

    suffix = "user" if args.query_uid is not None or args.query_name is not None else "output"
    directory = args.request_dir or Path.cwd()
    jobs = []
    seen = set()
    for cfg in configs:
        if args.refetch_ranking and cfg.handler == "Hydro":
            cfg.options = cfg.options.model_copy(update={"refetch_ranking": True})
        filename = f"{cfg.board_id}-{suffix}.png"
        if Path(filename).name != filename or "\0" in filename:
            raise ValueError("榜单 id 不能用于生成文件名")
        # 同一批默认输出共用一个目录。macOS 常见文件系统会折叠大小写和 Unicode 等价形式。
        key = _path_key(Path(filename))
        if key in seen:
            raise ValueError("多个榜单的输出路径相同")
        seen.add(key)
        output = args.output or directory / filename
        if directories and _path_key(output.resolve()) in directories:
            raise ValueError(f"图片输出路径与存储目录冲突：{output}")
        if output.is_dir():
            raise IsADirectoryError(f"图片输出路径已是目录：{output}")
        jobs.append((cfg, output))
    return jobs


def _publish(config: Config, output: Path, args, logger: logging.Logger) -> None:
    start = perf_counter()
    with publication(output) as tmp:
        image = generate(config, args)
        image.write_file(str(tmp))
        if tmp.stat().st_size == 0:
            raise OSError("未生成图片")
    logger.info("[%s] 生成图片成功，路径为 %s", config.board_id, output)
    if args.performance_statistics:
        timing = f"[{config.board_id}] {perf_counter() - start:.3f}s"
        if args.request_dir:
            with (args.request_dir / "performance.log").open("a", encoding="utf-8") as log:
                print(timing, file=log)
        else:
            logger.info("%s", timing)


def _execute(args, logger: logging.Logger) -> int:
    write_status(args.request_dir, "running")
    try:
        jobs = _jobs(args)
    except Exception:
        logger.exception("无法准备出图任务")
        write_status(args.request_dir, traceback.format_exc())
        return 1

    failures = []
    for config, output in jobs:
        try:
            _publish(config, output, args, logger)
        except Exception:
            logger.exception("[%s] 生成图片失败", config.board_id)
            failures.append(f"[{config.board_id}] {traceback.format_exc()}")
    write_status(args.request_dir, "\n".join(failures) or "ok")
    return 1 if failures else 0


def _run(args) -> int:
    if args.request_dir is not None:
        try:
            args.request_dir.mkdir(mode=0o700, parents=True, exist_ok=False)
        except OSError as exc:
            print(f"无法独占输出目录，请使用新的 --request-dir 路径。{exc}", file=sys.stderr)
            return 1
    try:
        with _logging(args) as logger:
            return _execute(args, logger)
    except OSError as exc:
        print(f"无法写入请求日志：{exc}", file=sys.stderr)
        return 1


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
