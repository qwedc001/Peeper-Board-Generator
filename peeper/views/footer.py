"""Shared attribution and tips for all built-in board and user views."""

from datetime import datetime

from peeper.config import Config
from peeper.constants import IMAGE_COPYRIGHT, VERSION_INFO
from peeper.models import UserCardInfo
from peeper.utils import rand_tips
from peeper.views.canvas import Canvas, wrap_lines


class Footer:
    """Pick content once, then measure and draw the same lines for every theme."""

    @classmethod
    def board(
        cls,
        config: Config,
        width: int,
        cutoff: datetime | None,
        *,
        note="",
        stars=False,
    ):
        try:
            tip = rand_tips(config)
        except FileNotFoundError:
            # Standalone API callers may have no tips file in their working directory.
            tip = ""
        return cls(
            width,
            config.get_config()["board_name"],
            cutoff=cutoff,
            tip=tip,
            note=note,
            stars=stars,
        )

    @classmethod
    def card(cls, info: UserCardInfo, width: int):
        return cls(width, info.data_source or info.platform_name)

    def __init__(self, width, source, *, cutoff=None, tip="", note="", stars=False):
        self.note = note
        self.stars = stars
        self.lines = wrap_lines([tip], width - 112, 28)
        self.sources = wrap_lines([f"From {source}"], width - 470, 24) if source else []
        self.time = (
            f"Data cutoff {cutoff:%Y/%m/%d %H:%M:%S}"
            if cutoff
            else f"Generated at {datetime.now():%Y/%m/%d %H:%M:%S}"
        )
        self.height = (
            156 + (52 if note or stars else 0) + max(0, len(self.sources) - 1) * 34
        )
        if self.lines:
            self.height += 42 * len(self.lines) + 22

    def draw(self, c: Canvas, x, top, ink, muted, accent):
        right = c.image.width - x
        y = top + 25
        if self.note or self.stars:
            c.text(
                x, y, self.note, 27, muted, width=right - x - (220 if self.stars else 0)
            )
            if self.stars:
                c.text(right, y, "* 不计入排名", 27, muted, align="right")
            y += 52
        if self.lines:
            c.text(x, y - 3, "Tips:", 32, accent, "H")
            for line in self.lines:
                c.text(x + 112, y, line, 28, ink)
                y += 42
            y += 22
        c.text(x, y, f"Peeper Board Generator {VERSION_INFO}", 32, ink, "B")
        c.text(right, y + 8, IMAGE_COPYRIGHT, 23, muted, "B", align="right")
        c.text(x, y + 53, self.time, 24, muted)
        for i, line in enumerate(self.sources):
            c.text(right, y + 53 + i * 34, line, 24, muted, align="right")
