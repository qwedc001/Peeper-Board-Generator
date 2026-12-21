"""Shared attribution and tips for all built-in board and user views."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import final

from peeper.config import Config
from peeper.constants import IMAGE_COPYRIGHT, VERSION_INFO
from peeper.models import UserCardInfo
from peeper.utils import rand_tips
from peeper.views.base import CONTENT_MARGIN
from peeper.views.canvas import Canvas
from peeper.views.fonts import DEFAULT, Font

GENERATOR_NAME = "Peeper Board Generator"


def board_tip(config: Config) -> str:
    try:
        return rand_tips(config)
    except FileNotFoundError:
        # Standalone API callers may have no tips file in their working directory.
        return ""


def footer_time(cutoff: datetime | None = None) -> str:
    if cutoff:
        return f"Data cutoff {cutoff:%Y/%m/%d %H:%M:%S}"
    return f"Generated at {datetime.now():%Y/%m/%d %H:%M:%S}"


@dataclass(frozen=True)
class FooterContent:
    source: str
    time: str
    tip: str = ""
    generator: str = GENERATOR_NAME
    version: str = VERSION_INFO
    copyright: str = IMAGE_COPYRIGHT
    platform: str = ""


@final
@dataclass(frozen=True)
class Footer:
    """One construction and drawing path, with a measured layout per style."""

    height: int
    _paint: Callable[[Canvas, int, int], None]

    @staticmethod
    def board(
        config: Config,
        cutoff: datetime | None,
        layout: Callable[[FooterContent], "Footer"],
    ) -> "Footer":
        return layout(
            FooterContent(
                source=config.get_config()["board_name"],
                time=footer_time(cutoff),
                tip=board_tip(config),
            )
        )

    @staticmethod
    def card(
        info: UserCardInfo, layout: Callable[[FooterContent], "Footer"]
    ) -> "Footer":
        return layout(
            FooterContent(
                source=info.data_source, platform=info.platform_name, time=footer_time()
            )
        )

    def draw(self, canvas: Canvas, x: int, top: int) -> None:
        self._paint(canvas, x, top)


@dataclass(frozen=True)
class FooterSpacing:
    top: int = 32
    tip_line: int = 46
    after_tip: int = 42
    tip_title_offset: int = -3
    tip_offset: int = 0
    tip_gap: int | None = None
    credit_offset: int = 0
    details: int = 60
    bottom: int = CONTENT_MARGIN + 27


@dataclass(frozen=True)
class FooterTypography:
    tip_title: int = 32
    generator: int = 32
    generator_weight: str = "B"
    version: int | None = None
    detail: int = 24
    detail_weight: str = "M"
    copyright: int = 20
    copyright_weight: str = "B"
    copyright_color: str | None = None
    punctuation: str = ""


@dataclass(frozen=True)
class CompactLayout:
    width: int
    ink: str
    muted: str
    accent: str
    note: str = ""
    fonts: Font = DEFAULT
    spacing: FooterSpacing = FooterSpacing()
    caption: str = ""
    typography: FooterTypography = FooterTypography()
    tip_span: int | None = None

    def __call__(self, content: FooterContent) -> Footer:
        gap, style = self.spacing, self.typography
        source = content.source or content.platform
        note_height = 52 if self.note else 0
        offset = (
            self.fonts.layout("Tips:", "H", style.tip_title).width + gap.tip_gap
            if gap.tip_gap is not None
            else 112
        )
        tip_width = min(self.tip_span or self.width, self.width) - offset
        lines = self.fonts.wrap_lines([content.tip], tip_width, 28)
        suffix = style.punctuation
        sources = (
            self.fonts.wrap_lines(
                [f"From {source}{suffix}"],
                self.width - 380,
                style.detail,
                style.detail_weight,
            )
            if source
            else []
        )
        tip_height = len(lines) * gap.tip_line + gap.after_tip if lines else 0
        generator_y = gap.top + note_height + tip_height
        details_y = generator_y + gap.details
        caption_y = details_y + (1 + len(sources)) * 34
        last_y = caption_y if self.caption else caption_y - 34
        height = last_y + gap.bottom - (gap.tip_offset if lines else 0)

        def paint(c: Canvas, x: int, top: int) -> None:
            ink, muted = self.ink, self.muted
            right = c.image.width - x
            y = top + gap.top
            if self.note:
                c.text(x, y, self.note, 27, muted, width=self.width)
            y += note_height
            if lines:
                c.text(
                    x,
                    y + gap.tip_title_offset,
                    "Tips:",
                    style.tip_title,
                    self.accent,
                    "H",
                )
                y += gap.tip_offset
                for line in lines:
                    c.text(x + offset, y, line, 28, ink)
                    y += gap.tip_line
            y = top + generator_y
            label = (
                content.generator
                if style.version
                else f"{content.generator} {content.version}"
            )
            width = c.text(x, y, label, style.generator, ink, style.generator_weight)
            if style.version:
                c.text(
                    x + width + 12,
                    y + style.generator - style.version,
                    content.version,
                    style.version,
                    ink,
                    "B",
                )
            c.text(
                x,
                top + details_y,
                content.time + suffix,
                style.detail,
                muted,
                style.detail_weight,
            )
            for i, line in enumerate(sources, 1):
                c.text(
                    x,
                    top + details_y + i * 34,
                    line,
                    style.detail,
                    muted,
                    style.detail_weight,
                )
            if self.caption:
                c.text(
                    x,
                    top + caption_y,
                    self.caption + suffix,
                    20,
                    muted,
                    style.detail_weight,
                    width=self.width - 380,
                )
            c.text(
                right,
                top + last_y + gap.credit_offset,
                content.copyright,
                style.copyright,
                style.copyright_color or muted,
                style.copyright_weight,
                align="right",
            )

        return Footer(height, paint)
