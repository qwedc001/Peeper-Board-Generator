"""Hydro 的排名观测、提交区间和状态批次必须独立于存储介质。"""

import os
import time as system_time
from datetime import date, datetime, time, timedelta
from unittest import skipUnless
from unittest.mock import patch

from peeper import ErrorCode, PeeperError, get_daily
from peeper.handlers.hydro.handler import HydroHandler, HydroRefresh
from peeper.models import DailyJson, DailySnapshot, RankingData, SubmissionData, UserData
from peeper.models.view import BoardViewDataModel
from peeper.rendering.renderer import render_html
from peeper.storage import FileStorage, MemoryStorage
from tests.offline_hydro import OfflineHydro


class TestHydroSnapshots(OfflineHydro):
    def setUp(self):
        super().setUp()
        self.today = date.today()
        self.yesterday = self.today - timedelta(days=1)
        self.midnight = datetime.combine(self.today, time.min).astimezone()
        self.raw = DailyJson([], [RankingData(UserData("Alice", "2", 0), "101", "1", False)])

    def configs(self):
        for store in (MemoryStorage(), FileStorage(self.root / "snapshots")):
            self.paths.clear()
            self.scripts.clear()
            yield self.config.copy(storage=store)

    def test_first_observation_is_not_incremented_again(self):
        for config in self.configs():
            data = get_daily(config, self.today)
            self.assertEqual(self.scripts, ["problemStat", "rp"])
            self.assertLess(self.paths.index("/record/rp"), self.paths.index("/ranking"))
            self.assertEqual(len(data.submissions), 3)
            self.assertEqual(data.rankings[0].accepted, "11")  # Alice 上午已 AC，平台统计里已含此题。
            self.assertTrue(data.stale)
            self.assertIn("滞后", BoardViewDataModel(data, self.today).note)
            self.paths.clear()
            self.assertEqual(get_daily(config, self.today), data)
            self.assertNotIn("/ranking", self.paths)
            self.assertEqual(self.scripts, ["problemStat", "rp"])
            stored = config.storage.read_snapshot(config.board_key, self.today)
            self.assertFalse(stored.data.estimated)
            self.assertIsNone(stored.ranking_cutoff)
            self.assertIsNotNone(stored.refresh_batch)
            self.assertLessEqual(stored.ranking_started_at, stored.captured_at)

    @skipUnless(hasattr(system_time, "tzset"), "需要运行时切换时区")
    def test_utc_snapshot_cannot_supply_shanghai_baseline_or_submissions(self):
        self.addCleanup(system_time.tzset)
        self.enterContext(patch.dict(os.environ))
        for config in self.configs():
            os.environ["TZ"] = "Asia/Shanghai"
            system_time.tzset()
            today = date.today()
            yesterday = today - timedelta(days=1)
            stamp = datetime.combine(today, time(hour=9)).astimezone()
            for row in self.records[:3]:
                row["judgeAt"] = datetime.combine(today, time.min).isoformat()
            for row in self.records[3:]:
                row["judgeAt"] = datetime.combine(yesterday, time.min).isoformat()
            os.environ["TZ"] = "UTC"
            system_time.tzset()
            for day in (today, yesterday):
                config.storage.write_snapshot(config.board_key, DailySnapshot(
                    day, self.raw, stamp, submissions_through=stamp, refresh_batch="same",
                ))
            os.environ["TZ"] = "Asia/Shanghai"
            system_time.tzset()
            for day in (today, yesterday):
                with self.assertRaises(PeeperError) as caught:
                    get_daily(config, day, cache_only=True)
                self.assertEqual(caught.exception.code, ErrorCode.CACHE_MISS)
            self.assertEqual(self.paths, [])
            with patch.object(HydroRefresh, "ensure_locked", return_value="same"):
                self.assertEqual(get_daily(config, today).rankings[0].accepted, "11")
            self.assertIn("/ranking", self.paths)
            for day in (today, yesterday):
                snapshot = config.storage.read_snapshot(config.board_key, day)
                self.assertEqual(len(snapshot.data.submissions), 3)
                self.assertEqual(snapshot.day_start, datetime.combine(day, time.min).astimezone())
                self.assertEqual(snapshot.day_end, snapshot.day_start + timedelta(days=1))

    def test_next_morning_refresh_is_still_a_fallback(self):
        stamp = self.midnight + timedelta(minutes=2)
        for config in self.configs():
            config.storage.write_snapshot(config.board_key, DailySnapshot(
                self.yesterday, self.raw, stamp, submissions_through=self.midnight, refresh_batch="morning",
            ))
            result = get_daily(config, self.yesterday, cache_only=True)
            self.assertIsNone(result.snapshot_at)
            self.assertEqual(result.fallback_at, stamp)
            self.assertIn("次日", BoardViewDataModel(result, self.yesterday, mode="full").note)

    def test_late_observation_is_published_once_for_yesterday(self):
        stamp = self.midnight + timedelta(hours=12)
        for config in self.configs():
            for day in (self.yesterday, self.today):
                config.storage.write_snapshot(config.board_key, DailySnapshot(
                    day, self.raw, stamp, submissions_through=self.midnight, refresh_batch="same",
                ))
            with (
                patch.object(HydroRefresh, "ensure_locked", return_value="same"),
                patch.object(config.storage, "write_snapshot", wraps=config.storage.write_snapshot) as write,
            ):
                get_daily(config, self.today)
            write.assert_called_once()
            self.assertEqual(write.call_args.args[1].day, self.today)
            self.assertNotIn("/ranking", self.paths)

    def test_instance_locked_when_new_ranking_only_published_today(self):
        for config in self.configs():
            config.storage.write_snapshot(config.board_key, DailySnapshot(
                self.yesterday, self.raw, self.midnight, submissions_through=self.midnight,
            ))
            publish = config.storage.write_snapshot

            def verify_locked(board, snapshot):
                self.assertEqual(snapshot.day, self.today)
                with self.assertRaises(PeeperError) as caught:
                    with config.storage.lock(HydroHandler(config).instance_key, timeout=0):
                        self.fail("instance released before publication")
                self.assertEqual(caught.exception.code, ErrorCode.LOCK_TIMEOUT)
                publish(board, snapshot)

            with patch.object(config.storage, "write_snapshot", side_effect=verify_locked) as write:
                get_daily(config, self.today)
            write.assert_called_once()

    def test_all_themes_show_observation_warning(self):
        data = get_daily(self.config, self.today)
        for mode in ("now", "rank"):
            model = BoardViewDataModel(data, self.today, mode=mode)
            for theme in ("misc", "press", "horizon", "garden"):
                with self.subTest(theme=theme, mode=mode):
                    html = render_html(f"{theme}/board.html", self.config, model)
                    self.assertIn("滞后", html)

    def test_known_cutoff_excludes_same_millisecond_and_prior_solved(self):
        cutoff = self.midnight + timedelta(hours=15, milliseconds=250)
        user = self.raw.rankings[0].user
        rows = [
            SubmissionData(user, 100, "Accepted", pid, pid, cutoff.timestamp() + delta)
            for pid, delta in [("A", 0), ("A", 0.001), ("B", 0.002), ("B", 0.003)]
        ]
        for config in self.configs():
            config.storage.write_snapshot(config.board_key, DailySnapshot(
                self.today, DailyJson(rows, self.raw.rankings), cutoff, ranking_cutoff=cutoff,
            ))
            for _ in range(2):
                data = get_daily(config, self.today, cache_only=True)
                self.assertEqual(data.rankings[0].accepted, "102")
                self.assertTrue(data.estimated)
                self.assertFalse(data.stale)
            self.assertEqual(config.storage.read_snapshot(config.board_key, self.today).data.rankings, self.raw.rankings)
            self.assertEqual(self.paths, [])

    def test_early_snapshot_does_not_imply_complete_submissions(self):
        stamp = self.midnight - timedelta(hours=4)
        for config in self.configs():
            config.storage.write_snapshot(config.board_key, DailySnapshot(
                self.yesterday, self.raw, stamp, submissions_through=stamp,
            ))
            partial = get_daily(config, self.yesterday, cache_only=True)
            self.assertTrue(partial.incomplete)
            self.assertEqual(self.paths, [])
            data = get_daily(config, self.yesterday)
            self.assertFalse(data.incomplete)
            self.assertEqual(len(data.submissions), 3)
            self.assertEqual(self.scripts, ["problemStat", "rp"])
            self.assertEqual(config.storage.read_snapshot(config.board_key, self.yesterday).submissions_through,
                             self.midnight)

    def test_estimated_snapshot_is_not_reused_as_official_baseline(self):
        estimated = DailyJson([], self.raw.rankings, estimated=True)
        for config in self.configs():
            config.storage.write_snapshot(config.board_key, DailySnapshot(
                self.yesterday, estimated, self.midnight, submissions_through=self.midnight,
            ))
            with self.assertRaises(PeeperError) as caught:
                get_daily(config, self.yesterday, cache_only=True)
            self.assertEqual(caught.exception.code, ErrorCode.CACHE_MISS)
            data = get_daily(config, self.yesterday)
            self.assertEqual(data.rankings[0].accepted, "11")
            self.assertEqual(self.scripts, ["problemStat", "rp"])

    def test_history_uses_current_exclusion_rules_and_restores_original_rank(self):
        for config in self.configs():
            config.storage.write_snapshot(config.board_key, DailySnapshot(
                self.yesterday, self.raw, self.midnight,
            ))
            for exclude in ([2], []):
                config.set_config("exclude_uid", exclude)
                historical = get_daily(config, self.yesterday, cache_only=True)
                self.assertEqual(historical.rankings[0].unrated, bool(exclude))
            self.assertEqual(self.paths, [])

    def test_no_cross_day_reuse_of_another_days_observation(self):
        for config in self.configs():
            config.storage.write_snapshot(config.board_key, DailySnapshot(
                self.yesterday, self.raw, self.midnight - timedelta(hours=8),
            ))
            config.storage.write_snapshot(config.board_key, DailySnapshot(
                self.today, self.raw, self.midnight + timedelta(days=1, hours=12),
            ))
            with self.assertRaises(PeeperError) as caught:
                get_daily(config, self.yesterday, cache_only=True)
            self.assertEqual(caught.exception.code, ErrorCode.CACHE_MISS)
            self.assertEqual(self.paths, [])

    def test_new_refresh_generation_replaces_todays_baseline(self):
        for config in self.configs():
            config.storage.write_snapshot(config.board_key, DailySnapshot(
                self.today, self.raw, self.midnight, refresh_batch="older",
            ))
            self.assertEqual(get_daily(config, self.today).rankings[0].accepted, "11")
            self.assertEqual(self.scripts, ["problemStat", "rp"])
            self.assertNotEqual(config.storage.read_snapshot(config.board_key, self.today).refresh_batch, "older")

    def test_cold_start_does_not_require_local_files(self):
        for target in (self.today, self.yesterday):
            self.scripts.clear()
            config = self.config.copy(storage=MemoryStorage())
            data = get_daily(config, target)
            self.assertEqual(len(data.submissions), 3)
            self.assertEqual(self.scripts, ["problemStat", "rp"])
            self.assertEqual(list((self.root / "data").iterdir()), [])

    def test_bad_base_url_rejected_before_login(self):
        for url in ("https://test:secret@example.org/", "https://example.org/?key=secret", "https://example.org/#secret"):
            self.config.set_config("url", url)
            with self.subTest(url=url), self.assertRaises(PeeperError) as caught:
                get_daily(self.config, self.today)
            self.assertNotIn("secret", str(caught.exception))
            self.assertEqual(self.paths, [])
