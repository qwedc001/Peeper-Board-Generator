"""仅把展示模型和已处理的素材交给模板，配置和平台会话留在后端。"""

import os
import struct
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from weakref import proxy

from jinja2 import BaseLoader, Environment, FileSystemLoader, StrictUndefined, Template
from jinja2.environment import TemplateModule

from peeper.config import Config
from peeper.constants import IMAGE_COPYRIGHT, VERSION_INFO
from peeper.errors import ErrorCode, PeeperError
from peeper.models import UserCardInfo
from peeper.models.view import BoardViewDataModel, UserCardViewDataModel
from peeper.models.view.board import submission_clock
from peeper.utils import load_tips, rand_tips
from peeper.themes import ROOT
from peeper.themes.misc import palette

from . import worker
from .assets import download_image, local_logo
from .engine import Engine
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


def validate_config(config: Config) -> None:
    """在访问平台前检查显式素材，缺省时不读取任何用户文件。"""
    logo = config.input_path("logo")
    if logo is not None:
        local_logo(logo)
    if config.input_path("tips") is not None:
        load_tips(config)


@dataclass(frozen=True)
class RenderedImage:
    data: bytes = field(repr=False)
    width: int
    height: int

    def write_file(self, path: str | Path) -> None:
        png_path(path).write_bytes(self.data)


def card_fields(card: UserCardViewDataModel | UserCardInfo) -> dict:
    """正式出图和 Studio 共用清理后的资料，模板仍可访问原始名片。"""

    def clean(fields: list[str]) -> tuple[str, ...]:
        return tuple(part for part in map(str.strip, fields) if part)

    return {
        "card": card,
        "timeline": clean(card.timeline),
        "social": clean(card.social),
        "metrics": tuple(card.iter_metrics()) if isinstance(card, UserCardInfo) else card.metrics,
    }


def _context(config: Config, model: ViewModel, theme: str) -> dict:
    """在进入渲染队列前备好素材。模板不接触平台配置和网络。"""
    logo = local_logo(config.input_path("logo"))
    now = datetime.now()
    if isinstance(model, BoardViewDataModel):
        tip = rand_tips(config, theme=theme)
        return {
            "board": model,
            "logo": logo,
            "source": config.get_config()["board_name"],
            "cutoff": model.data.snapshot_at,
            "now": now,
            "tip": tip,
        }

    accent = model.accent_color if isinstance(model, UserCardInfo) else ""
    return {
        **card_fields(model),
        "source": model.data_source or model.platform_name,
        "accent": palette.normalize_accent(accent),
        "avatar": download_image(model.avatar_url),
        "logo": logo or download_image(model.logo_url),
        "now": now,
        "cutoff": None,
        "tip": "",
    }


def template_page(view: Template, values: dict, engine: Engine) -> TemplateModule:
    """独立模板可以省略 typography。等模板填充后再选默认字体，避免每张图来回换字体。"""
    # 模板宏和上下文可能循环引用，只借用渲染线程持有的引擎。
    engine_ref = proxy(engine)
    selected = False

    def typography(*args, **kwargs):
        nonlocal selected
        selected = True
        return Typography(engine_ref, *args, **kwargs)

    page = view.make_module(dict(values, typography=typography))
    if not selected:
        engine.select_font(getattr(page, "font_family", "Na1coSans"))
    return page


def _prepare(template: str, config: Config, model: ViewModel):
    view = _templates.get_template(template)
    context = _context(config, model, template.partition("/")[0])

    return lambda engine: template_page(view, context, engine)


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
