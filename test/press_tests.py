"""赛点晨报的分栏、报头与人物专刊。"""

from datetime import datetime
from io import BytesIO
from tempfile import TemporaryDirectory
from unittest import TestCase

from PIL import Image

from peeper import render_daily, render_user_card
from peeper.config import Config
from peeper.models import SubmissionData, UserCardInfo, UserCardSection
from test.rendering import inspect_render, long_board


class PressTests(TestCase):
    def setUp(self):
        self.config = Config(
            self.enterContext(TemporaryDirectory()), {"board_name": "Demo OJ", "theme": "press"}
        )

    def test_short_tables_pair_only_when_columns_enabled(self):
        data = long_board(2)
        at = datetime(2026, 1, 1, 9)
        for row in data.rankings:
            data.submissions.append(SubmissionData(row.user, 100, "Accepted", "1", "练习题", int(at.timestamp())))

        with inspect_render() as pages:
            image = render_daily(data, self.config, target=at.date())
            render_daily(data, self.config, target=at.date(), separate_columns=False)

        for page, expected in zip(pages, [(671, 1148), (104, 1405)], strict=True):
            boxes = {r.text: n.transform[-2:] for n in page.nodes() for r in n.runs}
            self.assertEqual(boxes["今日过题数"], (104, 1148))
            self.assertEqual(boxes["题数排名"], expected)
            self.assertIn("星期四", boxes)
        with Image.open(BytesIO(image.data)) as png:
            # 双线报头、红日和九点的全通过柱。
            self.assertEqual(png.getpixel((110, 150))[:3], (25, 29, 32))
            self.assertEqual(png.getpixel((110, 157))[:3], (248, 243, 230))
            self.assertEqual(png.getpixel((208, 187))[:3], (189, 48, 38))
            self.assertEqual(png.getpixel((812, 700))[:3], (189, 48, 38))

    def test_portrait_initial_and_numbered_contact_section(self):
        card = UserCardInfo(
            "Hydro",
            "李华",
            rank="No. 101",
            social=["lihua@example.org"],
            sections=[UserCardSection("简介", ["练习图论"])],
        )
        with inspect_render() as pages:
            render_user_card(card, self.config)
        labels = {r.text: n.transform[-2:] for n in pages[0].nodes() for r in n.runs}
        self.assertEqual(labels["李"], (144, 503))
        self.assertEqual(labels["No. 101"][0], 516)
        self.assertEqual(labels["01"][1] - labels["简介"][1], 2)
        self.assertEqual(labels["02"][1] - labels["联系方式"][1], 2)
        self.assertIn("lihua@example.org", labels)
