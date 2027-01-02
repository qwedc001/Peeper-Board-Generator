"""判题时间可能不随 Hydro 记录 ID 单调递减。"""

from datetime import date, datetime, time, timedelta
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from peeper import ErrorCode, PeeperError, get_daily
from peeper.handlers.hydro import HydroHandler
from peeper.storage import FileStorage, MemoryStorage
from tests.offline_hydro import OfflineHydro


class TestSubmissionCoverage(OfflineHydro):
    def setUp(self):
        super().setUp()
        self.today = date.today()
        self.yesterday = self.today - timedelta(days=1)
        self.midnight = datetime.combine(self.today, time.min).astimezone()
        self.pages = []
        self.requested = []
        original = self.respond

        def respond(session, request):
            result = original(session, request)
            url = urlsplit(request.url)
            if url.path == "/record":
                page = int(parse_qs(url.query)["page"][0])
                self.requested.append(page)
                result["rdocs"] = self.pages[page - 1] if page <= len(self.pages) else []
            return result

        self.enterContext(patch.object(self, "respond", respond))

    def configs(self):
        for store in (MemoryStorage(), FileStorage(self.root / "snapshots")):
            self.paths.clear()
            self.requested.clear()
            self.scripts.clear()
            yield self.config.copy(storage=store)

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
            self.assertEqual(cfg.storage.read_snapshot(cfg.board_key, self.yesterday).submissions_through,
                             self.midnight)
            self.assertEqual(self.scripts, ["problemStat", "rp"])

    def test_bounded_scan_reports_gap_and_can_repair_without_resubmitting_scripts(self):
        self.timeline(0, -10, -32, -33, -34, -5, 0)
        for cfg in self.configs():
            yesterday = get_daily(cfg, self.yesterday)
            self.assertEqual(len(yesterday.submissions), 1)
            self.assertEqual(self.requested, [1, 2, 3, 4, 5, 1, 2, 3, 4])
            for day in (self.today, self.yesterday):
                snapshot = cfg.storage.read_snapshot(cfg.board_key, day)
                self.assertIsNone(snapshot.submissions_through)
                self.assertTrue(snapshot.data.incomplete)
                self.assertTrue(get_daily(cfg, day, cache_only=True).incomplete)
            self.requested.clear()
            get_daily(cfg, self.today)
            self.assertEqual(self.requested, [1, 2, 3, 4])
            cfg.set_config("submission_lookback_pages", 6)
            yesterday = get_daily(cfg, self.yesterday)
            today = get_daily(cfg, self.today, cache_only=True)
            for data in (yesterday, today):
                self.assertEqual(len(data.submissions), 2)
                self.assertFalse(data.incomplete)
            self.assertEqual(self.scripts, ["problemStat", "rp"])

    def test_partial_retry_preserves_yesterday_when_new_records_push_it_off_page(self):
        for cfg in self.configs():
            cfg.set_config("submission_page_limit", 3)
            self.timeline(-1, -2, -3, -4)
            first = get_daily(cfg, self.yesterday)
            self.assertEqual(len(first.submissions), 3)
            self.assertTrue(first.incomplete)
            self.timeline(0, -1, -2, -3, -4)
            self.requested.clear()
            cfg.set_config("refetch_ranking", True)
            get_daily(cfg, self.today)
            self.assertEqual(self.requested, [1, 2, 3])
            self.assertEqual(get_daily(cfg, self.yesterday, cache_only=True).submissions, first.submissions)
            cfg.set_config("refetch_ranking", False)
            self.timeline(0, 0, 0, -1, -2, -3, -4)
            retry = get_daily(cfg, self.yesterday)
            self.assertEqual(retry.submissions, first.submissions)
            self.assertTrue(retry.incomplete)
            cfg.set_config("submission_page_limit", 8)
            complete = get_daily(cfg, self.yesterday)
            self.assertEqual(len(complete.submissions), 4)
            self.assertFalse(complete.incomplete)
            self.assertEqual(self.scripts, ["problemStat", "rp"])

    def test_hard_limit_for_anonymous_pages_and_non_ac_boards(self):
        self.pages = [self.records[:1]] * 8
        for cfg in self.configs():
            cfg.set_config("submission_page_limit", 2)
            with HydroHandler(cfg) as handler:
                data = handler.get_today_submissions()
            self.assertTrue(data.incomplete)
            self.assertEqual(self.requested, [1, 2])
            self.assertFalse(self.scripts)
            self.assertIsNone(cfg.storage.read_snapshot(cfg.board_key, self.today))

    def test_invalid_limits_fail_before_login(self):
        for cfg in self.configs():
            for key in ("submission_page_limit", "submission_lookback_pages"):
                for value in (None, True, 0, -1, 3.5, "3"):
                    invalid = cfg.copy()
                    invalid.set_config(key, value)
                    with self.subTest(key=key, value=value), self.assertRaises(PeeperError) as caught:
                        get_daily(invalid, self.today)
                    self.assertEqual(caught.exception.code, ErrorCode.INVALID_ARGUMENT)
                    with HydroHandler(invalid) as handler, self.assertRaises(PeeperError) as caught:
                        handler.get_today_submissions()
                    self.assertEqual(caught.exception.code, ErrorCode.INVALID_ARGUMENT)
            self.assertFalse(self.paths)
