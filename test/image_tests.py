import asyncio
import os
import unittest
from itertools import pairwise
from unittest.mock import patch

import pixie
from easy_pixie import FontFamily, template
from easy_pixie.lines import Line
from easy_pixie.lines import draw_block as draw_text

from peeper import aio, generate_full, generate_now
from peeper.models import UserCardInfo, UserCardSection
from peeper.registry import get_view
from peeper.views import ROOT
from peeper.views.logo import logo_image
from peeper.views.providers.board_sections import progress_rows
from peeper.views.providers.board_tables import make_table
from peeper.views.user_card_layout import download_image
from test.offline_hydro import OfflineHydro

DEFAULT = FontFamily()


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

    def test_logo_uses_actual_stroke_independent_of_canvas_size(self):
        font = DEFAULT.brush("B", 48)
        for side in (88, 120):
            logo = logo_image("", side, font)
            coverage = sum(logo.get_color(x, side // 2).a for x in range(side // 2 - 10, side // 2 + 10))
            self.assertAlmostEqual(coverage, font.typeset("一").compute_bounds().h, delta=0.1)

    def test_logo_with_latin_only_font(self):
        font = unittest.mock.Mock()
        font.typeface.has_glyph.return_value = False
        font.typeset.return_value.compute_bounds.return_value.w = 6
        logo = logo_image("", 80, font)
        font.typeset.assert_called_once_with("I")
        self.assertAlmostEqual(sum(logo.get_color(x, 40).a for x in range(30, 50)), 6)

    def test_local_logo_overrides_generated_mark(self):
        path = str(self.root / "data/logo.png")
        source = pixie.Image(40, 40)
        source.fill(pixie.Color(0, 1, 0, 1))
        source.write_file(path)
        font = DEFAULT.brush("H", 96)
        self.assertEqual(logo_image(path, 140, font).get_color(0, 0).g, 1)
        tinted = logo_image(path, 140, font, pixie.Color(1, 0, 0, 1))
        self.assertEqual(tinted.get_color(0, 0).r, 1)

    def _misc(self, name, **values):
        theme = template(ROOT / "misc/misc.xml")
        return theme.inflate(name, values)

    def _rank_lines(self, names):
        rows = [{"user": name, "rank": 1, "Accepted": 100} for name in names]
        table = {"header": "训练", "title": "过题", "columns": 1, "top": "", "hint": "",
                     "rows": progress_rows(make_table("过题", rows, False).rows)}
        with patch.object(Line, "draw", autospec=True, side_effect=Line.draw) as draw:
            self._misc("Ranking", table=table).render(width=1024)
        return {call.args[0].text: call.args[0] for call in draw.call_args_list}

    def test_misc_rank_name_uses_balanced_bold(self):
        line = self._rank_lines(["李华 / Li Hua"])["李华 / Li Hua"]
        self.assertEqual(os.path.basename(line.font.typeface.file_path), "Na1coSans-Bold.ttf")
        self.assertEqual(line.font.size, 36)
        self.assertEqual(line.width, line.font.layout_bounds("李华 / Li Hua").x)

    def test_misc_folded_count_uses_bold(self):
        line = self._rank_lines([f"李华{i}" for i in range(10)])["省略 6 人"]
        self.assertEqual(line.font.typeface.ref, DEFAULT.brush("B", 36).typeface.ref)
        self.assertEqual(line.font.size, 36)

    def _header(self, title):
        logo = pixie.Image(140, 140)
        logo.fill(pixie.Color(0, 1, 0, 1))
        return self._misc("Header", title=title, subtitle="YOUR Online Judge", logo=logo,
                          accent="#0072ff", muted="#0072ff88")

    def test_misc_header_tracks_section_origin(self):
        section = self._header("昨日卷王天梯榜")
        for x, y in [(128, 168), (96, 136)]:
            with (
                self.subTest(x=x, y=y),
                patch.object(Line, "draw", autospec=True, side_effect=Line.draw) as draw,
            ):
                image = pixie.Image(1200, 400)
                section.draw(image, x, y)
                title, subtitle = draw.call_args_list
                self.assertEqual(image.get_color(x, y).g, 1)
                self.assertEqual(image.get_color(x - 1, y).a, 0)
                self.assertEqual(image.get_color(x, y - 1).a, 0)
                self.assertEqual(title.args[2], x + 140 + 12)
                self.assertAlmostEqual(title.args[3] + sum(title.args[0].ink_bounds()) / 2, y + 70, delta=1)
                self.assertEqual(subtitle.args[2], x)

    def test_misc_title_ink_stays_aligned_with_logo(self):
        for title in ("昨日卷王天梯榜", "今日当前WA榜单", "当前题数排名"):
            with (
                self.subTest(title=title),
                patch.object(Line, "draw", autospec=True, side_effect=Line.draw) as draw,
            ):
                self._header(title).draw(pixie.Image(1200, 400), 128, 168)
                heading, subtitle = draw.call_args_list
                bounds = heading.args[0].font.typeset(title).compute_bounds()
                self.assertAlmostEqual(heading.args[3] + bounds.y + bounds.h / 2, 168 + 70, delta=1)
                self.assertEqual(subtitle.args[3], 168 + 140)

    def test_download_timeout_cleanup(self):
        with (
            patch("tempfile.tempdir", str(self.root)),
            patch("peeper.views.user_card_layout._fetch_image", side_effect=TimeoutError),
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
            sections=[UserCardSection("最近提交", ["Mock Problem · Accepted · 100 分 · 01-01 12:00"], ["Accepted"]),
                      UserCardSection("用户描述", ["Mock description."])]
        )
        card_img = get_view("misc", "user")(self.config, card_info, logo_path).render()
        self.check_png(card_img, "user_card.png")
        self.assertGreater(card_img.height, card_img.width)
        minimal_img = get_view("misc", "user")(
            self.config, UserCardInfo(platform_name="Hydro", handle="Minimal"), logo_path
        ).render()
        self.check_png(minimal_img, "user_card_minimal.png")
        self.assertGreater(minimal_img.height, 0)
        notice = UserCardInfo("Hydro", "用户不存在", missing=True, timeline=["未找到 UID 为 999 的用户"])
        notice_img = get_view("misc", "user")(self.config, notice, logo_path).render()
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
