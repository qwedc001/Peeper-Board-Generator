"""Exercise real Pixie text placement, not just the dimensions of the finished PNG."""

import asyncio
import copy
from contextlib import contextmanager
from datetime import date, datetime
from unittest.mock import patch

import pixie
from easy_pixie import GradientColor, Line, draw_text

from peeper import aio, generate_user_card, render_daily
from peeper.constants import IMAGE_COPYRIGHT, VERSION_INFO
from peeper.handlers.hydro import HydroHandler
from peeper.models import SubmissionData, UserCardInfo, UserCardSection, UserData
from peeper.registry import THEMES as REGISTERED_THEMES
from peeper.registry import get_view
from peeper.statistics.board import build_board
from peeper.views import base
from peeper.views.canvas import Canvas, wrap_lines
from peeper.views.card import CardView
from peeper.views.fonts import (
    DEFAULT,
    OUTFIT,
    RESOURCE_HAN_ROUNDED_CN,
    SARASA_UI_SC,
    SOURCE_HAN_SERIF_CN,
    Font,
    FontFamily,
)
from peeper.views.footer import CompactLayout, Footer, FooterContent
from peeper.views.garden import FONTS as GARDEN_FONTS
from peeper.views.misc.sections import (
    _RankSection,
    _SimpleTextSection,
    _SubmitDetailSection,
)
from peeper.views.misc.user_card import _MetricsSection, _RatingSection
from peeper.views.press import FONTS as PRESS_FONTS
from test.offline_hydro import OfflineHydro
from test.preview import avatar, long_board, profile
from test.theme_tests import THEMES


@contextmanager
def capture_text(case):
    drawn = []
    original = Canvas._paint_line

    def measure(canvas, line, x, y, color, align):
        value = line.text
        width = original(canvas, line, x, y, color, align)
        if width:
            left = (
                x
                - width
                * {"left": 0, "center": 0.5, "right": 1}[align]
            )
            case.assertGreaterEqual(left, -1, value)
            case.assertLessEqual(left + width, canvas.image.width + 1, value)
            case.assertGreaterEqual(y, 0, value)
            case.assertLessEqual(y + max(run.size + run.y for run in line.runs), canvas.image.height, value)
            drawn.append((str(value), x, y, width))
        return width

    with patch.object(Canvas, "_paint_line", measure):
        yield drawn


def check_credit(case, text):
    case.assertEqual(text.count(IMAGE_COPYRIGHT), 1)
    case.assertIn("Peeper Board Generator", text)
    case.assertIn(VERSION_INFO, text)
    for label in ("赛点晨报", "夜航", "苔庭", "NIGHT", "G A R D E N"):
        case.assertNotIn(label, text)


