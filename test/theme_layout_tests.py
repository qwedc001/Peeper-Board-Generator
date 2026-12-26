"""Exercise real Pixie text placement, not just the dimensions of the finished PNG."""

import asyncio
import copy
from contextlib import contextmanager
from datetime import date, datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pixie
from easy_pixie import (
    FontFamily,
    GradientColor,
    Painter,
    Text,
    Views,
    square_image,
    template,
)
from easy_pixie.lines import Line
from easy_pixie.lines import draw_block as draw_text

from peeper import aio, generate_user_card, render_daily
from peeper.constants import IMAGE_COPYRIGHT, VERSION_INFO
from peeper.handlers.hydro import HydroHandler
from peeper.models import SubmissionData, UserCardInfo, UserCardSection, UserData
from peeper.registry import THEMES as REGISTERED_THEMES
from peeper.registry import get_view
from peeper.statistics.board import build_board
from peeper.views import ROOT
from peeper.views.providers import board_tables
from peeper.views.providers.board_sections import progress_rows, summary_fields
from peeper.views.providers.board_tables import make_table
from peeper.views.providers.footer_provider import FooterProvider
from peeper.views.user_card_layout import UserCardLayout
from test.offline_hydro import OfflineHydro
from test.preview import avatar, long_board, profile
from test.theme_tests import THEMES

DEFAULT = FontFamily()
PRESS_FONTS = template(ROOT / "press/press.xml").fonts
GARDEN_FONTS = template(ROOT / "garden/garden.xml").fonts


def footer_component(content):
    return template(ROOT / "night/night.xml").inflate(
        "Footer",
        {
            "data": content,
            "ink": "#111",
            "muted": "#555",
            "accent": "#123",
            "size": 24,
            "font_weight": "M",
            "height": 145,
        },
    )


def misc_blocks(entry, **data):
    theme = template(ROOT / "misc/misc.xml")
    with patch("easy_pixie.view.draw_block", wraps=draw_text) as paint:
        image = theme.render(entry, data, width=1024)
    return image, [call.args[1] for call in paint.call_args_list]


def ranking(rows):
    table = {
        "header": "训练",
        "title": "过题",
        "top": "",
        "hint": "",
        "columns": 1,
        "rows": progress_rows(make_table("过题", rows, False).rows),
    }
    _, blocks = misc_blocks("Ranking", table=table)
    return blocks[2:]


def text_title(title):
    with patch("easy_pixie.view.draw_block", wraps=draw_text) as paint:
        Text(" ".join(title.split()), size=72, font_weight="H", max_lines=2).render(1024)
    return paint.call_args.args[1]


@contextmanager
def capture_text(case):
    drawn = []
    original = Line.draw

    def measure(line, image, x, y, color):
        value = line.text
        width = round(line.width)
        if width:
            case.assertGreaterEqual(x, -1, value)
            case.assertLessEqual(x + width, image.width + 1, value)
            case.assertGreaterEqual(y, 0, value)
            case.assertLessEqual(y + line.font.size, image.height, value)
            drawn.append((str(value), x, y, width))
        original(line, image, x, y, color)

    with patch.object(Line, "draw", measure):
        yield drawn


def check_credit(case, text):
    case.assertEqual(text.count(IMAGE_COPYRIGHT), 1)
    case.assertIn("Peeper Board Generator", text)
    case.assertIn(VERSION_INFO, text)
    for label in ("赛点晨报", "夜航", "苔庭", "NIGHT", "G A R D E N"):
        case.assertNotIn(label, text)


