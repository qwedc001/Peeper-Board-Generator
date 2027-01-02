"""判题时间可能不随 Hydro 记录 ID 单调递减。"""

from datetime import timedelta
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from peeper import ErrorCode, PeeperError, get_daily
from peeper.handlers.hydro import HydroHandler
from peeper.handlers.hydro.submission import fetch_recent_submissions
from peeper.models import SubmissionCoverage
from tests.offline_hydro import OfflineHydro, configured


class TestSubmissionCoverage(OfflineHydro):
    def setUp(self):
        super().setUp()
        self.pages = []
        self.requested = []
        original = self.respond

        def respond(session, request):
            result = original(session, request)
            url = urlsplit(request.url)
            if url.path == "/record":
                page = int(parse_qs(url.query)["page"][0])
                self.requested.append(page)
                result["pdict"]["2"] = {"title": "A-B"}
                result["rdocs"] = self.pages[page - 1] if page <= len(self.pages) else []
            return result

        self.enterContext(patch.object(self, "respond", respond))

    def configs(self):
        for config in super().configs():
            self.requested.clear()
            yield config

    def timeline(self, *hours):
        self.pages = [
            [dict(self.records[2], _id=str(100 - index),
                  judgeAt=(self.midnight + timedelta(hours=hour)).isoformat())]
            for index, hour in enumerate(hours)
        ]

    def test_rejudged_rows_after_a_full_page_of_older_records(self):
        self.timeline(-10, -32, 0, -5, 0)
        for cfg in self.configs():
            yesterday = get_daily(cfg, self.yesterday)
            today = get_daily(cfg, self.today, cache_only=True)
            for data in (yesterday, today):
                self.assertEqual(len(data.submissions), 2)
                self.assertFalse(data.incomplete)
            stored = cfg.storage.read_snapshot(cfg.board_key, self.yesterday)
            self.assertEqual(stored.coverage, SubmissionCoverage.COMPLETE)
            self.assertEqual(self.scripts, ["problemStat", "rp"])

    def test_bounded_scan_reports_gap_and_can_repair_without_resubmitting_scripts(self):
        self.timeline(0, -10, -32, -33, -34, -5, 0)
        for cfg in self.configs():
            yesterday = get_daily(cfg, self.yesterday)
            self.assertEqual(len(yesterday.submissions), 1)
            self.assertEqual(self.requested, [1, 2, 3, 4, 5, 1, 2, 3, 4])
            for day in (self.today, self.yesterday):
                snapshot = cfg.storage.read_snapshot(cfg.board_key, day)
                self.assertEqual(snapshot.coverage, SubmissionCoverage.PARTIAL)
                self.assertTrue(get_daily(cfg, day, cache_only=True).incomplete)
            self.requested.clear()
            get_daily(cfg, self.today)
            self.assertEqual(self.requested, [1, 2, 3, 4])
            cfg = configured(cfg, submission_lookback_pages=6)
            yesterday = get_daily(cfg, self.yesterday)
            today = get_daily(cfg, self.today, cache_only=True)
            for data in (yesterday, today):
                self.assertEqual(len(data.submissions), 2)
                self.assertFalse(data.incomplete)
            self.assertEqual(self.scripts, ["problemStat", "rp"])

    @patch("peeper.handlers.hydro.submission.get_today_timestamp")
    def test_partial_today_skips_all_ac_increments_until_repaired(self, window):
        window.return_value = (self.midnight.timestamp(), (self.midnight + timedelta(days=1)).timestamp())
        for cfg in self.configs():
            self.timeline(0)
            initial = get_daily(cfg, self.today)
            # 截止点前已通过题 1。截断后只能看到重复 AC 和新题 2。
            judged = initial.snapshot_at + timedelta(microseconds=1)
            repeat = dict(self.records[2], _id="101", judgeAt=judged.isoformat())
            self.pages.insert(0, [dict(repeat, _id="102", pid=2), repeat])
            cfg = configured(cfg, submission_page_limit=1)
            cfg = configured(cfg, exclude_uid=[2])
            partial = get_daily(cfg, self.today)
            self.paths.clear()
            cached = get_daily(cfg, self.today, cache_only=True)
            self.assertFalse(self.paths)
            for data in (partial, cached):
                self.assertEqual(len(data.submissions), 2)
                self.assertTrue(data.incomplete)
                self.assertFalse(data.estimated)
                self.assertEqual(data.rankings[0].accepted, "11")
                self.assertTrue(data.rankings[0].unrated)

            cfg = configured(cfg, submission_page_limit=3)
            repaired = get_daily(cfg, self.today)
            self.assertEqual(len(repaired.submissions), 3)
            self.assertFalse(repaired.incomplete)
            self.assertTrue(repaired.estimated)
            self.assertEqual(repaired.rankings[0].accepted, "12")
            self.assertEqual(self.scripts, ["problemStat", "rp"])

    def test_partial_retry_preserves_yesterday_when_new_records_push_it_off_page(self):
        for cfg in self.configs():
            cfg = configured(cfg, submission_page_limit=3)
            self.timeline(-1, -2, -3, -4)
            first = get_daily(cfg, self.yesterday)
            self.assertEqual(len(first.submissions), 3)
            self.assertTrue(first.incomplete)
            self.timeline(0, -1, -2, -3, -4)
            self.requested.clear()
            cfg = configured(cfg, refetch_ranking=True)
            get_daily(cfg, self.today)
            self.assertEqual(self.requested, [1, 2, 3])
            self.assertEqual(get_daily(cfg, self.yesterday, cache_only=True).submissions, first.submissions)
            cfg = configured(cfg, refetch_ranking=False)
            self.timeline(0, 0, 0, -1, -2, -3, -4)
            retry = get_daily(cfg, self.yesterday)
            self.assertEqual(retry.submissions, first.submissions)
            self.assertTrue(retry.incomplete)
            cfg = configured(cfg, submission_page_limit=8)
            complete = get_daily(cfg, self.yesterday)
            self.assertEqual(len(complete.submissions), 4)
            self.assertFalse(complete.incomplete)
            self.assertEqual(complete.fallback_at, first.fallback_at)
            self.assertEqual(cfg.storage.read_snapshot(cfg.board_key, self.yesterday).coverage,
                             SubmissionCoverage.COMPLETE)
            self.assertEqual(self.scripts, ["problemStat", "rp"])

    def test_hard_limit_for_anonymous_pages_and_non_ac_boards(self):
        self.pages = [self.records[:1]] * 8
        for cfg in self.configs():
            cfg = configured(cfg, submission_page_limit=2)
            with HydroHandler(cfg) as handler:
                data = handler.get_today_submissions()
            self.assertTrue(data.incomplete)
            self.assertEqual(self.requested, [1, 2])
            self.assertFalse(self.scripts)
            self.assertIsNone(cfg.storage.read_snapshot(cfg.board_key, self.today))

    def test_special_records_do_not_become_ac_but_normal_contests_count(self):
        stamp = self.midnight - timedelta(milliseconds=1)
        row = dict(self.records[2], judgeAt=stamp.isoformat())
        self.pages = [[
            dict(row, contest="0" * 24),
            dict(row, contest="0" * 23 + "1", lang="_"),
            dict(row, uid=-2),
            dict(row, status=9),
            dict(row, hackTarget="rid"),
            dict(row, judgeAt=None),
            dict(row, contest="617526003e2b4572d811aa01"),
        ]]
        for cfg in self.configs():
            yesterday = get_daily(cfg, self.yesterday)
            with HydroHandler(cfg) as handler:
                handler.begin_session()
                recent = fetch_recent_submissions(handler, "2")
            for rows in (yesterday.submissions, recent):
                self.assertEqual([(r.at, r.verdict) for r in rows], [(stamp.timestamp(), "Accepted")])

    def test_page_overlap_rejudged_ac_is_not_published(self):
        ac = dict(self.records[2], _id="3")
        self.pages = [[ac], [dict(ac, status=2), dict(self.records[1], _id="2")]]
        with self.assertRaises(PeeperError) as caught:
            get_daily(self.config, self.today)
        self.assertEqual(caught.exception.code, ErrorCode.SOURCE)
        self.assertIsNone(self.config.storage.read_snapshot(self.config.board_key, self.today))
        self.pages[0] = [dict(ac, judgeAt=None, status=20)]
        data = get_daily(self.config, self.today)
        self.assertEqual([s.verdict for s in data.submissions], ["Wrong Answer", "Accepted"])
        self.assertEqual(self.scripts, ["problemStat", "rp"])

    def test_invalid_status_cannot_count_as_accepted(self):
        self.pages = [[dict(self.records[2], status=True)]]
        with self.assertRaises(PeeperError) as caught:
            get_daily(self.config, self.today)
        self.assertEqual(caught.exception.code, ErrorCode.SOURCE)
        self.assertIsNone(self.config.storage.read_snapshot(self.config.board_key, self.today))

    def test_wrong_record_page_cannot_mark_history_complete(self):
        self.timeline(-1)
        original = self.respond

        def respond(session, request):
            payload = original(session, request)
            if request.url.endswith("/record?all=1&page=2"):
                payload["page"] = 3
            return payload

        with patch.object(self, "respond", respond), self.assertRaises(PeeperError) as caught:
            get_daily(self.config, self.yesterday)
        self.assertEqual(caught.exception.code, ErrorCode.SOURCE)
        self.assertIsNone(self.config.storage.read_snapshot(self.config.board_key, self.yesterday))

    def test_invalid_limits_fail_before_login(self):
        for cfg in self.configs():
            for key in ("submission_page_limit", "submission_lookback_pages"):
                for value in (None, True, 0, -1, 3.5, "3"):
                    with self.subTest(key=key, value=value), self.assertRaises(PeeperError) as caught:
                        get_daily(configured(cfg, **{key: value}), self.today)
                    self.assertEqual(caught.exception.code, ErrorCode.INVALID_ARGUMENT)
                    with self.assertRaises(PeeperError) as caught, HydroHandler(
                        configured(cfg, **{key: value})
                    ) as handler:
                        handler.get_today_submissions()
                    self.assertEqual(caught.exception.code, ErrorCode.INVALID_ARGUMENT)
            self.assertFalse(self.paths)


class TestRankingCoverage(OfflineHydro):
    def test_mismatched_pagination_rejects_snapshot_then_reuses_refresh(self):
        today = self.today
        original = self.respond

        def respond(session, request):
            payload = original(session, request)
            url = urlsplit(request.url)
            if url.path == "/ranking" and isinstance(payload, dict):
                page = int(parse_qs(url.query)["page"][0])
                payload.update(page=page, ucount=total)
                if page == 2:
                    payload.update(last)
            return payload

        with patch.object(self, "respond", respond):
            for total, last in ((3, {}), (2, {"ucount": 1}), (2, {"ucount": False}), (2, {"page": 3})):
                with self.subTest(total=total, last=last), self.assertRaises(PeeperError) as caught:
                    get_daily(self.config, today)
                self.assertEqual(caught.exception.code, ErrorCode.SOURCE)
                for day in (today, today - timedelta(days=1)):
                    self.assertIsNone(self.config.storage.read_snapshot(self.config.board_key, day))
            total, last = 2, {}
            self.assertEqual(len(get_daily(self.config, today).rankings), 2)
            self.assertEqual(self.scripts, ["problemStat", "rp"])