class FontTests(OfflineHydro):
    def test_board_and_card_share_one_family(self):
        layout = Font.layout
        for theme, fonts in (
            ("press", PRESS_FONTS), ("night", DEFAULT),
            ("garden", GARDEN_FONTS), ("misc", DEFAULT),
        ):
            for kind in ("daily", "rank", "user"):
                with (
                    self.subTest(theme=theme, kind=kind),
                    patch.object(
                        Font, "layout", autospec=True, side_effect=layout
                    ) as calls,
                ):
                    if kind == "user":
                        info = UserCardInfo("Hydro", "李华", timeline=["简介"])
                        get_view(theme, kind)(self.config, info).render()
                    else:
                        render_daily(
                            long_board(15), self.config, target=date.today(),
                            theme=theme, mode="now" if kind == "daily" else kind,
                        )
                    self.assertTrue(calls.called)
                    for call in calls.call_args_list:
                        actual = call.args[0]
                        self.assertEqual(actual.primary.name, fonts.primary.name)
                        self.assertIs(actual.latin, fonts.latin)

    def test_font_metrics_and_wrapping(self):
        text = "李华 ABC 0123456789" * 4
        for fonts, family in ((PRESS_FONTS, SOURCE_HAN_SERIF_CN), (GARDEN_FONTS, RESOURCE_HAN_ROUNDED_CN)):
            self.assertIs(fonts.primary, family)
            self.assertIsNone(fonts.latin)
            for weight in ("M", "H"):
                path = family.path(weight)
                self.assertNotIn(" ", path.parent.name)
                with self.subTest(weight=weight, path=path):
                    run = fonts.layout("中文", weight, 32).runs[0]
                    self.assertEqual(run.face.file_path, str(path))
                    self.assertLess(run.y, 0)
                    lines = fonts.wrap_lines([text], 213, 32, weight)
                    self.assertEqual("".join(lines), text)
                    for line in lines:
                        self.assertLessEqual(fonts.layout(line, weight, 32).width, 213)

    def test_default_files_and_weights(self):
        self.assertIs(DEFAULT.primary, SARASA_UI_SC)
        self.assertIs(DEFAULT.latin, OUTFIT)
        for weight in "LRMBH":
            line = DEFAULT.layout("榜A", weight, 32)
            for run, family in zip(line.runs, (SARASA_UI_SC, OUTFIT), strict=True):
                self.assertEqual(run.face.file_path, str(family.path(weight)))
                self.assertTrue(family.path(weight).is_file())

    def test_theme_baselines_and_empty_tips(self):
        for fonts, expected in ((PRESS_FONTS, -5), (GARDEN_FONTS, -6)):
            self.assertEqual(fonts.layout("文", "M", 36).runs[0].y, expected)
        for fonts in (DEFAULT, PRESS_FONTS, GARDEN_FONTS):
            self.assertEqual(fonts.wrap_lines([""], 640, 28), [])

    def test_missing_font_preserves_default_weight(self):
        family = FontFamily("Missing", "body.ttf", "heading.ttf")
        for weight in ("M", "H"):
            with self.assertLogs("easy_pixie.font", "WARNING"):
                face = Font(family).face(weight)
            self.assertEqual(face.file_path, str(DEFAULT.primary.path(weight)))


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
                radius = views["daily"].corner_radius
                for kind, renderer in views.items():
                    module = "user_card" if kind == "user" else "board"
                    self.assertEqual(
                        renderer.__module__, f"peeper.views.{theme}.{module}"
                    )
                    self.assertIs(renderer.render, base.RoundedRenderer.render)
                    self.assertEqual(renderer.corner_radius, radius)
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
    """Layout landmarks measured on master (436771d), in final PNG coordinates."""

    def test_original_board_geometry_and_attribution(self):
        data = long_board(0)
        data.snapshot_at = datetime(2026, 12, 21, 0, 5, 12)
        gradient = GradientColor(["#00c6ff", "#0072ff"], [0.0, 1.0], "Ocean")
        with (
            patch("peeper.views.misc.board.pick_gradient_color", return_value=gradient),
            patch(
                "peeper.views.footer.rand_tips", return_value="一条测试提示"
            ) as choose,
            patch("peeper.views.misc.sections.draw_text", wraps=draw_text) as text,
            capture_text(self) as drawn,
        ):
            image = render_daily(
                data, self.config, target=date.today(), mode="rank", theme="misc"
            )
        choose.assert_called_once_with(self.config)
        self.assertEqual((image.width, image.height), (1312, 1211))
        marks = [
            (t.content, x, y)
            for _, t, x, y in (call.args for call in text.call_args_list)
        ]
        self.assertEqual(marks[0], ("当前题数排名", 260, 168))
        self.assertEqual(marks[1][1:], (128, 307))
        positions = {label: (x, y) for label, x, y, _ in drawn}
        self.assertEqual(positions["Tips:"], (128, 728))
        self.assertEqual(positions["一条测试提示"], (234, 736))
        generator = positions["Peeper Board Generator"]
        self.assertEqual(positions[VERSION_INFO], (622, 864))
        self.assertEqual(generator[1] - positions["Tips:"][1], 120)
        self.assertEqual(positions["Ocean."], (128, generator[1] + 134))
        self.assertIn("Data cutoff 2026/12/21 00:05:12.", [row[0] for row in drawn])
        credit = next(row for row in drawn if row[0] == IMAGE_COPYRIGHT)
        self.assertEqual(credit[1:3], (image.width - 128, 1000))
        self.assertFalse(any(mark[0] == IMAGE_COPYRIGHT for mark in marks))

    def test_card_platform_fallback_and_spacing(self):
        with (
            capture_text(self) as drawn,
            patch("peeper.views.footer.rand_tips") as choose,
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
        section = _RankSection(self.config, "训练", "过题", rows)
        first, second = section.section_render_materials
        self.assertEqual(first["str_uname"].lines[0].text, narrow)
        name, = second["str_uname"].lines
        self.assertIn("…", name.text[1:-1])
        width = sum(second[key].lines[0].width for key in ("str_rank", "str_uname", "str_value"))
        self.assertLessEqual(width + 32 + 28 + 36, 1248 - 2 * 128)
        title = _SimpleTextSection(self.config, "最受欢迎的题目", wide).str_title
        self.assertEqual(len(title.lines), 2)
        self.assertTrue(title.lines[-1].text.endswith("…"))
        self.assertTrue(all(line.width <= 1024 for line in title.lines))

    def test_external_labels_keep_both_sides_of_a_newline(self):
        rows = [{"user": "李华\r\n007", "rank": 1, "Accepted": 1}]
        section = _RankSection(self.config, "训练", "过题", rows)
        name = section.section_render_materials[0]["str_uname"]
        self.assertEqual([row.text for row in name.lines], ["李华 007"])
        title = _SimpleTextSection(self.config, "热门", "A\nB\nC").str_title
        self.assertEqual([row.text for row in title.lines], ["A B C"])

    def test_long_usernames_preserve_distinct_suffixes(self):
        prefix = "LiHua_0123456789_ABCDEFGHIJKLMNOPQRSTUVWXYZ_"
        rows = [
            {"user": prefix + suffix, "rank": rank, "Accepted": 100 - rank}
            for rank, suffix in enumerate(("01", "02"), 1)
        ]
        section = _RankSection(self.config, "训练", "过题", rows)
        for row, suffix in zip(section.section_render_materials, ("01", "02"), strict=True):
            line, = row["str_uname"].lines
            self.assertTrue(line.text.startswith("LiHua_"))
            self.assertTrue(line.text.endswith("_" + suffix))
            self.assertEqual(line.text.count("…"), 1)
            self.assertLessEqual(line.width + row["str_rank"].lines[0].width
                                 + row["str_value"].lines[0].width, 896)

    def test_submit_detail_height_matches_painted_end(self):
        for verdicts in (None, {"Accepted": 9, "Wrong Answer": 3}):
            for average in (-1, 75):
                with self.subTest(verdicts=verdicts, average=average):
                    section = _SubmitDetailSection(
                        self.config, 12, 0.75, 5, verdicts, avg_score=average
                    )
                    end = section.render(pixie.Image(1312, 520), 128, 73)
                    self.assertEqual(section.get_height(), end - 73)
                    self.assertEqual(section.get_height(), 211 if verdicts else 158)

    def test_palette_follows_wrapped_source_without_star_note(self):
        source = "线上评测系统" * 15
        layout = CompactLayout(
            1056, "#111", "#555", "#123", caption="Ocean"
        )
        for tip in ("", "测试" * 40):
            with self.subTest(tip=tip), capture_text(self) as drawn:
                footer = layout(FooterContent(source, "Generated at", tip))
                footer.draw(Canvas(1312, footer.height), 128, 0)
                self.assertNotIn("* 不计入排名", [r[0] for r in drawn])
                if tip:
                    lines = [row for row in drawn if row[1] == 240]
                    self.assertEqual("".join(row[0] for row in lines), tip)
                else:
                    self.assertNotIn("Tips:", [row[0] for row in drawn])
                last_source, caption = drawn[-3:-1]
                self.assertEqual(caption[0], "Ocean")
                self.assertEqual(caption[2] - last_source[2], 34)
                self.assertEqual(caption[3], DEFAULT.layout("Ocean", "M", 20).width)

    def test_misc_card_numbers_keep_digits_and_shared_size(self):
        digits = "1234567890" * 2
        info = UserCardInfo("Hydro", "Alice", rating=digits, rank="No. 12345",
                            accent_color="#0072ff")
        rating = _RatingSection(self.config, info, pixie.Color(0, 0, 0, 1))
        self.assertGreater(len(rating.str_rating.lines), 1)
        self.assertEqual("".join(line.text for line in rating.str_rating.lines), digits)
        values = [("题数", "1"), ("提交", "12"), ("分数", "100.00"), ("通过率", "100.00%")]
        cells = _MetricsSection(self.config, values)._cells
        self.assertEqual(len({value.line_height for value, _ in cells}), 1)
        for (block, _), (_, expected) in zip(cells, values, strict=True):
            self.assertEqual([line.text for line in block.lines], [expected])

    def test_misc_star_note_tracks_visible_rows(self):
        data = long_board(3)
        data.rankings[1].unrated = True
        for show in (True, False):
            with self.subTest(show=show), capture_text(self) as drawn:
                self.config.get_config()["show_unrated"] = show
                render_daily(data, self.config, target=date.today(), mode="rank", theme="misc")
                labels = [row[0] for row in drawn]
                self.assertNotIn("* 不计入排名", labels)

    def test_misc_wraps_tip_in_first_column(self):
        tip = "换行测试" * 20
        counts = []
        for separate in (False, True):
            with (
                patch("peeper.views.footer.rand_tips", return_value=tip),
                capture_text(self) as drawn,
            ):
                image = render_daily(
                    long_board(36), self.config, target=date.today(), mode="rank",
                    theme="misc", limit=36, separate_columns=separate,
                )
            lines = [row for row in drawn if row[1] == 234]
            self.assertEqual("".join(row[0] for row in lines), tip)
            for _, x, _, width in lines:
                self.assertLessEqual(x + width, image.width - 128)
            counts.append(len(lines))
        self.assertEqual(counts, [3, 3])


class FooterTests(OfflineHydro):
    def test_shared_footer_entry_points(self):
        for theme, views in REGISTERED_THEMES.items():
            for kind in ("daily", "rank", "user"):
                with (
                    self.subTest(theme=theme, kind=kind),
                    patch.object(Footer, "board", wraps=Footer.board) as board,
                    patch.object(Footer, "card", wraps=Footer.card) as card,
                    patch.object(
                        Footer, "draw", autospec=True, side_effect=Footer.draw
                    ) as draw,
                ):
                    if kind == "user":
                        views[kind](
                            self.config, UserCardInfo("Hydro", "Alice")
                        ).render()
                        card.assert_called_once()
                        board.assert_not_called()
                    else:
                        render_daily(
                            long_board(1),
                            self.config,
                            target=date.today(),
                            mode="now" if kind == "daily" else "rank",
                            theme=theme,
                        )
                        board.assert_called_once()
                        card.assert_not_called()
                    entry = card if kind == "user" else board
                    self.assertIs(type(entry.call_args.args[-1]), CompactLayout)
                    draw.assert_called_once()
                    self.assertIs(type(draw.call_args.args[0]), Footer)

    def test_tip_wrap_credit_and_time_source(self):
        tip = "接下来请检查每一行的显示范围" * 8 + "\n最后一行"
        for theme in REGISTERED_THEMES:
            for mode in ("full", "rank", "now"):
                data = long_board(30)
                if mode == "full":
                    data.snapshot_at = datetime(2026, 12, 21, 0, 5, 12)
                with (
                    self.subTest(theme=theme, mode=mode),
                    patch("peeper.views.footer.rand_tips", return_value=tip) as choose,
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
                        "From " + self.config.get_config()["board_name"], [label.removesuffix(".") for label in labels]
                    )
                    self.assertIn(
                        "Tips:" + tip.replace("\n", "") + "Peeper Board Generator", text
                    )
                    if mode == "full":
                        self.assertIn("Data cutoff 2026/12/21 00:05:12", [label.removesuffix(".") for label in labels])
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
                patch("peeper.views.footer.rand_tips", return_value=tip),
                capture_text(self) as drawn,
            ):
                render_daily(data, self.config, target=date.today(), theme=theme, mode="rank")
                self.assertNotIn("* 不计入排名", [r[0] for r in drawn])
                start = next(i for i, row in enumerate(drawn) if row[0] == "Tips:")
                end = next(i for i, row in enumerate(drawn) if row[0].startswith("Peeper Board"))
                lines = drawn[start + 1:end]
                self.assertEqual("".join(row[0] for row in lines), tip)
                self.assertGreater(len(lines), 1)
                step, gap = (48, 64) if theme == "misc" else (46, 42)
                self.assertEqual(lines[1][2] - lines[0][2], step)
                self.assertEqual(drawn[end][2] - lines[-1][2], step + gap)

    def test_note_keeps_star_out_of_tip_row(self):
        layout = CompactLayout(1056, "#111", "#555", "#123", note="估算值")
        with capture_text(self) as drawn:
            footer = layout(FooterContent("OJ", "Generated at", "测试提示"))
            footer.draw(Canvas(1312, footer.height), 128, 0)
        positions = {text: y for text, _, y, _ in drawn}
        self.assertNotIn("* 不计入排名", positions)
        self.assertEqual(positions["测试提示"] - positions["估算值"], 52)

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
                        view = get_view(theme, "user")
                        inset = view.padding if view.includes_padding else 0
                        self.assertEqual(rows[-1][1].height - inset - timestamp_y, {"misc": 213, "night": 213, "garden": 173, "press": 177}[theme])
                    credit, _, x, y, _ = next(r for r in rows if r[0].text == IMAGE_COPYRIGHT)
                    self.assertGreaterEqual(x, 0)
                    self.assertLessEqual(x + credit.width, image.width)
                    self.assertGreaterEqual(y, 0)
                    self.assertLess(y + max(run.size for run in credit.runs), image.height)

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
        self.assertEqual(
            positions, sorted(positions, key=lambda item: (item[1], item[2]))
        )
        self.assertEqual(len({(x, y) for _, x, y in positions}), len(names))

    def test_shared_column_calculations(self):
        for theme in REGISTERED_THEMES:
            with (
                self.subTest(theme=theme),
                patch.object(
                    base, "rank_columns", wraps=base.rank_columns
                ) as columns,
                patch.object(base, "rank_depth", wraps=base.rank_depth) as depth,
            ):
                render_daily(
                    long_board(15), self.config, target=date.today(),
                    mode="rank", theme=theme, limit=15, separate_columns=True,
                )
                columns.assert_any_call(15, True)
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
                misc = _RankSection(
                    self.config,
                    "训练",
                    "过题",
                    model.rankings,
                    separate_columns=enabled,
                )
                self.assertEqual(misc.get_columns(), expected)
                for theme in THEMES:
                    with self.subTest(theme=theme, count=count, enabled=enabled):
                        view = get_view(theme, "rank")(
                            self.config, model, "", separate_columns=enabled
                        )
                        self.assertEqual(view.tables[0].columns, expected)
                        with capture_text(self) as drawn:
                            image = view.render()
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
                    UserData(f"参赛{i}", str(i), 0),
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
                    with self.subTest(
                        mode=mode, verdict=verdict, theme=theme, enabled=enabled
                    ):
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
                        cumulative = [
                            row[0] for row in drawn if row[0].startswith("训练")
                        ]
                        self.assertEqual(
                            len(cumulative),
                            0
                            if verdict != "Accepted"
                            else (10 if mode == "full" else 5),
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
                    render_daily(data, self.config, target=date.today(), theme=theme, mode="rank", limit=limit)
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
            table, = get_view(theme, "rank")(self.config, model, "").tables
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
                self.assertEqual(view.tables[0].columns, 2 if show else 1)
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
                    "peeper.views.card.download_image",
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
                    *[
                        line
                        for part in info.sections
                        for line in [part.title, *part.lines]
                    ],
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
                    sections=[
                        UserCardSection("详细资料", ["超长简介" * 75 + "\n结束标记"])
                    ],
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
                    "peeper.views.card.download_image",
                    side_effect=[portrait, logo],
                ) as download,
                patch.object(
                    CardView, "prepare_picture", wraps=CardView.prepare_picture
                ) as prepare,
            ):
                view = views["user"](self.config, info)
                self.assertIsInstance(view, CardView)
                view.render()
                self.assertEqual(download.call_count, 2)
                self.assertCountEqual(
                    [id(call.args[0]) for call in prepare.call_args_list],
                    [id(portrait), id(logo)],
                )
                for call in prepare.call_args_list:
                    self.assertEqual(
                        call.kwargs.get("crop", True), theme != "misc"
                    )

    def test_failed_avatar_and_icon_use_fallback(self):
        info = profile()
        info.logo_url = "//preview.invalid/logo.png"
        logo = str(self.root / "data/logo.png")
        for theme in REGISTERED_THEMES:
            with (
                self.subTest(theme=theme),
                patch("peeper.views.card.fetch_url", side_effect=TimeoutError) as get,
                self.assertLogs(level="WARNING"),
            ):
                view = get_view(theme, "user")(self.config, info, logo)
                self.assertIsNone(view.avatar)
                self.assertIsNotNone(view.icon)
                self.assertEqual(
                    get.call_args.args[0], "https://preview.invalid/logo.png"
                )
                self.assertGreater(view.render().height, 0)

    def test_center_crop_and_mask(self):
        canvas = Canvas(80, 40, "#ffffff")
        source = Canvas(120, 40, "#ff0000")
        source.rect(40, 0, 40, 40, "#0000ff")
        CardView.picture(canvas, source.image, 0, 0, 40, 20)
        CardView.picture(canvas, None, 40, 0, 40)
        self.assertEqual(canvas.image.get_color(0, 0).r, 1)
        self.assertEqual(canvas.image.get_color(5, 20).r, 0)
        self.assertEqual(canvas.image.get_color(20, 20).b, 1)
        self.assertEqual(canvas.image.get_color(60, 20).g, 1)

    def test_wrap_respects_width_and_hard_breaks(self):
        paragraphs = ["abc中文" * 45, "hello\nworld"]
        lines = wrap_lines(paragraphs, 220, 32)
        self.assertEqual("".join(lines), paragraphs[0] + "helloworld")
        self.assertEqual(lines[-2:], ["hello", "world"])
        self.assertTrue(all(DEFAULT.layout(line, "M", 32).width <= 220 for line in lines))
