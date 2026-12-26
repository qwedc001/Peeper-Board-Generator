"""Exercise the production browser, offline context and PNG writer."""

import asyncio
from datetime import date
from io import BytesIO
from unittest.mock import patch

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
    UserCardInfo,
    UserCardSection,
    UserData,
    UserProfileData,
)
from peeper.rendering import assets, browser
from test.offline_hydro import OfflineHydro
from test.rendering import inspect_page, long_board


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
        with inspect_page("""() => ({
            fonts: [...document.fonts].filter(f => f.status === 'loaded').map(f => f.weight).sort(),
            heading: document.querySelector('h1').innerText,
            logo: !!document.querySelector('h1 svg.logo'),
            offline: !navigator.onLine
        })""") as pages:
            self.check_png(generate_full(self.config), "full.png")
        self.assertEqual(
            pages,
            [{"fonts": ["400", "700", "900"], "heading": "昨日卷王天梯榜", "logo": True, "offline": True}],
        )

    def test_now_and_custom_logo(self):
        Image.new("RGBA", (32, 32), "navy").save(self.root / "data/logo.png")
        with inspect_page("() => !!document.querySelector('h1 .logo.custom')") as pages:
            self.check_png(generate_now(self.config), "now.png")
        self.assertEqual(pages, [True])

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
        with inspect_page("() => Array.from(document.querySelectorAll('dd'), e => e.offsetHeight)") as pages:
            image = render_user_card(card_info, self.config)
        self.check_png(image, "card.png")
        self.assertGreater(image.height, image.width)
        self.assertEqual(len(set(pages[0])), 1)
        minimal = render_user_card(UserCardInfo("Hydro", "Minimal"), self.config)
        self.check_png(minimal, "minimal.png")
        with patch("peeper.handlers.hydro.HydroHandler.get_user", return_value=None):
            self.check_png(generate_user_card(self.config, uid="999"), "notice.png")

    def test_user_text_is_escaped_and_long_words_wrap(self):
        user = UserData(
            "<img src='nope'>π 錩 旸 堉 峣 垚 鋆 旻 淏 珺 玥 炘", "1", 0, description="long" * 120
        )
        with inspect_page("""() => ({
            images: document.images.length, handle: document.querySelector('h1').textContent,
            fits: [...document.querySelectorAll('p, h1, dd')].every(e => e.scrollWidth <= e.clientWidth)
        })""") as pages:
            result = asyncio.run(aio.render_user_card(UserProfileData(user, "Hydro"), self.config))
        self.assertEqual(pages, [{"images": 0, "handle": user.name, "fits": True}])
        self.check_png(result, "unicode.png")

    def test_failed_capture_and_manual_close_allow_next_request(self):
        with patch.object(browser, "_capture", side_effect=browser.Error("browser disconnected")):
            with self.assertRaises(PeeperError) as caught:
                render_daily(DailyJson([], []), self.config, target=date.today())
            self.assertEqual(caught.exception.code, ErrorCode.RENDER)
        for _ in range(2):
            image = render_daily(long_board(5), self.config, target=date.today(), mode="rank")
            self.check_png(image, "recovered.png")
            browser.close_browser()

    def test_long_single_column_is_not_clipped_to_viewport(self):
        with inspect_page("""() => ({
            last: document.querySelector('li:last-child strong').innerText,
            bottom: document.querySelector('footer').getBoundingClientRect().bottom
        })""") as pages:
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
        self.assertEqual(pages[0]["last"], "1")
        self.assertGreater(image.height, pages[0]["bottom"])
        with Image.open(BytesIO(image.data)) as decoded:
            decoded.verify()
