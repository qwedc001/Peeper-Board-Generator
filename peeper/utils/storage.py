"""Atomic JSON publication. Writers must separately lock read-modify-write operations."""

import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

from peeper.errors import ErrorCode, wrap_errors


def atomic_json(path: Path, content: object):
    with wrap_errors(ErrorCode.CACHE_IO, "写入缓存失败"):
        path.parent.mkdir(parents=True, exist_ok=True)
        stream = NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False)
        tmp = Path(stream.name)
        try:
            with stream:
                json.dump(content, stream, default=vars, ensure_ascii=False, indent=4)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(tmp, path)
        finally:
            tmp.unlink(missing_ok=True)