class FontTests(OfflineHydro):
    def test_board_and_card_share_one_family(self):
        resolve = FontFamily.path
        for theme, fonts in (
            ("press", PRESS_FONTS),
            ("night", DEFAULT),
            ("garden", GARDEN_FONTS),
            ("misc", DEFAULT),
        ):
            for kind in ("daily", "rank", "user"):
                with (
                    self.subTest(theme=theme, kind=kind),
                    patch.object(FontFamily, "path", autospec=True, side_effect=resolve) as calls,
                ):
                    if kind == "user":
                        info = UserCardInfo("Hydro", "李华", timeline=["简介"])
                        get_view(theme, kind)(self.config, info).render()
                    else:
                        render_daily(
                            long_board(15),
                            self.config,
                            target=date.today(),
                            theme=theme,
                            mode="now" if kind == "daily" else kind,
                        )
                    self.assertTrue(calls.called)
                    for call in calls.call_args_list:
                        actual = call.args[0]
                        self.assertEqual(actual, fonts)

    def test_font_metrics_and_wrapping(self):
        text = "李华 ABC 0123456789" * 4
        for fonts, family in ((PRESS_FONTS, "SourceHanSerifCN"), (GARDEN_FONTS, "ResourceHanRoundedCN")):
            for weight, style in (("M", "Medium"), ("B", "Heavy"), ("H", "Heavy")):
                with self.subTest(weight=weight, family=family):
                    path = Path(fonts.brush(weight, 32).typeface.file_path)
                    self.assertEqual(path.stem, f"{family}-{style}")
                    self.assertEqual(path.parent.name, family)
                    lines = fonts.wrap_lines([text], 213, 32, weight)
                    self.assertEqual(" ".join(lines).replace(" ", ""), text.replace(" ", ""))
                    for line in lines:
                        self.assertLessEqual(fonts.layout(line, weight, 32).width, 213)

    def test_empty_tips(self):
        for fonts in (DEFAULT, PRESS_FONTS, GARDEN_FONTS):
            self.assertEqual(fonts.wrap_lines([""], 640, 28), [])


