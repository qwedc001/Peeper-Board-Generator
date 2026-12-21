"""Shared attribution and tips for all built-in board and user views."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import final

from peeper.config import Config
from peeper.constants import IMAGE_COPYRIGHT, VERSION_INFO
from peeper.models import UserCardInfo
from peeper.utils import rand_tips
from peeper.views.canvas import Canvas
from peeper.views.fonts import DEFAULT, FontFamily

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
    top: int = 25
    tip_line: int = 42
    after_tip: int = 22
    details: int = 53
    bottom: int = 78


@dataclass(frozen=True)
class CompactLayout:
    width: int
    ink: str
    muted: str
    accent: str
    note: str = ""
    stars: bool = False
    fonts: FontFamily = DEFAULT
    spacing: FooterSpacing = FooterSpacing()
    caption: str = ""
    stars_with_tip: bool = False

    def __call__(self, content: FooterContent) -> Footer:
        gap = self.spacing
        source = content.source or content.platform
        inline = (
            self.stars
            and self.stars_with_tip
            and not self.note
            and bool(content.tip.strip())
        )
        note_height = 52 if self.note or (self.stars and not inline) else 0
        tip_width = self.width - 112 - (220 if inline else 0)
        lines = self.fonts.wrap_lines([content.tip], tip_width, 28)
        sources = (
            self.fonts.wrap_lines([f"From {source}"], self.width - 470, 24)
            if source
            else []
        )
        tip_height = len(lines) * gap.tip_line + gap.after_tip if lines else 0
        generator_y = gap.top + note_height + tip_height
        details_y = generator_y + gap.details
        caption_y = details_y + max(1, len(sources)) * 34
        last_y = caption_y if self.caption else caption_y - 34
        height = last_y + gap.bottom

        def paint(c: Canvas, x: int, top: int) -> None:
            ink, muted, accent = self.ink, self.muted, self.accent
            right = c.image.width - x
            y = top + gap.top
            if self.note:
                c.text(
                    x,
                    y,
                    self.note,
                    27,
                    muted,
                    width=right - x - (220 if self.stars else 0),
                )
            if self.stars:
                c.text(right, y, "* 不计入排名", 27, muted, align="right")
            y += note_height
            if lines:
                c.text(x, y - 3, "Tips:", 32, accent, "H")
                for line in lines:
                    c.text(x + 112, y, line, 28, ink)
                    y += gap.tip_line
            y = top + generator_y
            c.text(x, y, f"{content.generator} {content.version}", 32, ink, "B")
            c.text(right, y + 8, content.copyright, 23, muted, "B", align="right")
            c.text(x, top + details_y, content.time, 24, muted)
            for i, line in enumerate(sources):
                c.text(right, top + details_y + i * 34, line, 24, muted, align="right")

            if self.caption:
                c.text(
                    right,
                    top + caption_y,
                    self.caption,
                    20,
                    muted,
                    width=self.width,
                    align="right",
                )

        return Footer(height, paint)
