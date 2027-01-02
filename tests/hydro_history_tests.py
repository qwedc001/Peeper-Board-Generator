"""双后端复核日终观测、提交覆盖和次日排名来源。"""

from datetime import timedelta
from unittest.mock import patch

from peeper import get_daily
from peeper.handlers.hydro.handler import HydroRefresh
from peeper.models import DailySnapshot, RankingData, SubmissionCoverage, UserData
from tests.offline_hydro import OfflineHydro


class TestHistory(OfflineHydro):
    @staticmethod
    def rankings(count):
        return [RankingData(UserData("Alice", "2", 0), str(count), "1", False)]

    def test_first_next_day_observation_replaces_even_a_late_ranking_and_survives_batch_change(self):
        before = self.midnight - timedelta(minutes=10)
        after = self.midnight + timedelta(minutes=1)
        for cfg in self.configs():
            store, key = cfg.storage, cfg.board_key
            store.write_snapshot(key, DailySnapshot(
                self.yesterday, [], self.rankings(100), before, refresh_batch="old",
            ))
            store.write_snapshot(key, DailySnapshot(
                self.today, [], self.rankings(102), after, refresh_batch="new",
            ))
            with patch.object(HydroRefresh, "ensure_locked", return_value="new"):
                result = get_daily(cfg, self.yesterday)
            self.assertIsNone(result.snapshot_at)
            self.assertEqual(result.fallback_at, after)
            self.assertFalse(result.incomplete)
            self.assertEqual(len(result.submissions), 3)
            self.assertEqual(result.rankings[0].accepted, "102")
            self.assertNotIn("/ranking", self.paths)
            archived = store.read_snapshot(key, self.yesterday)
            self.assertEqual(archived.refresh_batch, "new")
            self.assertEqual(archived.coverage, SubmissionCoverage.COMPLETE)
            with patch.object(HydroRefresh, "ensure_locked", return_value="later"):
                self.assertEqual(get_daily(cfg, self.today).rankings[0].accepted, "11")
            self.assertEqual(store.read_snapshot(key, self.yesterday), archived)

    def test_partial_evening_submissions_are_retried_when_ranking_is_cached(self):
        for cfg in self.configs():
            store, key = cfg.storage, cfg.board_key
            store.write_snapshot(key, DailySnapshot(
                self.yesterday, [], self.rankings(100), self.midnight - timedelta(minutes=1),
                SubmissionCoverage.PARTIAL,
            ))
            store.write_snapshot(key, DailySnapshot(
                self.today, [], self.rankings(102), self.midnight, refresh_batch="same",
            ))
            with patch.object(HydroRefresh, "ensure_locked", return_value="same"):
                get_daily(cfg, self.today)
            archived = store.read_snapshot(key, self.yesterday)
            self.assertEqual(len(archived.submissions), 3)
            self.assertEqual(archived.coverage, SubmissionCoverage.COMPLETE)
            self.assertEqual(archived.rankings[0].accepted, "102")
            self.assertNotIn("/ranking", self.paths)

    def test_unarchived_history_returns_only_its_own_incomplete_observation(self):
        before = self.midnight - timedelta(hours=9)
        for cfg in self.configs():
            store, key = cfg.storage, cfg.board_key
            store.write_snapshot(key, DailySnapshot(self.yesterday, [], self.rankings(100), before))
            store.write_snapshot(key, DailySnapshot(self.today, [], self.rankings(123), self.midnight))
            with patch.object(store, "read_snapshot", wraps=store.read_snapshot) as read:
                result = get_daily(cfg, self.yesterday, cache_only=True)
            read.assert_called_once_with(key, self.yesterday)
            self.assertEqual(result.snapshot_at, before)
            self.assertTrue(result.incomplete)
            self.assertEqual(result.rankings[0].accepted, "100")
            self.assertEqual(self.paths, [])

    def test_daily_api_uses_ac_order_without_rewriting_platform_ranks(self):
        raw = [
            RankingData(UserData("Alice", "2", 0), "9", "1", False),
            RankingData(UserData("Bob", "3", 0), "100", "2", False),
            RankingData(UserData("Carol", "4", 0), "100", "3", False),
        ]
        for cfg in self.configs():
            for day in (self.yesterday, self.today):
                snapshot = DailySnapshot(day, [], raw, self.midnight)
                cfg.storage.write_snapshot(cfg.board_key, snapshot)
                result = get_daily(cfg, day, cache_only=True)
                self.assertEqual([(row.uid, row.rank) for row in result.rankings],
                                 [("3", "1"), ("4", "2"), ("2", "3")])
                self.assertEqual(cfg.storage.read_snapshot(cfg.board_key, day), snapshot)
            self.assertEqual(self.paths, [])
