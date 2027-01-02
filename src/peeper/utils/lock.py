"""Native file locks shared by threads and processes using the same data directory."""

from contextlib import contextmanager
from hashlib import sha256
from math import isfinite
from pathlib import Path

from filelock import FileLock, Timeout

from peeper.errors import ErrorCode, PeeperError


def resource_key(namespace: str, identifier: str) -> str:
    # IDs may be URLs or contain path separators.
    return sha256(f"{namespace}\0{identifier}".encode()).hexdigest()


def timeout_seconds(value: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not isfinite(value) or value < 0:
        raise PeeperError(ErrorCode.INVALID_ARGUMENT, "超时时间应为非负有限秒数")
    return value


@contextmanager
def file_mutex(path: Path, timeout: float):
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        lock = FileLock(path, fallback_to_soft=False)
        lock.acquire(timeout=timeout_seconds(timeout))
    except Timeout as exc:
        raise PeeperError(ErrorCode.LOCK_TIMEOUT, "等待互斥锁超时") from exc
    except OSError as exc:
        raise PeeperError(ErrorCode.LOCK_IO, "无法获取文件锁") from exc
    try:
        yield
    finally:
        lock.release()
