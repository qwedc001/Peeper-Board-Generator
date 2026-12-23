import asyncio
import os
import unittest
from itertools import pairwise
from unittest.mock import patch

import pixie

from peeper import aio, generate_full, generate_now
from peeper.views.base import logo_image
from peeper.views.card import download_image
from peeper.views.fonts import DEFAULT
from peeper.views.misc.sections import _RankSection, _TitleSection
from peeper.views.misc.user_card import (
    UserCardGenerator,
    UserCardInfo,
    UserCardSection,
    render_user_notice,
)
from peeper.views.typography import draw_text
from test.offline_hydro import OfflineHydro


class GenerateTest(OfflineHydro):
    def check_png(self, image, name):
        path = str(self.root / name)
        image.write_file(path)
        decoded = pixie.read_image(path)
        self.assertEqual((decoded.width, decoded.height), (image.width, image.height))
        self.assertGreater(decoded.width * decoded.height, 0)

    def test_default_logo_matches_title_strokes(self):
        widths = []
        for weight in "LRMBH":
            font = DEFAULT.brush(weight, 96)
            logo = logo_image("", 140, font)
            stroke = font.typeset("一").compute_bounds().h
            for center in (35, 70, 105):
                coverage = sum(logo.get_color(x, 84).a for x in range(center - 12, center + 12))
                self.assertAlmostEqual(coverage, stroke, delta=0.1)
            widths.append(coverage)
        self.assertTrue(all(a < b for a, b in pairwise(widths)))
        self.assertEqual(logo.get_color(0, 0).a, 0)

    def test_local_logo_overrides_generated_mark(self):
        path = str(self.root / "data/logo.png")
        source = pixie.Image(40, 40)
        source.fill(pixie.Color(0, 1, 0, 1))
        source.write_file(path)
        font = DEFAULT.brush("H", 96)
        self.assertEqual(logo_image(path, 140, font).get_color(0, 0).g, 1)
        tinted = logo_image(path, 140, font, pixie.Color(1, 0, 0, 1))
        self.assertEqual(tinted.get_color(0, 0).r, 1)

    def test_misc_rank_name_uses_balanced_bold(self):
        section = _RankSection(
            self.config, "训练", "过题",
            [{"user": "李华 / Li Hua", "rank": 1, "Accepted": 100}],
        )
        line = section.section_render_materials[0]["str_uname"].lines[0]
        self.assertEqual(os.path.basename(line.font.typeface.file_path), "Na1coSans-Bold.ttf")
        self.assertEqual(line.font.size, 36)
        self.assertEqual(line.width, line.font.layout_bounds("李华 / Li Hua").x)

    def test_misc_folded_count_uses_bold(self):
        section = _RankSection(
            self.config, "训练", "过题",
            [{"user": f"李华{i}", "rank": 1, "Accepted": 100} for i in range(10)],
        )
        folded = next(row for row in section.section_render_materials if row.get("ellipsis"))
        line = folded["str_uname"].lines[0]
        self.assertEqual(line.text, "省略 6 人")
        self.assertEqual(line.font.typeface.ref, DEFAULT.brush("B", 36).typeface.ref)
        self.assertEqual(line.font.size, 36)

    def test_misc_header_tracks_section_origin(self):
        section = _TitleSection(
            self.config, "#0072ff", str(self.root / "data/logo.png"),
            "昨日卷王天梯榜", "YOUR Online Judge",
        )
        for x, y in [(128, 168), (96, 136)]:
            with (
                self.subTest(x=x, y=y),
                patch("peeper.views.base.draw_img") as logo,
                patch("peeper.views.misc.sections.draw_text") as text,
            ):
                section.render(pixie.Image(1200, 400), x, y)
                loc = logo.call_args.args[2]
                title, subtitle = text.call_args_list
                self.assertEqual((loc.x, loc.y), (x - 20, y - 8))
                self.assertEqual(title.args[2:4], (x + 132, y))
                self.assertEqual(subtitle.args[2], x)

    def test_misc_title_ink_stays_aligned_with_logo(self):
        for title in ("昨日卷王天梯榜", "今日当前WA榜单", "当前题数排名"):
            section = _TitleSection(self.config, "#0072ff", "", title, "YOUR Online Judge")
            line = section.str_title.lines[0]
            for offset in (line.offset, 0):
                with (
                    self.subTest(title=title, offset=offset),
                    patch.object(type(line), "offset", offset),
                    patch("peeper.views.misc.sections.draw_text") as draw,
                ):
                    section.render(pixie.Image(1200, 400), 128, 168)
                    heading, subtitle = draw.call_args_list
                    self.assertEqual(heading.args[3] + round(line.ink_bounds()[0]), 181)
                    self.assertEqual(subtitle.args[3], 168 + section.str_title.height)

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
        styled_string = DEFAULT.styled("Hello, world!", "B", 24)
        self.assertEqual(styled_string.lines[0].text, "Hello, world!")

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
        text = ("Typesetting is the arrangement and composition of text in graphic design and publishing in both "
                "digital and traditional medias. π 錩 旸 堉 峣 垚 鋆 旻 淏 珺 玥 炘.")

        block = DEFAULT.styled(text, "B", 20, max_width=360, font_color=(0, 0, 0, 128))
        draw_text(output_img, block, 10, 10)

        self.check_png(output_img, "test_font.png")
        self.assertIsNotNone(output_img)


if __name__ == '__main__':
    unittest.main()
