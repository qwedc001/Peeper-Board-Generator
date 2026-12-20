import asyncio
import os
import unittest
from unittest.mock import patch

import easy_pixie
import pixie
from easy_pixie import StyledString

from peeper import aio, generate_full, generate_now
from peeper.views.card import download_image
from peeper.views.misc.sections import _TitleSection
from peeper.views.misc.user_card import (
    UserCardGenerator,
    UserCardInfo,
    UserCardSection,
    render_user_notice,
)
from test.offline_hydro import OfflineHydro


class GenerateTest(OfflineHydro):
    def check_png(self, image, name):
        path = str(self.root / name)
        image.write_file(path)
        decoded = pixie.read_image(path)
        self.assertEqual((decoded.width, decoded.height), (image.width, image.height))
        self.assertGreater(decoded.width * decoded.height, 0)

    def test_misc_header_tracks_section_origin(self):
        section = _TitleSection(
            self.config, "#0072ff", str(self.root / "data/logo.png"),
            "昨日卷王天梯榜", "YOUR Online Judge",
        )
        for x, y in [(128, 168), (96, 136)]:
            with (
                self.subTest(x=x, y=y),
                patch("peeper.views.misc.sections.draw_img") as logo,
                patch("peeper.views.misc.sections.draw_text") as text,
            ):
                section.render(pixie.Image(1200, 400), x, y)
                loc = logo.call_args.args[2]
                title, subtitle = text.call_args_list
                self.assertEqual((loc.x, loc.y), (x - 20, y - 8))
                self.assertEqual(title.args[2:4], (x + 132, y))
                self.assertEqual(subtitle.args[2], x)

    def test_download_timeout_cleanup(self):
        with (
            patch("tempfile.tempdir", str(self.root)),
            patch("peeper.views.card.fetch_url", side_effect=TimeoutError),
            self.assertLogs(level="WARNING"),
        ):
            self.assertIsNone(download_image("https://hydro.invalid/avatar"))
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

    def test_load(self):
        styled_string = StyledString("Hello, world!", "B", 24)
        self.assertIsNotNone(styled_string.font)

    def test_gen_full(self):
        output_img = generate_full(self.config)
        self.check_png(output_img, "full.png")
        self.assertIsNotNone(output_img)

    def test_gen_now(self):
        output_img = generate_now(self.config)
        self.check_png(output_img, "now.png")
        self.assertIsNotNone(output_img)

    def test_gen_verdict(self):
        output_img = generate_now(self.config, verdict="Wrong Answer")
        self.check_png(output_img, "verdict_wa.png")
        self.assertIsNotNone(output_img)

    def test_gen_user_card(self):
        logo_path = os.path.join(self.config.work_dir, "data", "logo.png")
        card_info = UserCardInfo(
            platform_name="Hydro", handle="Mock User", rating="1234.56", rank="No. 1",
            data_source="FJNUACM Online Judge",
            social=["邮箱 mock@example.com", "QQ 123456"],
            timeline=["UID: 1 · 注册于 2020-01-01 00:00:00"],
            metrics=[("通过题目", "100"), ("今日提交", "6"), ("平均分数", "80.00"), ("AC 率", "50.00")],
            sections=[UserCardSection("最近提交", ["Mock Problem · Accepted · 100 分 · 01-01 12:00"]),
                      UserCardSection("用户描述", ["Mock description."])]
        )
        card_img = UserCardGenerator(self.config, card_info, logo_path).render()
        self.check_png(card_img, "user_card.png")
        self.assertGreater(card_img.height, card_img.width)
        minimal_img = UserCardGenerator(
            self.config, UserCardInfo(platform_name="Hydro", handle="Minimal"), logo_path
        ).render()
        self.check_png(minimal_img, "user_card_minimal.png")
        self.assertGreater(minimal_img.height, 0)
        notice_img = render_user_notice(self.config, "Hydro", "用户不存在",
                                        "未找到 UID 为 999 的用户", logo_path)
        self.check_png(notice_img, "user_card_notice.png")
        self.assertGreater(notice_img.height, 0)

    def test_font(self):
        output_img = pixie.Image(400, 200)
        output_img.fill(pixie.Color(1, 1, 1, 1))
        # 字体已随 easy_pixie 一起分发，不再放在项目的 data/ 目录下
        font = pixie.read_font(os.path.join(
            os.path.dirname(easy_pixie.__file__), 'data', 'font', 'OPPOSans-B.ttf'))
        font.size = 20
        font.paint.color = pixie.Color(0, 0, 0, 0.5)

        text = ("Typesetting is the arrangement and composition of text in graphic design and publishing in both "
                "digital and traditional medias. π 錩 旸 堉 峣 垚 鋆 旻 淏 珺 玥 炘.")

        output_img.fill_text(
            font,
            text,
            bounds=pixie.Vector2(360, 180),
            transform=pixie.translate(10, 10)
        )

        self.check_png(output_img, "test_font.png")
        self.assertIsNotNone(output_img)


if __name__ == '__main__':
    unittest.main()
