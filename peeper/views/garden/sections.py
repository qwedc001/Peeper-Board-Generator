"""Palette, dimensions and artwork shared by the board and user card."""

from itertools import pairwise
from math import cos, pi, sin, tau

from peeper.views.base import CONTENT_MARGIN, Frame

PAPER = "#FAF6E9"
INK = "#183D32"
FERN = "#41654E"
MOSS = "#72945D"
SAGE = "#C2D296"
RUST = "#B6422D"
RULE = "#D6DBC4"
GOLD = "#F6BF54"
FRAME = Frame(INK, 112)
CORNER_RADIUS = 88
WIDTH = 1120
LEFT = TOP = CONTENT_MARGIN
RIGHT = WIDTH - LEFT
ROW = 76


def _leaf(c, x, y, dx, dy, color, *, veined=False):
    # Bend the midrib and taper both edges towards the stem and tip.
    def point(t, offset=0):
        bow = 0.09 * sin(pi * t) + offset
        return x + dx * t - dy * bow, y + dy * t + dx * bow

    samples = [i / 24 for i in range(25)]
    c.polygon(
        [point(t, 0.21 * sin(t * pi) ** 0.8) for t in samples]
        + [point(t, -0.18 * sin(t * pi) ** 0.8) for t in reversed(samples)],
        color,
    )
    if veined:
        for a, b in pairwise(samples[:22]):
            c.line(*point(a), *point(b), INK, 2)
        for i in range(1, 6):
            t = i / 8
            for side in (-1, 1):
                c.line(
                    *point(t),
                    *point(t + 0.17, side * 0.15 * sin((t + 0.17) * pi)),
                    INK,
                    1.6,
                )


def _flower(c, x, y, radius, color):
    # Slightly irregular lobes and two rings of contrasting pollen.
    outline = []
    for i in range(168):
        a = tau * i / 168
        r = radius * (0.53 + 0.45 * abs(sin(3.5 * a)) ** 0.44 + 0.03 * sin(17 * a))
        outline.append((x + r * cos(a), y + r * sin(a)))
    c.polygon(outline, color)
    if radius > 40:
        for i in range(21):
            a = tau * (i + 0.5) / 21
            c.line(
                x, y, x + radius * cos(a) * 0.63, y + radius * sin(a) * 0.63, RUST, 2
            )
    c.circle(x, y, radius * 0.35, GOLD)
    c.circle(x, y, radius * 0.18, INK)
    if radius > 40:
        for i in range(15):
            a = tau * i / 15
            c.circle(x + radius * 0.27 * cos(a), y + radius * 0.27 * sin(a), 2.4, INK)


def _bouquet(c):
    for x, y, dx, dy, color in [
        (936, 303, -203, -138, MOSS),
        (935, 299, 167, -195, SAGE),
        (902, 195, -167, -143, SAGE),
        (898, 163, 99, -152, MOSS),
        (1008, 308, 101, -69, MOSS),
        (843, 317, -181, -65, SAGE),
        (882, 320, -140, -16, FERN),
        (928, 311, 154, -90, FERN),
    ]:
        _leaf(c, x, y, dx, dy, color, veined=True)
    for end in [(882, 145), (1031, 93), (733, 198)]:
        c.line(932, 326, *end, SAGE, 4)
    _flower(c, 1031, 93, 50, PAPER)
    _flower(c, 733, 198, 39, GOLD)
    _flower(c, 882, 145, 100, "#F07750")
    for x, y, r in [
        (675, 120, 5),
        (699, 134, 8),
        (709, 105, 4),
        (853, 37, 5),
        (1100, 190, 7),
    ]:
        c.circle(x, y, r, GOLD)
