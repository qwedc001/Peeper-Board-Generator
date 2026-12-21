"""Data and drawing contracts shared by the three opt-in board themes."""

import tempfile
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

import pixie

from peeper import render_daily
from peeper.config import Config
from peeper.models import DailyJson, RankingData, UserData
from peeper.registry import get_view
from peeper.statistics.board import build_board
from peeper.views.canvas import Canvas
from test.lihua import lihua_profile, lihua_sample, preview_tips
from test.preview import sample

THEMES = ("press", "night", "garden")


class ThemeTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.cfg = Config(str(self.folder), {"board_name": "星河 OJ"})
        self.day = date.today() - timedelta(days=1)
        self.data = sample(self.day)

    def test_readme_lihua_sample(self):
        model = build_board(lihua_sample(self.day), self.day, "full", "Accepted", 10, True)
        stats = model.stats
        self.assertEqual((stats.users_submitted, stats.total_submits, len(stats.total_board)), (75, 833, 71))
        self.assertEqual((round(stats.avg_score, 2), round(100 * stats.ac_rate, 2)), (51.09, 35.29))
        self.assertEqual(stats.play_of_the_oj, "Li Hua")
        self.assertEqual(stats.popular_problem, ("简单计算器", 10))
        self.assertEqual(stats.first_ac.user.name, "历华")
        self.assertEqual(stats.hourly_data["17"][1], 104)
        self.assertEqual([row["user"] for row in stats.top_five], ["Li Hua", "笠划", "黎哗", "例铧", "厉骅", "力滑"])

    def test_preview_tips_and_card(self):
        tips = preview_tips(4)
        self.assertEqual(len(set(tips)), 4)
        self.assertTrue(all(tips))
        card = lihua_profile(lihua_sample(self.day))
        self.assertEqual(dict(card.metrics)["通过题目"], "170")
        self.assertEqual(dict(card.metrics)["昨日提交"], "12")
        self.assertEqual(len(card.sections[0].lines), 3)

    def test_configuration_and_explicit_override(self):
        self.cfg.set_config("theme", "garden")
        for theme in THEMES:
            with self.subTest(theme=theme):
                self.assertIsNot(get_view(theme, "user"), get_view("misc", "user"))
                self.assertIsNot(get_view(theme, "daily"), get_view("misc", "daily"))
                self.assertIs(get_view(theme, "rank"), get_view(theme, "daily"))
        selected = render_daily(self.data, self.cfg, target=self.day, mode="full")
        explicit = render_daily(self.data, self.cfg, target=self.day, mode="full", theme="night")
        self.assertNotEqual(selected.width, explicit.width)
        self.assertEqual(self.cfg.get_config()["theme"], "garden")

    def test_rank_rows_stars_ties_and_history(self):
        self.data.fallback_at = datetime(2026, 1, 2, 10)
        model = build_board(self.data, self.day, "full", "Accepted", 10, True)
        for theme in THEMES:
            view = get_view(theme, "daily")(self.cfg, model, "")
            self.assertEqual(view.title, "昨日卷王天梯榜")
            self.assertIn("次日快照", view.note)
            daily, cumulative = view.tables
            self.assertEqual([row.rank for row in daily.rows[:6]], [1, 2, 3, 4, 4, 6])
            self.assertEqual([row.value for row in daily.rows[:3]], [12, 9, 8])
            self.assertTrue(view.has_stars)
            self.assertTrue(cumulative.rows[2].unrated)
            self.assertEqual(cumulative.rows[3].rank, 3)

    def test_verdict_count_includes_rows_beyond_top_ten(self):
        for row in self.data.submissions:
            row.verdict = "Wrong Answer"
        model = build_board(self.data, date.today(), "now", "Wrong Answer", 5, True)
        model.estimated = True
        for theme in THEMES:
            view = get_view(theme, "daily")(self.cfg, model, "")
            self.assertEqual(len(view.tables), 1)
            self.assertEqual(view.tables[0].title, "WA 排行榜")
            self.assertIn("100.00%", view.note)
            self.assertIn(str(len(self.data.submissions)), view.note)
            self.assertEqual(view.title, "今日当前WA榜单")
            self.assertGreater(view.render().height, 0)

    def test_empty_and_full_png(self):
        self.cfg.set_config("board_name", "长站点名 " * 100)
        self.data.submissions[0].user.name = "long_name\n测试" * 50
        for theme in THEMES:
            for mode, verdict in [("full", "AC"), ("rank", "AC"), ("now", "WA")]:
                with self.subTest(theme=theme, mode=mode):
                    image = render_daily(
                        DailyJson([], []), self.cfg, target=self.day, mode=mode, verdict=verdict, theme=theme
                    )
                    self.assertGreater(image.height, 0)
            full = render_daily(self.data, self.cfg, target=self.day, mode="full", theme=theme)
            output = str(self.folder / f"{theme}.png")
            full.write_file(output)
            decoded = pixie.read_image(output)
            self.assertEqual((decoded.width, decoded.height), (full.width, full.height))

    def test_large_tie_and_starred_accounts(self):
        rankings = [RankingData(UserData(f"选手 {i}", str(i), 0), "50", "1", i < 110) for i in range(220)]
        model = build_board(DailyJson([], rankings), self.day, "rank", "Accepted", 100, True)
        for theme in THEMES:
            view = get_view(theme, "rank")(self.cfg, model, "")
            (table,) = view.tables
            self.assertEqual(table.omitted, 0)
            self.assertEqual(len(table.rows), 10)
            self.assertEqual([table.rows[i].count for i in (2, 7)], [106, 106])
            self.assertEqual(table.columns, 1)
            self.assertTrue(table.rows[0].unrated)
            self.assertFalse(table.rows[-1].unrated)
            self.assertGreater(view.render().height, 0)

    def test_full_percentage_is_not_truncated(self):
        c = Canvas(240, 120, "#fff")
        with patch.object(c, "_paint_line", wraps=c._paint_line) as label:
            drawn = c.number(0, 0, "100.00%", 56, "#111", width=232)
        self.assertLessEqual(drawn, 232)
        line = label.call_args.args[0]
        self.assertEqual("".join(run.text for run in line.runs), "100.00%")
        self.assertGreater(label.call_args.args[2], 0)

    def test_text_respects_pixel_budget(self):
        c = Canvas(240, 120, "#ffffff")
        self.assertEqual(c.text(0, 0, "不可放下", 32, "#111", width=1), 0)
        self.assertLessEqual(c.text(200, 20, "abc中文" * 200, 36, "#111", width=160, align="right"), 160)
