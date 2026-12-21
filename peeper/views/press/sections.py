"""Palette, dimensions and artwork shared by the board and user card."""

from peeper.views.base import CONTENT_MARGIN, Frame
from peeper.views.canvas import Canvas

PAPER, INK, RED = "#F8F3E6", "#191D20", "#BD3026"
MUTED, RULE = "#605D55", "#BEB8A8"
FRAME = Frame(PAPER, 116, side=12)
CORNER_RADIUS = 0
WIDTH, MARGIN = 1200, CONTENT_MARGIN
RIGHT = WIDTH - MARGIN
SPAN = RIGHT - MARGIN
GUTTER = 54
ROW = 66


def _sprinter(c: Canvas, x, y):
    """A cut-paper runner crossing the sun, drawn in a 190 by 154 box."""
    c.circle(x + 104, y + 77, 76, RED)
    for i, length in enumerate((72, 95, 80, 60)):
        c.rect(x + 95 - length, y + 58 + 13 * i, length, 6, PAPER)
    c.circle(x + 135, y + 36, 13, INK)
    for points in (
        [
            (44, 62),
            (78, 33),
            (124, 48),
            (143, 72),
            (176, 49),
            (145, 87),
            (136, 87),
            (117, 68),
            (92, 89),
            (129, 94),
            (133, 106),
            (100, 149),
            (113, 110),
            (67, 103),
            (60, 93),
            (100, 53),
            (79, 45),
        ],
        [(63, 88), (41, 109), (0, 112), (44, 122), (83, 98)],
    ):
        c.polygon([(x + u, y + v) for u, v in points], INK)


def _checkers(c, x, y):
    for i in range(8):
        for j in range(3):
            if (i + j) % 2 == 0:
                c.rect(x + i * 12, y + j * 12, 12, 12, INK)


def _rule(c, y):
    c.rect(MARGIN, y, c.image.width - 2 * MARGIN, 7, INK)
    c.rect(MARGIN, y + 12, c.image.width - 2 * MARGIN, 2, INK)
