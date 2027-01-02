from datetime import date, datetime
import time
import unittest
from unittest.mock import patch

from lxml import etree

from peeper import ErrorCode, PeeperError, generate_now
from peeper.config import Config
from peeper.handlers.hydro import HydroHandler
from peeper.handlers.hydro.ranking import fetch_rankings
from peeper.handlers.hydro.submission import fetch_submissions
from peeper.handlers.hydro.user import _extract_description, fetch_user
from peeper.models import DailyJson, DailySnapshot, SubmissionData, UserData
from peeper.statistics.ranking import display_names, rank_submissions
from peeper.statistics.submission import (
    analyze_hourly,
    get_first_ac,
    get_most_popular_problem,
    summarize,
)
from peeper.utils import get_date_string
from tests.offline_hydro import OfflineHydro, configured


class TestPreflight(OfflineHydro):
    def test_invalid_config_never_logs_in(self):
        for key, value in (("board_name", None), ("show_unrated", 1), ("exclude_uid", ["2"]),
                           ("exclude_reg_date", "2026-02-29")):
            with self.subTest(key=key), self.assertRaises(PeeperError) as caught:
                generate_now(configured(self.config, **{key: value}))
            self.assertEqual(caught.exception.code, ErrorCode.INVALID_ARGUMENT)
            self.assertEqual(self.paths, [])

    def test_invalid_local_timestamp_fails_before_refresh(self):
        # 不同系统的 timestamp() 可用范围不同，模拟本地时区换算失败。
        with patch("peeper.handlers.hydro.config.datetime") as clock:
            clock.combine.return_value.timestamp.side_effect = ValueError("year 0 is out of range")
            del self.values["exclude_reg_date"]
            for options in ({}, {"exclude_reg_date": "0001-01-01"}):
                with self.subTest(options=options), self.assertRaisesRegex(PeeperError, "exclude_reg_date") as error:
                    generate_now(Config(self.values | options))
                self.assertEqual(error.exception.code, ErrorCode.INVALID_ARGUMENT)
        self.assertEqual(self.paths, [])
        self.assertEqual(self.scripts, [])

    def test_wa_does_not_refresh_or_publish_incomplete_snapshot(self):
        self.assertGreater(generate_now(self.config, verdict="WA").width, 0)
        self.assertEqual(self.scripts, [])
        self.assertNotIn("/ranking", self.paths)
        self.assertIsNone(self.config.storage.read_snapshot(self.config.board_key, date.today()))

    def test_optional_exclusions(self):
        del self.values["exclude_uid"], self.values["exclude_reg_date"]
        self.config = Config(self.values)
        self.assertGreater(generate_now(self.config).width, 0)
        self.assertEqual(self.scripts, ["problemStat", "rp"])


class TestHydro(OfflineHydro):
    def setUp(self):
        super().setUp()
        self.handler = self.enterContext(HydroHandler(self.config))
        self.handler.begin_session()
        self.config = self.handler.config

    def test_reload_rp(self):
        self.handler.reload_all(("rp",))
        self.assertEqual(self.scripts, ["rp"])

    def test_reload_problemStat(self):
        self.handler.reload_all(("problemStat",))
        self.assertEqual(self.scripts, ["problemStat"])

    def test_fetch_submissions_yesterday(self):
        rows = fetch_submissions(self.handler, True)
        self.assertEqual(len(rows), 3)
        self.assertEqual(time.strftime("%Y-%m-%d", time.localtime(rows[0].at)), get_date_string(True))

    def test_fetch_submissions_today(self):
        rows = fetch_submissions(self.handler, False)
        self.assertEqual([row.score for row in rows], [0, 100, 100])

    def test_get_first_ac(self):
        self.assertEqual(get_first_ac(fetch_submissions(self.handler, False)).user.name, "Alice")

    def test_hourly_ac(self):
        hour = analyze_hourly(fetch_submissions(self.handler, False))[0]
        self.assertEqual((hour.rate, hour.total), (2/3, 3))

    def test_popular_problem(self):
        self.assertEqual(get_most_popular_problem(fetch_submissions(self.handler, False)), ("A+B", 2))

    def test_classify_by_verdict(self):
        result = summarize(fetch_submissions(self.handler, False))
        self.assertEqual(result.verdicts, {"Accepted": 2, "Wrong Answer": 1})
        self.assertAlmostEqual(result.ac_rate, 2/3)

    def test_rank_by_verdict(self):
        rows = fetch_submissions(self.handler, False)
        names = display_names(rows, [])
        self.assertEqual({r.user.name for r in rank_submissions(rows, "Accepted", names)}, {"Alice", "Bob"})
        self.assertEqual([(r.user.name, r.value) for r in rank_submissions(rows, "Wrong Answer", names)], [("Alice", 1)])

    def test_fetch_user(self):
        user = fetch_user(self.handler, "2")
        self.assertEqual((user.name, user.qq), ("Alice", "123456"))

    def test_daily_json_save(self):
        rows = fetch_submissions(self.handler, False)
        snapshot = DailySnapshot(
            day=date.today(),
            submissions=rows,
            rankings=fetch_rankings(self.handler),
            captured_at=datetime.now().astimezone(),
        )
        self.config.storage.write_snapshot(self.config.board_key, snapshot)
        self.assertEqual(self.handler.get_daily(date.today(), cache_only=True).submissions, rows)

    def test_daily_json_load(self):
        self.handler.get_daily(date.today())
        daily = self.handler.get_daily(date.today(), cache_only=True)
        self.assertEqual([r.user.name for r in daily.rankings], ["Alice", "Bob"])
        self.assertEqual(len(daily.submissions), 3)

    def test_login(self):
        self.assertEqual(self.paths, ["/login"])
        self.assertEqual(self.handler.session.cookies["sid"], "mock")


