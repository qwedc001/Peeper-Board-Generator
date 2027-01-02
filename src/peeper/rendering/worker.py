"""所有入口共享一个渲染线程，入队和等待结果共用同一份超时预算。"""

import atexit
import os
from collections import OrderedDict
from collections.abc import Callable
from concurrent.futures import Future, wait
from threading import Condition, Thread, current_thread
from time import monotonic
from traceback import clear_frames
from typing import TypeVar

from peeper.errors import ErrorCode, PeeperError

from .engine import Engine

T = TypeVar("T")
_TIMEOUT = 15
_QUEUE_LIMIT = 4

# 按入队顺序取任务。超时的调用方可凭自己的 Future 立即移除尚未执行的任务。
_pending: OrderedDict[Future, Callable] = OrderedDict()
_ready = Condition()
_thread: Thread | None = None
_closing = False


def _after_fork() -> None:
    # 只有调用 fork 的线程存活。不能使用父进程的锁，也不能重放它已入队的请求。
    global _pending, _ready, _thread, _closing
    _pending = OrderedDict()
    _ready = Condition()
    _thread = None
    _closing = False


if hasattr(os, "register_at_fork"):
    os.register_at_fork(after_in_child=_after_fork)


def _work() -> None:
    global _thread, _closing
    engine = None
    while True:
        with _ready:
            while not _pending and not _closing:
                _ready.wait()
            if not _pending:
                engine = _thread = None
                _closing = False
                _ready.notify_all()
                return
            result, callback = _pending.popitem(last=False)
            _ready.notify_all()
        try:
            if engine is None:
                engine = Engine()
            result.set_result(callback(engine))
        except BaseException as exc:  # noqa: BLE001  将异常交还调用方，并在下一次重建引擎。
            engine = None
            # 保留原始调用栈，但避免失败帧继续持有整套字体和图片。
            clear_frames(exc.__traceback__)
            result.set_exception(exc)
        finally:
            del callback, result


def run(callback: Callable[[Engine], T]) -> T:
    global _thread
    if current_thread() is _thread:
        raise RuntimeError("渲染线程不能等待自身")
    deadline = monotonic() + _TIMEOUT
    result: Future[T] = Future()
    with _ready:
        if not _ready.wait_for(
            lambda: not _closing and len(_pending) < _QUEUE_LIMIT, timeout=deadline - monotonic()
        ):
            raise PeeperError(ErrorCode.TIMEOUT, "等待渲染队列超时")
        if _thread is None:
            thread = Thread(target=_work, daemon=True, name="peeper-takumi")
            thread.start()
            _thread = thread
        _pending[result] = callback
        _ready.notify_all()

    if not wait([result], timeout=deadline - monotonic()).done:
        with _ready:
            # 已被取走的任务仍由渲染线程收尾，避免另开实例导致内存峰值翻倍。
            _pending.pop(result, None)
            _ready.notify_all()
        raise PeeperError(ErrorCode.TIMEOUT, "等待渲染结果超时")
    return result.result()


@atexit.register
def close_renderer() -> None:
    """处理完已入队的任务再释放渲染器，下次调用时重新初始化。"""
    global _closing
    with _ready:
        thread = _thread
        if thread is None:
            return
        if current_thread() is thread:
            raise RuntimeError("渲染线程不能等待自身")
        _closing = True
        _ready.notify_all()
    thread.join(timeout=_TIMEOUT)
    if thread.is_alive():
        raise PeeperError(ErrorCode.TIMEOUT, "等待渲染线程退出超时")
