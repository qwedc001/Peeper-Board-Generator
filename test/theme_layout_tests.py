"""Exercise real Pixie text placement, not just the dimensions of the finished PNG."""

import asyncio
import copy
from contextlib import contextmanager
from datetime import date, datetime
from unittest.mock import patch

import pixie
from easy_pixie import StyledString

from peeper import aio, generate_user_card, render_daily
from peeper.constants import IMAGE_COPYRIGHT, VERSION_INFO
from peeper.handlers.hydro import HydroHandler
from peeper.models import SubmissionData, UserCardInfo, UserCardSection, UserData
from peeper.registry import THEMES as REGISTERED_THEMES
from peeper.registry import get_view
from peeper.statistics.board import build_board
from peeper.views.canvas import Canvas, wrap_lines
from peeper.views.card import CardView
from peeper.views.misc.sections import _RankSection
from test.offline_hydro import OfflineHydro
from test.preview import avatar, long_board, profile
from test.theme_tests import THEMES


@contextmanager
def capture_text(case):
    drawn = []
    original = Canvas.text

    def measure(canvas, x, y, value, size, *args, **kwargs):
        width = original(canvas, x, y, value, size, *args, **kwargs)
        if width:
            left = (
                x
                - width
                * {"left": 0, "center": 0.5, "right": 1}[kwargs.get("align", "left")]
            )
            case.assertGreaterEqual(left, -1, value)
            case.assertLessEqual(left + width, canvas.image.width + 1, value)
            case.assertGreaterEqual(y, 0, value)
            case.assertLessEqual(y + size, canvas.image.height, value)
            drawn.append((str(value), x, y, width))
        return width

    with patch.object(Canvas, "text", measure):
        yield drawn


def check_credit(case, text):
    case.assertEqual(text.count(IMAGE_COPYRIGHT), 1)
    case.assertIn(f"Peeper Board Generator {VERSION_INFO}", text)
    for label in ("赛点晨报", "夜航", "苔庭", "NIGHT", "G A R D E N"):
        case.assertNotIn(label, text)


class FrameTests(OfflineHydro):
    def check_frame(self, image, radius):
        path = str(self.root / "rounded.png")
        image.write_file(path)
        png = pixie.read_image(path)
        w, h = png.width, png.height
        for x, y in [(0, 0), (32, 32), (31, h // 2), (w // 2, 31)]:
            for col in (x, w - 1 - x):
                for row in (y, h - 1 - y):
                    self.assertEqual(png.get_color(col, row).a, 0)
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


class FooterTests(OfflineHydro):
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
                        "From " + self.config.get_config()["board_name"], labels
                    )
                    self.assertIn(
                        "Tips:" + tip.replace("\n", "") + "Peeper Board Generator", text
                    )
                    if mode == "full":
                        self.assertIn("Data cutoff 2026/12/21 00:05:12", labels)
                        self.assertNotIn("Generated at", text)
                    else:
                        self.assertIn("Generated at", text)
                        self.assertNotIn("Data cutoff", text)

    def test_all_registered_cards_wrap_long_sources_and_credit_once(self):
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
                self.assertLess(stamp[1] + stamp[3], first[1] - first[3])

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

    def test_split_daily_and_verdict_ties_do_not_lose_entries(self):
        data = long_board(31)
        # A tie at first place crosses both column breaks, even with the verdict top-10 limit.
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
                            if row[0] in ("当日过题", "WA 提交")
                        )
                        self.check_order(drawn[start:], names, 3 if enabled else 1)
                        cumulative = [
                            row[0] for row in drawn if row[0].startswith("训练")
                        ]
                        self.assertEqual(
                            len(cumulative),
                            0
                            if verdict != "Accepted"
                            else (10 if mode == "full" else 5),
                        )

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
                self.assertEqual("* 不计入排名" in labels, show)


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
                    self.assertIn(expected, text)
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

    def test_failed_avatar_and_icon_use_fallback(self):
        info = profile()
        info.logo_url = "//preview.invalid/logo.png"
        logo = str(self.root / "data/logo.png")
        for theme in THEMES:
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
        font = StyledString("A", "M", 32).font
        paragraphs = ["abc中文" * 45, "hello\nworld"]
        lines = wrap_lines(paragraphs, 220, 32)
        self.assertEqual("".join(lines), paragraphs[0] + "helloworld")
        self.assertEqual(lines[-2:], ["hello", "world"])
        self.assertTrue(all(font.layout_bounds(line).x <= 220 for line in lines))
