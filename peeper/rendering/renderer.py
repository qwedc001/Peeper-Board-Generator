"""仅把展示模型和已处理的素材交给模板，配置和平台会话留在后端。"""

import re
import struct
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, StrictUndefined

from peeper.config import Config
from peeper.constants import IMAGE_COPYRIGHT, VERSION_INFO
from peeper.models import UserCardInfo
from peeper.models.view import BoardViewDataModel, UserCardViewDataModel
from peeper.utils import rand_tips
from peeper.views import ROOT

from .assets import download_image, local_logo

ViewModel = BoardViewDataModel | UserCardViewDataModel | UserCardInfo

_templates = Environment(
    loader=FileSystemLoader(ROOT),
    autoescape=True,
    undefined=StrictUndefined,
    trim_blocks=True,
    lstrip_blocks=True,
)
_templates.globals.update(version=VERSION_INFO, copyright=IMAGE_COPYRIGHT)
_templates.filters["clock"] = lambda at: datetime.fromtimestamp(at).strftime("%H:%M:%S")


@dataclass(frozen=True)
class RenderedImage:
    data: bytes = field(repr=False)
    width: int
    height: int

    def write_file(self, path: str | Path) -> None:
        Path(path).write_bytes(self.data)


def render_html(template: str, config: Config, model: ViewModel) -> str:
    logo = str(Path(config.work_dir) / "data/logo.png")
    now = datetime.now()
    view = _templates.get_template(template)
    if isinstance(model, BoardViewDataModel):
        try:
            tip = rand_tips(config)
        except FileNotFoundError:
            tip = ""
        return view.render(
            board=model,
            logo=local_logo(logo),
            source=config.get_config()["board_name"],
            cutoff=model.data.snapshot_at,
            now=now,
            tip=tip,
        )

    accent = model.accent_color if isinstance(model, UserCardInfo) else ""
    metrics = tuple(model.iter_metrics()) if isinstance(model, UserCardInfo) else model.metrics
    return view.render(
        card=model,
        metrics=metrics,
        source=model.data_source or model.platform_name,
        accent=accent if re.fullmatch(r"#[0-9a-fA-F]{6}", accent) else "",
        avatar=download_image(model.avatar_url),
        logo=download_image(model.logo_url) or local_logo(logo),
        now=now,
        cutoff=None,
        tip="",
    )


def render(template: str, config: Config, model: ViewModel) -> RenderedImage:
    from .browser import screenshot

    html = render_html(template, config, model)
    png = screenshot(ROOT / template, html)
    # PNG 的 IHDR 含宽高，无需解码或重新压缩像素。
    width, height = struct.unpack_from(">II", png, 16)
    return RenderedImage(png, width, height)
