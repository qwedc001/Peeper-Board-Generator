"""在真实字体和测量器上验证省略、缩放和名称消歧。"""

from unittest import TestCase
from unittest.mock import patch

from peeper.rendering import worker
from peeper.rendering.typography import Typography
from peeper.statistics.ranking import DisplayName


class TypographyTests(TestCase):
    def test_width_escapes_markup_and_caches_per_request(self):
        def check(engine):
            with patch.object(engine, "measure", wraps=engine.measure) as measure:
                text = Typography(engine)
                self.assertEqual(text.width(123, 36), text.width("123", 36))
                measure.assert_called_once()
                self.assertNotEqual(text.width(123, 36, 700), text.width(123, 36))
                self.assertGreater(text.width("<b></b>", 36), 0)
                Typography(engine).width(123, 36)
                self.assertEqual(measure.call_count, 4)

        worker.run(check)

    def test_font_fits_at_largest_size_or_minimum(self):
        def check(engine):
            text = Typography(engine)
            value = "1234.56"
            for size in (40, 48, 56):
                budget = text.width(value, size)
                self.assertEqual(text.fit_size(value, budget, 56, 40), size)
            self.assertEqual(text.fit_size(value, 1, 56, 40), 40)

        worker.run(check)

    def test_middle_ellipsis_keeps_complete_graphemes(self):
        def check(engine):
            text = Typography(engine)
            for symbol in ("甲", "e\u0301", "👩🏾‍🚀", "🇨🇳"):
                expected = symbol + "…" + symbol
                budget = text.width(expected, 36)
                self.assertEqual(text.ellipsize(symbol * 10, budget, 36), expected)
            self.assertEqual(text.ellipsize("甲乙", 1, 36), "")

        worker.run(check)

    def test_title_remeasures_line_breaks_after_ellipsis(self):
        def check(engine):
            text = Typography(engine)
            # 连字符后的断行位置会受省略号影响，即便单独量末行时它能放下。
            for title, width in [("数据结构专题" * 10, 1024), ("strtol-TestTest🧑🏿‍🤝‍🧑🏼" * 3, 625)]:
                short = text.ellipsize(title, width, 72, lines=2)
                html = f'<span style="overflow-wrap:anywhere;font:900 72px Na1coSans">{short}</span>'
                first, last = engine.measure(html, width).runs
                self.assertTrue(title.startswith(first.text))
                self.assertIn("…", last.text)
            self.assertEqual(text.ellipsize("题" * 20, 1024, 72, lines=2), "题" * 20)

        worker.run(check)

    def test_mixed_direction_title_counts_lines_instead_of_text_runs(self):
        def check(engine):
            text = Typography(engine)
            title = "算法 甲乙 中文 شرح 题面 答题 答题"
            self.assertEqual(text.ellipsize(title, 1024, 72, lines=2), title)
            shortened = text.ellipsize(title * 3, 1024, 72, lines=2)
            self.assertTrue(shortened.startswith("算法 甲乙 中文 شرح 题面 答题"))
            self.assertIn("…", shortened)
            runs = text._measure(shortened, 72, 900, 1024).runs
            self.assertEqual(len({run.y for run in runs}), 2)

        worker.run(check)

    def test_single_line_summary_collapses_whitespace_before_shortening(self):
        def check(engine):
            text = Typography(engine, "ResourceHanRoundedCN", "none")
            budget = text.width("甲 乙…", 26, 500)
            self.assertEqual(text.ellipsize("甲\n\t乙丙丁", budget, 26, 500, middle=False), "甲 乙…")

        worker.run(check)

    def test_collision_in_one_column_adds_uid_everywhere_in_one_image(self):
        def check(engine):
            text = Typography(engine)
            users = [
                DisplayName(uid=uid, name="甲" * 8 + uid + "乙" * 8, uid_suffix=f" (UID {uid})", ambiguous=False) for uid in ("1", "2")
            ]
            self.assertEqual(text.username(users[0], 400, 36, 700), text.username(users[1], 400, 36, 700))
            self.assertTrue(text.resolve_names())
            for user in users:
                handle, suffix = text.username(user, 1024, 36, 700)
                self.assertEqual((handle, suffix), (user.name, user.uid_suffix.strip()))
            self.assertFalse(text.resolve_names())
            self.assertEqual(Typography(engine).username(users[0], 400, 36, 700)[1], "")

        worker.run(check)
