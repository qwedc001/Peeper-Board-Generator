"""按评审版 Misc 的成图坐标验收。输入为离线构造的数据，无需旧渲染器。"""

from datetime import date, timedelta
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from PIL import Image

from peeper import render_daily, render_user_card
from peeper.config import Config
from peeper.models import (
    DailyJson,
    RankingData,
    SubmissionData,
    UserCardInfo,
    UserCardSection,
    UserData,
)
from peeper.rendering import palette, renderer
from test.rendering import inspect_render, long_board


def sample_board():
    # 截止位并列、跨栏并列、四组折叠行、两位打星用户，统计明细换行一次。
    board = long_board(12)
    board.rankings[0].unrated = board.rankings[10].unrated = True
    counts = [15, 13, 12, 9, 8, 8] + [7] * 3 + [6] * 4 + [5] * 5 + [4] * 10 + [3] * 17 + [2] * 10 + [1] * 16
    for uid, count in enumerate(counts):
        user = UserData(f"选手_{uid:02}", str(uid), 0)
        for problem in range(count):
            board.submissions.append(SubmissionData(user, 100, "Accepted", str(problem), "练习", uid))
    for uid, count in enumerate([8, 7, 7] + [6] * 9):
        board.submissions.extend(
            [SubmissionData(board.rankings[uid].user, 0, "Wrong Answer", "0", "练习", uid)] * count
        )
    for verdict in ("Time Limit Exceeded", "Memory Limit Exceeded", "Runtime Error", "Compile Error"):
        board.submissions.extend([SubmissionData(board.rankings[0].user, 0, verdict, "0", "练习", 0)] * 100)
    return board


