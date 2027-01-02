"""离线导入旧 data/ 和升级历史榜单。"""

from typing import Literal

from peeper.errors import PeeperError
from peeper.models.base.model import Model

MIGRATION_ERRORS = (OSError, ValueError, KeyError, TypeError, OverflowError, RecursionError, PeeperError)


class MigrationResult(Model, frozen=True):
    message: str
    level: Literal["info", "warning", "error"] = "info"
