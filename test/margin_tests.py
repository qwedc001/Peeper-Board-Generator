"""Measure visible ink inside the rounded frame, including per-font leading."""

from datetime import date
from itertools import pairwise
from types import SimpleNamespace
from unittest.mock import patch

from easy_pixie import FontFamily, GradientColor, hex_to_color, template
from easy_pixie.lines import Line

from peeper import render_daily
from peeper.constants import IMAGE_COPYRIGHT
from peeper.models import UserCardInfo
from peeper.registry import get_view
from peeper.views import ROOT
from peeper.views.providers.board_sections import summary_fields
from test.lihua import lihua_sample
from test.offline_hydro import OfflineHydro
from test.preview import avatar, long_board

DEFAULT = FontFamily()


def ink_edge(image, *, top):
    # Avoid the transparent corners and the skyline / botanical artwork at upper right.
    xs = range(106, 440, 3) if top else range(145, image.width - 145, 5)

    def sample(x, offset):
        return image.get_color(x, 32 + offset if top else image.height - 33 - offset)

    background = {x: sample(x, 26) for x in xs}
    for distance in range(27, 208):
        for x, ref in background.items():
            ink = sample(x, distance)
            if max(abs(ink.r - ref.r), abs(ink.g - ref.g), abs(ink.b - ref.b)) > 0.17:
                return distance
    raise AssertionError("Missing ink within the expected margin")


