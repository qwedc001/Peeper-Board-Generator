"""Exercise the production renderer, offline assets and PNG writer."""

import asyncio
import json
from datetime import date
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
from tests.offline_hydro import OfflineHydro, configured
from tests.rendering import inspect_render, long_board


class GenerateTest(OfflineHydro):
    def check_png(self, image, name):
        path = self.root / name
        image.write_file(path)
        self.assertEqual(path.read_bytes(), image.data)
        with Image.open(path) as decoded:
            self.assertEqual(decoded.format, "PNG")
            self.assertEqual(decoded.size, (image.width, image.height))
            self.assertEqual(decoded.mode, "RGBA")
            decoded.verify()

    def test_write_file_checks_extension_before_overwriting(self):
        image = render_user_card(UserCardInfo(platform_name="Hydro", handle="李华"), self.config)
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
        for theme in ("misc", "press", "horizon", "garden"):
            with self.subTest(theme=theme), inspect_render() as pages:
                render_daily(daily, self.config, target=date.today(), mode="rank", theme=theme)
                labels = [run.text for run in pages[0].runs() if "(UID " in run.text]
                self.assertCountEqual(labels, [f"(UID {i})" for i in range(7)])

    def test_long_daily_board_scales_before_drawing_without_losing_the_tail(self):
        rows = []
        for i in range(105):
            user = UserData(name=f"选手{i}", uid=str(i), register_at=0)
            for j in range(21 - i // 5):
                rows.append(
                    SubmissionData(
                        user=user, score=100, verdict="Accepted", problem_id=str(j), problem_name="练习", at=i
                    )
                )
        # 以较低预算触发真实的等比缩放，同时覆盖高度向上取整的边界。
        budget = 5_000_000
        with (
            patch("peeper.rendering.engine._MAX_PIXELS", budget),
            patch("peeper.rendering.renderer.rand_tips", return_value=""),
            inspect_render() as pages,
        ):
            image = render_daily(
                DailyJson(submissions=rows, rankings=[]), self.config, target=date.today(), mode="full"
            )
        self.assertIn("选手104", [run.text for run in pages[0].runs()])
        layout = pages[0].layout
        self.assertGreater(layout.width * layout.height, budget)
        self.assertLessEqual(image.width * image.height, budget)
        scale = image.width / layout.width
        self.assertAlmostEqual(image.height, layout.height * scale, delta=2)
        self.check_png(image, "scaled.png")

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
        doc = html.fromstring(page.html)
        self.assertTrue(doc.xpath('//h1/svg[@class="logo"]'))
        self.assertNotIn("@font-face", page.html)
        self.assertFalse(doc.xpath("//script | //link"))

    def test_now_and_custom_logo(self):
        Image.new("RGBA", (32, 32), "navy").save(self.root / "data/logo.png")
        self.config = configured(self.config, logo="data/logo.png")
        with inspect_render() as pages:
            image = generate_now(self.config)
        self.check_png(image, "now.png")
        doc = html.fromstring(pages[0].html)
        logo = doc.xpath('//h1/span[@class="logo custom"]/@style')
        self.assertIn("data:image/png;base64,", logo[0])

    def test_local_card_logo_skips_site_icon(self):
        logo = self.root / "logo.png"
        Image.new("RGBA", (32, 32), "navy").save(logo)
        self.config = configured(self.config, logo=str(logo))
        card = UserCardInfo(platform_name="OJ", handle="小明", logo_url="https://example.invalid/favicon.png")
        with patch("peeper.rendering.renderer.download_image", return_value=None) as fetch, inspect_render() as pages:
            render_user_card(card, self.config)
        self.assertNotIn(card.logo_url, [c.args[0] for c in fetch.call_args_list])
        self.assertIn("data:image/png;base64,", pages[0].html)

    def test_offline_card_never_downloads_external_assets(self):
        self.config = configured(self.config, remote_images=False)
        card = UserCardInfo(
            platform_name="OJ",
            handle="小明",
            avatar_url="https://example.invalid/avatar",
            logo_url="https://example.invalid",
        )
        with patch("peeper.rendering.renderer.download_image") as fetch:
            render_user_card(card, self.config)
            fetch.assert_not_called()
        with self.assertRaises(PeeperError) as caught:
            self.config = configured(self.config, remote_images="false")
            render_user_card(card, self.config)
        self.assertEqual(caught.exception.code, ErrorCode.INVALID_ARGUMENT)

    def test_explicit_logo_and_tips_inputs(self):
        board = long_board(2)
        for key, message in (("logo", "Logo"), ("tips", "提示语")):
            with self.subTest(key=key):
                self.config = configured(self.config, **{key: "data/missing"})
                with self.assertRaises(PeeperError) as caught:
                    render_daily(board, self.config, target=date.today(), mode="rank")
                self.assertEqual(caught.exception.code, ErrorCode.INVALID_ARGUMENT)
                self.assertIn(message, caught.exception.message)
                self.config = configured(self.config, **{key: None})

        invalid = self.root / "data/invalid.png"
        invalid.write_bytes(b"not an image")
        self.config = configured(self.config, logo="data/invalid.png")
        with self.assertRaises(PeeperError) as caught:
            render_daily(board, self.config, target=date.today(), mode="rank")
        self.assertEqual(caught.exception.code, ErrorCode.INVALID_ARGUMENT)
        self.config = configured(self.config, logo=None)

        tips = self.root / "custom-tips.json"
        tips.write_text(
            json.dumps([{"section": "custom", "tips": ["自定义提示语"]}], ensure_ascii=False),
            encoding="utf-8",
        )
        self.config = configured(self.config, tips="custom-tips.json")
        with inspect_render() as pages:
            render_daily(board, self.config, target=date.today(), mode="rank")
        self.assertIn("自定义提示语", pages[0].html)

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
            metrics=[("通过题目", "100"), ("今日提交", "6"), ("平均分数", "80.00"), ("AC 率", "100.00")],
            sections=[
                UserCardSection(title="最近提交", lines=["Mock Problem · Accepted · 100 分 · 01-01 12:00"]),
                UserCardSection(title="用户描述", lines=["Mock description."]),
            ],
        )
        self.check_png(render_user_card(card_info, self.config), "card.png")
        minimal = render_user_card(UserCardInfo(platform_name="Hydro", handle="Minimal"), self.config)
        self.check_png(minimal, "minimal.png")
        with patch("peeper.handlers.hydro.HydroHandler.get_user", return_value=None):
            self.check_png(generate_user_card(self.config, uid="999"), "notice.png")

    def test_user_text_is_escaped(self):
        user = UserData(
            name="<img src='nope'>π 錩 旸 堉 峣 垚 鋆 旻 淏 珺 玥 炘", uid="1", register_at=0, description="long" * 120
        )
        with inspect_render() as pages:
            result = asyncio.run(aio.render_user_card(UserProfileData(user=user, platform_name="Hydro"), self.config))
        doc = html.fromstring(pages[0].html)
        self.assertFalse(doc.xpath("//img"))
        self.assertEqual(doc.find(".//h1").text_content(), user.name)
        self.assertIn(user.description, doc.text_content())
        self.check_png(result, "unicode.png")

    def test_failed_render_and_manual_close_allow_next_request(self):
        with patch.object(Engine, "render", side_effect=RuntimeError("render failed")):
            with self.assertRaises(PeeperError) as caught:
                render_daily(DailyJson(submissions=[], rankings=[]), self.config, target=date.today())
            self.assertEqual(caught.exception.code, ErrorCode.RENDER)
        for _ in range(2):
            image = render_daily(long_board(5), self.config, target=date.today(), mode="rank")
            self.check_png(image, "recovered.png")
            native = worker.run(lambda engine: ref(engine._renderer))
            close_renderer()
            self.assertIsNone(native(), "template macros retained the native renderer after close")

    def test_template_macros_release_finished_boards_and_cards(self):
        for theme in ("misc", "press", "horizon", "garden"):
            with self.subTest(theme=theme):
                snapshot = long_board(8)
                user = snapshot.rankings[0].user
                snapshot.submissions.append(
                    SubmissionData(user=user, score=100, verdict="Accepted", problem_id="1", problem_name="题", at=0)
                )
                card = UserCardInfo(platform_name="Hydro", handle=user.name)
                board_ref, card_ref = ref(snapshot), ref(card)
                render_daily(snapshot, self.config, target=date.today(), mode="full", theme=theme)
                render_user_card(card, self.config, theme=theme)
                del snapshot, card
                worker.run(lambda _: None)  # Wait for the preceding callback to unwind.
                self.assertIsNone(board_ref())
                self.assertIsNone(card_ref())

    def test_compact_summary_disambiguates_long_names(self):
        snapshot = long_board(4)
        for i, row in enumerate(snapshot.rankings):
            row.user.name = "集训队员" * 10 + str(i) + "算法小组" * 10
            snapshot.submissions.append(
                SubmissionData(
                    user=row.user, score=100, verdict="Accepted", problem_id="1", problem_name="数据结构专题" * 10, at=i
                )
            )
        with inspect_render() as pages:
            render_daily(snapshot, self.config, target=date.today(), mode="full", theme="horizon")
        summary = html.fromstring(pages[0].html).text_content()
        for row in snapshot.rankings:
            self.assertIn(f"(UID {row.user.uid})", summary)

    def test_long_single_column_includes_last_row(self):
        data = long_board(100)
        with inspect_render() as pages:
            image = render_daily(
                data, self.config, target=date.today(), mode="rank", limit=100, separate_columns=False
            )
        self.assertIn(data.rankings[-1].user.name, html.fromstring(pages[0].html).text_content())
        self.check_png(image, "long.png")
