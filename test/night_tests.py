"""Night 主题的分时曲线、头像刻度、单项指标与提交时间线。"""

from datetime import datetime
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
from test.rendering import inspect_render


class NightTests(TestCase):
    def setUp(self):
        self.config = Config(
            self.enterContext(TemporaryDirectory()), {"board_name": "Demo OJ", "theme": "night"}
        )

    def test_hourly_curves_share_the_scale_and_keep_the_last_tick(self):
        hour = datetime(2026, 1, 3, 9)
        user = UserData("李华", "1", 0)
        rows = [
            SubmissionData(user, 100, verdict, str(i), "练习", int(hour.timestamp()))
            for i, verdict in enumerate(("Accepted", "Wrong Answer", "Wrong Answer"))
        ]
        with inspect_render() as pages:
            result = render_daily(DailyJson(rows, []), self.config, target=hour.date())
        ticks = [
            run.text for node in pages[0].nodes() if 760 <= node.transform[-1] < 800 for run in node.runs
        ]
        self.assertEqual(ticks, ["00", "03", "06", "09", "12", "15", "18", "21", "23"])
        with Image.open(BytesIO(result.data)) as png:
            # 九点总提交 3 次、通过 1 次。两条曲线共用 764px 的零线和 112px 的量程。
            self.assertEqual(png.getpixel((559, 652))[:3], (126, 166, 218))
            self.assertEqual(png.getpixel((559, 727))[:3], (82, 229, 183))
            self.assertEqual(png.getpixel((821, 764))[:3], (82, 229, 183))

    def test_portrait_initial_and_single_metric_alignment(self):
        card = UserCardInfo("Hydro", "李华", rating="1500", metrics=[("AC 率", "100%")])
        with inspect_render() as pages:
            result = render_user_card(card, self.config)
        runs = {run.text: (node, run) for node in pages[0].nodes() for run in node.runs}
        portrait, initial = runs["李"]
        self.assertAlmostEqual(portrait.transform[-2] + initial.x + initial.width / 2, 252, delta=1)
        for value in ("1500", "100%"):
            node, run = runs[value]
            self.assertAlmostEqual(node.transform[-2] + run.x + run.width, 1179, delta=1)
        with Image.open(BytesIO(result.data)) as png:
            self.assertEqual(png.getpixel((252, 494))[:3], (82, 229, 183))
            self.assertEqual(png.getpixel((349, 550))[:3], (255, 187, 85))

    def test_timeline_skips_empty_lines_without_changing_verdicts(self):
        section = UserCardSection("最近提交", ["甲", "", "乙"], ["Wrong Answer", "", "Accepted"])
        card = UserCardInfo("Hydro", "李华", sections=[section])
        result = render_user_card(card, self.config)
        with Image.open(BytesIO(result.data)) as png:
            self.assertEqual(png.getpixel((144, 875))[:3], (163, 186, 208))
            self.assertEqual(png.getpixel((144, 945))[:3], (82, 229, 183))
