from enum import StrEnum


class HydroErrorCode(StrEnum):
    REFRESH_FAILED = "hydro.refresh_failed"
    REFRESH_TIMEOUT = "hydro.refresh_timeout"
    REFRESH_UNKNOWN = "hydro.refresh_unknown"
    SUDO_FAILED = "hydro.sudo_failed"