class TestDescriptionExtraction(unittest.TestCase):
    """富文本简介转文本：行内标签（如链接）不应产生额外换行"""

    @staticmethod
    def _extract(body: str) -> str:
        html = etree.HTML('<html><body><div class="section__body typo richmedia">'
                          f'{body}</div></body></html>')
        return _extract_description(html)

    def test_inline_link_keeps_single_line(self):
        self.assertEqual(self._extract('<p>Bilibili: <a href="x">@Floating-Ocean</a></p>'
                                       '<p>second line</p>'),
                         "Bilibili: @Floating-Ocean\nsecond line")

    def test_br_is_line_break(self):
        self.assertEqual(self._extract('<p>a<br>b</p>'), "a\nb")

    def test_list_items_are_separate_lines(self):
        self.assertEqual(self._extract('<ul><li>a</li><li>b</li></ul>'), "a\nb")

    def test_empty_description(self):
        self.assertEqual(self._extract(''), "")


class TestCalculateRankingNewUser(unittest.TestCase):
    """离线验证 calculate_ranking 的补建逻辑与 unrated 判定。"""

    def setUp(self):
        self.config = Config({
            "id": "test",
            "handler": "Hydro",
            "exclude_uid": [],
            "exclude_reg_date": "2020-01-01",
            "url": "https://example.com/",
        })

    def _set_baseline(self, rankings):
        self.prior = DailyJson.from_json({"submissions": [], "rankings": rankings})

    def calculate(self, submissions):
        return HydroHandler(self.config).calculate_ranking(submissions, self.prior, time.time())

    def _make_submission(self, uid, name, problem_id, register_at, offset):
        return SubmissionData(
            user=UserData(name=name, uid=uid, register_at=register_at),
            score=100,
            verdict="Accepted",
            problem_id=problem_id,
            problem_name=f"problem-{problem_id}",
            at=int(time.time()) + 60 + offset,
        )

    def test_new_user_is_added_and_counted(self):
        self._set_baseline([
            {"user_name": "old", "accepted": "5", "uid": "1",
             "rank": 0, "unrated": False},
        ])
        submissions = [
            self._make_submission("2", "new", "A", 1700000000, 0),
            self._make_submission("2", "new", "A", 1700000000, 1),  # 重复 AC，应忽略
            self._make_submission("2", "new", "B", 1700000000, 2),
            self._make_submission("1", "old", "C", 1700000000, 3),
        ]

        rankings = self.calculate(submissions)
        ranking_by_uid = {ranking.uid: ranking for ranking in rankings}

        self.assertEqual(ranking_by_uid["1"].accepted, "6")
        self.assertEqual(ranking_by_uid["2"].accepted, "2")
        self.assertFalse(ranking_by_uid["2"].unrated)
        self.assertEqual([ranking.uid for ranking in rankings], ["1", "2"])

    def test_new_user_unrated_rules(self):
        self.config = configured(self.config, exclude_uid=[3])
        self.config = configured(self.config, exclude_reg_date="2026-01-01")
        self._set_baseline([])
        submissions = [
            self._make_submission("2", "recent", "A", 1800000000, 0),
            self._make_submission("3", "excluded_by_uid", "B", 1800000000, 1),
            self._make_submission("4", "old_reg", "C", 1500000000, 2),
        ]

        rankings = self.calculate(submissions)
        ranking_by_uid = {ranking.uid: ranking for ranking in rankings}

        self.assertFalse(ranking_by_uid["2"].unrated)
        self.assertTrue(ranking_by_uid["3"].unrated)
        self.assertTrue(ranking_by_uid["4"].unrated)

    def test_user_data_from_json_falls_back_to_zero(self):
        user = UserData.from_json({"name": "legacy", "uid": "7"})
        self.assertEqual(user.register_at, 0)

    def test_existing_user_unrated_is_recomputed(self):
        # 昨日因注册时间被标为 unrated 的用户，在 exclude_reg_date 调整后应重新计入榜单，
        # 而不是被 |= 永久固化
        self.config = configured(self.config, exclude_reg_date="2026-01-01")
        self._set_baseline([
            {"user": {"name": "recent", "uid": "1", "register_at": 1800000000},
             "accepted": "5", "rank": 0, "unrated": True},
        ])

        rankings = self.calculate([])

        self.assertFalse(rankings[0].unrated)

    def test_existing_user_unrated_by_reg_date_is_kept(self):
        # 反过来，注册时间早于 exclude_reg_date 的用户必须被判成 unrated
        self.config = configured(self.config, exclude_reg_date="2026-01-01")
        self._set_baseline([
            {"user": {"name": "old_reg", "uid": "1", "register_at": 1500000000},
             "accepted": "5", "rank": 0, "unrated": False},
        ])

        rankings = self.calculate([])

        self.assertTrue(rankings[0].unrated)

    def test_missing_register_at_uses_current_uid_rules_only(self):
        self._set_baseline([
            {"user_name": "old", "accepted": "5", "uid": "1", "rank": 0, "unrated": True},
        ])

        rankings = self.calculate([])

        self.assertFalse(rankings[0].unrated)
        self.config = configured(self.config, exclude_uid=[1])
        self.assertTrue(self.calculate([])[0].unrated)
        self.assertEqual(rankings[0].user_name, "old")


if __name__ == '__main__':
    unittest.main()
