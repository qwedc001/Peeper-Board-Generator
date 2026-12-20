"""Stable public errors. Keep implementation exceptions in __cause__."""

from contextlib import contextmanager
from enum import StrEnum


class ErrorCode(StrEnum):
    INVALID_ARGUMENT = "invalid_argument"
    UNKNOWN_HANDLER = "unknown_handler"
    UNKNOWN_THEME = "unknown_theme"
    UNKNOWN_VIEW = "unknown_view"
    UNSUPPORTED = "unsupported"
    AUTH = "auth"
    TIMEOUT = "timeout"
    NETWORK = "network"
    LOCK_TIMEOUT = "lock_timeout"
    LOCK_IO = "lock_io"
    CACHE_MISS = "cache_miss"
    CACHE_IO = "cache_io"
    SOURCE = "source"
    RENDER = "render"
    INTERNAL = "internal"


class PeeperError(Exception):
    def __init__(self, code: ErrorCode, message: str, detail_code: StrEnum | None = None):
        self.detail_code = detail_code
        self.code = code
        self.message = message
        super().__init__(message)

    def to_dict(self) -> dict[str, str]:
        result = {"code": self.code.value, "message": self.message}
        if self.detail_code:
            result["detail_code"] = self.detail_code.value
        return result


@contextmanager
def wrap_errors(code: ErrorCode, message: str):
    """Translate once at the boundary that knows which operation failed."""
    try:
        yield
    except PeeperError:
        raise
    except Exception as exc:
        raise PeeperError(code, message) from exc