class FrameTests(OfflineHydro):
    def check_frame(self, image, radius):
        path = str(self.root / "rounded.png")
        image.write_file(path)
        png = pixie.read_image(path)
        w, h = png.width, png.height
        for x, y in [(0, 0), (32, 32), (31, h // 2), (w // 2, 31)]:
            for col in (x, w - 1 - x):
                for row in (y, h - 1 - y):
                    self.assertEqual(png.get_color(col, row).a, int(radius == 0 and x == y == 32))
        for x, y in [(32, h // 2), (w - 33, h // 2), (w // 2, 32), (w // 2, h - 33)]:
            self.assertEqual(png.get_color(x, y).a, 1)
        # The diagonal crosses the circular edge at r * (1 - 1/sqrt(2)).
        edge = 32 + round(radius * (1 - 2**-0.5))
        self.assertEqual(png.get_color(edge - 2, edge - 2).a, 0)
        self.assertEqual(png.get_color(edge + 2, edge + 2).a, 1)

    def test_all_registered_output_frames(self):
        for theme, views in REGISTERED_THEMES.items():
            with self.subTest(theme=theme):
                path = ROOT / theme / f"{theme}.xml"
                radius = template(path).frame.radius
                for renderer in views.values():
                    self.assertEqual(renderer.args, (path,))
                for mode in ("now", "full", "rank"):
                    image = render_daily(
                        long_board(30),
                        self.config,
                        target=date.today(),
                        mode=mode,
                        limit=30,
                        theme=theme,
                    )
                    self.check_frame(image, radius)
                info = UserCardInfo("Hydro", "李华")
                self.check_frame(views["user"](self.config, info).render(), radius)


class MiscLayoutTests(OfflineHydro):
    """核验标题、提示和署名的排版。"""

    def test_board_geometry_and_attribution(self):
        data = long_board(0)
        data.snapshot_at = datetime(2026, 12, 21, 0, 5, 12)
        gradient = GradientColor(["#00c6ff", "#0072ff"], [0.0, 1.0], "Ocean")
        with (
            patch("easy_pixie.pick_gradient_color", return_value=gradient),
            patch("peeper.views.providers.footer_provider.rand_tips", return_value="一条测试提示") as choose,
            patch("easy_pixie.view.draw_block", wraps=draw_text) as text,
            capture_text(self) as drawn,
        ):
            image = render_daily(data, self.config, target=date.today(), mode="rank", theme="misc")
        choose.assert_called_once_with(self.config)
        self.assertEqual((image.width, image.height), (1312, 1204))
        marks = [(t.content, x, y) for _, t, x, y in (call.args for call in text.call_args_list)]
        self.assertEqual(next((x, y) for v, x, y in marks if v.endswith("Rank List")), (128, 300))
        positions = {label: (x, y) for label, x, y, _ in drawn}
        self.assertEqual(positions["当前题数排名"][0], 128 + 140 + 12)
        self.assertEqual(positions["Tips:"], (128, 721))
        self.assertEqual(positions["一条测试提示"], (128 + DEFAULT.layout("Tips:", "H", 36).width + 12, positions["Tips:"][1] + 8))
        generator = positions["Peeper Board Generator"]
        version_x = 128 + DEFAULT.layout("Peeper Board Generator", "H", 36).width + 12
        self.assertEqual(positions[VERSION_INFO], (version_x, generator[1] + 16))
        self.assertEqual(generator[1] - positions["Tips:"][1], 120)
        self.assertEqual(positions["Ocean."], (128, generator[1] + 134))
        self.assertIn("Data cutoff 2026/12/21 00:05:12.", [row[0] for row in drawn])
        credit = next(row for row in drawn if row[0] == IMAGE_COPYRIGHT)
        self.assertEqual((credit[1] + credit[3], credit[2]), (image.width - 128, generator[1] + 152))
        self.assertEqual(sum(mark[0] == IMAGE_COPYRIGHT for mark in marks), 1)

    def test_card_platform_fallback_and_spacing(self):
        with (
            capture_text(self) as drawn,
            patch("peeper.views.providers.footer_provider.rand_tips") as choose,
        ):
            info = UserCardInfo("Hydro", "Alice")
            image = get_view("misc", "user")(self.config, info).render()
        choose.assert_not_called()
        self.assertEqual((image.width, image.height), (1472, 813))
        stamp = next(row for row in drawn if row[0].startswith("Generated at"))
        source = next(row for row in drawn if row[0] == "From Hydro")
        self.assertEqual(stamp[1:3], (128, 568))
        self.assertEqual(source[1:3], (128, stamp[2] + 34))

    def test_misc_labels_fit_by_pixel_width(self):
        narrow = "i" * 32
        wide = "李华" * 32
        rows = [
            {"user": name, "rank": rank, "Accepted": 100 - rank}
            for rank, name in enumerate((narrow, wide), 1)
        ]
        _, first, _, rank2, second, value2 = ranking(rows)
        self.assertEqual(first.lines[0].text, narrow)
        (name,) = second.lines
        self.assertIn("…", name.text[1:-1])
        width = sum(block.lines[0].width for block in (rank2, second, value2))
        self.assertLessEqual(width + 32 + 28 + 36, 1024)
        self.assertGreater(width + 32 + 28 + 36, 1024 - 32)
        title = text_title(wide)
        self.assertEqual(len(title.lines), 2)
        self.assertTrue(title.lines[-1].text.endswith("…"))
        self.assertTrue(all(line.width <= 1024 for line in title.lines))

    def test_external_labels_keep_both_sides_of_a_newline(self):
        rows = [{"user": "李华\r\n007", "rank": 1, "Accepted": 1}]
        name = ranking(rows)[1]
        self.assertEqual([row.text for row in name.lines], ["李华 007"])
        title = text_title("A\nB\nC")
        self.assertEqual([row.text for row in title.lines], ["A B C"])

    def test_long_usernames_preserve_distinct_suffixes(self):
        prefix = "LiHua_0123456789_ABCDEFGHIJKLMNOPQRSTUVWXYZ_"
        rows = [
            {"user": prefix + suffix, "rank": rank, "Accepted": 100 - rank}
            for rank, suffix in enumerate(("01", "02"), 1)
        ]
        blocks = ranking(rows)
        for i, suffix in enumerate(("01", "02")):
            rank, name, value = blocks[3 * i : 3 * i + 3]
            (line,) = name.lines
            self.assertTrue(line.text.startswith("LiHua_"))
            self.assertTrue(line.text.endswith("_" + suffix))
            self.assertEqual(line.text.count("…"), 1)
            self.assertLessEqual(line.width + rank.lines[0].width + value.lines[0].width, 1024 - 32 - 28 - 36)

    def test_submit_detail_height_matches_painted_end(self):
        for verdicts in (None, {"Accepted": 9, "Wrong Answer": 3}):
            for average in (-1, 75):
                with self.subTest(verdicts=verdicts, average=average):
                    stats = SimpleNamespace(
                        total_submits=12,
                        ac_rate=0.75,
                        avg_score=average,
                        users_submitted=5,
                        verdict_data={"verdicts": verdicts},
                    )
                    image, blocks = misc_blocks("Summary", stats=summary_fields(stats, "Accepted", "AC"))
                    expected = blocks[0].height + 16 + blocks[1].height
                    if verdicts:
                        detail = blocks[-1]
                        self.assertEqual(detail.line_height, int(detail.font.default_line_height() * 1.2))
                        expected += 16 + detail.height
                    self.assertEqual(image.height, expected)

    def test_palette_follows_wrapped_source_without_star_note(self):
        source = "线上评测系统" * 15
        for tip in ("", "测试" * 40):
            with self.subTest(tip=tip), capture_text(self) as drawn:
                with patch("peeper.views.providers.footer_provider.rand_tips", return_value=tip):
                    footer = footer_component(FooterProvider(source, config=self.config).provide(caption="Ocean"))
                footer.measure(1056).draw(pixie.Image(1312, 1800), 128, 0)
                self.assertNotIn("* 不计入排名", [r[0] for r in drawn])
                if tip:
                    tip_x = 128 + DEFAULT.layout("Tips:", "H", 32).width + 12
                    lines = [row for row in drawn if row[1] == tip_x]
                    self.assertEqual("".join(row[0] for row in lines), tip)
                else:
                    self.assertNotIn("Tips:", [row[0] for row in drawn])
                last_source, caption = drawn[-3:-1]
                self.assertEqual(caption[0], "Ocean")
                self.assertEqual(caption[2] - last_source[2], 34)
                self.assertEqual(caption[3], DEFAULT.layout("Ocean", "M", 20).width)

    def test_misc_card_numbers_keep_digits_and_shared_size(self):
        digits = "1234567890" * 2
        info = UserCardInfo("Hydro", "Alice", rating=digits, rank="No. 12345", accent_color="#0072ff")
        values = [("题数", "1"), ("提交", "12"), ("分数", "100.00"), ("通过率", "100.00%")]
        info.metrics = values
        with patch("easy_pixie.view.draw_block", wraps=draw_text) as draw:
            get_view("misc", "user")(self.config, info).render()
        blocks = {"".join(line.text for line in c.args[1].lines): c.args[1] for c in draw.call_args_list}
        self.assertGreater(len(blocks[digits].lines), 1)
        self.assertEqual("".join(line.text for line in blocks[digits].lines), digits)
        self.assertEqual(len({blocks[v].line_height for _, v in values}), 1)
        for _, value in values:
            self.assertEqual([line.text for line in blocks[value].lines], [value])

    def test_misc_star_note_tracks_visible_rows(self):
        data = long_board(3)
        data.rankings[1].unrated = True
        for show in (True, False):
            with self.subTest(show=show), capture_text(self) as drawn:
                self.config.get_config()["show_unrated"] = show
                render_daily(data, self.config, target=date.today(), mode="rank", theme="misc")
                labels = [row[0] for row in drawn]
                self.assertNotIn("* 不计入排名", labels)

    def test_misc_wraps_tip_to_available_width(self):
        tip = "换行测试" * 20
        counts = []
        for separate in (False, True):
            with (
                patch("peeper.views.providers.footer_provider.rand_tips", return_value=tip),
                capture_text(self) as drawn,
            ):
                image = render_daily(
                    long_board(36),
                    self.config,
                    target=date.today(),
                    mode="rank",
                    theme="misc",
                    limit=36,
                    separate_columns=separate,
                )
            tip_x = 128 + DEFAULT.layout("Tips:", "H", 36).width + 12
            lines = [row for row in drawn if row[1] == tip_x]
            self.assertEqual("".join(row[0] for row in lines), tip)
            for _, x, _, width in lines:
                self.assertLessEqual(x + width, image.width - 128)
            counts.append(len(lines))
        self.assertEqual(counts, [3, 1])


class FooterTests(OfflineHydro):
    def test_shared_footer_entry_points(self):
        for theme, views in REGISTERED_THEMES.items():
            for kind in ("daily", "rank", "user"):
                with (
                    self.subTest(theme=theme, kind=kind),
                    capture_text(self) as drawn,
                ):
                    if kind == "user":
                        views[kind](self.config, UserCardInfo("Hydro", "Alice")).render()
                    else:
                        render_daily(
                            long_board(1),
                            self.config,
                            target=date.today(),
                            mode="now" if kind == "daily" else "rank",
                            theme=theme,
                        )
                    shared = template(ROOT / "misc/misc.xml").entries["Footer"]
                    self.assertIs(template(ROOT / theme / f"{theme}.xml").entries["Footer"], shared)
                    self.assertEqual(sum(row[0] == IMAGE_COPYRIGHT for row in drawn), 1)

    def test_tip_wrap_credit_and_time_source(self):
        tip = "接下来请检查每一行的显示范围" * 8 + "\n最后一行"
        for theme in REGISTERED_THEMES:
            for mode in ("full", "rank", "now"):
                data = long_board(30)
                if mode == "full":
                    data.snapshot_at = datetime(2026, 12, 21, 0, 5, 12)
                with (
                    self.subTest(theme=theme, mode=mode),
                    patch("peeper.views.providers.footer_provider.rand_tips", return_value=tip) as choose,
                    capture_text(self) as drawn,
                ):
                    render_daily(
                        data,
                        self.config,
                        target=date.today(),
                        theme=theme,
                        mode=mode,
                        limit=30,
                    )
                    choose.assert_called_once_with(self.config)
                    labels = [row[0] for row in drawn]
                    text = "".join(labels)
                    check_credit(self, text)
                    self.assertIn(
                        "From " + self.config.get_config()["board_name"],
                        [label.removesuffix(".") for label in labels],
                    )
                    self.assertIn("Tips:" + tip.replace("\n", "") + "Peeper Board Generator", text)
                    if mode == "full":
                        self.assertIn(
                            "Data cutoff 2026/12/21 00:05:12", [label.removesuffix(".") for label in labels]
                        )
                        self.assertNotIn("Generated at", text)
                    else:
                        self.assertIn("Generated at", text)
                        self.assertNotIn("Data cutoff", text)

    def test_board_tip_wraps_without_star_note(self):
        data = long_board(4)
        data.rankings[1].unrated = True
        self.config.get_config()["show_unrated"] = True
        tip = "长提示换行" * 12
        for theme in REGISTERED_THEMES:
            with (
                self.subTest(theme=theme),
                patch("peeper.views.providers.footer_provider.rand_tips", return_value=tip),
                capture_text(self) as drawn,
            ):
                render_daily(data, self.config, target=date.today(), theme=theme, mode="rank")
                self.assertNotIn("* 不计入排名", [r[0] for r in drawn])
                start = next(i for i, row in enumerate(drawn) if row[0] == "Tips:")
                end = next(i for i, row in enumerate(drawn) if row[0].startswith("Peeper Board"))
                lines = drawn[start + 1 : end]
                self.assertEqual("".join(row[0] for row in lines), tip)
                self.assertGreater(len(lines), 1)
                step, gap = (48, 64) if theme == "misc" else (46, 42)
                self.assertEqual(lines[1][2] - lines[0][2], step)
                self.assertEqual(drawn[end][2] - lines[-1][2], step + gap)

    def test_note_keeps_star_out_of_tip_row(self):
        with capture_text(self) as drawn:
            with patch("peeper.views.providers.footer_provider.rand_tips", return_value="测试提示"):
                footer = footer_component(FooterProvider("OJ", config=self.config).provide(note="估算值"))
            footer.measure(1056).draw(pixie.Image(1312, 1800), 128, 0)
        positions = {text: y for text, _, y, _ in drawn}
        self.assertNotIn("* 不计入排名", positions)
        self.assertEqual(positions["Tips:"] - positions["估算值"], 52)
        self.assertEqual(positions["测试提示"] + 28, positions["Tips:"] + 32)

    def test_card_copyright_drawn_once_in_every_theme(self):
        # Both Canvas and Misc text blocks ultimately paint positioned lines.
        for theme in REGISTERED_THEMES:
            for source in ("", "数据来源" * 28):
                with (
                    self.subTest(theme=theme, source=source),
                    patch.object(Line, "draw", autospec=True, side_effect=Line.draw) as paint,
                ):
                    info = UserCardInfo("Hydro", "Alice", data_source=source)
                    image = get_view(theme, "user")(self.config, info).render()
                    rows = [call.args for call in paint.call_args_list]
                    text = "".join(row[0].text for row in rows)
                    check_credit(self, text)
                    self.assertIn("Generated at", text)
                    self.assertNotIn("Tips:", text)
                    generator_y = next(r[3] for r in rows if r[0].text.startswith("Peeper Board"))
                    timestamp_y = next(r[3] for r in rows if r[0].text.startswith("Generated at"))
                    self.assertEqual(timestamp_y - generator_y, 60)
                    if not source:
                        # Misc paints in the padded frame. Other cards add it after layout.
                        inset = template(ROOT / theme / f"{theme}.xml").frame.inset
                        self.assertEqual(
                            rows[-1][1].height - inset - timestamp_y,
                            {"misc": 213, "night": 213, "garden": 173, "press": 177}[theme],
                        )
                    credit, _, x, y, _ = next(r for r in rows if r[0].text == IMAGE_COPYRIGHT)
                    self.assertGreaterEqual(x, 0)
                    self.assertLessEqual(x + credit.width, image.width)
                    self.assertGreaterEqual(y, 0)
                    self.assertLess(y + credit.font.size, image.height)

    def test_compact_cards_wrap_long_sources_and_credit_once(self):
        source = "数据来源" * 28
        for theme in REGISTERED_THEMES:
            with self.subTest(theme=theme), capture_text(self) as drawn:
                info = UserCardInfo("Hydro", "Alice", data_source=source)
                get_view(theme, "user")(self.config, info).render()
                text = "".join(row[0] for row in drawn)
                check_credit(self, text)
                self.assertIn("Generated at", text)
                self.assertNotIn("Tips:", text)
                self.assertIn("From " + source, text)
                stamp = next(row for row in drawn if row[0].startswith("Generated at"))
                first = next(row for row in drawn if row[0].startswith("From "))
                self.assertEqual(first[1:3], (stamp[1], stamp[2] + 34))

    def test_no_tip_file_retains_credit(self):
        (self.root / "data/tips.json").unlink()
        for theme in REGISTERED_THEMES:
            with self.subTest(theme=theme), capture_text(self) as drawn:
                render_daily(
                    long_board(1),
                    self.config,
                    target=date.today(),
                    theme=theme,
                    mode="rank",
                )
                text = "".join(row[0] for row in drawn)
                check_credit(self, text)
                self.assertNotIn("Tips:", text)


class ColumnTests(OfflineHydro):
    def check_order(self, drawn, names, columns):
        positions = [(label, x, y) for label, x, y, _ in drawn if label in names]
        self.assertEqual([label for label, _, _ in positions], names)
        if not names:
            return
        xs = sorted({x for _, x, _ in positions})
        self.assertEqual(len(xs), columns)
        self.assertEqual(positions, sorted(positions, key=lambda item: (item[1], item[2])))
        self.assertEqual(len({(x, y) for _, x, y in positions}), len(names))

    def test_shared_column_calculations(self):
        for theme in REGISTERED_THEMES:
            with (
                self.subTest(theme=theme),
                patch.object(board_tables, "rank_columns", wraps=board_tables.rank_columns) as columns,
                patch.object(board_tables, "rank_depth", wraps=board_tables.rank_depth) as depth,
            ):
                render_daily(
                    long_board(15),
                    self.config,
                    target=date.today(),
                    mode="rank",
                    theme=theme,
                    limit=15,
                    separate_columns=True,
                )
                columns.assert_any_call(15, True)
                if theme != "misc":
                    depth.assert_any_call(15, 2)

    def test_misc_and_all_themes_at_column_boundaries(self):
        for count, columns in [
            (0, 1),
            (1, 1),
            (14, 1),
            (15, 2),
            (16, 2),
            (29, 2),
            (30, 3),
            (31, 3),
            (100, 3),
        ]:
            data = long_board(count)
            names = [item.user.name for item in data.rankings]
            model = build_board(data, date.today(), "rank", "Accepted", 100, True)
            for enabled in (True, False):
                expected = columns if enabled else 1
                for theme in REGISTERED_THEMES:
                    with self.subTest(theme=theme, count=count, enabled=enabled):
                        view = get_view(theme, "rank")(self.config, model, "", separate_columns=enabled)
                        self.assertEqual(view.provider.tables[0].columns, expected)
                        with capture_text(self) as drawn:
                            image = view.render()
                        if theme == "misc":
                            self.assertEqual(image.width, 256 + 1056 * expected)
                            self.assertEqual([r[0] for r in drawn if r[0] in names], names)
                        else:
                            self.check_order(drawn, names, expected)
                        self.assertGreater(image.height, 0)
                        del image

    def test_ties_fold_before_column_selection(self):
        data = long_board(31)
        # A 31-way tie should fit one column, including the omitted count.
        for mode, verdict in [
            ("full", "Accepted"),
            ("now", "Accepted"),
            ("now", "Wrong Answer"),
        ]:
            for i, row in enumerate(data.rankings):
                row.user.name = f"训练{i}"
            data.submissions = [
                SubmissionData(
                    UserData(f"参赛{i}", f"participant-{i}", 0),
                    100,
                    verdict,
                    "A",
                    "测试",
                    10000 + i,
                )
                for i in range(len(data.rankings))
            ]
            names = [s.user.name for s in data.submissions]
            for theme in THEMES:
                for enabled in (True, False):
                    with self.subTest(mode=mode, verdict=verdict, theme=theme, enabled=enabled):
                        with capture_text(self) as drawn:
                            render_daily(
                                data,
                                self.config,
                                target=date.today(),
                                mode=mode,
                                verdict=verdict,
                                theme=theme,
                                separate_columns=enabled,
                            )
                        # Ignore the first AC callout in the summary.
                        start = next(
                            i
                            for i, row in enumerate(drawn)
                            if row[0] in ("当日 OJ 总榜", "今日过题数", "WA 排行榜")
                        )
                        self.check_order(drawn[start:], names[:2] + names[-2:], 1)
                        self.assertIn("省略 27 人", "".join(r[0] for r in drawn[start:]))
                        cumulative = [row[0] for row in drawn if row[0].startswith("训练")]
                        self.assertEqual(
                            len(cumulative),
                            0 if verdict != "Accepted" else (10 if mode == "full" else 5),
                        )

    def test_fold_boundaries_in_all_themes(self):
        for n, limit, hidden in ((5, 10, 0), (6, 10, 2), (4, 5, 0), (5, 5, 1)):
            start = 4 if limit == 5 else 0
            data = long_board(start + n)
            for row in data.rankings[start:]:
                row.accepted = "12"
            names = [row.user.name for row in data.rankings]
            expected = names if not hidden else (names[:8] if limit == 5 else names[:2] + names[-2:])
            for theme in REGISTERED_THEMES:
                with (
                    self.subTest(theme=theme, n=n, limit=limit),
                    patch.object(Line, "draw", autospec=True, side_effect=Line.draw) as draws,
                ):
                    render_daily(
                        data, self.config, target=date.today(), theme=theme, mode="rank", limit=limit
                    )
                    labels = [call.args[0].text for call in draws.call_args_list]
                    self.assertEqual([label for label in labels if label in names], expected)
                    markers = [label for label in labels if "省略" in label and "人" in label]
                    self.assertEqual(len(markers), int(hidden > 0))
                    if hidden:
                        self.assertIn(f"省略 {hidden} 人", markers[0])

    def test_table_cap_counts_raw_rows_after_folding(self):
        data = long_board(110)
        for row in data.rankings[:10]:
            row.unrated = True
        model = build_board(data, date.today(), "rank", "Accepted", 100, True)
        for theme in THEMES:
            (table,) = get_view(theme, "rank")(self.config, model, "").provider.tables
            self.assertEqual(table.omitted, 10)
            self.assertEqual([row.rank for row in table.rows], list(range(1, 101)))

    def test_stars_filtered_before_column_selection(self):
        data = long_board(15)
        data.rankings[3].unrated = True
        for show in (True, False):
            model = build_board(data, date.today(), "rank", "Accepted", 20, show)
            for theme in THEMES:
                view = get_view(theme, "rank")(self.config, model, "")
                with capture_text(self) as drawn:
                    view.render()
                self.assertEqual(view.provider.tables[0].columns, 2 if show else 1)
                labels = [r[0] for r in drawn]
                self.assertEqual("*" in labels, show)
                self.assertNotIn("* 不计入排名", labels)


class CardTests(OfflineHydro):
    def test_card_api_with_avatar_and_all_fields(self):
        info = profile()
        before = copy.deepcopy(info)
        for theme in THEMES:
            with (
                self.subTest(theme=theme),
                patch.object(HydroHandler, "get_user", return_value=info),
                patch(
                    "peeper.views.user_card_layout.download_image",
                    side_effect=lambda url: avatar() if url else None,
                ),
                capture_text(self) as drawn,
            ):
                image = generate_user_card(self.config, uid="1024", theme=theme)
                output = str(self.root / (theme + ".png"))
                image.write_file(output)
                self.assertEqual(pixie.read_image(output).height, image.height)
                text = "".join(row[0] for row in drawn)
                check_credit(self, text)
                self.assertIn("Generated at", text)
                self.assertNotIn("Tips:", text)
                for expected in (
                    info.platform_name,
                    info.handle,
                    info.rating,
                    info.rank,
                    info.data_source,
                    *info.social,
                    *info.timeline,
                    *[v for pair in info.metrics for v in pair],
                    *[line for part in info.sections for line in [part.title, *part.lines]],
                ):
                    self.assertIn(" ".join(expected.split()), " ".join(text.split()))
                self.assertEqual(info, before)
        self.assertEqual(self.paths, [])

    def test_missing_user_async_by_name_and_configured_theme(self):
        for theme in THEMES:
            self.config.set_config("theme", theme)
            with (
                self.subTest(theme=theme),
                patch.object(HydroHandler, "get_user", return_value=None) as lookup,
                capture_text(self) as drawn,
            ):
                asyncio.run(aio.generate_user_card(self.config, name="unknown"))
                lookup.assert_called_once_with(uid=None, name="unknown")
                labels = [item[0] for item in drawn]
                check_credit(self, "".join(labels))
                self.assertIn("用户不存在", labels)
                self.assertIn("未找到用户 unknown", labels)

    def test_sparse_profile_multirow_metrics_and_long_description(self):
        for theme in THEMES:
            renderer = get_view(theme, "user")
            base = renderer(self.config, UserCardInfo("Hydro", "空白")).render()
            for rating, rank in [("1234", ""), ("", "No. 101")]:
                info = UserCardInfo(
                    "Hydro",
                    "长昵称" * 200,
                    rating=rating,
                    rank=rank,
                    metrics=[(f"指标{i}", str(9999999 + i)) for i in range(7)],
                    sections=[UserCardSection("详细资料", ["超长简介" * 75 + "\n结束标记"])],
                )
                with (
                    self.subTest(theme=theme, rating=rating),
                    capture_text(self) as drawn,
                ):
                    image = renderer(self.config, info).render()
                    self.assertGreater(image.height, base.height)
                    content = "".join(item[0] for item in drawn)
                    self.assertIn(rating or rank, content)
                    self.assertIn("超长简介" * 75 + "结束标记", content)
                    for key, value in info.metrics:
                        self.assertIn(key, content)
                        self.assertIn(value, content)

    def test_shared_remote_pictures(self):
        for theme, views in REGISTERED_THEMES.items():
            info = profile()
            info.logo_url = "//preview.invalid/logo.png"
            portrait, logo = avatar(), avatar()
            with (
                self.subTest(theme=theme),
                patch(
                    "peeper.views.user_card_layout.download_image",
                    side_effect=[portrait, logo],
                ) as download,
                patch.object(Views, "render", autospec=True, side_effect=Views.render) as render,
            ):
                view = views["user"](self.config, info)
                self.assertIsInstance(view, UserCardLayout)
                download.assert_not_called()
                view.render()
                self.assertEqual(download.call_count, 2)
                data = render.call_args.args[2]
                self.assertIs(data["avatar"], portrait)
                self.assertIs(data["icon"], logo)

    def test_failed_avatar_and_icon_use_fallback(self):
        info = profile()
        info.logo_url = "//preview.invalid/logo.png"
        logo = str(self.root / "data/logo.png")
        for theme in REGISTERED_THEMES:
            with (
                self.subTest(theme=theme),
                patch("peeper.views.user_card_layout._fetch_image", side_effect=TimeoutError) as get,
                self.assertLogs(level="WARNING"),
            ):
                view = get_view(theme, "user")(self.config, info, logo)
                self.assertGreater(view.render().height, 0)
                self.assertEqual(get.call_args.args[0], "https://preview.invalid/logo.png")

    def test_center_crop_and_mask(self):
        source = pixie.Image(120, 40)
        source.fill(pixie.Color(1, 0, 0, 1))
        Painter(source).rectangle((40, 0, 40, 40), "#0000ff")
        tile = square_image(source, 40, 20)
        self.assertEqual(tile.get_color(0, 0).a, 0)
        self.assertEqual(tile.get_color(5, 20).r, 0)
        self.assertEqual(tile.get_color(20, 20).b, 1)

    def test_wrap_respects_width_and_hard_breaks(self):
        paragraphs = ["abc中文" * 45, "hello\nworld"]
        lines = DEFAULT.wrap_lines(paragraphs, 220, 32)
        self.assertEqual("".join(lines), paragraphs[0] + "helloworld")
        self.assertEqual(lines[-2:], ["hello", "world"])
        self.assertTrue(all(DEFAULT.layout(line, "M", 32).width <= 220 for line in lines))
