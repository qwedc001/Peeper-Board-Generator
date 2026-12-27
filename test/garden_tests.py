"""Garden 的分时植株、榜首花标和名片时间线。"""

from datetime import date, datetime
from io import BytesIO
from tempfile import TemporaryDirectory
from unittest import TestCase

from PIL import Image

from peeper import render_daily, render_user_card
from peeper.config import Config
from peeper.models import (
    DailyJson,
    SubmissionData,
    UserCardInfo,
    UserCardSection,
    UserData,
)
from test.rendering import inspect_render, long_board


class GardenTests(TestCase):
    def setUp(self):
        self.config = Config(
            self.enterContext(TemporaryDirectory()),
            {"board_name": "Demo OJ", "theme": "garden"},
        )

    def test_hourly_stems_show_acceptance_and_mark_the_peak(self):
        hour = datetime(2026, 1, 3, 9)
        user = UserData("李华", "1", 0)
        rows = [
            SubmissionData(user, 100, verdict, str(i), "练习", int(hour.timestamp()))
            for i, verdict in enumerate(("Accepted", "Wrong Answer", "Wrong Answer"))
        ]
        with inspect_render() as pages:
            image = render_daily(
                DailyJson(rows, []), self.config, target=hour.date(), verdict="WA"
            )
        title = next(r for r in pages[0].runs() if r.text == "今日当前WA榜单")
        self.assertEqual(round(title.width), 600)
        with Image.open(BytesIO(image.data)) as png:
            # 九点峰值的叶片为锈红色，深色茎段占底部三分之一，八点无提交。
            self.assertEqual(png.getpixel((497, 709))[:3], (182, 66, 45))
            self.assertEqual(png.getpixel((488, 766))[:3], (194, 210, 150))
            self.assertEqual(png.getpixel((488, 807))[:3], (24, 61, 50))
            self.assertEqual(png.getpixel((446, 819))[:3], (171, 183, 152))

    def test_leader_name_and_score_paint_above_the_progress_bar(self):
        image = render_daily(
            long_board(30), self.config, target=date(2026, 1, 3), mode="rank", limit=30
        )
        with Image.open(BytesIO(image.data)) as png:
            self.assertEqual(png.getpixel((110, 577))[:3], (238, 196, 163))
            self.assertEqual(png.getpixel((420, 590))[:3], (246, 221, 192))
            for box in ((177, 555, 440, 607), (449, 555, 559, 607)):
                colors = png.crop(box).convert("RGB").getcolors(2048)
                self.assertIn((182, 66, 45), {color for _, color in colors})

    def test_card_balances_metrics_and_skips_blank_timeline_entries(self):
        value = "9" * 54
        card = UserCardInfo(
            "Hydro",
            "李华",
            metrics=[("积分", value)] + [(f"第{i}项", str(i)) for i in range(1, 5)],
            sections=[UserCardSection("最近提交", ["甲", " ", "乙"])],
        )
        with inspect_render() as pages:
            image = render_user_card(card, self.config)
        self.assertIn(value, "".join(r.text for r in pages[0].runs()))
        with Image.open(BytesIO(image.data)) as png:
            # 无头像时保留主花。五项指标均分为三列和两列。
            self.assertEqual(png.getpixel((915, 259))[:3], (246, 191, 84))
            self.assertEqual(png.getpixel((425, 488))[:3], (214, 219, 196))
            self.assertEqual(png.getpixel((592, 630))[:3], (214, 219, 196))
            self.assertEqual(png.getpixel((113, 842))[:3], (182, 66, 45))
            self.assertEqual(png.getpixel((113, 907))[:3], (114, 148, 93))
