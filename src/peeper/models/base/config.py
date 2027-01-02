"""配置只描述用户输入，存储和网络会话不参与序列化。"""

from typing import Annotated

from pydantic import Field

from .model import Model

Text = Annotated[str, Field(pattern=r"\S")]
BoardId = Annotated[str, Field(pattern=r"^[^/\\\x00]*[^/\\\s\x00][^/\\\x00]*$")]
Timeout = Annotated[float, Field(ge=0, allow_inf_nan=False)]


class Options(Model, frozen=True):
    """配置模型默认只读。"""


class RenderConfig(Options):
    board_name: Text | None = None
    theme: Text = "misc"
    show_unrated: bool = True
    remote_images: bool = True
    logo: Text | None = None
    tips: Text | None = None


class HandlerConfig(Options):
    handler: Text
    id: BoardId
    namespace: str = ""
    instance_id: Text = Field(default_factory=str, exclude_if=lambda value: not value)  # 缺省时由平台推导。
    lock_timeout: Timeout = 660