class MiscLayoutTests(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.config = Config(str(self.root), {"board_name": "YOUR Online Judge"})
        self.enterContext(patch.object(renderer, "rand_tips", return_value="检查边界条件。"))
        blue = palette.gradients()[125]  # #126 Facebook Messenger
        self.enterContext(patch.dict(renderer._templates.globals, pick_gradient=lambda: blue))

    def assert_ink(self, image, expected):
        # 固定蓝色渐变。测量 PNG 上半对比度的文字外沿，容许光栅化的一像素差异。
        with Image.open(BytesIO(image.data)) as png:
            blue = png.getchannel("B")
            for left, top, right, bottom in expected:
                region = blue.crop((left - 10, top - 10, right + 10, bottom + 10))
                threshold = sum(region.getextrema()) / 2
                box = region.point(lambda v, cutoff=threshold: 255 if v < cutoff else 0).getbbox()
                self.assertIsNotNone(box, (left, top))
                target = (10, 10, right - left + 10, bottom - top + 10)
                for edge, ref in zip(box, target):
                    self.assertAlmostEqual(edge, ref, delta=1, msg=f"文字起点 {(left, top)}")

    def assert_dashed_fill(self, rows, alpha):
        daily = DailyJson([], rows)
        solid = palette.Gradient("solid", ("#0072FF",) * 3)
        with patch.dict(renderer._templates.globals, pick_gradient=lambda: solid), inspect_render() as pages:
            image = render_daily(daily, self.config, target=date.today(), mode="rank", limit=100)
        nodes = list(pages[0].nodes())
        omitted = next(n for n in nodes if any(run.text.startswith("省略") for run in n.runs))
        bar = next(
            n
            for n in nodes
            if n.height == 52 and abs(n.transform[-1] - (omitted.transform[-1] - 2)) <= 2
        )
        x, y = bar.transform[-2:]
        with Image.open(BytesIO(image.data)) as png:
            rgb = png.convert("RGB")
            background = rgb.getpixel((50, round(y + 26)))
            fill = rgb.getpixel((round(x + 10), round(y + 26)))
        expected = tuple(round(channel * (255 - alpha) / 255) for channel in background)
        for actual, target in zip(fill, expected):
            self.assertAlmostEqual(actual, target, delta=2)

    def test_unrated_omitted_bar_uses_unrated_fill(self):
        rows = [
            RankingData(UserData(f"星标{i}", str(i), 0), str(100 - i), str(i + 1), True)
            for i in range(10)
        ]
        rows.append(RankingData(UserData("正式", "99", 0), "50", "1", False))
        self.assert_dashed_fill(rows, 10)

    def test_rated_omitted_bar_keeps_normal_fill(self):
        rows = [RankingData(UserData(f"选手{i}", str(i), 0), "100", "1", False) for i in range(10)]
        self.assert_dashed_fill(rows, 18)

    def test_reviewed_board_sizes_and_ink(self):
        board = sample_board()
        target = date.today() - timedelta(days=1)
        # 可见墨迹的左、上、右、下边界，右端和下端不计入矩形。
        boxes = {
            "full": [
                (266, 184, 928, 275),  # 标题
                (135, 222, 151, 273),  # 标志三根竖条，与参考版等粗、底部对齐
                (170, 187, 186, 273),
                (205, 204, 221, 273),
                (163, 915, 182, 967),  # 首行名次
                (1006, 935, 1042, 965),  # 前两名分值跟随不同长度的进度条
                (886, 1054, 922, 1084),
                (1185, 830, 1398, 864),  # 分布图标题
                (2241, 460, 2382, 494),  # 第三栏标题
                (130, 2131, 270, 2165),  # 下方总榜
            ],
            "single": [(129, 2053, 342, 2087), (130, 4878, 270, 4912)],
            "now": [(942, 795, 978, 825), (129, 2627, 342, 2661)],
            "wa": [(129, 726, 378, 760)],
            "rank": [(270, 184, 823, 275)],
            "empty": [(130, 726, 271, 760)],
        }
        for name, data, options, size in [
            ("full", board, {"mode": "full"}, (3424, 4406)),
            ("single", board, {"mode": "full", "separate_columns": False}, (1312, 10128)),
            ("now", board, {}, (3424, 3692)),
            ("wa", board, {"verdict": "WA"}, (1312, 2399)),
            ("rank", long_board(36), {"mode": "rank", "limit": 36}, (3424, 2609)),
            ("empty", DailyJson([], []), {}, (1312, 1470)),
        ]:
            with self.subTest(scene=name):
                image = render_daily(data, self.config, target=target, **options)
                self.assertEqual((image.width, image.height), size)
                self.assert_ink(image, boxes[name])

    def test_card_geometry(self):
        avatar = self.root / "avatar.png"
        Image.new("RGB", (176, 176), "navy").save(avatar)
        card = UserCardInfo(
            "Hydro",
            "李华 / Li Hua",
            avatar_url=str(avatar),
            rating="1842",
            rank="No. 1",
            accent_color="#0072FF",
            social=["邮箱 lihua@example.org"],
            timeline=["UID 17"],
            metrics=[
                ("通过题目", "170"),
                ("昨日提交", "12"),
                ("平均分数", "58.33"),
                ("AC 率", "41.67%"),
            ],
            sections=[
                UserCardSection("最近提交", ["甲", "乙", "丙"]),
                UserCardSection("用户描述", ["一", "二"]),
            ],
        )
        with patch.object(renderer, "download_image", renderer.local_logo), inspect_render() as pages:
            image = render_user_card(card, self.config)
        self.assertEqual((image.width, image.height), (1472, 2396))
        boxes = {
            tuple(round(v) for v in (*node.transform[-2:], node.width, node.height))
            for node in pages[0].nodes()
        }
        # 头像、分数、排名、指标、两个详情区和页脚的外框。
        for box in [
            (128, 185, 190, 190),
            (128, 618, 1216, 372),
            (1148, 756, 160, 81),
            (128, 1098, 1216, 185),
            (128, 1391, 1216, 257),
            (128, 1756, 1216, 195),
            (128, 2059, 1216, 305),
        ]:
            self.assertIn(box, boxes)
        self.assert_ink(image, [(354, 269, 932, 355), (191, 760, 591, 900), (1180, 778, 1276, 811)])

    def test_large_values_and_long_titles(self):
        board = long_board(4)
        for i, row in enumerate(board.rankings):
            row.accepted = str(8888888888 - i)
            row.user.name = "集训队员" * 10 + str(i) + "算法小组" * 10
            board.submissions.append(SubmissionData(row.user, 100, "Accepted", "1", "数据结构专题" * 10, i))
        with inspect_render() as pages:
            render_daily(board, self.config, target=date.today(), mode="full")
        nodes = [node for node in pages[0].nodes() if node.runs]
        values = {row.accepted for row in board.rankings}
        scores = {node.runs[0].text: node for node in nodes if node.runs[0].text in values}
        self.assertEqual(scores.keys(), values)
        for score in scores.values():
            self.assertLessEqual(score.transform[-2] + score.width, 128 + 1024 + 1)
        self.assertEqual(round(scores["8888888888"].transform[-2]), 914)
        title = next(node for node in nodes if node.runs[0].text.startswith("数据结构专题"))
        self.assertEqual(title.height, 190)
        self.assertEqual(len(title.runs), 2)
        self.assertIn("…", title.runs[-1].text)

    def test_oversized_scores_wrap_without_displacing_names(self):
        board = long_board(2)
        for row in board.rankings:
            row.accepted = "8" * 40
            row.user.name = "同名选手"
        with inspect_render() as pages:
            render_daily(board, self.config, target=date.today(), mode="rank")
        labels = ["".join(run.text for run in node.runs) for node in pages[0].nodes() if node.runs]
        self.assertEqual(labels.count("8" * 40), 2)
        self.assertEqual(labels.count("同名选手"), 2)
        self.assertIn("(UID 0)", labels)
        self.assertIn("(UID 1)", labels)
        for node in pages[0].nodes():
            if node.runs and node.runs[0].text.startswith("888"):
                self.assertGreater(len(node.runs), 1)
                self.assertLessEqual(node.transform[-2] + node.width, 128 + 1024 + 1)

    def test_two_column_sections_and_wide_ranking(self):
        board = long_board(20)
        for i, row in enumerate(board.rankings):
            board.submissions.extend(
                SubmissionData(row.user, 100, "Accepted", str(k), "练习题", i) for k in range(20 - i)
            )
        for mode, height, wide in [("full", 4449, "完整榜单"), ("now", 3535, "过题数榜单")]:
            with self.subTest(mode=mode), inspect_render() as pages:
                image = render_daily(board, self.config, target=date.today(), mode=mode)
                self.assertEqual((image.width, image.height), (2368, height))
                labels = {n.runs[0].text: n for n in pages[0].nodes() if n.runs}
                self.assertEqual(labels[wide].width, 2080)
                self.assertEqual(labels["提交时间分布"].transform[-2], 128)
                self.assertEqual(labels["训练榜单"].transform[-2], 1184)
