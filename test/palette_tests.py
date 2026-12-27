"""Misc 配色数据、实际渐变方向、名片选色与主题提示。"""

import hashlib
from collections import Counter
from datetime import date, datetime
from io import BytesIO
from pathlib import Path
from shutil import copyfile
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from lxml import html
from PIL import Image

from peeper import render_daily, render_user_card
from peeper.config import Config
from peeper.models import DailyJson, UserCardInfo, UserCardSection
from peeper.models.view import BoardViewDataModel
from peeper.rendering import palette, renderer
from test.rendering import inspect_render, long_board


class PaletteTests(TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        (root / "data").mkdir()
        copyfile(Path(__file__).resolve().parents[1] / "data/tips.json", root / "data/tips.json")
        self.config = Config(str(root), {"board_name": "OJ", "theme": "night"})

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

    def test_three_stops_reverse_without_mutating_shared_palette(self):
        with patch.object(palette, "random") as rng, patch.object(renderer, "rand_tips", return_value="提示"):
            rng.choice.side_effect = lambda groups: groups[0]
            rng.randrange.side_effect = [0, 1, 0]
            samples = []
            for _ in range(3):
                with inspect_render() as pages:
                    image = render_daily(DailyJson([], []), self.config, target=date.today(), theme="misc")
                self.assertIn("#1 Omolon.", html.fromstring(pages[0].html).text_content())
                with Image.open(BytesIO(image.data)) as png:
                    # 中心和偏离对角线的右上取样点都在旧版椭圆渐变的中间色附近。
                    w, h = png.width - 64, png.height - 64
                    for point in ((png.width // 2, png.height // 2), (w - 8, 72)):
                        middle = png.getpixel(point)[:3]
                        for actual, expected in zip(middle, (192, 217, 250), strict=True):
                            self.assertAlmostEqual(actual, expected, delta=2)
                    self.assertEqual(png.getpixel((33, 33))[3], 0)
                    samples.append((png.getpixel((72, 72)), png.getpixel((w - 8, h - 8))))
            self.assertNotEqual(*samples[0])
            self.assertEqual(samples[0], samples[1][::-1])
            self.assertEqual(samples[0], samples[2])

    def test_one_choice_per_board_including_second_layout_pass(self):
        daily = long_board(2)
        daily.rankings[0].user.name, daily.rankings[1].user.name = "组🦊", "组🦆"
        with patch.object(palette, "random") as rng:
            rng.choice.side_effect = lambda groups: groups[7]
            rng.randrange.return_value = 1
            for mode in ("now", "full", "rank"):
                model = BoardViewDataModel(daily, date.today(), mode=mode)
                doc = html.fromstring(renderer.render_html("misc/board.html", self.config, model))
                self.assertIn("#8 Blue & Orange.", doc.find(".//footer").text_content())
                self.assertIn("--stops:#0085CA, #FD8112", doc.find(".//article").get("style"))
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
        card = UserCardInfo("OJ", "甲")
        clock = self.enterContext(patch.object(renderer, "datetime"))
        clock.now.return_value = datetime(2026, 1, 1)
        with patch.object(palette, "random") as rng, inspect_render() as pages:
            rng.choice.side_effect = lambda items: items[0]
            rng.randrange.return_value = 1
            automatic = render_user_card(card, self.config, theme="misc")
            self.assertIn("--color:#2D9EE0", pages[0].html)
            self.assertFalse(card.accent_color)
            for theme in ("night", "garden", "press"):
                render_user_card(card, self.config, theme=theme)
            self.assertEqual(rng.randrange.call_count, 1)
            self.assertEqual(rng.choice.call_count, 2)
        explicit = render_user_card(
            UserCardInfo("OJ", "甲", accent_color="#2D9EE0"), self.config, theme="misc"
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
                card = UserCardInfo("OJ", "甲", accent_color=color)
                with self.subTest(color=color), inspect_render() as pages:
                    render_user_card(card, self.config, theme="misc")
                    self.assertIn(f"--color:{expected}", pages[0].html)
                    self.assertEqual(card.accent_color, color)
            pick.assert_not_called()

    def test_rgba_keeps_text_alpha_and_fixed_panel_opacity(self):
        # 原版分别插值渐变颜色和透明度，评分底板则始终使用 36/255 的透明度。
        for color, end, title in (
            ("#f000", (154, 152, 152), (185, 210)),
            ("#ff000080", (204, 168, 168), (95, 125)),
            ("#ff0000", (254, 184, 184), (0, 2)),
        ):
            card = UserCardInfo(
                "Hydro",
                "USERNAME",
                accent_color=color,
                rating="2000",
                rank="No. 5",
                sections=[UserCardSection("详情", ["测试"])],
            )
            image = render_user_card(card, self.config, theme="misc")
            with self.subTest(color=color), Image.open(BytesIO(image.data)) as png:
                corner = png.getpixel((1400, png.height - 72))
                for actual, expected in zip(corner, (*end, 255), strict=True):
                    self.assertAlmostEqual(actual, expected, delta=3)
                green = png.getchannel("G")
                darkest = min(green.crop((128, 247, 718, 368)).getextrema())
                self.assertTrue(title[0] <= darkest <= title[1], darkest)
                contrast = green.getpixel((113, 620)) - green.getpixel((146, 620))
                self.assertAlmostEqual(contrast, 33, delta=3)

    def test_original_tip_follows_the_resolved_template(self):
        tip = "榜单的背景颜色来自 ui-gradients 项目，可以通过左下角的信息确定具体是什么颜色组。"
        model = BoardViewDataModel(DailyJson([], []), date.today())
        with patch("peeper.utils.random") as rng:
            rng.choice.side_effect = lambda tips: tip if tip in tips else tips[0]
            for theme in ("misc", "night", "garden", "press"):
                page = renderer.render_html(f"{theme}/board.html", self.config, model)
                self.assertEqual(tip in page, theme == "misc")
