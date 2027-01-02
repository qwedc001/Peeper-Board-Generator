import json
import os
import time
from datetime import datetime, timedelta, timezone
from unittest import TestCase
from unittest.mock import patch

from peeper.storage import DailySnapshot, SubmissionCoverage


class TestDailySnapshot(TestCase):
    def test_round_trip_keeps_distinct_observation_and_coverage(self):
        stamp = datetime(2024, 1, 3, 13, 14, 15, 678000).astimezone()
        day = stamp.date() - timedelta(days=1)
        for coverage in SubmissionCoverage:
            snapshot = DailySnapshot(
                day=day, submissions=[], rankings=[], captured_at=stamp, coverage=coverage, refresh_batch="abc"
            )
            payload = json.loads(json.dumps(snapshot.to_json()))
            self.assertEqual(set(payload), {
                "day", "submissions", "rankings", "captured_at", "coverage",
                "refresh_batch", "day_start", "day_end",
            })
            self.assertEqual(DailySnapshot.from_json(payload), snapshot)
            result = snapshot.to_daily()
            self.assertEqual(result.incomplete, coverage != SubmissionCoverage.COMPLETE)
            self.assertEqual(result.fallback_at, stamp)
            self.assertIsNone(result.snapshot_at)

    def test_current_is_not_a_completed_day(self):
        now = datetime.now().astimezone()
        for coverage in SubmissionCoverage:
            snapshot = DailySnapshot(day=now.date(), submissions=[], rankings=[], captured_at=now, coverage=coverage)
            result = snapshot.to_daily()
            self.assertEqual(result.incomplete, coverage == SubmissionCoverage.PARTIAL)
            self.assertEqual(result.snapshot_at, now)
            self.assertIsNone(result.fallback_at)

    def test_dst_changes_length_of_local_day(self):
        # Windows 无 tzset，直接读取纽约在夏令时切换前后的两个偏移量。
        if hasattr(time, "tzset"):
            self.addCleanup(time.tzset)
            self.enterContext(patch.dict(os.environ, TZ="America/New_York"))
            time.tzset()
        for stamp, start_offset, end_offset in [(datetime(2026, 3, 8), -5, -4), (datetime(2026, 11, 1), -4, -5)]:
            start = stamp.replace(tzinfo=timezone(timedelta(hours=start_offset)))
            end = (stamp + timedelta(days=1)).replace(tzinfo=timezone(timedelta(hours=end_offset)))
            if hasattr(time, "tzset"):
                snapshot = DailySnapshot(day=stamp.date(), submissions=[], rankings=[], captured_at=start)
                self.assertEqual((snapshot.day_start, snapshot.day_end), (start, end))
            else:
                snapshot = DailySnapshot(
                    day=stamp.date(), submissions=[], rankings=[], captured_at=start, day_start=start, day_end=end
                )
            decoded = DailySnapshot.from_json(json.loads(json.dumps(snapshot.to_json())))
            self.assertEqual(decoded.day_end - decoded.day_start, end - start)
            self.assertEqual(decoded, snapshot)

    def test_rejects_missing_naive_or_mismatched_day_boundaries(self):
        stamp = datetime.now().astimezone()
        payload = DailySnapshot(day=stamp.date(), submissions=[], rankings=[], captured_at=stamp).to_json()
        for change in ({"day_start": None}, {"day_start": stamp.replace(tzinfo=None).isoformat()},
                       {"day_end": payload["day_start"]}):
            with self.subTest(change=change), self.assertRaises((TypeError, ValueError)):
                DailySnapshot.from_json(payload | change)

    def test_rejects_naive_capture_or_invalid_coverage(self):
        stamp = datetime.now(timezone.utc)
        with self.assertRaises(ValueError):
            DailySnapshot(day=stamp.date(), submissions=[], rankings=[], captured_at=stamp.replace(tzinfo=None))
        with self.assertRaises(ValueError):
            DailySnapshot(day=stamp.date(), submissions=[], rankings=[], captured_at=stamp, coverage=True)
