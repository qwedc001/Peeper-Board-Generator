"""Peeper 的 XML 视图及主题资源。"""

from pathlib import Path
from threading import RLock

ROOT = Path(__file__).parent
RENDER_LOCK = RLock()


def render_view(factory, *args, **kwargs):
    """构造和绘图串行执行。视图可实现 preload() 在锁外获取远程资源。"""
    with RENDER_LOCK:
        layout = factory(*args, **kwargs)
    preload = getattr(layout, "preload", None)
    if preload is not None:
        preload()
    with RENDER_LOCK:
        return layout.render()
