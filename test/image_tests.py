import os
import unittest

import easy_pixie
import pixie
from easy_pixie import StyledString

from peeper import generate_full, generate_now
from peeper.config import Configs
from peeper.views.misc.user_card import (
    UserCardGenerator,
    UserCardInfo,
    UserCardSection,
    render_user_notice,
)

config_path = os.path.join(os.path.dirname(__file__), "..", "config.json")
config = Configs(config_path).get_configs()[0] if os.path.exists(config_path) else None
oj_url = config.get_config()["url"] if config else None


@unittest.skipUnless(config, "需要本地 Hydro config.json")
class GenerateTest(unittest.TestCase):
    def test_load(self):
        styled_string = StyledString("Hello, world!", "B", 24)
        print(styled_string.content)
        print(styled_string.height)
        print(styled_string.font)
        print(styled_string.line_multiplier)
        self.assertIsNotNone(styled_string.font)

    def test_gen_full(self):
        output_img = generate_full(config)
        output_img.write_file("full.png")
        self.assertIsNotNone(output_img)

    def test_gen_now(self):
        output_img = generate_now(config)
        output_img.write_file("now.png")
        self.assertIsNotNone(output_img)

    def test_gen_verdict(self):
        output_img = generate_now(config, verdict="Wrong Answer")
        output_img.write_file("verdict_wa.png")
        self.assertIsNotNone(output_img)

    def test_gen_user_card(self):
        logo_path = os.path.join(config.work_dir, "data", "logo.png")
        card_info = UserCardInfo(
            platform_name="Hydro", handle="Mock User", rating="1234.56", rank="No. 1",
            data_source="FJNUACM Online Judge",
            social=["邮箱 mock@example.com", "QQ 123456"],
            timeline=["UID: 1 · 注册于 2020-01-01 00:00:00"],
            metrics=[("通过题目", "100"), ("今日提交", "6"), ("平均分数", "80.00"), ("AC 率", "50.00")],
            sections=[UserCardSection("最近提交", ["Mock Problem · Accepted · 100 分 · 01-01 12:00"]),
                      UserCardSection("用户描述", ["Mock description."])]
        )
        card_img = UserCardGenerator(config, card_info, logo_path).render()
        card_img.write_file("user_card.png")
        self.assertGreater(card_img.height, card_img.width)
        minimal_img = UserCardGenerator(
            config, UserCardInfo(platform_name="Hydro", handle="Minimal"), logo_path
        ).render()
        minimal_img.write_file("user_card_minimal.png")
        self.assertGreater(minimal_img.height, 0)
        notice_img = render_user_notice(config, "Hydro", "用户不存在",
                                        "未找到 UID 为 999 的用户", logo_path)
        notice_img.write_file("user_card_notice.png")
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

        output_img.write_file("test_font.png")
        self.assertIsNotNone(output_img)


if __name__ == '__main__':
    unittest.main()
