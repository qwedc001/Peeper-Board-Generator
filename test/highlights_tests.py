"""Check the text painted in each theme, including ties and incomplete data."""

import unittest
from datetime import date, timedelta
from itertools import pairwise
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from xml.etree import ElementTree

import pixie
from easy_pixie import Chart, FontFamily, Text, template
from easy_pixie.lines import Line

from peeper import render_daily
from peeper.config import Config
from peeper.models import DailyJson, UserCardInfo, UserCardSection
from peeper.models.verdict import ALIAS_MAP
from peeper.registry import get_view
from peeper.statistics.board import build_board
from peeper.views import ROOT as VIEWS
from peeper.views.board_layout import BoardLayout
from peeper.views.providers.board_content import (
    highlights,
    hourly_series,
    peak_hour,
    spotlight,
)
from peeper.views.providers.board_sections import distribution, summary_fields
from test.lihua import lihua_sample
from test.preview import ROOT, long_board
from test.theme_layout_tests import GARDEN_FONTS, PRESS_FONTS, misc_blocks
from test.theme_tests import THEMES

DEFAULT = FontFamily()
THEME = template(VIEWS / "night/night.xml")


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

    def test_misc_width_tracks_xml_resources(self):
        path = Path(self.enterContext(TemporaryDirectory())) / "wide.xml"
        theme = ElementTree.parse(VIEWS / "misc/misc.xml")
        theme.find("Import").set("src", str(VIEWS / "components/footer.xml"))
        sizes = {"columnWidth": "1100", "columnGap": "40", "columnEnd": "12", "margin": "150"}
        for key, value in sizes.items():
            theme.find(f"Resources/Dimen[@name='{key}']").set("value", value)
        theme.write(path, encoding="utf-8")
        model = build_board(long_board(15), self.day, "rank", "Accepted", 15, True)
        with patch.object(Line, "draw", autospec=True, side_effect=Line.draw) as draw:
            image = BoardLayout(path, self.cfg, model, "").render()
        self.assertEqual(image.width, 2 * 1100 + 40 + 12 + 2 * 150)
        # 每列名次在列起点右侧 32 像素，十五行按 8 + 7 分栏。
        positions = [c.args[2] - 32 for c in draw.call_args_list if c.args[0].text in {"1", "9"}]
        self.assertEqual(positions, [150, 1290])
        self.assertEqual(image.width - positions[-1] - 1100, 150 + 12)

    def test_misc_breakdown_preserves_gutter_and_height(self):
        model = build_board(self.data, self.day, "full", "Accepted", 10, True)
        image, blocks = misc_blocks("Summary", stats=summary_fields(model.stats, "Accepted", "AC"))
        block = blocks[-1]
        self.assertEqual(
            [line.text for line in block.lines],
            [
                "收到 75 个人的提交，其中包含 294AC, 322WA, 31TLE, 3MLE, 44RE,",
                "139CE",
            ],
        )
        model.stats.verdict_data["verdicts"] = {"Accepted": 1}
        smaller, blocks = misc_blocks("Summary", stats=summary_fields(model.stats, "Accepted", "AC"))
        self.assertEqual(len(blocks[-1].lines), 1)
        self.assertEqual(block.line_height, blocks[-1].line_height)
        self.assertGreater(image.height, smaller.height)

    def test_all_themes_wrap_complete_verdict_groups(self):
        counts = {name: 123456 for name in ALIAS_MAP.values()}
        expected = [f"123456{alias}" for alias in ALIAS_MAP]
        model = build_board(self.data, self.day, "full", "Accepted", 10, True)
        model.stats.verdict_data["verdicts"] = counts
        _, blocks = misc_blocks("Summary", stats=summary_fields(model.stats, "Accepted", "AC"))
        rows = blocks[-1].lines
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
            with self.subTest(fonts=fonts):
                detail = next(d for d in highlights(model) if d["label"] == "判题明细")
                with patch.object(Line, "draw", autospec=True, side_effect=Line.draw) as draw:
                    Text(detail["items"], size=26, font_family=fonts,
                          separator=" · ", line_height=46).render(width=1024 - 184)
                groups = [call.args[0].text for call in draw.call_args_list]
                for call in draw.call_args_list:
                    self.assertLessEqual(call.args[0].width, 1024 - 184)
                self.assertGreater(len(groups), 1)
                self.assertEqual(" · ".join(groups).split(" · "), expected)

    def test_sparse_distribution_keeps_hour_positions(self):
        bars = distribution({"17": (0.5, 4), "8": (1, 2)})["bars"]
        self.assertEqual(len(bars), 24)
        self.assertEqual(bars[8], {"total": 0.5, "accepted": 0.5})
        self.assertEqual(bars[17], {"total": 1, "accepted": 0.5})
        self.assertEqual(sum(bar["total"] for bar in bars), 1.5)
        self.assertEqual(distribution({}), {"bars": [], "caption": ""})

    def test_peak_rate_belongs_to_selected_hour(self):
        hourly = {"8": (1, 3), "17": (0, 3)}
        self.assertEqual(peak_hour(hourly), (17, 3, 0))
        self.assertIn("17:00 - 17:59", distribution(hourly)["caption"])
        self.assertIn("0.00%", distribution(hourly)["caption"])

    def test_tied_winner_and_other_modes(self):
        data = DailyJson([row for row in self.data.submissions if row.verdict == "Accepted"][-2:], [])
        model = build_board(data, self.day, "full", "Accepted", 10, True)
        self.assertIn("00:00:04", spotlight(model).tie)
        self.assertEqual(spotlight(model).name, "历华")
        for mode, verdict in [
            ("now", "Accepted"),
            ("now", "Wrong Answer"),
            ("rank", "Accepted"),
        ]:
            model = build_board(self.data, self.day, mode, verdict, 10, True)
            rows = highlights(model)
            self.assertFalse(any("卷王" in row["label"] or "Top 5" in row["label"] for row in rows))
            if mode == "rank":
                self.assertFalse(rows)

    def test_rank_without_rating(self):
        for theme in ("misc", *THEMES):
            with self.subTest(theme=theme):
                info = UserCardInfo("Hydro", "李华", rank="No. 42")
                text = self.painted(
                    lambda theme=theme, info=info: get_view(theme, "user")(self.cfg, info).render()
                )
                self.assertIn("No. 42", text)
                self.assertEqual(info.metrics, [])

    def test_no_acceptance_still_shows_stats(self):
        self.data.submissions = [s for s in self.data.submissions if s.verdict == "Wrong Answer"]
        for theme in ("misc", *THEMES):
            with self.subTest(theme=theme):
                text = self.painted(
                    lambda theme=theme: render_daily(
                        self.data, self.cfg, target=self.day, mode="full", theme=theme
                    )
                )
                self.assertIn("322WA", text)
                self.assertNotIn("Never gonna give you up", text)

    def test_night_card_nested_rows_and_literal_data(self):
        card = get_view("night", "user")
        info = UserCardInfo(
            "Hydro",
            "@row.name<&>",
            rating="1876",
            metrics=[(f"指标{i}", str(i)) for i in range(5)],
            sections=[
                UserCardSection(
                    "最近提交", ["A · Accepted · B", "", "C · Wrong Answer · D"],
                    ["Accepted", "", "Wrong Answer"],
                ),
                UserCardSection("", ["@item.label", "末行"]),
            ],
        )
        text = self.painted(lambda: card(self.cfg, info).render())
        for value in (
            info.handle,
            "1876",
            "指标0",
            "指标4",
            "Accepted",
            "Wrong Answer",
            "@item.label",
            "末行",
        ):
            self.assertEqual(text.count(value), 1, value)
        other = UserCardInfo("Hydro", "新用户")
        text = self.painted(lambda: card(self.cfg, other).render())
        self.assertIn("新用户", text)
        self.assertNotIn("指标", text)
        self.assertNotIn("最近提交", text)

    def test_night_board_and_card_share_template(self):
        with patch.object(THEME, "inflate", wraps=THEME.inflate) as build:
            render_daily(self.data, self.cfg, target=self.day, mode="full", theme="night")
            info = UserCardInfo("Hydro", "李华")
            get_view("night", "user")(self.cfg, info).render()
        board, card = build.call_args_list
        self.assertEqual(board.args[1]["model"].target, self.day)
        self.assertNotIn("view", board.args[1])
        self.assertIs(card.args[1]["info"], info)
        self.assertEqual([call.args[0] for call in build.call_args_list], ["BoardView", "UserCardView"])

    def test_night_curves_share_scale_and_stay_ordered(self):
        for width in (1272, 1536, 1800):
            with self.subTest(width=width):
                canvas = pixie.Image(width, 756)
                series = hourly_series([(0.25, 8), (0, 0), (1, 4)] + [(0, 0)] * 20 + [(0, 2)])
                (chart,) = THEME.inflate("Hourly", {"series": series}).children
                self.assertEqual(chart.series["总提交"], (8, 0, 4) + (0,) * 20 + (2,))
                self.assertEqual(chart.series["通过"], (2, 0, 4) + (0,) * 21)
                self.assertEqual(chart.labels, [f"{hour:02}" for hour in range(24)])
                chart.measure(width - 236).draw(canvas, 118, 520)
                for x, y in ((134, 528), (width - 135, 612)):
                    self.assertGreater(canvas.get_color(x, y).a, 0.5)
                self.assertGreater(
                    canvas.get_color(140, 544).a,
                    canvas.get_color(140, 601).a,
                )

    def test_empty_night_chart_has_no_data_lines(self):
        with patch.object(Chart, "_plot") as draw:
            labels = self.painted(lambda: THEME.render("Hourly", {"series": hourly_series([])}, width=1008))
        self.assertIn("暂无提交", labels)
        self.assertNotIn("峰值", labels)
        draw.assert_not_called()

    def test_table_headings_omit_units_including_continuations(self):
        for theme in ("misc", *THEMES):
            for mode, verdict in (("full", "AC"), ("now", "WA"), ("rank", "AC")):
                with (
                    self.subTest(theme=theme, mode=mode),
                    patch.object(Line, "draw", autospec=True, side_effect=Line.draw) as draw,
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
                    self.assertFalse(any(t.startswith("单位") or t in {"题", "次"} for t in labels))
                    self.assertIn("WA 排行榜" if verdict == "WA" else "题数排名", labels)
                    if mode == "full" and theme == "press":
                        self.assertIn("昨日 OJ 总榜（续）", labels)

    def test_night_reserves_dynamic_logo_space_without_file(self):
        model = build_board(self.data, self.day, "full", "Accepted", 10, True)
        view = get_view("night", "daily")(self.cfg, model, "")
        with patch.object(Line, "draw", autospec=True, side_effect=Line.draw) as draw:
            view.render()
        title = next(call.args for call in draw.call_args_list if call.args[0].text == view.provider.title)
        self.assertEqual(title[2], 96 + int(view.views.resources["dimen.logo"]) + 6)
