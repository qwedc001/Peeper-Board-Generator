"""Regression cases shared by the board and user-card renderers."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import pixie
from easy_pixie import (
    FontFamily,
    StyledString,
    Text,
    apply_tint,
    calculate_height,
    calculate_width,
    template,
)
from easy_pixie.lines import Line
from easy_pixie.lines import draw_block as draw_text

from peeper.views import ROOT

DEFAULT = FontFamily()
PRESS_FONTS = template(ROOT / "press/press.xml").fonts
GARDEN_FONTS = template(ROOT / "garden/garden.xml").fonts


class TypographyTests(unittest.TestCase):
    def test_default_uses_native_weights_and_metrics(self):
        text = "榜单 Top 3 · 李华 35.29%"
        for weight, style in zip(
            "LRMBH", ("Light", "Regular", "Medium", "Bold", "Black")
        ):
            with self.subTest(weight=weight):
                line = DEFAULT.layout(text, weight, 36)
                native = StyledString(text, weight, 36).font
                self.assertEqual(
                    Path(line.font.typeface.file_path).name, f"Na1coSans-{style}.ttf"
                )
                self.assertEqual(line.font.typeface.ref, native.typeface.ref)
                self.assertEqual(line.width, native.layout_bounds(text).x)
                self.assertEqual(line.font.size, 36)

    def test_native_line_metrics_for_default_and_custom_fonts(self):
        for fonts in (DEFAULT, PRESS_FONTS, GARDEN_FONTS):
            with self.subTest(font=fonts):
                text = "昨日卷王 123 AC\n\n李华"
                block = fonts.styled(text, "M", 36, line_multiplier=1.3, padding_bottom=7)
                native = StyledString(
                    text, "M", 36, custom_font_path=block.font.typeface.file_path,
                    line_multiplier=1.3, padding_bottom=7,
                )
                self.assertEqual(block.height, native.height)
                line = block.lines[0]
                box = native.font.typeset(line.text).compute_bounds()
                self.assertEqual(line.ink_bounds(), (box.y, box.y + box.h))

    def test_long_platform_label_keeps_size_and_truncates(self):
        with patch.object(Line, "draw", autospec=True, side_effect=Line.draw) as paint:
            Text(
                "星河 OJ " * 20, size=32, width=220, font_family=GARDEN_FONTS,
                ink_align="top", font_weight="H", max_lines=1, line_height="em",
            ).render()
        line = paint.call_args.args[0]
        self.assertEqual(line.font.size, 32)
        self.assertTrue(line.text.endswith("…"))
        self.assertLessEqual(line.width, 220)

    def test_brush_is_independent(self):
        first = DEFAULT.layout("李华", "H", 64)
        smaller, size = DEFAULT.fit("100.00%", "H", 64, 160, number=True)
        self.assertLess(size, 64)
        self.assertEqual(first.font.size, 64)
        self.assertEqual(first.font.typeface.ref, smaller.font.typeface.ref)

    def test_logo_alpha_matches_original(self):
        logo = pixie.Image(256, 1)
        for i in range(256):
            logo.set_color(i, 0, pixie.Color(0, 1, 0, i / 255))
        tint = pixie.Color(0.2, 0.6, 1, 0.4)
        a = apply_tint(logo, tint)
        for i in range(256):
            self.assertEqual(a.get_color(i, 0).a, logo.get_color(i, 0).a)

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

    def test_heading_guides_survive_font_changes_and_shrinking(self):
        for fonts in (DEFAULT, GARDEN_FONTS):
            for title in ("当前题数排名", "今日当前HKD榜单"):
                for center in (False, True):
                    with self.subTest(font=fonts, title=title, center=center):
                        image = pixie.Image(680, 240)
                        label = Text(
                            title, font_family=fonts, font_weight="H", color="#fff",
                            size=86, width=600, ink_align="center" if center else "top", auto_size=True, max_lines=1, line_height="em",
                        )
                        label.draw(image, 10, 100)
                        line, _ = fonts.fit(title, "H", 86, 600, number=True)
                        _, bottom = line.align_ink(100, center=center)
                        rows = [
                            y for y in range(image.height)
                            if any(image.get_color(x, y).a for x in range(10, 620))
                        ]
                        guide = (rows[0] + rows[-1] + 1) / 2 if center else rows[0]
                        self.assertAlmostEqual(guide, 100, delta=1)
                        self.assertAlmostEqual(rows[-1] + 1, bottom, delta=1)

    def test_block_and_canvas_share_positions(self):
        text = "李华 3AC·33%"
        block = DEFAULT.styled(text, "H", 63)
        width = round(calculate_width(block))
        canvas = pixie.Image(500, 120)
        label = Text(text, size=63, font_weight="H", align="right", line_height="font")
        self.assertEqual(label.width, width)
        label.draw(canvas, 20, 10)
        image = pixie.Image(500, 120)
        draw_text(image, block, 20, 10)
        with TemporaryDirectory() as folder:
            a, b = Path(folder) / "block.png", Path(folder) / "canvas.png"
            image.write_file(str(a))
            canvas.write_file(str(b))
            self.assertTrue(a.read_bytes() == b.read_bytes())

    def test_long_handle_wrap_and_ellipsis(self):
        handle = "LiHua_0123456789_ABCDEFGHIJKLMNOPQRSTUVWXYZ"
        rows = DEFAULT.wrap_lines([handle], 992, 92, "H")
        self.assertEqual("".join(rows), handle)
        for row in rows:
            self.assertLessEqual(DEFAULT.layout(row, "H", 92).width, 992)
        line, _ = DEFAULT.fit(handle, "H", 63, 800)
        self.assertTrue(line.text.endswith("…"))
        self.assertTrue(handle.startswith(line.text[:-1]))
        self.assertLessEqual(line.width, 800)
        self.assertEqual(DEFAULT.fit(handle * 100, "H", 63, 800)[0].text, line.text)

    def test_middle_ellipsis_respects_tiny_widths_and_full_fit(self):
        text = "李华" * 12 + "_02"
        full = DEFAULT.layout(text, "B", 36).width
        dots = DEFAULT.layout("…", "B", 36).width
        for width, expected in ((0, ""), (dots - 1, ""), (dots, "…"), (full, text)):
            with self.subTest(width=width):
                line, _ = DEFAULT.fit(text, "B", 36, width, middle_ellipsis=True)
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
        line, size = DEFAULT.fit("100.00%", "H", 56, 215, number=True)
        self.assertLess(size, 56)
        self.assertLessEqual(line.width, 215)
        self.assertGreater(DEFAULT.layout(line.text, "H", size + 1).width, 215)
        self.assertEqual(line.text, "100.00%")

    def test_garden_badge_normalizes_spaces_before_fitting(self):
        with patch.object(Line, "draw", autospec=True, side_effect=Line.draw) as paint:
            Text(
                "Rating   1842    ·    排名   No. 7", size=34, font_weight="B",
                font_family=GARDEN_FONTS, width=590, auto_size=True, max_lines=1, line_height="em",
            ).render()
        line = paint.call_args.args[0]
        self.assertEqual(line.text, "Rating 1842 · 排名 No. 7")
        self.assertIn("ResourceHanRoundedCN", line.font.typeface.file_path)

    def test_easy_pixie_measures_displayed_lines(self):
        block = DEFAULT.styled(
            "李华\n\nLiHua_" + "123" * 30,
            "B",
            32,
            max_width=180,
            max_lines=3,
            padding_bottom=9,
        )
        self.assertIsInstance(block, StyledString)
        self.assertTrue(block.content.endswith("…"))
        self.assertIn("李华\n\n", block.content)
        self.assertEqual(
            calculate_width(block), max(line.width for line in block.lines)
        )
        self.assertEqual(calculate_height(block), 3 * block.line_height + 9)
        self.assertEqual(
            calculate_width([block, None, block]), 2 * calculate_width(block)
        )
        self.assertEqual(calculate_height([block, None, block]), 2 * block.height)

    def test_line_budget_and_hard_breaks(self):
        value = DEFAULT.styled("A\r\n\nB\nC", "M", 32, max_lines=3)
        self.assertEqual([line.text for line in value.lines], ["A", "", "B"])
        self.assertEqual(DEFAULT.wrap_lines(["A\n", "", "B"], 200, 32), ["A", "", "B"])

    def test_tip_does_not_orphan_punctuation(self):
        width = DEFAULT.layout("测试换行", "M", 28).width
        for mark in "。！？，":
            self.assertEqual(
                DEFAULT.wrap_lines(["测试换行" + mark], width, 28),
                ["测试换", "行" + mark],
            )

    def test_narrow_column_makes_progress(self):
        self.assertEqual(DEFAULT.wrap_lines(["中文A"], 1, 36), ["中", "文", "A"])