class TestMargins(OfflineHydro):
    def test_board_and_card_margins(self):
        logo = str(self.root / "data/logo.png")
        gradient = GradientColor(["#00c6ff", "#0072ff"], [0.0, 1.0], "Ocean")
        for theme, side, margin in (
            ("press", 72, 116),
            ("garden", 60, 112),
            ("night", 96, 152),
            ("misc", 96, 152),
        ):
            for kind in ("rank", "user"):
                with (
                    self.subTest(theme=theme, kind=kind),
                    patch(
                        "easy_pixie.pick_gradient_color",
                        return_value=gradient,
                    ),
                    patch.object(
                        Line, "draw", autospec=True, side_effect=Line.draw
                    ) as draw,
                ):
                    if kind == "user":
                        info = UserCardInfo(
                            "Hydro",
                            "北辰",
                            data_source="星河 OJ",
                            accent_color="#0072ff",
                        )
                        image = get_view(theme, kind)(self.config, info, logo).render()
                    else:
                        image = render_daily(
                            long_board(2),
                            self.config,
                            target=date.today(),
                            mode=kind,
                            theme=theme,
                        )
                    self.assertAlmostEqual(ink_edge(image, top=True), margin, delta=3)
                    bottom = 160 if (theme, kind) == ("misc", "rank") else margin
                    self.assertAlmostEqual(ink_edge(image, top=False), bottom, delta=4)
                    paints = {
                        line.text: (x, img.width - x - line.width, img.width)
                        for line, img, x, _, _ in (
                            call.args for call in draw.call_args_list
                        )
                    }
                    left, _, width = next(
                        v
                        for k, v in paints.items()
                        if k.startswith("Peeper Board Generator")
                    )
                    _, right, _ = paints[IMAGE_COPYRIGHT]
                    # Misc draws directly into the final image, others add the frame after drawing.
                    inset = (
                        32 if width == image.width else -(image.width - width - 64) // 2
                    )
                    self.assertEqual(left - inset, side)
                    self.assertAlmostEqual(right - inset, side, delta=1)

    def test_misc_platform_reserves_logo_and_avatar(self):
        info = UserCardInfo(
            "星河" * 60, "北辰", avatar_url="https://preview.invalid/image.png"
        )
        with (
            patch("peeper.views.user_card_layout.download_image", side_effect=[avatar(), None]),
            patch.object(Line, "draw", autospec=True, side_effect=Line.draw) as draw,
        ):
            image = get_view("misc", "user")(
                self.config, info, str(self.root / "data/logo.png")
            ).render()
        lines = [
            (line, x)
            for line, _, x, _, _ in (call.args for call in draw.call_args_list)
            if line.text.startswith(("星", "河"))
        ]
        self.assertGreater(len(lines), 1)
        for line, x in lines:
            self.assertLessEqual(x + line.width, image.width - 32 - 96)

    def test_press_header_and_column_ink_centres(self):
        def centre(image, x0, x1, y0, y1):
            ys = [
                y
                for y in range(y0, y1)
                if any(image.get_color(x, y).r < 0.62 for x in range(x0, x1, 2))
            ]
            return (min(ys) + max(ys)) / 2

        for count in (10, 20, 31):
            with self.subTest(count=count):
                image = render_daily(
                    long_board(count),
                    self.config,
                    target=date.today(),
                    mode="rank",
                    limit=36,
                    theme="press",
                )
                title = centre(image, 305, 820, 168, 335)
                date_block = centre(
                    image, image.width - 380, image.width - 104, 168, 335
                )
                self.assertAlmostEqual(title, 250.5, delta=1)
                self.assertAlmostEqual(date_block, title, delta=1)
                # Between the 7px and 3px rules, including the 32+56px frame.
                cols = 1 + count // 15
                width = (image.width - 208 - 54 * (cols - 1)) // cols
                for i in range(cols):
                    x = 104 + i * (width + 54)
                    label = centre(image, x, x + width, 422, 501)
                    self.assertAlmostEqual(label, 461, delta=1)

    def test_night_heading_is_primary_and_skyline_is_inset(self):
        self.config.set_config("board_name", "测试站点" * 40)
        for count in (10, 20, 31):
            with (
                self.subTest(count=count),
                patch.object(
                    Line, "draw", autospec=True, side_effect=Line.draw
                ) as draw,
            ):
                image = render_daily(
                    long_board(count),
                    self.config,
                    target=date.today(),
                    mode="rank",
                    limit=36,
                    theme="night",
                )
                rows = [call.args for call in draw.call_args_list]
                title, _, x, y, white = next(
                    r for r in rows if r[0].text == "当前题数排名"
                )
                label, _, left, top, muted = next(
                    r for r in rows if "· 测试站点" in r[0].text
                )
                self.assertTrue(
                    label.text.startswith(date.today().strftime("%Y.%m.%d"))
                )
                self.assertTrue(label.text.endswith("…"))
                self.assertLessEqual(label.width, image.width - 786)
                self.assertEqual(left, 96)
                self.assertEqual(x, left + 118 + 6)
                # Three distinct stems, aligned to the title's visible height.
                scan = [image.get_color(i, 235).g > 0.65 for i in range(128, 246)]
                self.assertEqual(sum(a and not b for a, b in pairwise(scan)), 3)
                self.assertAlmostEqual(y + sum(title.ink_bounds()) / 2, 38 + 118 / 2, delta=1)
                self.assertGreater(top, y + title.ink_bounds()[1])
                self.assertLess(muted.r, white.r)
                self.assertLess(label.font.size, 32)
                self.assertEqual(title.font.size, 81)
                right = image.width - 128
                self.assertTrue(
                    all(image.get_color(right + 1, j).g < 0.1 for j in range(175, 410))
                )
                self.assertTrue(
                    any(image.get_color(right - 3, j).g > 0.16 for j in range(175, 410))
                )

    def test_misc_full_width_footer_ink(self):
        data = long_board(31)
        gradient = GradientColor(["#00c6ff", "#0072ff"], [0.0, 1.0], "Ocean")
        with (
            patch("easy_pixie.pick_gradient_color", return_value=gradient),
            patch("peeper.views.providers.footer_provider.rand_tips", return_value="这是测试提示。" * 10),
            patch.object(Line, "draw", autospec=True, side_effect=Line.draw) as draw,
        ):
            image = render_daily(
                data,
                self.config,
                target=date.today(),
                mode="rank",
                limit=36,
                theme="misc",
            )
        self.assertEqual((image.width, image.height), (3424, 2490))
        rows = [call.args for call in draw.call_args_list]
        begin = next(i for i, r in enumerate(rows) if r[0].text == "Tips:")
        footer = rows[begin:]
        self.assertEqual(
            [r[3] for r in footer],
            [2007, 2015, 2127, 2143, 2193, 2227, 2261, 2279],
        )
        self.assertEqual(
            [round(r[4].a * 255) for r in footer], [208] * 4 + [136] * 3 + [72]
        )
        line, _, x, _, _ = footer[1]
        self.assertEqual(x, 128 + footer[0][0].width + 12)
        self.assertGreater(line.width, 1056)
        self.assertLessEqual(x + line.width, image.width - 128)
        for row, weight, size in zip(
            footer, "HMHBBBBH", [36, 28, 36, 20, 20, 20, 20, 16], strict=True
        ):
            line = row[0]
            self.assertEqual(line.font.size, size)
            self.assertEqual(line.font.typeface.ref, DEFAULT.brush(weight, size).typeface.ref)

    def test_misc_columns_share_outer_padding_and_keep_scores_inside(self):
        for count, separate, width, columns in (
            (14, True, 1312, 1),
            (15, True, 2368, 2),
            (31, True, 3424, 3),
            (31, False, 1312, 1),
        ):
            data = long_board(count)
            for i, row in enumerate(data.rankings):
                row.user.name = "长名字" * 18 + str(i)
                row.accepted = str(1111111111 - i)
            with (
                self.subTest(count=count, separate=separate),
                patch.object(
                    Line, "draw", autospec=True, side_effect=Line.draw
                ) as draw,
            ):
                image = render_daily(
                    data,
                    self.config,
                    target=date.today(),
                    mode="rank",
                    theme="misc",
                    limit=36,
                    separate_columns=separate,
                )
                self.assertEqual(image.width, width)
                rows = [call.args for call in draw.call_args_list]
                scores = [
                    (line, x)
                    for line, _, x, _, _ in rows
                    if line.text.isdigit() and len(line.text) == 10
                ]
                self.assertEqual(len(scores), count)
                depth = (count + columns - 1) // columns
                for i, (line, x) in enumerate(scores):
                    left = 128 + (i // depth) * 1056
                    self.assertGreater(x, left + 360)
                    self.assertLessEqual(x + line.width, left + 1024)
                ranks = [
                    x
                    for line, _, x, _, _ in rows
                    if line.text.isdigit() and len(line.text) <= 2
                ]
                self.assertEqual(
                    sorted(set(ranks)), [160 + 1056 * i for i in range(columns)]
                )

    def test_night_visible_section_gaps(self):
        day = date.today()
        data = lihua_sample(day)
        self.config.set_config("board_name", "YOUR Online Judge")
        for separate in (False, True):
            with (
                self.subTest(separate=separate),
                patch.object(
                    Line, "draw", autospec=True, side_effect=Line.draw
                ) as draw,
            ):
                render_daily(
                    data,
                    self.config,
                    target=day,
                    mode="now",
                    theme="night",
                    separate_columns=separate,
                )
                rows = [call.args for call in draw.call_args_list]

                def edges(text, rows=rows):
                    line, _, _, y, _ = next(
                        r for r in rows if r[0].text.startswith(text)
                    )
                    a, b = line.ink_bounds()
                    return y + a, y + b

                image = rows[0][1]
                color = hex_to_color("#111F32")
                # 在面板左侧的留白处测量实际边界，不依赖背景由哪个组件绘制
                panel = [
                    y for y in range(200, 800)
                    if abs(image.get_color(107, y).g - color.g) < 0.002
                ]
                panel_top, panel_bottom = min(panel), max(panel) + 1
                stamp = edges(day.strftime("%Y.%m.%d"))
                stats = edges(str(len(data.submissions)))
                chart = edges("分时提交")
                feature = edges("今日最速通过")
                gaps = [
                    panel_top - stamp[1],
                    chart[0] - stats[1],
                    feature[0] - panel_bottom,
                ]
                for gap in gaps:
                    self.assertTrue(60 <= gap <= 86, gaps)

    def test_misc_wide_metrics_stay_within_column(self):
        for count in (833, 100000, 99999999):
            stats = SimpleNamespace(total_submits=count, ac_rate=1, users_submitted=50,
                                    verdict_data={"verdicts": {}}, avg_score=100)
            theme = template(ROOT / "misc/misc.xml")
            section = theme.inflate("Summary", {"stats": summary_fields(stats, "Accepted", "AC")},
                                    )
            with (
                self.subTest(count=count),
                patch.object(
                    Line, "draw", autospec=True, side_effect=Line.draw
                ) as draw,
            ):
                section.render(width=1024)
                rows = [call.args for call in draw.call_args_list]
                for line, _, x, _, _ in rows:
                    self.assertLessEqual(x + line.width, 1024)
                if count == 833:
                    width = max(rows[0][0].width, rows[1][0].width)
                    self.assertAlmostEqual(rows[2][2] - width, 132, delta=1)
