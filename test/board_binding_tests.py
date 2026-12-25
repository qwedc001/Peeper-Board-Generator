"""同一份榜单的不同布局应保留相同的排名、身份和快照来源。"""

from datetime import date, datetime
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from easy_pixie import Views
from easy_pixie.lines import Line

from peeper import render_daily
from peeper.config import Config
from peeper.models import SubmissionData
from peeper.registry import THEMES
from peeper.statistics.board import build_board
from peeper.views.providers import board_tables
from peeper.views.providers.board_data_provider import BoardDataProvider
from test.preview import long_board


class BoardBindingTests(TestCase):
    def setUp(self):
        self.config = Config(self.enterContext(TemporaryDirectory()), {"board_name": "OJ"})
        self.day = date(2026, 1, 1)

    def test_fallback_source_is_drawn_once_for_rank_and_full(self):
        daily = long_board(3)
        daily.fallback_at = datetime(2026, 1, 2, 10, 15)
        daily.estimated = True
        for theme in THEMES:
            for mode in ("rank", "full"):
                with (
                    self.subTest(theme=theme, mode=mode),
                    patch.object(Line, "draw", autospec=True, side_effect=Line.draw) as draw,
                ):
                    render_daily(daily, self.config, target=self.day, mode=mode, theme=theme)
                    text = "".join(call.args[0].text for call in draw.call_args_list)
                    self.assertIn("次日", text)
                    self.assertEqual(text.count("2026-01-02 10:15"), 1)
                    self.assertNotIn("估算值", text)
                    self.assertNotIn("理论值", text)

    def test_estimate_note_requires_scores(self):
        daily = long_board(1)
        daily.estimated = True
        model = build_board(daily, self.day, "rank", "Accepted", 10, True)
        for theme, views in THEMES.items():
            with self.subTest(theme=theme):
                provider = views["rank"](self.config, model, "").provider
                self.assertIn("估算值", provider.note)
                with patch.object(model, "rankings", []):
                    data = provider.provide()
                    self.assertFalse(data["footer"]["note"])
                    if "sections" in data:
                        self.assertFalse(data["sections"][0]["text"]["hint"])

    def test_balanced_sections_and_table_columns_share_one_fold(self):
        views = Views("""<Views>
            <Resources><String name="flow" value="balanced"/></Resources>
            <View name="BoardView"><Column>
                <Text for="s in sections" if="@s.table" id="s.table.title"/>
                <Column for="table in tables">
                    <Text id="table.title"/>
                    <Column for="column in table.columns">
                        <Text for="row in column" id="row.data.uid"/>
                    </Column>
                </Column>
            </Column></View>
        </Views>""")
        daily = long_board(15)
        model = build_board(daily, self.day, "rank", "Accepted", 15, True)
        provider = BoardDataProvider(self.config, model, views.resources)
        with (
            patch.object(board_tables, "fold_rows", wraps=board_tables.fold_rows) as fold,
            patch.object(board_tables, "rank_depth", wraps=board_tables.rank_depth) as depth,
        ):
            data = provider.provide()
            depth.assert_not_called()
            tree = views.inflate("BoardView", data)
            section, table = tree.children
            self.assertEqual(section.value, table.children[0].value)
            self.assertEqual(len(table.children[1:]), 2)
            self.assertEqual(
                [item.value for col in table.children[1:] for item in col.children],
                [row["uid"] for row in data["sections"][0]["table"]["rows"]],
            )
            views.inflate("BoardView", data)
            fold.assert_called_once()
            depth.assert_called_once_with(15, 2)

    def test_drawn_rankings_disambiguate_long_and_whitespace_names(self):
        daily = long_board(4)
        long_name = "甲乙丙丁" * 10
        names = [long_name, long_name, "同  名", "同 名"]
        for row, name in zip(daily.rankings, names, strict=True):
            row.user.name = name
        for theme in THEMES:
            with (
                self.subTest(theme=theme),
                patch.object(Line, "draw", autospec=True, side_effect=Line.draw) as draw,
            ):
                render_daily(daily, self.config, target=self.day, mode="rank", theme=theme)
                text = " ".join(call.args[0].text for call in draw.call_args_list)
                for uid in (0, 1):
                    self.assertRegex(text, rf"甲乙[甲乙丙丁]*…[甲乙丙丁]* \(UID {uid}\)")
                self.assertIn("同 名 (UID 2)", text)
                self.assertIn("同 名 (UID 3)", text)

    def test_three_columns_keep_distinct_uid_prefixes(self):
        daily = long_board(30)
        for row, uid in zip(daily.rankings[:2], ("123451", "223451"), strict=True):
            row.user.name = "甲乙丙丁" * 10
            row.user.uid = uid
        for theme in THEMES:
            with (
                self.subTest(theme=theme),
                patch.object(Line, "draw", autospec=True, side_effect=Line.draw) as draw,
            ):
                render_daily(daily, self.config, target=self.day, mode="rank", theme=theme, limit=30)
                labels = [call.args[0].text for call in draw.call_args_list]
                self.assertEqual(sum(s.startswith("甲") for s in labels), 2, labels)
                for uid in ("123451", "223451"):
                    self.assertTrue(any(s.endswith(f"(UID {uid})") for s in labels), labels)

    def test_all_layouts_expose_same_rankings_and_first_solver(self):
        daily = long_board(2)
        for i, item in enumerate(daily.rankings):
            item.user.name = "同名"
            daily.submissions.append(SubmissionData(item.user, 100, "Accepted", "A", "题", i + 1))
        model = build_board(daily, self.day, "now", "Accepted", 10, True)
        for theme, views in THEMES.items():
            with self.subTest(theme=theme):
                data = views["daily"](self.config, model, "").provider.provide()
                day, cumulative = data["tables"]
                for table in (day, cumulative):
                    rows = table["data"].rows
                    self.assertEqual([row.uid for row in rows], ["0", "1"])
                    self.assertEqual([row.name for row in rows], ["同名 (UID 0)", "同名 (UID 1)"])
                self.assertEqual(data["summary"].feature.name, "同名 (UID 0)")
                if "sections" in data:
                    first = next(s["text"] for s in data["sections"] if s["text"])
                    self.assertEqual(first["title"], "同名 (UID 0)")
