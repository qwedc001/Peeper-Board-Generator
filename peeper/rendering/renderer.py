"""仅把展示模型和已处理的素材交给模板，配置和平台会话留在后端。"""

import os
import struct
from dataclasses import dataclass, field
from datetime import datetime
from functools import partial
from pathlib import Path
from weakref import proxy

from jinja2 import BaseLoader, Environment, FileSystemLoader, StrictUndefined

from peeper.config import Config
from peeper.constants import IMAGE_COPYRIGHT, VERSION_INFO
from peeper.errors import ErrorCode, PeeperError
from peeper.models import UserCardInfo
from peeper.models.view import BoardViewDataModel, UserCardViewDataModel
from peeper.models.view.board import submission_clock
from peeper.utils import rand_tips
from peeper.views import ROOT

from . import palette, worker
from .assets import download_image, local_logo
from .typography import Typography

ViewModel = BoardViewDataModel | UserCardViewDataModel | UserCardInfo


def template_environment(loader: BaseLoader, factory: type[Environment] = Environment) -> Environment:
    """编辑器和正式出图共用转义、空白处理、全局变量与过滤器，模板缓存各自独立。"""
    env = factory(
        loader=loader,
        autoescape=True,
        undefined=StrictUndefined,
        trim_blocks=True,
        lstrip_blocks=True,
    )
    env.globals.update(
        version=VERSION_INFO,
        copyright=IMAGE_COPYRIGHT,
        pick_gradient=palette.pick_gradient,
        pick_accent=palette.pick_accent,
    )
    env.filters["clock"] = submission_clock
    return env


def _init_templates() -> None:
    # fork 时父进程的其他线程可能持有模板缓存锁，子进程直接创建新缓存。
    global _templates
    _templates = template_environment(FileSystemLoader(ROOT))


_init_templates()
if hasattr(os, "register_at_fork"):
    os.register_at_fork(after_in_child=_init_templates)


def png_path(path: str | Path) -> Path:
    """CLI 在取数前检查目标文件，直接调用 write_file 时也执行相同检查。"""
    target = Path(path)
    if target.suffix.lower() != ".png":
        raise PeeperError(ErrorCode.INVALID_ARGUMENT, "图片输出路径必须以 .png 结尾")
    return target


@dataclass(frozen=True)
class RenderedImage:
    data: bytes = field(repr=False)
    width: int
    height: int

    def write_file(self, path: str | Path) -> None:
        png_path(path).write_bytes(self.data)


def _context(config: Config, model: ViewModel, theme: str) -> dict:
    """在进入渲染队列前备好素材。模板不接触平台配置和网络。"""
    logo = str(Path(config.work_dir) / "data/logo.png")
    now = datetime.now()
    if isinstance(model, BoardViewDataModel):
        try:
            tip = rand_tips(config, theme=theme)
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
        "accent": palette.normalize_accent(accent),
        "avatar": download_image(model.avatar_url),
        "logo": download_image(model.logo_url) or local_logo(logo),
        "now": now,
        "cutoff": None,
        "tip": "",
    }


def _prepare(template: str, config: Config, model: ViewModel):
    view = _templates.get_template(template)
    context = _context(config, model, template.partition("/")[0])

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
        return engine.render(
            str(page),
            page.canvas_width,
            inset=getattr(page, "canvas_inset", 0),
            fit=isinstance(model, BoardViewDataModel),
        )

    png = worker.run(draw)
    # PNG 的 IHDR 含宽高，无需解码或重新压缩像素。
    width, height = struct.unpack_from(">II", png, 16)
    return RenderedImage(png, width, height)
