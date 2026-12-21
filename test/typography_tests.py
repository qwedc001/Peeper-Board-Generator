"""Regression cases shared by the board and user-card renderers."""

import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

import pixie

from peeper.views.canvas import Canvas
from peeper.views.fonts import (
    DEFAULT,
    OUTFIT,
    RESOURCE_HAN_ROUNDED_CN,
    SARASA_UI_SC,
    Font,
)
from peeper.views.typography import calculate_width, draw_text


class TypographyTests(unittest.TestCase):
    def test_font_composition_does_not_mutate_family_or_default(self):
        # Changing one weight on a new family cannot affect the global presets.
        family = replace(SARASA_UI_SC, bold=SARASA_UI_SC.heading)
        plain = Font(primary=family)
        mixed = Font(primary=family, latin=OUTFIT)
        self.assertFalse(hasattr(family, "latin"))
        self.assertEqual(len(plain.layout("中A", "B", 36).runs), 1)
        chinese, latin = mixed.layout("中A", "B", 36).runs
        self.assertEqual(chinese.face.file_path, str(SARASA_UI_SC.path("H")))
        self.assertEqual(latin.face.file_path, str(OUTFIT.path("B")))
        self.assertNotEqual(chinese.face.file_path, DEFAULT.face("B").file_path)

    def test_mixed_font_uses_primary_for_whole_word_with_missing_glyph(self):
        primary = DEFAULT.face("M")
        companion = Mock(spec=pixie.Typeface)
        companion.has_glyph.side_effect = lambda code: code != ord("x")
        with patch.object(Font, "faces", return_value=(primary, companion)):
            line = DEFAULT.layout("中文Ax", "M", 40)
        self.assertEqual([run.text for run in line.runs], ["中", "文", "Ax"])
        self.assertTrue(all(run.face is primary for run in line.runs))
        self.assertEqual(
            [call.args[0] for call in companion.has_glyph.call_args_list],
            [ord("A"), ord("x")],
        )

    def test_missing_companion_uses_theme_primary(self):
        family = RESOURCE_HAN_ROUNDED_CN
        mixed = Font(family, replace(OUTFIT, bold="missing-bold.ttf"))
        with self.assertLogs("peeper.views.fonts", "WARNING"):
            line = mixed.layout("榜A", "B", 36)
        self.assertEqual(len(line.runs), 1)
        self.assertEqual(line.runs[0].face.file_path, str(family.path("B")))
        self.assertEqual(line.width, Font(family).layout("榜A", "B", 36).width)
        self.assertEqual(len(mixed.layout("榜A", "M", 36).runs), 2)

    def test_body_compensates_for_enlarged_latin_glyphs(self):
        for size in (26, 28):
            runs = DEFAULT.layout("收75AC", "M", size).runs
            self.assertEqual(Path(runs[0].face.file_path).name, "SarasaUiSC-Regular.ttf")
            for run in runs[1:]:
                self.assertGreater(run.size, size)
                self.assertEqual(Path(run.face.file_path).name, "Outfit-Light.ttf")
        self.assertEqual(OUTFIT.path("R").name, "Outfit-Regular.ttf")
        self.assertEqual(OUTFIT.path("H").name, "Outfit-SemiBold.ttf")

    def test_bold_mixed_labels_keep_latin_and_cjk_weights(self):
        for size, label in (
            (20, "生成时间 12:00"),
            (26, "过题 Top 5"),
            (28, "排名 No. 1"),
            (36, "WA 占比（322 次）"),
            (40, "附加练习 4-1"),
        ):
            with self.subTest(label=label):
                line = DEFAULT.layout(label, "B", size)
                for run in line.runs:
                    expected = "Outfit-Regular.ttf" if run.text.isascii() else "SarasaUiSC-SemiBold.ttf"
                    self.assertEqual(Path(run.face.file_path).name, expected)
                self.assertEqual(DEFAULT.fit(label, "B", size, line.width)[0].text, label)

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
        line, _ = DEFAULT.fit(handle, "H", 63, 800)
        self.assertEqual(line.text, "LiHua_0123456789_A…")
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
        self.assertEqual(size, 47)
        self.assertLessEqual(line.width, 215)
        self.assertGreater(DEFAULT.layout(line.text, "H", size + 1).width, 215)
        self.assertEqual("".join(run.text for run in line.runs), "100.00%")

    def test_garden_badge_normalizes_spaces_before_fitting(self):
        c = Canvas(600, 100, fonts=Font(RESOURCE_HAN_ROUNDED_CN))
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
            side_effect=lambda p: face if p == DEFAULT.primary.path("M") else None,
        ):
            line = DEFAULT.layout("李华123", "H", 40)
            self.assertTrue(all(run.face is face for run in line.runs))
            self.assertIs(Font(OUTFIT).face("H"), face)
        with (
            patch("peeper.views.fonts._load", return_value=None),
            self.assertRaises(FileNotFoundError),
        ):
            DEFAULT.styled("李华", "M", 32)
