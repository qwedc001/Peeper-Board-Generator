"""Test the HTML contract without network access or PNG encoding."""

from datetime import date, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

from jinja2 import ChoiceLoader, DictLoader
from lxml import html

from peeper import render_daily
from peeper.config import Config
from peeper.models import DailyJson, UserCardInfo
from peeper.models.view import BoardViewDataModel
from peeper.registry import THEMES, discover_themes, get_view
from peeper.rendering import renderer
from peeper.themes import BaseTheme, register_theme
from peeper.themes.base import card_fields
from peeper.rendering.renderer import render_html
from tests.rendering import long_board


class TestTemplates(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.config = Config(
            {"board_name": "合成 OJ", "handler": "Hydro", "id": "demo", "url": "https://example.invalid",
             "credentials": {"uname": "demo", "password": "EXCLUDE_ME"}}
        )

    def board(self, daily, **kwargs):
        model = BoardViewDataModel(data=daily, target=date.today(), **kwargs)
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
            self.assertEqual(get_view("board", "rank").template, "board/board.html")
            self.assertEqual(get_view("card", "user").template, "card/user_card.html")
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
            image = render_daily(
                DailyJson(submissions=[], rankings=[]), self.config, target=date.today(), theme="example"
            )
        self.assertEqual(image.width, 464)

    def test_explicit_binding_can_add_fields_and_fallback_keeps_misc(self):
        class Headline(BaseTheme):
            def fields(self, model, context):
                return {"headline": f"{context.source} · {model.summary.total}"}

        path = "custom/board.html"
        env = renderer._templates
        loader = DictLoader({path: "<h1>{{ headline }}</h1>"})
        with (
            patch.dict("peeper.themes._BINDINGS"),
            patch.dict(THEMES, custom={"daily": path}),
            patch.object(env, "loader", loader),
        ):
            register_theme("custom", Headline())
            with self.assertRaisesRegex(ValueError, "已注册"):
                register_theme("custom", Headline())
            model = BoardViewDataModel(data=DailyJson(submissions=[], rankings=[]), target=date.today())
            page = render_html(get_view("custom", "daily"), self.config, model)
            self.assertIn("合成 OJ · 0", page)
            self.assertEqual(get_view("custom", "user").options, ("accent_color",))

    def test_standalone_entry_uses_its_own_font_or_the_default(self):
        env = renderer.template_environment(DictLoader({}))
        source = "{% set canvas_width = 400 %}<p>独立主题</p>"
        engine = Mock()
        for setup, expected in [
            ('{% set font_family = "SourceHanSerifCN" %}', "SourceHanSerifCN"),
            ("", "Na1coSans"),
            ('{% set text = typography("ResourceHanRoundedCN") %}', "ResourceHanRoundedCN"),
        ]:
            with self.subTest(expected=expected):
                renderer.template_page(env.from_string(setup + source), {}, engine)
                engine.select_font.assert_called_once_with(expected)
                engine.reset_mock()

    def test_card_fields_trim_input_without_rewriting_it(self):
        card = UserCardInfo(platform_name="OJ", handle="甲", timeline=[" ", " UID 17 "], social=[" a@b.c ", ""])
        fields = card_fields(card)
        self.assertEqual(fields["timeline"], ("UID 17",))
        self.assertEqual(fields["social"], ("a@b.c",))
        self.assertEqual(card.timeline, [" ", " UID 17 "])

    def test_history_and_attribution_appear_once_with_builtin_tip(self):
        data = long_board(3)
        data.fallback_at = datetime(2024, 6, 2, 0, 1)
        for mode in ("full", "rank"):
            doc = self.board(data, mode=mode)
            text = doc.find("body").text_content()
            self.assertEqual(text.count("次日快照"), 1)
            self.assertEqual(text.count("Peeper Board Generator"), 1)
            self.assertNotIn("EXCLUDE_ME", text)
        data.fallback_at = None
        data.snapshot_at = datetime(2024, 6, 1, 23, 58)
        self.assertIn("Ranking observed at 2024/06/01 23:58:00", self.board(data).text_content())

    def test_every_theme_preserves_independent_warnings(self):
        history = long_board(2)
        history.incomplete = history.estimated = True
        history.fallback_at = datetime(2024, 6, 2, 0, 1)
        today = long_board(2)
        today.estimated = today.incomplete = True
        today.snapshot_at = datetime(2024, 6, 2, 12, 35)
        for name in ("misc", "garden", "horizon", "press"):
            with self.subTest(theme=name):
                def text(data, **options):
                    model = BoardViewDataModel(data=data, target=date.today(), **options)
                    doc = html.fromstring(render_html(f"{name}/board.html", self.config, model))
                    return doc.find("body").text_content()

                full = text(history, mode="full")
                for label in ("提交记录未覆盖全天", "次日", "2024-06-02 00:01", "估算"):
                    self.assertEqual(full.count(label), 1, label)
                now = text(today)
                self.assertIn("提交记录可能不完整", now)
                self.assertNotIn("滞后", now)
                self.assertEqual(now.count("估算"), 1)
                observed = long_board(2)
                self.assertNotIn("估算", text(observed))
                wa = text(DailyJson(submissions=[], rankings=[], incomplete=True), verdict="Wrong Answer")
                self.assertEqual(wa.count("提交记录可能不完整"), 1)

    def test_card_escapes_text_and_untrusted_style_values(self):
        card = UserCardInfo(
            platform_name="OJ",
            handle="<script>danger()</script>",
            accent_color="red; background:url(https://example.invalid)",
            rank="No. 5",
        )
        source = render_html("misc/user_card.html", self.config, card)
        doc = html.fromstring(source)
        self.assertEqual(doc.find(".//h1").text_content(), card.handle)
        self.assertFalse(doc.xpath("//script"))
        self.assertNotIn("example.invalid", source)
        self.assertNotIn("EXCLUDE_ME", source)
