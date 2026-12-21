"""Regression cases shared by the board and user-card renderers."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import pixie

from peeper.views.canvas import Canvas
from peeper.views.fonts import DEFAULT, OUTFIT, RESOURCE_HAN_ROUNDED_CN
from peeper.views.typography import calculate_width, draw_text, fit


class TypographyTests(unittest.TestCase):
    def test_mixed_ink_alignment(self):
        centres = []
        for char in "李3A":
            image = pixie.Image(120, 120)
            line = DEFAULT.layout(char, "H", 63)
            line.draw(image, 10, 10, pixie.Color(1, 1, 1, 1))
            rows = [
                y
                for y in range(image.height)
                if any(image.get_color(x, y).a for x in range(image.width))
            ]
            centres.append((rows[0] + rows[-1]) / 2)
        self.assertLessEqual(max(centres) - min(centres), 3)

    def test_block_and_canvas_share_positions(self):
        text = "李华 3AC·33%"
        block = DEFAULT.styled(text, "H", 63)
        self.assertEqual(calculate_width(block), 462)
        self.assertEqual(
            [round(run.x) for run in block.lines[0].runs],
            [0, 63, 141, 182, 298, 326, 369, 412],
        )
        canvas = Canvas(500, 120)
        self.assertEqual(
            canvas.text(482, 10, text, 63, "#000", "H", align="right"), 462
        )
        image = pixie.Image(500, 120)
        draw_text(image, block, 20, 10)
        with TemporaryDirectory() as folder:
            a, b = Path(folder) / "block.png", Path(folder) / "canvas.png"
            image.write_file(str(a))
            canvas.image.write_file(str(b))
            self.assertTrue(a.read_bytes() == b.read_bytes())

    def test_long_handle_wrap_and_ellipsis(self):
        handle = "LiHua_0123456789_ABCDEFGHIJKLMNOPQRSTUVWXYZ"
        rows = DEFAULT.wrap_lines([handle], 992, 92, "H")
        self.assertEqual(rows, ["LiHua_0123456789_", "ABCDEFGHIJKLMN", "OPQRSTUVWXYZ"])
        line, _ = fit(DEFAULT, handle, "H", 63, 800)
        self.assertEqual(line.text, "LiHua_0123456789_A…")
        self.assertLessEqual(line.width, 800)
        self.assertEqual(fit(DEFAULT, handle * 100, "H", 63, 800)[0].text, line.text)

    def test_middle_ellipsis_respects_tiny_widths_and_full_fit(self):
        text = "李华" * 12 + "_02"
        full = DEFAULT.layout(text, "B", 36).width
        dots = DEFAULT.layout("…", "B", 36).width
        for width, expected in ((0, ""), (dots - 1, ""), (dots, "…"), (full, text)):
            with self.subTest(width=width):
                line, _ = fit(DEFAULT, text, "B", 36, width, middle_ellipsis=True)
                self.assertEqual(line.text, expected)
                self.assertLessEqual(line.width, width)

    def test_wrap_keeps_words_and_newlines(self):
        block = DEFAULT.styled(
            "继续挑战 Dynamic Programming 练习赛。\n\n李华", "M", 32, max_width=260
        )
        self.assertEqual(
            [line.text for line in block.lines],
            ["继续挑战", "Dynamic", "Programming", "练习赛。", "", "李华"],
        )
        self.assertLessEqual(calculate_width(block), 260)

    def test_percentage_fits_without_removing_digits(self):
        line, size = fit(DEFAULT, "100.00%", "H", 56, 215, number=True)
        self.assertEqual(size, 47)
        self.assertLessEqual(line.width, 215)
        self.assertGreater(DEFAULT.layout(line.text, "H", size + 1).width, 215)
        self.assertEqual("".join(run.text for run in line.runs), "100.00%")

    def test_garden_badge_normalizes_spaces_before_fitting(self):
        c = Canvas(600, 100, fonts=RESOURCE_HAN_ROUNDED_CN)
        with patch.object(c, "_paint_line", wraps=c._paint_line) as paint:
            c.number(
                0, 0, "Rating   1842    ·    排名   No. 7", 34, "#000", "B", width=590
            )
        line = paint.call_args.args[0]
        self.assertEqual(line.text, "Rating 1842 · 排名 No. 7")
        self.assertEqual(len(line.runs), 1)

    def test_renderer_never_requests_library_fonts(self):
        with patch("easy_pixie.StyledString.__init__", side_effect=AssertionError):
            canvas = Canvas(400, 200)
            canvas.number(10, 10, "100.00%", 56, "#111", width=215)
            block = DEFAULT.styled("昨日榜单 Rating 1833", "B", 32)
            draw_text(canvas.image, block, 10, 100)

    def test_local_fallback_and_missing_default(self):
        face = DEFAULT.face("M")
        with patch(
            "peeper.views.fonts._load",
            side_effect=lambda p: face if p == DEFAULT.path("M") else None,
        ):
            line = DEFAULT.layout("李华123", "H", 40)
            self.assertTrue(all(run.face is face for run in line.runs))
            self.assertIs(OUTFIT.face("H"), face)
        with (
            patch("peeper.views.fonts._load", return_value=None),
            self.assertRaises(FileNotFoundError),
        ):
            DEFAULT.styled("李华", "M", 32)
