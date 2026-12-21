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
class CompactLayout:
    width: int
    ink: str
    muted: str
    accent: str
    note: str = ""
    stars: bool = False
    fonts: FontFamily = DEFAULT

    def __call__(self, content: FooterContent) -> Footer:
        source = content.source or content.platform
        lines = self.fonts.wrap_lines([content.tip], self.width - 112, 28)
        sources = (
            self.fonts.wrap_lines([f"From {source}"], self.width - 470, 24)
            if source else []
        )
        height = (
            156 + (52 if self.note or self.stars else 0) + max(0, len(sources) - 1) * 34
        )
        if lines:
            height += 42 * len(lines) + 22

        def paint(c: Canvas, x: int, top: int) -> None:
            ink, muted, accent = self.ink, self.muted, self.accent
            right = c.image.width - x
            y = top + 25
            if self.note or self.stars:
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
                y += 52
            if lines:
                c.text(x, y - 3, "Tips:", 32, accent, "H")
                for line in lines:
                    c.text(x + 112, y, line, 28, ink)
                    y += 42
                y += 22
            c.text(x, y, f"{content.generator} {content.version}", 32, ink, "B")
            c.text(right, y + 8, content.copyright, 23, muted, "B", align="right")
            c.text(x, y + 53, content.time, 24, muted)
            for i, line in enumerate(sources):
                c.text(right, y + 53 + i * 34, line, 24, muted, align="right")

        return Footer(height, paint)
