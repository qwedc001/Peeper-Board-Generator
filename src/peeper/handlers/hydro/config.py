"""Hydro 专属配置，允许无凭据读取历史榜。"""

from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import BeforeValidator, Field, PositiveInt, PrivateAttr, SecretStr, field_validator

from peeper.config import site_parts
from peeper.models.base.config import HandlerConfig, Options, Text, Timeout


class Credentials(Options):
    uname: Text
    password: SecretStr = Field(min_length=1, repr=False)


def _date(value):
    return date.fromisoformat(value) if isinstance(value, str) else value


class HydroConfig(HandlerConfig):
    handler: Literal["Hydro"]
    url: Text
    credentials: Credentials | None = Field(default=None, repr=False)
    exclude_uid: tuple[int, ...] = Field(default=(), strict=False)
    exclude_reg_date: Annotated[date, BeforeValidator(_date)] = date(1970, 1, 1)
    submission_lookback_pages: PositiveInt = 3
    submission_page_limit: PositiveInt = 200
    refresh_timeout: Timeout = 300
    refetch_ranking: bool = False

    _exclude_time: float = PrivateAttr()

    def model_post_init(self, context):
        # 缺省日期也要在登录前完成本地时区换算。
        try:
            self._exclude_time = datetime.combine(self.exclude_reg_date, datetime.min.time()).timestamp()
        except (ValueError, OverflowError, OSError) as exc:
            raise ValueError("exclude_reg_date 超出本地时间范围") from exc

    @property
    def exclude_time(self) -> float:
        return self._exclude_time

    @field_validator("url")
    @classmethod
    def site(cls, value):
        site_parts(value)
        return value.rstrip("/") + "/"
