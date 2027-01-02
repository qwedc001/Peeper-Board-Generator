"""主题配色、渐变方向、名片选色与主题提示。"""

import hashlib
from collections import Counter
from datetime import date, datetime
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from lxml import html

from peeper import render_user_card
from peeper.config import Config
from peeper.models import DailyJson, UserCardInfo
from peeper.models.view import BoardViewDataModel
from peeper.rendering import renderer
from peeper.themes import RenderContext, get_view
from peeper.themes.misc import palette
from tests.rendering import inspect_render, long_board


class PaletteTests(TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        self.config = Config({"board_name": "OJ", "theme": "horizon"})

    def test_horizon_scene_follows_render_time_on_boards_and_cards(self):
        board = BoardViewDataModel(data=DailyJson(submissions=[], rankings=[]), target=date(2025, 12, 31))
        card = UserCardInfo(platform_name="OJ", handle="甲")
        clock = self.enterContext(patch.object(renderer, "datetime"))
        for start, end, scene in (
            (0, 5, "night"), (5, 7, "dawn"), (7, 17, "day"), (17, 19, "dusk"), (19, 24, "night"),
        ):
            for hour, minute in ((start, 0), (end - 1, 59)):
                clock.now.return_value = datetime(2026, 1, 1, hour, minute)
                for entry, model in (("board", board), ("user_card", card)):
                    with self.subTest(entry=entry, hour=hour, minute=minute):
                        page = renderer.render_html(f"horizon/{entry}.html", self.config, model)
                        self.assertIn(f'data-scene="{scene}"', page)

    def test_original_catalog_and_numbers(self):
        # 旧项目锁定版本中 ui-gradient.json 的 SHA-256，忽略检出时的换行符差异。
        data = Path(palette.__file__).with_name("ui-gradient.json").read_text(encoding="utf-8")
        self.assertEqual(
            hashlib.sha256(data.encode()).hexdigest(),
            "438285ca1c8dba5687160f790c42efe3f8feb22a98ca3017f62067344a0e58c2",
        )
        groups = palette.gradients()
        self.assertEqual(Counter(len(g.colors) for g in groups), {2: 352, 3: 44})
        self.assertEqual(groups[125].name, "#126 Facebook Messenger")
        self.assertEqual(groups[-1].name, "#396 KurdLab")
        for index, group in enumerate(groups, 1):
            self.assertTrue(group.name.startswith(f"#{index} "))
            for color in group.colors:
                self.assertRegex(color, r"^#[0-9a-fA-F]{6}$")

    def test_render_context_controls_both_board_and_card_randomness(self):
        board = BoardViewDataModel(data=long_board(2), target=date.today())
        card = UserCardInfo(platform_name="OJ", handle="甲")
        daily = get_view("misc", "daily")
        user = get_view("misc", "user")

        def colors(context):
            return daily.bind(board, context).values["palette"], user.bind(card, context).values["accent"]

        seed = 18
        expected = Random(seed)
        gradient, accent = palette.pick_gradient(expected), palette.pick_accent(expected)
        with patch.object(palette, "random") as global_rng:
            self.assertEqual(
                colors(RenderContext(source="OJ", now=datetime.now(), rng=Random(seed))), (gradient, accent)
            )
            rng = Random(seed)
            state = rng.getstate()
            fixed = {"gradient": 2, "accent_color": "#0072FF"}
            self.assertEqual(colors(RenderContext(source="OJ", now=datetime.now(), options=fixed, rng=rng)),
                             (palette.gradients()[1], "#0072FF"))
            self.assertEqual(rng.getstate(), state)
            self.assertFalse(global_rng.mock_calls)

    def test_three_stops_reverse_without_mutating_shared_palette(self):
        original = palette.gradients()[0]
        with patch.object(palette, "random") as rng:
            rng.choice.return_value = original
            rng.randrange.side_effect = [0, 1, 0]
            self.assertEqual(palette.pick_gradient(), original)
            self.assertEqual(palette.pick_gradient().colors, original.colors[::-1])
            self.assertEqual(palette.pick_gradient(), original)

    def test_one_choice_per_board_including_second_layout_pass(self):
        daily = long_board(2)
        daily.rankings[0].user.name, daily.rankings[1].user.name = "组🦊", "组🦆"
        with patch.object(palette, "random") as rng:
            rng.choice.side_effect = lambda groups: groups[7]
            rng.randrange.return_value = 1
            for mode in ("now", "full", "rank"):
                model = BoardViewDataModel(data=daily, target=date.today(), mode=mode)
                doc = html.fromstring(renderer.render_html("misc/board.html", self.config, model))
                self.assertIn("(UID 0)", doc.text_content())
            self.assertEqual(rng.choice.call_count, 3)
            self.assertEqual(rng.randrange.call_count, 3)

    def test_card_filters_brightness_and_saturation_and_retries(self):
        gray = palette.Gradient("gray", ("#000000", "#808080"))
        trio = palette.Gradient("trio", ("#ffff00", "#ffffff", "#1a4590"))
        with patch.object(palette, "pick_gradient", side_effect=[gray, trio]) as pick:
            self.assertEqual(palette.pick_accent(), "#1a4590")
            self.assertEqual(pick.call_count, 2)
        with patch.object(palette, "pick_gradient", return_value=gray) as pick:
            self.assertEqual(palette.pick_accent(), "#2F80ED")
            self.assertEqual(pick.call_count, 12)

    def test_card_uses_a_vivid_stop_from_the_shared_catalog(self):
        card = UserCardInfo(platform_name="OJ", handle="甲")
        clock = self.enterContext(patch.object(renderer, "datetime"))
        clock.now.return_value = datetime(2026, 1, 1)
        with patch.object(palette, "random") as rng, inspect_render() as pages:
            rng.choice.side_effect = lambda items: items[0]
            rng.randrange.return_value = 1
            automatic = render_user_card(card, self.config, theme="misc")
            self.assertIn("--color:#2D9EE0", pages[0].html)
            self.assertFalse(card.accent_color)
            for theme in ("horizon", "garden", "press"):
                render_user_card(card, self.config, theme=theme)
            self.assertEqual(rng.randrange.call_count, 1)
            self.assertEqual(rng.choice.call_count, 2)
        explicit = render_user_card(
            UserCardInfo(platform_name="OJ", handle="甲", accent_color="#2D9EE0"), self.config, theme="misc"
        )
        self.assertEqual(automatic.data, explicit.data)

    def test_explicit_card_colors_take_precedence(self):
        with patch.object(palette, "pick_gradient") as pick:
            for color, expected in (
                ("abc", "#aabbcc"),
                ("#1234", "#11223344"),
                ("fe5623", "#fe5623"),
                ("#aabbccdd", "#aabbccdd"),
            ):
                card = UserCardInfo(platform_name="OJ", handle="甲", accent_color=color)
                with self.subTest(color=color), inspect_render() as pages:
                    render_user_card(card, self.config, theme="misc")
                    self.assertIn(f"--color:{expected}", pages[0].html)
                    self.assertEqual(card.accent_color, color)
            pick.assert_not_called()

    def test_original_tip_follows_the_resolved_template(self):
        tip = "榜单的背景颜色来自 ui-gradients 项目，可以通过左下角的信息确定具体是什么颜色组。"
        model = BoardViewDataModel(data=DailyJson(submissions=[], rankings=[]), target=date.today())
        with patch("peeper.utils.random") as rng:
            rng.choice.side_effect = lambda tips: tip if tip in tips else tips[0]
            for theme in ("misc", "horizon", "garden", "press"):
                page = renderer.render_html(f"{theme}/board.html", self.config, model)
                self.assertEqual(tip in page, theme == "misc")
