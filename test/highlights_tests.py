"""Check the text painted in each theme, including ties and incomplete data."""

import unittest
from datetime import date, timedelta
from itertools import pairwise
from unittest.mock import patch

from peeper import render_daily
from peeper.config import Config
from peeper.models import DailyJson, UserCardInfo
from peeper.models.verdict import ALIAS_MAP
from peeper.registry import get_view
from peeper.statistics.board import build_board
from peeper.views.canvas import Canvas
from peeper.views.fonts import DEFAULT
from peeper.views.garden import FONTS as GARDEN_FONTS
from peeper.views.highlights import highlights, peak_hour, spotlight
from peeper.views.misc.sections import _HourlyDistributionSection, _SubmitDetailSection
from peeper.views.night.board import _curves, _hourly_chart, _plot
from peeper.views.press import FONTS as PRESS_FONTS
from peeper.views.typography import Line
from test.lihua import lihua_sample
from test.preview import ROOT
from test.theme_tests import THEMES


class HighlightsTests(unittest.TestCase):
    def setUp(self):
        self.cfg = Config(str(ROOT), {"board_name": "测试", "id": "summary"})
        self.day = date.today() - timedelta(days=1)
        self.data = lihua_sample(self.day)

    def painted(self, draw):
        with patch.object(Line, "draw", autospec=True, side_effect=Line.draw) as paint:
            draw()
        return " ".join(call.args[0].text for call in paint.call_args_list)

    def test_full_board_highlights(self):
        for theme in ("misc", *THEMES):
            with self.subTest(theme=theme):
                text = self.painted(
                    lambda theme=theme: render_daily(
                        self.data, self.cfg, target=self.day, mode="full", theme=theme
                    )
                )
                for value in (
                    "昨日卷王天梯榜",
                    "昨日卷王",
                    "昨日最速通过",
                    "昨日最受欢迎的题目",
                    "Li Hua",
                    "历华",
                    "默契的游戏",
                    "00:00:04",
                    "简单计算器",
                    "17:00",
                    "23.08%",
                    "294AC",
                    "322WA",
                    "Top 5",
                ):
                    self.assertIn(value, text)
                self.assertNotIn("红色为通过", text)
                if theme != "misc":
                    self.assertLess(text.index("昨日卷王"), text.index("昨日最速通过"))
                    self.assertIn("力滑 8 题", text)

    def test_misc_breakdown_preserves_gutter_and_height(self):
        model = build_board(self.data, self.day, "full", "Accepted", 10, True)
        counts = model.stats.verdict_data["verdicts"]
        section = _SubmitDetailSection(self.cfg, 833, 0.3529, 75, counts, avg_score=51.09)
        block = section.str_verdict_detail
        self.assertEqual([line.text for line in block.lines], [
            "收到 75 个人的提交，其中包含 294AC, 322WA, 31TLE, 3MLE, 44RE,",
            "139CE",
        ])
        short = _SubmitDetailSection(self.cfg, 1, 1, 1, {"Accepted": 1})
        self.assertEqual(len(short.str_verdict_detail.lines), 1)
        self.assertGreater(block.line_height, short.str_verdict_detail.line_height)
        self.assertEqual(section.render(Canvas(1200, 450).image, 0, 0), section.get_height())

    def test_all_themes_wrap_complete_verdict_groups(self):
        counts = {name: 123456 for name in ALIAS_MAP.values()}
        expected = [f"123456{alias}" for alias in ALIAS_MAP]
        misc = _SubmitDetailSection(self.cfg, 1234560, 0.1, 75, counts)
        rows = misc.str_verdict_detail.lines
        self.assertGreater(len(rows), 1)
        self.assertTrue(all(line.width <= 1024 - 96 for line in rows))
        summary = " ".join(line.text for line in rows)
        self.assertEqual(summary, "收到 75 个人的提交，其中包含 " + ", ".join(expected))
        for row, following in pairwise(rows):
            self.assertTrue(row.text.endswith(","))
            trial = row.text + " " + following.text.split()[0]
            self.assertGreater(DEFAULT.layout(trial, "M", 28).width, 1024 - 96)
        model = build_board(self.data, self.day, "full", "Accepted", 10, True)
        model.stats.verdict_data["verdicts"] = counts
        for fonts in (DEFAULT, PRESS_FONTS, GARDEN_FONTS):
            with self.subTest(fonts=fonts.primary.name):
                groups = []
                for label, value in highlights(model, 1024, fonts).rows:
                    if label == "判题明细" or (groups and not label):
                        self.assertLessEqual(fonts.layout(value, "M", 26).width, 1024 - 184)
                        groups.append(value)
                    elif groups:
                        break
                self.assertGreater(len(groups), 1)
                self.assertEqual(" · ".join(groups).split(" · "), expected)

    def test_peak_rate_belongs_to_selected_hour(self):
        hourly = {"8": (1, 3), "17": (0, 3)}
        self.assertEqual(peak_hour(hourly), (17, 3, 0))
        detail = _HourlyDistributionSection._pack_hourly_detail(hourly)
        self.assertEqual((detail["hot_time"], detail["hot_ac"]), (17, 0))

    def test_tied_winner_and_other_modes(self):
        data = DailyJson(
            [row for row in self.data.submissions if row.verdict == "Accepted"][-2:], []
        )
        model = build_board(data, self.day, "full", "Accepted", 10, True)
        self.assertIn("00:00:04", spotlight(model).tie)
        self.assertEqual(spotlight(model).name, "历华")
        for mode, verdict in [
            ("now", "Accepted"),
            ("now", "Wrong Answer"),
            ("rank", "Accepted"),
        ]:
            model = build_board(self.data, self.day, mode, verdict, 10, True)
            rows = highlights(model, 1000).rows
            self.assertFalse(
                any("卷王" in label or "Top 5" in label for label, _ in rows)
            )
            if mode == "rank":
                self.assertFalse(rows)

    def test_rank_without_rating(self):
        for theme in ("misc", *THEMES):
            with self.subTest(theme=theme):
                info = UserCardInfo("Hydro", "李华", rank="No. 42")
                text = self.painted(
                    lambda theme=theme, info=info: get_view(theme, "user")(
                        self.cfg, info
                    ).render()
                )
                self.assertIn("No. 42", text)
                self.assertEqual(info.metrics, [])

    def test_no_acceptance_still_shows_stats(self):
        self.data.submissions = [
            s for s in self.data.submissions if s.verdict == "Wrong Answer"
        ]
        for theme in ("misc", *THEMES):
            with self.subTest(theme=theme):
                text = self.painted(
                    lambda theme=theme: render_daily(
                        self.data, self.cfg, target=self.day, mode="full", theme=theme
                    )
                )
                self.assertIn("322WA", text)
                self.assertNotIn("Never gonna give you up", text)

    def test_night_curves_share_scale_and_stay_ordered(self):
        for width in (1272, 1536, 1800):
            with self.subTest(width=width):
                canvas = Canvas(width, 756)
                with patch("peeper.views.night.board._plot", wraps=_plot) as plot:
                    _hourly_chart(canvas, {"0": (0.25, 8), "2": (1, 4), "23": (0, 2)})
                _, xs, totals, passed, peak = plot.call_args.args
                self.assertEqual((xs[0], xs[-1], peak), (134, width - 134, 8))
                self.assertEqual(totals, [8, 0, 4] + [0] * 20 + [2])
                self.assertEqual(passed, [2, 0, 4] + [0] * 21)
                self.assertGreater(
                    canvas.image.get_color(140, 544).a,
                    canvas.image.get_color(140, 601).a,
                )
        totals = [0, 10, 11, 20, 11, 0, 0, 6]
        passed = [0, 1, 11, 11, 9, 0, 0, 6]
        upper, lower = _curves(totals, passed)
        self.assertEqual(upper[::16], totals)
        self.assertEqual(lower[::16], passed)
        for i, (a, b) in enumerate(zip(upper, lower, strict=True)):
            self.assertLessEqual(b, a)
            for series, value in ((totals, a), (passed, b)):
                ends = series[i // 16 : i // 16 + 2]
                self.assertTrue(min(ends) <= value <= max(ends))

    def test_empty_night_chart_has_no_data_lines(self):
        canvas = Canvas(1200, 756)
        with patch.object(canvas, "line", wraps=canvas.line) as draw:
            labels = self.painted(lambda: _hourly_chart(canvas, {}))
        self.assertIn("暂无提交", labels)
        self.assertNotIn("峰值", labels)
        self.assertTrue(all(call.args[1] < 528 for call in draw.call_args_list))

    def test_table_headings_omit_units_including_continuations(self):
        for theme in ("misc", *THEMES):
            for mode, verdict in (("full", "AC"), ("now", "WA"), ("rank", "AC")):
                with (
                    self.subTest(theme=theme, mode=mode),
                    patch.object(
                        Line, "draw", autospec=True, side_effect=Line.draw
                    ) as draw,
                ):
                    render_daily(
                        self.data,
                        self.cfg,
                        target=self.day,
                        mode=mode,
                        verdict=verdict,
                        theme=theme,
                        limit=36,
                    )
                    labels = [call.args[0].text for call in draw.call_args_list]
                    self.assertFalse(
                        any(t.startswith("单位") or t in {"题", "次"} for t in labels)
                    )
                    self.assertIn(
                        "WA 排行榜" if verdict == "WA" else "题数排名", labels
                    )
                    if mode == "full" and theme == "press":
                        self.assertIn("昨日 OJ 总榜（续）", labels)

    def test_night_without_local_logo_does_not_reserve_logo_space(self):
        model = build_board(self.data, self.day, "full", "Accepted", 10, True)
        view = get_view("night", "daily")(self.cfg, model, "")
        with patch.object(Line, "draw", autospec=True, side_effect=Line.draw) as draw:
            view.render()
        title = next(
            call.args for call in draw.call_args_list if call.args[0].text == view.title
        )
        self.assertEqual(title[2], 92)
