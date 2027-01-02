"""Hydro 的排名观测、提交区间和状态批次必须独立于存储介质。"""

from datetime import datetime, time, timedelta, timezone
from unittest.mock import patch

from peeper import ErrorCode, PeeperError, get_daily
from peeper.handlers.hydro.handler import HydroHandler, HydroRefresh
from peeper.models import DailyJson, DailySnapshot, RankingData, SubmissionCoverage, SubmissionData, UserData
from peeper.models.view import BoardViewDataModel
from peeper.rendering.renderer import render_html
from peeper.storage import MemoryStorage
from tests.offline_hydro import OfflineHydro, configured


class TestHydroSnapshots(OfflineHydro):
    def setUp(self):
        super().setUp()
        self.rankings = [
            RankingData(user=UserData(name="Alice", uid="2", register_at=0), accepted="101", rank="1", unrated=False)
        ]

    def test_first_observation_is_not_incremented_again(self):
        for config in self.configs():
            data = get_daily(config, self.today)
            self.assertEqual(self.scripts, ["problemStat", "rp"])
            self.assertLess(self.paths.index("/record/rp"), self.paths.index("/ranking"))
            self.assertEqual(len(data.submissions), 3)
            self.assertEqual(data.rankings[0].accepted, "11")  # Alice 上午已 AC，平台统计里已含此题。
            self.assertFalse(data.estimated)
            self.assertNotIn("滞后", BoardViewDataModel(data=data, target=self.today).note)
            self.paths.clear()
            self.assertEqual(get_daily(config, self.today), data)
            self.assertNotIn("/ranking", self.paths)
            self.assertEqual(self.scripts, ["problemStat", "rp"])
            stored = config.storage.read_snapshot(config.board_key, self.today)
            self.assertEqual(stored.coverage, SubmissionCoverage.CURRENT)
            self.assertIsNotNone(stored.refresh_batch)
            self.assertEqual(stored.captured_at, data.snapshot_at)

    def test_foreign_day_cannot_supply_local_baseline_or_submissions(self):
        # 不依赖 tzset。显式模拟另一个时区写出的快照，读写端仍用真实本地时区。
        today, yesterday = self.today, self.yesterday
        for config in self.configs():
            for day in (today, yesterday):
                local = datetime.combine(day, time.min).astimezone()
                foreign = timezone.utc if local.utcoffset() else timezone(timedelta(hours=8))
                start = datetime.combine(day, time.min, foreign)
                config.storage.write_snapshot(config.board_key, DailySnapshot(
                    day=day, submissions=[], rankings=self.rankings, captured_at=self.midnight, refresh_batch="same",
                    day_start=start, day_end=start + timedelta(days=1),
                ))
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
                self.assertEqual(len(snapshot.submissions), 3)
                self.assertEqual(snapshot.day_start, datetime.combine(day, time.min).astimezone())
                self.assertEqual(snapshot.day_end, datetime.combine(day + timedelta(days=1), time.min).astimezone())

    def test_late_observation_is_published_once_for_yesterday(self):
        stamp = self.midnight + timedelta(hours=12)
        for config in self.configs():
            for day in (self.yesterday, self.today):
                config.storage.write_snapshot(config.board_key, DailySnapshot(
                    day=day, submissions=[], rankings=self.rankings, captured_at=stamp,
                    coverage=SubmissionCoverage.COMPLETE if day == self.yesterday else SubmissionCoverage.CURRENT,
                    refresh_batch="same",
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
            config.storage.write_snapshot(
                config.board_key,
                DailySnapshot(
                    day=self.yesterday,
                    submissions=[],
                    rankings=self.rankings,
                    captured_at=self.midnight,
                    coverage=SubmissionCoverage.COMPLETE,
                ),
            )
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

    def test_all_themes_omit_warning_for_an_unmodified_observation(self):
        data = get_daily(self.config, self.today)
        for mode in ("now", "rank"):
            model = BoardViewDataModel(data=data, target=self.today, mode=mode)
            for theme in ("misc", "press", "horizon", "garden"):
                with self.subTest(theme=theme, mode=mode):
                    html = render_html(f"{theme}/board.html", self.config, model)
                    self.assertNotIn("滞后", html)
                    self.assertNotIn("估算", html)

    def test_only_new_problems_after_capture_trigger_estimation(self):
        captured = self.midnight + timedelta(hours=12, milliseconds=250)
        user = self.rankings[0].user
        rows = [
            SubmissionData(
                user=user, score=100, verdict=verdict, problem_id=pid, problem_name=pid, at=captured.timestamp() + delta
            )
            for pid, delta, verdict in [
                ("A", 0.001, "Accepted"),
                ("A", -1, "Accepted"),
                ("B", 0, "Accepted"),
                ("B", 0.001, "Accepted"),
                ("C", 0.002, "Wrong Answer"),
            ]
        ]
        new = [
            SubmissionData(
                user=user,
                score=100,
                verdict="Accepted",
                problem_id="C",
                problem_name="C",
                at=captured.timestamp() + offset,
            )
            for offset in (0.003, 0.004)
        ]
        for config in self.configs():
            for submissions, estimated in ((rows, False), (rows + new, True)):
                snapshot = DailySnapshot(
                    day=self.today, submissions=submissions, rankings=self.rankings, captured_at=captured
                )
                config.storage.write_snapshot(config.board_key, snapshot)
                for _ in range(2):
                    data = get_daily(config, self.today, cache_only=True)
                    self.assertEqual(data.rankings[0].accepted, "102" if estimated else "101")
                    self.assertEqual(data.estimated, estimated)
                    self.assertEqual("估算" in BoardViewDataModel(data=data, target=self.today).note, estimated)
                    self.assertEqual(data.snapshot_at, captured)
                self.assertEqual(config.storage.read_snapshot(config.board_key, self.today), snapshot)
            self.assertEqual(self.paths, [])

    def test_refetch_replaces_estimate_and_never_saves_it_as_raw(self):
        user = self.rankings[0].user
        new = SubmissionData(
            user=user,
            score=100,
            verdict="Accepted",
            problem_id="B",
            problem_name="B",
            at=self.midnight.timestamp() + 0.001,
        )
        for config in self.configs():
            config.storage.write_snapshot(config.board_key, DailySnapshot(
                day=self.today, submissions=[], rankings=self.rankings, captured_at=self.midnight, refresh_batch="same",
            ))
            with (
                patch.object(HydroRefresh, "ensure_locked", return_value="same"),
                patch("peeper.handlers.hydro.handler.fetch_submissions",
                      side_effect=lambda cfg, old: [] if old else [new]),
            ):
                for _ in range(2):
                    data = get_daily(config, self.today)
                    self.assertTrue(data.estimated)
                    self.assertEqual(data.rankings[0].accepted, "102")
                    stored = config.storage.read_snapshot(config.board_key, self.today)
                    self.assertEqual(stored.rankings[0].accepted, "101")
                self.assertNotIn("/ranking", self.paths)
                config = configured(config, refetch_ranking=True)
                refreshed = get_daily(config, self.today)
                self.assertIn("/ranking", self.paths)
                self.assertEqual(refreshed.rankings[0].accepted, "11")
                self.assertFalse(refreshed.estimated)
                self.assertEqual(get_daily(config, self.yesterday, cache_only=True).rankings[0].accepted, "101")

    def test_today_rejects_a_cross_day_ranking_even_in_the_same_batch(self):
        for config in self.configs():
            for stamp in (self.midnight - timedelta(seconds=1), self.midnight + timedelta(days=1)):
                config.storage.write_snapshot(config.board_key, DailySnapshot(
                    day=self.today, submissions=[], rankings=self.rankings, captured_at=stamp, refresh_batch="same",
                ))
                with self.assertRaises(PeeperError) as caught:
                    get_daily(config, self.today, cache_only=True)
                self.assertEqual(caught.exception.code, ErrorCode.CACHE_MISS)
            with patch.object(HydroRefresh, "ensure_locked", return_value="same"):
                self.assertEqual(get_daily(config, self.today).rankings[0].accepted, "11")
            self.assertIn("/ranking", self.paths)

    def test_imported_snapshot_excludes_cancelled_and_negative_uid_without_rewriting(self):
        stamp = self.midnight.timestamp() + 1
        rows = [
            SubmissionData(
                user=UserData(name="system", uid="-2", register_at=0),
                score=100,
                verdict="Accepted",
                problem_id="A",
                problem_name="A",
                at=stamp,
            ),
            SubmissionData(
                user=self.rankings[0].user, score=0, verdict="Cancelled", problem_id="B", problem_name="B", at=stamp
            ),
        ]
        for config in self.configs():
            saved = DailySnapshot(day=self.today, submissions=rows, rankings=[], captured_at=self.midnight)
            config.storage.write_snapshot(config.board_key, saved)
            result = get_daily(config, self.today, cache_only=True)
            self.assertFalse(result.submissions or result.rankings or result.estimated)
            self.assertEqual(config.storage.read_snapshot(config.board_key, self.today), saved)
            self.assertFalse(
                HydroHandler(config).calculate_ranking(rows, DailyJson(submissions=[], rankings=[]), stamp - 1)
            )
            self.assertFalse(self.paths)

    def test_exclusion_rules_apply_only_when_reading_rankings(self):
        for config in self.configs():
            config = configured(config, exclude_uid=[2])
            self.assertTrue(get_daily(config, self.today).rankings[0].unrated)
            for day in (self.today, self.yesterday):
                stored = config.storage.read_snapshot(config.board_key, day)
                self.assertFalse(stored.rankings[0].unrated)
            self.paths.clear()
            for exclude in ([2], []):
                config = configured(config, exclude_uid=exclude)
                historical = get_daily(config, self.yesterday, cache_only=True)
                self.assertEqual(historical.rankings[0].unrated, bool(exclude))
            self.assertEqual(self.paths, [])

    def test_new_refresh_generation_replaces_todays_baseline(self):
        for config in self.configs():
            config.storage.write_snapshot(
                config.board_key,
                DailySnapshot(
                    day=self.today,
                    submissions=[],
                    rankings=self.rankings,
                    captured_at=self.midnight,
                    refresh_batch="older",
                ),
            )
            self.assertEqual(get_daily(config, self.today).rankings[0].accepted, "11")
            self.assertEqual(self.scripts, ["problemStat", "rp"])
            self.assertNotEqual(config.storage.read_snapshot(config.board_key, self.today).refresh_batch, "older")
            archived = config.storage.read_snapshot(config.board_key, self.yesterday)
            self.assertEqual(archived.refresh_batch, "older")
            self.assertEqual(archived.rankings, self.rankings)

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
            with self.subTest(url=url), self.assertRaises(PeeperError) as caught:
                self.config = configured(self.config, url=url)
                get_daily(self.config, self.today)
            self.assertNotIn("secret", str(caught.exception))
            self.assertEqual(self.paths, [])
