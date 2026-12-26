"""Rank bars must remain comparable across columns without replacing the score."""

import unittest
from datetime import date
from unittest.mock import patch

from easy_pixie import Painter, Text, blocks
from easy_pixie.lines import Line

from peeper import render_daily
from peeper.config import Config
from test.preview import ROOT, long_board

BAR_COLORS = {
    "press": {"#BD302619", "#191D200E"},
    "night": {"#BD8748", "#30786E"},
    "garden": {"#F6DDC0", "#DEE8CD"},
}


class TestProgress(unittest.TestCase):
    def draw(self, theme, scores, separate):
        bars = []
        values = []
        rect, measure = Painter.rectangle, Text.measure

        def record_rect(c, bounds, color, radius=0):
            x, _, w, h = bounds
            if theme == "night":
                self.assertNotIn(color, {"#60432B", "#163C43", "#2C2930"})
                self.assertNotEqual((h, color), (9, "#253950"), "Old segmented track")
            if color in BAR_COLORS[theme]:
                if theme == "garden":
                    self.assertEqual(radius, min(w, h) / 2)
                else:
                    self.assertEqual(radius, 0)
                    self.assertEqual(h, 66 if theme == "press" else 4)
                if w > 0:
                    bars.append((c.x + x, w))
            rect(c, bounds, color, radius)

        def record_label(label, *args, **kwargs):
            box = measure(label, *args, **kwargs)
            if label.minimum and not label.options["ink_align"]:
                paint = box.paint

                def record_score(image, x, y):
                    with patch.object(Line, "draw", autospec=True, side_effect=Line.draw) as drawn:
                        paint(image, x, y)
                    values.append(drawn.call_args.args[0].text)

                box.paint = record_score
            return box

        daily = long_board(len(scores))
        for row, score in zip(daily.rankings, scores, strict=True):
            row.accepted = str(score)
        cfg = Config(str(ROOT), {"board_name": "测试", "id": "progress"})
        with (
            patch.object(Text, "measure", record_label),
            patch.object(Painter, "rectangle", record_rect),
        ):
            render_daily(
                daily,
                cfg,
                target=date.today(),
                mode="rank",
                theme=theme,
                separate_columns=separate,
                limit=100,
            )
        self.assertEqual(values, list(map(str, scores if any(scores) else scores[:4])))
        return bars

    def test_one_scale_for_entire_table(self):
        for theme in BAR_COLORS:
            for count, separate, columns in (
                (15, False, 1),
                (15, True, 2),
                (30, True, 3),
            ):
                with self.subTest(theme=theme, columns=columns):
                    scores = [120000] + [60000 - i // 3 for i in range(count - 2)] + [0]
                    bars = self.draw(theme, scores, separate)
                    self.assertEqual(len({x for x, _ in bars}), columns)
                    for (_, width), score in zip(bars, scores[:-1], strict=True):
                        self.assertAlmostEqual(width / bars[0][1], score / scores[0])

    def test_misc_gradient_bars_have_round_ends(self):
        cfg = Config(str(ROOT), {"board_name": "测试", "id": "progress"})
        with patch.object(
            blocks, "draw_gradient_rect", wraps=blocks.draw_gradient_rect
        ) as fill:
            render_daily(
                long_board(30), cfg, target=date.today(), mode="rank", theme="misc"
            )
        bars = [call for call in fill.call_args_list if len(call.args) == 5]
        self.assertTrue(bars)
        for call in bars:
            _, loc, _, _, radius = call.args
            self.assertEqual(radius, min(loc.width, loc.height) / 2)

    def test_short_bars_keep_their_proportion(self):
        for theme in BAR_COLORS:
            with self.subTest(theme=theme):
                full, short = self.draw(theme, [100, 1], True)
                self.assertAlmostEqual(short[1], full[1] / 100)

    def test_zero_and_empty(self):
        for theme in BAR_COLORS:
            for scores in ([], [0, 0], [0] * 15):
                with self.subTest(theme=theme, count=len(scores)):
                    self.assertEqual(self.draw(theme, scores, True), [])
