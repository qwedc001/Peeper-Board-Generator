"""双后端复核日终观测、提交覆盖和次日排名来源。"""

from datetime import date, datetime, time, timedelta
from unittest.mock import patch

from peeper import ErrorCode, PeeperError, get_daily
from peeper.handlers.hydro.handler import HydroRefresh
from peeper.models import DailyJson, DailySnapshot, RankingData, UserData
from peeper.storage import FileStorage, MemoryStorage
from tests.offline_hydro import OfflineHydro


class TestHistory(OfflineHydro):
    def setUp(self):
        super().setUp()
        self.today = date.today()
        self.yesterday = self.today - timedelta(days=1)
        self.midnight = datetime.combine(self.today, time.min).astimezone()

    def configs(self):
        for store in (MemoryStorage(), FileStorage(self.root / "history")):
            self.paths.clear()
            yield self.config.copy(storage=store)

    @staticmethod
    def rankings(count):
        return [RankingData(UserData("Alice", "2", 0), str(count), "1", False)]

    def test_yesterday_observation_takes_priority_over_closer_next_day(self):
        before = self.midnight - timedelta(minutes=30)
        after = self.midnight + timedelta(minutes=6)
        for cfg in self.configs():
            store, key = cfg.storage, cfg.board_key
            store.write_snapshot(key, DailySnapshot(
                self.yesterday, DailyJson([], self.rankings(100)), before,
                submissions_through=before, refresh_batch="old",
            ))
            store.write_snapshot(key, DailySnapshot(
                self.today, DailyJson([], self.rankings(102)), after, refresh_batch="new",
            ))
            with patch.object(HydroRefresh, "ensure_locked", return_value="new"):
                result = get_daily(cfg, self.yesterday)
            self.assertEqual(result.snapshot_at, before)
            self.assertIsNone(result.fallback_at)
            self.assertEqual(len(result.submissions), 3)
            self.assertEqual(result.rankings[0].accepted, "100")
            stored = store.read_snapshot(key, self.yesterday)
            self.assertEqual(stored.captured_at, before)
            self.assertEqual(stored.refresh_batch, "old")
            self.assertEqual(stored.submissions_through, self.midnight)
            self.assertEqual(get_daily(cfg, self.today, cache_only=True).rankings[0].accepted, "102")
            self.assertNotIn("/ranking", self.paths)

    def test_unknown_submission_coverage_is_not_a_complete_day(self):
        for cfg in self.configs():
            snapshot = DailySnapshot(
                self.yesterday, DailyJson([], self.rankings(100)),
                self.midnight - timedelta(hours=3), refresh_batch="previous",
            )
            cfg.storage.write_snapshot(cfg.board_key, snapshot)
            partial = get_daily(cfg, self.yesterday, cache_only=True)
            self.assertTrue(partial.incomplete)
            self.assertEqual(self.paths, [])
            self.assertEqual(cfg.storage.read_snapshot(cfg.board_key, self.yesterday), snapshot)
            recovered = get_daily(cfg, self.yesterday)
            self.assertFalse(recovered.incomplete)
            self.assertEqual(len(recovered.submissions), 3)

    def test_next_day_estimate_cannot_supply_a_historical_ranking(self):
        for cfg in self.configs():
            store, key = cfg.storage, cfg.board_key
            store.write_snapshot(key, DailySnapshot(
                self.yesterday, DailyJson([], self.rankings(100)), self.midnight - timedelta(hours=9),
                submissions_through=self.midnight,
            ))
            after = self.midnight + timedelta(hours=1)
            store.write_snapshot(key, DailySnapshot(
                self.today, DailyJson([], self.rankings(123), estimated=True), after,
            ))
            with self.assertRaises(PeeperError) as caught:
                get_daily(cfg, self.yesterday, cache_only=True)
            self.assertEqual(caught.exception.code, ErrorCode.CACHE_MISS)
            store.write_snapshot(key, DailySnapshot(self.today, DailyJson([], self.rankings(110)), after))
            result = get_daily(cfg, self.yesterday, cache_only=True)
            self.assertEqual(result.fallback_at, after)
            self.assertEqual(result.rankings[0].accepted, "110")
            self.assertEqual(self.paths, [])

    def test_daily_api_uses_ac_order_without_rewriting_platform_ranks(self):
        raw = DailyJson([], [
            RankingData(UserData("Alice", "2", 0), "9", "1", False),
            RankingData(UserData("Bob", "3", 0), "100", "2", False),
            RankingData(UserData("Carol", "4", 0), "100", "3", False),
        ])
        for cfg in self.configs():
            for day in (self.yesterday, self.today):
                snapshot = DailySnapshot(day, raw, self.midnight, submissions_through=self.midnight)
                cfg.storage.write_snapshot(cfg.board_key, snapshot)
                result = get_daily(cfg, day, cache_only=True)
                self.assertEqual([(row.uid, row.rank) for row in result.rankings],
                                 [("3", "1"), ("4", "2"), ("2", "3")])
                self.assertEqual(cfg.storage.read_snapshot(cfg.board_key, day), snapshot)
            self.assertEqual(self.paths, [])
