"""仅把展示模型和已处理的素材交给模板，配置和平台会话留在后端。"""

import re
import struct
from dataclasses import dataclass, field
from datetime import datetime
from functools import partial
from pathlib import Path
from weakref import proxy

from jinja2 import Environment, FileSystemLoader, StrictUndefined

from peeper.config import Config
from peeper.constants import IMAGE_COPYRIGHT, VERSION_INFO
from peeper.models import UserCardInfo
from peeper.models.view import BoardViewDataModel, UserCardViewDataModel
from peeper.utils import rand_tips
from peeper.views import ROOT

from . import worker
from .assets import download_image, local_logo
from .typography import Typography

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


def _context(config: Config, model: ViewModel) -> dict:
    """在进入渲染队列前备好素材。模板不接触平台配置和网络。"""
    logo = str(Path(config.work_dir) / "data/logo.png")
    now = datetime.now()
    if isinstance(model, BoardViewDataModel):
        try:
            tip = rand_tips(config)
        except FileNotFoundError:
            tip = ""
        return {
            "board": model,
            "logo": local_logo(logo),
            "source": config.get_config()["board_name"],
            "cutoff": model.data.snapshot_at,
            "now": now,
            "tip": tip,
        }

    accent = model.accent_color if isinstance(model, UserCardInfo) else ""
    metrics = tuple(model.iter_metrics()) if isinstance(model, UserCardInfo) else model.metrics
    return {
        "card": model,
        "metrics": metrics,
        "source": model.data_source or model.platform_name,
        "accent": accent if re.fullmatch(r"#[0-9a-fA-F]{6}", accent) else "",
        "avatar": download_image(model.avatar_url),
        "logo": download_image(model.logo_url) or local_logo(logo),
        "now": now,
        "cutoff": None,
        "tip": "",
    }


def _prepare(template: str, config: Config, model: ViewModel):
    view = _templates.get_template(template)
    context = _context(config, model)

    def fill(engine):
        # 宏和上下文可能循环引用。只借用线程持有的引擎，关闭时即可释放字体。
        return view.make_module(dict(context, typography=partial(Typography, proxy(engine))))

    return fill


def render_html(template: str, config: Config, model: ViewModel) -> str:
    """使用和出图相同的字体测量与模板，返回排版后的 HTML。"""
    fill = _prepare(template, config, model)
    return worker.run(lambda engine: str(fill(engine)))


def render(template: str, config: Config, model: ViewModel) -> RenderedImage:
    fill = _prepare(template, config, model)

    def draw(engine):
        page = fill(engine)
        return engine.render(str(page), page.canvas_width, inset=getattr(page, "canvas_inset", 0))

    png = worker.run(draw)
    # PNG 的 IHDR 含宽高，无需解码或重新压缩像素。
    width, height = struct.unpack_from(">II", png, 16)
    return RenderedImage(png, width, height)
