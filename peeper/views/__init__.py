"""Peeper 的 XML 视图及主题资源。"""

from pathlib import Path
from threading import RLock

ROOT = Path(__file__).parent
RENDER_LOCK = RLock()
