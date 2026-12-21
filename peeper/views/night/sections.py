"""Palette, dimensions and artwork shared by the board and user card."""

from peeper.views.base import MISC_MARGIN, VERTICAL_MARGIN, Frame

INK = "#0B1220"
PANEL = "#111F32"
RULE = "#253950"
WHITE = "#EAF2FF"
MUTED = "#A3BAD0"
MINT = "#52E5B7"
AMBER = "#FFBB55"
FRAME = Frame(INK, VERTICAL_MARGIN)
CORNER_RADIUS = 88
ART_WIDTH = 1200
MARGIN = MISC_MARGIN
WIDTH = 1080 + 2 * MARGIN
SPAN = WIDTH - MARGIN * 2
ROW = 79


def draw_skyline(c, *, scale=0.74):
    # The city occupies the right half of the original artwork.
    c.right_art(_skyline, ART_WIDTH, 328, INK, inset=MARGIN, top=43, scale=scale)


def _skyline(c):
    # Layer the moon, two ridges, city and finally a foreshortened track.
    c.circle(968, 145, 122, "#112439")
    c.circle(968, 145, 104, "#17364A")
    c.circle(968, 145, 84, "#A1FFE1")
    for y in (142, 155, 171, 190):
        c.rect(880, y, 176, (y - 120) / 10, "#17364A")
    for x, y in [(684, 96), (818, 63), (1088, 92), (1144, 44), (779, 141)]:
        c.polygon([(x - 85, y + 24), (x + 5, y - 4), (x, y)], "#456780")
        c.circle(x, y - 2, 3, WHITE)
    c.polygon(
        [
            (600, 245),
            (754, 172),
            (840, 201),
            (935, 173),
            (1010, 204),
            (1132, 145),
            (1200, 159),
            (1200, 254),
        ],
        "#284761",
    )
    c.polygon(
        [
            (572, 252),
            (717, 211),
            (830, 226),
            (940, 204),
            (1012, 216),
            (1200, 174),
            (1200, 264),
        ],
        "#18344E",
    )
    for i, h in enumerate(
        (22, 37, 23, 86, 55, 66, 25, 45, 41, 22, 14, 21, 29, 60, 42, 83, 132, 88, 45)
    ):
        x = 670 + i * 28
        c.rect(x, 254 - h, 30, h, INK)
        if h >= 80:
            c.rect(x + 12, 230 - h, 3, 25, RULE)
            c.circle(x + 13, 230 - h, 3, AMBER)
        for j in range(1, h // 11):
            color = AMBER if (j + i) % 7 == 0 else "#3C7483"
            c.rect(x + 5 + (i + j) % 2 * 10, 254 - h + 10 * j, 7, 4, color)
    c.rect(564, 254, 636, 66, INK)
    c.polygon([(940, 243), (968, 243), (1200, 315), (634, 315)], PANEL)
    for x, dx, color in [
        (580, 36, "#2A5564"),
        (635, 18, MINT),
        (855, 12, WHITE),
        (1060, 10, WHITE),
        (1174, 23, MINT),
    ]:
        tip = 954 + (x - 954) / 18
        c.polygon([(tip, 243), (tip + 2, 243), (x + dx, 315), (x, 315)], color)
    for y in (257, 275, 303):
        for x in (954 - (y - 243) * 4.6, 954 + (y - 243) * 3.5):
            c.rect(x, y, 6 + (y - 243) / 4, 4, AMBER)
