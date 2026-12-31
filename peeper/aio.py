"""Awaitable counterparts to the synchronous peeper API."""

import asyncio
import os
from collections.abc import Callable, Coroutine
from concurrent.futures import Future, ThreadPoolExecutor
from contextvars import copy_context
from functools import wraps
from typing import Any, ParamSpec, TypeVar

from . import api

P = ParamSpec("P")
T = TypeVar("T")


def _init_pool() -> None:
    # An inherited executor can have idle slots but no surviving worker threads.
    global _worker
    _worker = ThreadPoolExecutor(max_workers=4, thread_name_prefix="peeper")


_init_pool()
if hasattr(os, "register_at_fork"):
    os.register_at_fork(after_in_child=_init_pool)


def submit(func: Callable[P, T], /, *args: P.args, **kwargs: P.kwargs) -> Future[T]:
    """Schedule a synchronous Peeper operation, even without an event loop."""
    return _worker.submit(copy_context().run, func, *args, **kwargs)


def _async(func: Callable[P, T]) -> Callable[P, Coroutine[Any, Any, T]]:
    @wraps(func)
    async def call(*args: P.args, **kwargs: P.kwargs) -> T:
        return await asyncio.wrap_future(submit(func, *args, **kwargs))

    return call


get_daily = _async(api.get_daily)
render_daily = _async(api.render_daily)
generate_full = _async(api.generate_full)
generate_now = _async(api.generate_now)
generate_rank = _async(api.generate_rank)
generate_user_card = _async(api.generate_user_card)
render_user_card = _async(api.render_user_card)
