"""Test the HTML contract without network access or PNG encoding."""

from datetime import date, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from jinja2 import ChoiceLoader, DictLoader
from lxml import html

from peeper import render_daily
from peeper.config import Config
from peeper.models import DailyJson, SubmissionData, UserCardInfo, UserData
from peeper.models.view import BoardViewDataModel
from peeper.registry import THEMES, discover_themes, get_view
from peeper.rendering import renderer
from peeper.rendering.renderer import render_html
from test.rendering import long_board


class TestTemplates(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.config = Config(
            str(self.root), {"board_name": "合成 OJ", "credentials": {"password": "EXCLUDE_ME"}}
        )

    def board(self, daily, **kwargs):
        model = BoardViewDataModel(daily, date.today(), **kwargs)
        return html.fromstring(render_html("misc/board.html", self.config, model))

    def test_only_theme_templates_are_discovered_and_missing_entries_fall_back(self):
        for folder, entry in (
            ("board", "board.html"),
            ("card", "user_card.html"),
            ("shared", "board.html"),
            ("_disabled", "board.html"),
            ("empty", "style.css"),
        ):
            directory = self.root / folder
            directory.mkdir()
            (directory / entry).touch()
        themes = discover_themes(self.root)
        self.assertEqual(set(themes), {"board", "card"})
        with patch.dict(THEMES, themes):
            self.assertEqual(get_view("board", "rank"), "board/board.html")
            self.assertEqual(get_view("card", "user"), "card/user_card.html")
            self.assertEqual(get_view("card", "daily"), get_view("misc", "daily"))
            self.assertEqual(get_view("board", "user"), get_view("misc", "user"))

    def test_independent_theme_controls_its_own_canvas(self):
        # A theme can choose a width without touching the renderer or supplying Python code.
        name = "example/board.html"
        source = """
            {% extends "shared/base.html" %}
            {% set canvas_width = 464 %}
            {% block styles %}article { width: 400px; height: 80px; background: #fff; }{% endblock %}
            {% block content %}<article>{{ board.title }}</article>{% endblock %}
        """
        env = renderer._templates
        loader = ChoiceLoader([DictLoader({name: source}), env.loader])
        with patch.object(env, "loader", loader), patch.dict(THEMES, example={"daily": name}):
            image = render_daily(DailyJson([], []), self.config, target=date.today(), theme="example")
        self.assertEqual((image.width, image.height), (464, 144))

    def test_empty_denominator_and_zero_verdict_count_are_distinct(self):
        data = DailyJson([], [])
        empty = self.board(data, verdict="Wrong Answer")
        self.assertEqual(empty.xpath("//dt/text()"), ["提交总数"])
        self.assertEqual(empty.xpath("//dd/text()"), ["0"])
        data.submissions.append(SubmissionData(UserData("甲", "1", 0), 100, "Accepted", "1", "题", 0))
        zero = self.board(data, verdict="Wrong Answer")
        self.assertEqual(zero.xpath("//dt/text()"), ["提交总数", "WA 占比（0 次）"])
        self.assertEqual([v.text_content() for v in zero.xpath("//dd")], ["1", "0.00"])

    def test_history_and_attribution_appear_once_without_tip_file(self):
        data = long_board(3)
        data.fallback_at = datetime(2024, 6, 2, 0, 1)
        for mode in ("full", "rank"):
            doc = self.board(data, mode=mode)
            text = doc.find("body").text_content()
            self.assertEqual(text.count("次日本地缓存"), 1)
            self.assertEqual(text.count("Peeper Board Generator"), 1)
            self.assertNotIn("Tips", text)
            self.assertNotIn("EXCLUDE_ME", text)
        data.fallback_at = None
        data.snapshot_at = datetime(2024, 6, 1, 23, 58)
        self.assertIn("Data cutoff 2024/06/01 23:58:00", self.board(data).text_content())

    def test_same_second_winners_do_not_claim_exclusive_first_place(self):
        rows = [
            SubmissionData(UserData(name, name, 0), 100, "Accepted", "1", "练习", 123)
            for name in ("Bob", "Alice")
        ]
        model = BoardViewDataModel(DailyJson(rows, []), date.today(), mode="full")
        self.assertEqual(model.champion.user.uid, model.first_ac.user.uid)
        for theme in ("misc", "press", "night", "garden"):
            with self.subTest(theme=theme):
                doc = html.fromstring(render_html(f"{theme}/board.html", self.config, model))
                text = doc.find("body").text_content()
                self.assertNotIn("率先通过", text)
                self.assertIn("并列第一", text)

    def test_hourly_passed_counts_use_one_scale_even_for_small_bars(self):
        user = UserData("甲", "1", 0)
        rows = []
        for hour, total, passed in [(8, 1, 1), (9, 500, 5), (10, 5, 5), (11, 30, 0)]:
            at = int(datetime(2026, 1, 3, hour).timestamp())
            for i in range(total):
                verdict = "Accepted" if i < passed else "Wrong Answer"
                rows.append(SubmissionData(user, 100, verdict, str(i), "题", at))
        model = BoardViewDataModel(DailyJson(rows, []), date(2026, 1, 3))
        for theme, scale in (("press", 112), ("garden", 104)):
            with self.subTest(theme=theme):
                doc = html.fromstring(render_html(f"{theme}/board.html", self.config, model))
                if theme == "press":
                    bars = doc.xpath('//figure/svg/g/rect[@fill="var(--accent)"]/@height')
                    heights = [float(value) for value in bars]
                else:
                    stems = doc.xpath('//figure/svg/g/path[@stroke="var(--ink)"]/@d')
                    heights = [float(value.split("V-")[1]) for value in stems]
                self.assertEqual(len(heights), 3)
                self.assertLess(heights[0], heights[1])
                self.assertAlmostEqual(heights[1], 5 * scale / 500)
                self.assertEqual(heights[1], heights[2])

    def test_card_escapes_text_and_untrusted_style_values(self):
        card = UserCardInfo(
            "OJ",
            "<script>danger()</script>",
            accent_color="red; background:url(https://example.invalid)",
            rank="No. 5",
        )
        source = render_html("misc/user_card.html", self.config, card)
        doc = html.fromstring(source)
        self.assertEqual(doc.find(".//h1").text_content(), card.handle)
        self.assertFalse(doc.xpath("//script"))
        self.assertNotIn("example.invalid", source)
        self.assertNotIn("EXCLUDE_ME", source)
        self.assertIn("No. 5", doc.find("body").text_content())

    def test_chart_keeps_24_hours_and_full_statistics_without_ac(self):
        user = UserData("甲", "1", 0)
        rows = [SubmissionData(user, 0, result, "1", "题", 0) for result in ("Wrong Answer", "Unknown Error")]
        doc = self.board(DailyJson(rows, []), mode="full")
        self.assertEqual(len(doc.xpath('//svg[@class="chart"]/g')), 24)
        self.assertEqual(doc.xpath('//span[@class="verdict"]/text()'), ["1WA,", "1其他"])
        self.assertIn("0.00%", doc.find("body").text_content())
        self.assertNotIn("最速通过", doc.find("body").text_content())
