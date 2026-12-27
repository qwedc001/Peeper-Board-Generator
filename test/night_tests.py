"""Night 主题的分时曲线、头像刻度、单项指标与提交时间线。"""

from datetime import date, datetime
from io import BytesIO
from tempfile import TemporaryDirectory
from unittest import TestCase

from lxml import html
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

    def test_default_mark_matches_reference_stroke_and_alignment(self):
        with inspect_render() as pages:
            result = render_daily(long_board(3), self.config, target=date.today())
        logo = next(n for n in pages[0].nodes() if round(n.width) == 118 and round(n.height) == 118)
        self.assertEqual(round(logo.transform[-2]), 112)
        with Image.open(BytesIO(result.data)) as png:
            gray = png.convert("L")
            for left, top, right, bottom in [
                (135, 214, 148, 257),
                (164, 185, 178, 257),
                (194, 199, 207, 257),
            ]:
                region = gray.crop((left - 6, top - 6, right + 6, bottom + 6))
                box = region.point(lambda v: 255 if v > 160 else 0).getbbox()
                self.assertIsNotNone(box)
                self.assertEqual(
                    (box[0] + left - 6, box[1] + top - 6, box[2] + left - 6, box[3] + top - 6),
                    (left, top, right, bottom),
                )

    def test_tied_peak_marker_matches_the_reported_hour(self):
        user = UserData("李华", "1", 0)
        day = datetime(2026, 1, 3)
        rows = [
            SubmissionData(user, score, verdict, "1", "练习", int(day.replace(hour=hour).timestamp()))
            for hour, score, verdict in [(2, 100, "Accepted"), (17, 0, "Wrong Answer")]
        ]
        with inspect_render() as pages:
            render_daily(DailyJson(rows, []), self.config, target=day.date())
        doc = html.fromstring(pages[0].html)
        self.assertIn("17:00 – 17:59", doc.text_content())
        chart = doc.xpath('//svg[@class="chart"]')[0]
        step = (float(chart.get("width")) - 32) / 23
        total, passed = chart.xpath("./circle/@cx")
        self.assertAlmostEqual(float(total), 16 + 17 * step)
        self.assertAlmostEqual(float(passed), 16 + 2 * step)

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
