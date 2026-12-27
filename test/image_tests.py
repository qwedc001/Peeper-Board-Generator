"""Exercise the production renderer, offline assets and PNG writer."""

import asyncio
from datetime import date
from io import BytesIO
from unittest.mock import patch
from weakref import ref

from lxml import html
from PIL import Image

from peeper import (
    ErrorCode,
    PeeperError,
    aio,
    generate_full,
    generate_now,
    generate_user_card,
    render_daily,
    render_user_card,
)
from peeper.models import (
    DailyJson,
    SubmissionData,
    UserCardInfo,
    UserCardSection,
    UserData,
    UserProfileData,
)
from peeper.rendering import assets, close_renderer, worker
from peeper.rendering.engine import Engine
from test.offline_hydro import OfflineHydro
from test.rendering import inspect_render, long_board


class GenerateTest(OfflineHydro):
    def check_png(self, image, name):
        path = self.root / name
        image.write_file(path)
        self.assertEqual(path.read_bytes(), image.data)
        with Image.open(path) as decoded:
            self.assertEqual(decoded.format, "PNG")
            self.assertEqual(decoded.size, (image.width, image.height))
            self.assertEqual(decoded.mode, "RGBA")
            self.assertEqual(decoded.getpixel((0, 0))[-1], 0)
            left, top, right, bottom = decoded.getbbox()
            self.assertEqual((left, top, right), (32, 32, image.width - 32))
            self.assertAlmostEqual(bottom, image.height - 32, delta=1)

    def test_write_file_checks_extension_before_overwriting(self):
        image = render_user_card(UserCardInfo("Hydro", "李华"), self.config)
        target = self.root / "card.jpeg"
        target.write_bytes(b"previous")
        with self.assertRaises(PeeperError) as caught:
            image.write_file(str(target))
        self.assertEqual(caught.exception.code, ErrorCode.INVALID_ARGUMENT)
        self.assertEqual(target.read_bytes(), b"previous")
        self.check_png(image, "card.PnG")

    def test_visually_identical_names_get_uids_in_each_font(self):
        names = ["Alice", "Alice\u200b", "组🦊", "组🦆", "张𠀀", "张𠀁", "\u200b", "张三", "张四"]
        daily = long_board(len(names))
        for row, name in zip(daily.rankings, names):
            row.user.name = name
        for theme in ("misc", "press", "night", "garden"):
            with self.subTest(theme=theme), inspect_render() as pages:
                render_daily(daily, self.config, target=date.today(), mode="rank", theme=theme)
                labels = [run.text for run in pages[0].runs() if "(UID " in run.text]
                self.assertCountEqual(labels, [f"(UID {i})" for i in range(7)])

    def test_large_rank_after_folded_tie_stays_in_its_column(self):
        rows = []
        for i in range(10003):
            user = UserData(f"选手{i}", str(i), 0)
            rows.append(SubmissionData(user, 100, "Accepted", "A", "练习", i))
            if i < 10000:
                rows.append(SubmissionData(user, 100, "Accepted", "B", "练习", i))
        daily = DailyJson(rows, [])
        for theme, width in (("garden", 64), ("press", 73), ("night", 90)):
            with self.subTest(theme=theme), inspect_render() as pages:
                render_daily(daily, self.config, target=date.today(), theme=theme)
                ranks = [run for run in pages[0].runs() if run.text == "10001"]
                self.assertEqual(len(ranks), 3)
                for rank in ranks:
                    self.assertLessEqual(rank.width, width)

    def test_long_daily_board_scales_before_drawing_without_losing_the_tail(self):
        rows = []
        for i in range(105):
            user = UserData(f"选手{i}", str(i), 0)
            for j in range(21 - i // 5):
                rows.append(SubmissionData(user, 100, "Accepted", str(j), "练习", i))
        # 以较低预算触发真实的等比缩放，同时覆盖高度向上取整的边界。
        budget = 5_000_000
        with (
            patch("peeper.rendering.engine._MAX_PIXELS", budget),
            patch("peeper.rendering.renderer.rand_tips", return_value=""),
            inspect_render() as pages,
        ):
            image = render_daily(DailyJson(rows, []), self.config, target=date.today(), mode="full")
        self.assertIn("选手104", [run.text for run in pages[0].runs()])
        layout = pages[0].layout
        self.assertGreater(layout.width * layout.height, budget)
        self.assertLessEqual(image.width * image.height, budget)
        scale = image.width / layout.width
        self.assertAlmostEqual(image.height, layout.height * scale, delta=2)
        with Image.open(BytesIO(image.data)) as png:
            left, top, right, bottom = png.getbbox()
            for margin in (left, top, png.width - right, png.height - bottom):
                self.assertAlmostEqual(margin, 32 * scale, delta=1)

    def test_download_timeout_cleanup(self):
        with patch.object(assets, "_fetch_image", side_effect=TimeoutError), self.assertLogs(level="WARNING"):
            self.assertIsNone(assets.download_image("https://hydro.invalid/avatar"))
        self.assertEqual(list(self.root.glob("*.png")), [])

    def test_concurrent_refresh_and_render(self):
        async def render():
            return await asyncio.gather(
                asyncio.to_thread(generate_now, self.config),
                aio.generate_now(self.config, verdict="WA"),
                aio.generate_rank(self.config),
                asyncio.to_thread(generate_full, self.config),
            )

        images = asyncio.run(render())
        self.assertEqual(self.scripts, ["problemStat", "rp"])
        for index, image in enumerate(images):
            self.check_png(image, f"concurrent-{index}.png")

    def test_local_fonts_and_default_mark(self):
        with inspect_render() as pages:
            image = generate_full(self.config)
        self.check_png(image, "full.png")
        page = pages[0]
        self.assertIn("昨日卷王天梯榜", [run.text for run in page.runs()])
        doc = html.fromstring(page.html)
        self.assertTrue(doc.xpath('//h1/svg[@class="logo"]'))
        self.assertNotIn("@font-face", page.html)
        self.assertFalse(doc.xpath("//script | //link"))

    def test_now_and_custom_logo(self):
        Image.new("RGBA", (32, 32), "navy").save(self.root / "data/logo.png")
        with inspect_render() as pages:
            image = generate_now(self.config)
        self.check_png(image, "now.png")
        doc = html.fromstring(pages[0].html)
        logo = doc.xpath('//h1/span[@class="logo custom"]/@style')
        self.assertIn("data:image/png;base64,", logo[0])
        # An opaque custom mask fills the logo area in the heading colour.
        with Image.open(BytesIO(image.data)) as png:
            self.assertLess(max(png.getpixel((131, 164))[:3]), 130)

    def test_gen_verdict(self):
        self.check_png(generate_now(self.config, verdict="Wrong Answer"), "verdict_wa.png")

    def test_gen_user_card(self):
        card_info = UserCardInfo(
            platform_name="Hydro",
            handle="Mock User",
            rating="1234.56",
            rank="No. 1",
            data_source="FJNUACM Online Judge",
            social=["邮箱 mock@example.com", "QQ 123456"],
            timeline=["UID 1 · 注册于 2020-01-01 00:00:00"],
            metrics=[("通过题目", "100"), ("今日提交", "6"), ("平均分数", "80.00"), ("AC 率", "100.00%")],
            sections=[
                UserCardSection("最近提交", ["Mock Problem · Accepted · 100 分 · 01-01 12:00"]),
                UserCardSection("用户描述", ["Mock description."]),
            ],
        )
        with inspect_render() as pages:
            image = render_user_card(card_info, self.config)
        self.check_png(image, "card.png")
        self.assertGreater(image.height, image.width)
        expected = {"100", "6", "80.00", "100.00%"}
        values = {r.text: r.height for r in pages[0].runs() if r.text in expected}
        self.assertEqual(values.keys(), expected)
        self.assertEqual(len(set(values.values())), 1)
        minimal = render_user_card(UserCardInfo("Hydro", "Minimal"), self.config)
        self.check_png(minimal, "minimal.png")
        with patch("peeper.handlers.hydro.HydroHandler.get_user", return_value=None):
            self.check_png(generate_user_card(self.config, uid="999"), "notice.png")

    def test_user_text_is_escaped_and_long_words_wrap(self):
        user = UserData(
            "<img src='nope'>π 錩 旸 堉 峣 垚 鋆 旻 淏 珺 玥 炘", "1", 0, description="long" * 120
        )
        with inspect_render() as pages:
            result = asyncio.run(aio.render_user_card(UserProfileData(user, "Hydro"), self.config))
        doc = html.fromstring(pages[0].html)
        self.assertFalse(doc.xpath("//img"))
        self.assertEqual(doc.find(".//h1").text_content(), user.name)
        nodes = [n for n in pages[0].nodes() if n.runs]
        self.assertTrue(any(len(n.runs) > 1 and n.runs[0].text.startswith("long") for n in nodes))
        for node in nodes:
            for run in node.runs:
                self.assertLessEqual(run.x + run.width, node.width + 1, run.text)
        self.check_png(result, "unicode.png")

    def test_failed_render_and_manual_close_allow_next_request(self):
        with patch.object(Engine, "render", side_effect=RuntimeError("render failed")):
            with self.assertRaises(PeeperError) as caught:
                render_daily(DailyJson([], []), self.config, target=date.today())
            self.assertEqual(caught.exception.code, ErrorCode.RENDER)
        for _ in range(2):
            image = render_daily(long_board(5), self.config, target=date.today(), mode="rank")
            self.check_png(image, "recovered.png")
            native = worker.run(lambda engine: ref(engine._renderer))
            close_renderer()
            self.assertIsNone(native(), "template macros retained the native renderer after close")

    def test_template_macros_release_finished_boards_and_cards(self):
        for theme in ("misc", "press", "night", "garden"):
            with self.subTest(theme=theme):
                snapshot = long_board(8)
                user = snapshot.rankings[0].user
                snapshot.submissions.append(SubmissionData(user, 100, "Accepted", "1", "题", 0))
                card = UserCardInfo("Hydro", user.name)
                board_ref, card_ref = ref(snapshot), ref(card)
                render_daily(snapshot, self.config, target=date.today(), mode="full", theme=theme)
                render_user_card(card, self.config, theme=theme)
                del snapshot, card
                worker.run(lambda _: None)  # Wait for the preceding callback to unwind.
                self.assertIsNone(board_ref())
                self.assertIsNone(card_ref())

    def test_compact_summaries_keep_uid_and_score_together(self):
        snapshot = long_board(4)
        for i, row in enumerate(snapshot.rankings):
            row.user.name = "集训队员" * 10 + str(i) + "算法小组" * 10
            snapshot.submissions.append(
                SubmissionData(row.user, 100, "Accepted", "1", "数据结构专题" * 10, i)
            )
        for theme, left in (("press", 288), ("night", 312), ("garden", 276)):
            with self.subTest(theme=theme), inspect_render() as pages:
                render_daily(snapshot, self.config, target=date.today(), mode="full", theme=theme)
                lines = [(n, r) for n in pages[0].nodes() for r in n.runs if r.text.endswith(" 1 题")]
                self.assertEqual(len(lines), 4)
                for i, (node, run) in enumerate(lines):
                    self.assertIn("…", run.text)
                    self.assertTrue(run.text.endswith(f"(UID {i}) 1 题"))
                    self.assertLessEqual(run.x + run.width, node.width + 1)
                    self.assertEqual(node.transform[-2], left)
                    self.assertEqual(node.transform[-1] - lines[0][0].transform[-1], 46 * i)

    def test_long_single_column_includes_last_row_and_footer(self):
        with inspect_render() as pages:
            image = render_daily(
                long_board(100),
                self.config,
                target=date.today(),
                mode="rank",
                limit=100,
                separate_columns=False,
            )
        self.assertEqual(image.width, 1312)
        self.assertGreater(image.height, 10000)
        doc = html.fromstring(pages[0].html)
        self.assertEqual(doc.xpath("//li/strong/text()")[-1], "1")
        bottom = {r.text: n.transform[-1] + r.y + r.height for n in pages[0].nodes() for r in n.runs}
        self.assertGreater(bottom["1"], 10000)
        self.assertGreater(bottom["Peeper Board Generator"], bottom["1"])
        self.assertLess(max(bottom.values()), image.height - 32)
        with Image.open(BytesIO(image.data)) as decoded:
            decoded.verify()
