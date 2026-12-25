"""用临时的第五个主题验证注册、数据绑定、图片输出与输入边界。"""

from datetime import date, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from xml.etree import ElementTree

from easy_pixie import DataProvider, Layout, Views, color_to_hex
from easy_pixie.lines import Line

from peeper import generate_user_card, render_daily
from peeper.config import Config
from peeper.models import UserCardInfo, UserCardSection
from peeper.registry import THEMES, discover_themes, xml_theme
from peeper.statistics.board import build_board
from peeper.views import ROOT
from peeper.views.board_layout import BoardLayout
from peeper.views.providers.board_content import Summary
from peeper.views.providers.board_data_provider import BoardDataProvider
from peeper.views.providers.footer_provider import FooterProvider
from peeper.views.providers.user_card_provider import (
    UserCardProvider,
    prepare_card,
    section_data,
)
from peeper.views.user_card_layout import UserCardLayout
from test.preview import long_board


class XmlThemeTests(TestCase):
    def test_providers_expose_bindings_without_rendering_the_view(self):
        cfg = Config(self.enterContext(TemporaryDirectory()), {"handler": "Hydro", "board_name": "OJ"})
        model = build_board(long_board(2), date.today(), "rank", "Accepted", 10, True)
        info = UserCardInfo("Hydro", "李华", metrics=[("排名", "1")])
        for name, views in THEMES.items():
            with self.subTest(theme=name):
                board = views["rank"](cfg, model, "").provider
                card = views["user"](cfg, info).provider
                self.assertIsInstance(board, BoardDataProvider)
                self.assertIsInstance(card, UserCardProvider)
                with (
                    patch.object(Views, "render") as render,
                    patch("peeper.views.user_card_layout.download_image") as download,
                ):
                    board_data = board.provide()
                    card_data = card.provide()
                    render.assert_not_called()
                    download.assert_not_called()
                for provider in (board, card, FooterProvider("OJ")):
                    self.assertIsInstance(provider, DataProvider)
                    self.assertFalse(hasattr(provider, "render"))
                self.assertIn("copyright", board_data["footer"])
                self.assertIn("copyright", card_data["footer"])
                self.assertIs(board_data["model"], model)
                self.assertIs(card_data["info"], info)
                for key in ("model", "tables", "summary", "columns", "width"):
                    self.assertIn(key, board_data)
                for key in ("info", "card", "metrics", "columns", "source", "platform_id", "width"):
                    self.assertIn(key, card_data)

    def test_card_does_not_depend_on_board_flow(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        cfg = Config(str(root), {"board_name": "OJ"})
        info = UserCardInfo("Hydro", "李华", metrics=[("通过", "42")])
        for name, flow in (("press", "balanced"), ("misc", "paired")):
            with self.subTest(theme=name):
                source = ROOT / name
                tree = ElementTree.parse(source / f"{name}.xml")
                tree.find("Resources/String[@name='flow']").set("value", flow)
                for node in tree.findall(".//*[@src]"):
                    node.set("src", str((source / node.get("src")).resolve()))
                path = root / f"{name}.xml"
                tree.write(path, encoding="utf-8")
                card = xml_theme(path)["user"](cfg, info)
                expected = THEMES[name]["user"](cfg, info)
                fields = card.provider.provide()
                self.assertEqual(fields["width"], expected.provider.provide()["width"])
                self.assertEqual("gradient" in fields, name == "misc")
                image, original = card.render(), expected.render()
                self.assertEqual((image.width, image.height), (original.width, original.height))

    def test_garden_timeline_connects_multiline_entries_only(self):
        info = UserCardInfo("OJ", "甲", sections=[UserCardSection("活动", ["很长的内容" * 20, "B"])])
        card = THEMES["garden"]["user"](None, info)
        image = card.render()
        # 穿过两枚圆点的竖线。第一项换行后，连接线应延伸到下一项的圆点。
        x = card.views.frame.padding + int(card.views.resources["dimen.margin"]) + 21
        colors = [color_to_hex(image.get_color(x, y)) for y in range(image.height)]

        def color(key):
            return card.views.resources["color." + key].lower() + "ff"

        first = colors.index(color("rust"), 500)
        last = colors.index(color("moss"), first)
        self.assertGreater(last - first, 100)
        self.assertEqual(set(colors[first + 20 : last - 6]), {color("sage")})
        self.assertEqual(colors[last + 25], color("paper"))

    def test_empty_tips_are_optional(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        cfg = Config(str(root), {"board_name": "OJ"})
        folder = root / "data"
        folder.mkdir(exist_ok=True)
        footer = FooterProvider("OJ", config=cfg)
        self.assertEqual(footer.provide()["tip"], "")
        for content in ("[]", '[{"tips": []}]'):
            (folder / "tips.json").write_text(content, encoding="utf-8")
            self.assertEqual(footer.provide()["tip"], "")

    def test_layouts_share_easy_pixie_render(self):
        for cls in (BoardLayout, UserCardLayout):
            self.assertIs(cls.render, Layout.render)

    def test_footer_tip_and_cutoff_are_board_only(self):
        cfg = Config(self.enterContext(TemporaryDirectory()), {"handler": "Hydro", "board_name": "OJ"})
        with patch("peeper.views.providers.footer_provider.rand_tips", return_value="提示") as tips:
            board = FooterProvider("OJ", datetime(2026, 1, 2, 3, 4, 5), cfg).provide(
                caption="Ocean", detailed=True
            )
            card = FooterProvider("OJ").provide()
        tips.assert_called_once_with(cfg)
        self.assertEqual(board["time"], "Data cutoff 2026/01/02 03:04:05.")
        self.assertEqual(board["tip"], "提示")
        self.assertEqual(board["caption"], "Ocean.")
        self.assertTrue(card["time"].startswith("Generated at "))
        self.assertEqual(card["tip"], "")
        self.assertEqual(card["copyright"], board["copyright"])

    def test_extra_theme_only_needs_xml(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        cfg = Config(str(root), {"handler": "Hydro", "board_name": "Test OJ"})
        folder = root / "extra"
        folder.mkdir()
        (folder / "extra.xml").write_text(
            """<Views>
            <Resources>
                <String name="flow" value="paired"/>
                <Dimen name="span" value="400"/>
                <Dimen name="logo" value="42"/>
                <Dimen name="margin" value="0"/>
                <Color name="ink" value="#234567"/>
            </Resources>
            <View name="BoardView">
                <Column background="#ffffff">
                    <Image id="logo" width="@dimen.logo" height="@dimen.logo"/>
                    <Text lineHeight="em" maxLines="1" id="title" color="@color.ink"/>
                    <Text lineHeight="em" maxLines="1" id="model.mode"/>
                    <Text lineHeight="em" maxLines="1" for="table in tables" id="table.title"/>
                    <Text lineHeight="em" maxLines="1" for="table in tables" id="table.data.maximum"/>
                    <Text lineHeight="em" maxLines="1" for="group in groups">分组</Text>
                    <Text lineHeight="em" maxLines="1" if="@summary" id="summary.peak"/>
                </Column>
            </View>
            <View name="UserCardView">
                <Column background="#ffffff">
                    <Text lineHeight="em" maxLines="1" id="info.handle"/>
                    <Text lineHeight="em" maxLines="1" id="source"/>
                </Column>
            </View>
            </Views>""",
            encoding="utf-8",
        )
        (folder / "unused.xml").write_text("unused")
        extra = discover_themes(root)
        self.assertEqual(list(extra), ["extra"])
        with (
            patch.dict(THEMES, extra),
            patch.object(Line, "draw", autospec=True, side_effect=Line.draw) as draw,
        ):
            for mode in ("now", "full", "rank"):
                image = render_daily(long_board(2), cfg, target=date.today(), theme="extra", mode=mode)
                self.assertEqual(image.width, 400)
                self.assertLess(image.get_color(21, 21).r, 0.5)
                labels = [call.args[0].text for call in draw.call_args_list]
                self.assertIn(mode, labels)
                self.assertIn("题数排名", labels)
                self.assertIn("分组", labels)
                draw.reset_mock()
            with patch("peeper.api.get_handler") as handler:
                handler.return_value.__enter__.return_value.get_user.return_value = UserCardInfo(
                    "Hydro", "李华"
                )
                card = generate_user_card(cfg, theme="extra", uid="1")
            self.assertEqual(card.width, 400)
            self.assertEqual([call.args[0].text for call in draw.call_args_list], ["李华", "Hydro"])

    def test_verdict_is_independent_of_title(self):
        text = "题 · Accepted · A · Wrong Answer · 0 分 · 12:00"
        structured = UserCardSection("提交动态", [text, "", "成功"], ["Wrong Answer", "", "Accepted"])
        self.assertEqual([e["accepted"] for e in section_data(structured)["events"]], [False, True])
        self.assertEqual(section_data(UserCardSection("最近提交", [text]))["events"], [])
        self.assertEqual(section_data(UserCardSection("介绍", [text]))["paragraphs"], [text])

    def test_missing_verdict_keeps_event_without_assuming_acceptance(self):
        text = "B · Accepted · 100 分 · 12:00"
        section = UserCardSection("最近提交", ["", "A", text], ["", "Accepted"])
        self.assertEqual(
            section_data(section)["events"],
            [{"text": "A", "accepted": True}, {"text": text, "accepted": False}],
        )
        self.assertEqual(section_data(UserCardSection("最近提交", [text]))["paragraphs"], [text])

    def test_metric_roles(self):
        info = UserCardInfo(
            "Hydro", "李华", metrics=[("ACM 场次", "2"), ("通过比例", "98%")], accepted_metrics={"通过比例"}
        )
        card = prepare_card(info)["card"]
        row = card.metric_rows[0]
        self.assertEqual(list(card.balanced_rows), [row])
        self.assertEqual([m["accepted"] for m in row], [False, True])

    def test_reused_board_reads_current_model(self):
        cfg = Config(self.enterContext(TemporaryDirectory()), {"handler": "Hydro", "board_name": "OJ"})
        for name, theme in THEMES.items():
            with self.subTest(theme=name):
                model = build_board(long_board(36), date.today(), "rank", "Accepted", 36, True)
                layout = theme["rank"](cfg, model, "")
                first = layout.render()
                model.rankings.clear()
                second = layout.render()
                self.assertLess(second.width, first.width)
                if "tables" in (data := layout.provider.provide()):
                    self.assertEqual(data["tables"][0]["columns"], [])

    def test_real_handle_matching_missing_message_keeps_initial(self):
        self.assertEqual(prepare_card(UserCardInfo("OJ", "用户不存在"))["initial"], "用")
        self.assertEqual(prepare_card(UserCardInfo("OJ", "Not found", missing=True))["initial"], "?")

    def test_peak_marker_does_not_need_palette(self):
        model = build_board(long_board(0), date.today(), "now", "Accepted", 10, True)
        model.stats.hourly_data = {"1": (0.5, 2), "2": (0, 2)}
        hours = Summary(model).hours
        self.assertEqual([item["peak"] for item in hours[:3]], [False, True, True])
        self.assertNotIn("color", hours[1])
        model.stats.hourly_data.clear()
        self.assertFalse(Summary(model).hours[0]["peak"])

    def test_all_themes_cap_after_folding_and_report_omissions(self):
        cfg = Config(self.enterContext(TemporaryDirectory()), {"handler": "Hydro", "board_name": "OJ"})
        daily = long_board(110)
        for row in daily.rankings[:10]:
            row.unrated = True
        model = build_board(daily, date.today(), "rank", "Accepted", 100, True)
        for theme, views in THEMES.items():
            with self.subTest(theme=theme):
                data = views["rank"](cfg, model, "").provider.provide()
                if theme == "misc":
                    table = data["sections"][0]["table"]
                    self.assertEqual(len(table["rows"]), 100)
                    self.assertIn("另有 10 人", table["hint"])
                elif theme == "press":
                    self.assertNotIn("accent", data["tables"][0])
                    self.assertIs(data["tables"][0]["columns"][0], data["groups"][0][0]["rows"])
                    columns = data["groups"][0]
                    self.assertEqual(sum(len(col["rows"]) for col in columns), 100)
                    self.assertIn("另有 10 ", columns[-1]["note"])
                else:
                    self.assertNotIn("groups", data)
                    table = data["tables"][0]
                    self.assertEqual(len(table["data"].rows), 100)
                    self.assertIn("另有 10 ", table["omitted"])

    def test_card_only_prepares_requested_sections(self):
        info = UserCardInfo("Hydro", "李华", sections=[UserCardSection("介绍", ["简介"])])
        with patch("peeper.views.providers.user_card_provider.section_data", wraps=section_data) as parse:
            card = prepare_card(info)["card"]
            self.assertEqual(card.blocks[0]["lines"], ["简介"])
            parse.assert_not_called()
            self.assertEqual(card.sections[0]["paragraphs"], ["简介"])
            parse.assert_called_once()
