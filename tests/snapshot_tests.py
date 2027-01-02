import json
import os
import time
from datetime import datetime, timedelta, timezone
from unittest import TestCase, skipUnless
from unittest.mock import patch

from peeper.models.base.daily import DailyJson, DailySnapshot


class TestDailySnapshot(TestCase):
    def test_round_trip_keeps_distinct_observation_and_coverage(self):
        stamp = datetime(2027, 1, 3, 13, 14, 15, 678000, timezone(timedelta(hours=8)))
        day = stamp.date() - timedelta(days=1)
        snapshot = DailySnapshot(
            day,
            DailyJson([], [], fallback_at=stamp, estimated=True, incomplete=True, stale=True),
            stamp,
            ranking_started_at=stamp - timedelta(seconds=1),
            ranking_cutoff=stamp - timedelta(seconds=2),
            submissions_through=stamp.replace(hour=0, minute=0, second=0, microsecond=0),
            refresh_batch="abc",
        )
        self.assertEqual(DailySnapshot.from_json(json.loads(json.dumps(snapshot.to_json()))), snapshot)

    @skipUnless(hasattr(time, "tzset"), "需要运行时切换时区")
    def test_dst_changes_length_of_local_day(self):
        self.addCleanup(time.tzset)
        self.enterContext(patch.dict(os.environ, TZ="America/New_York"))
        time.tzset()
        for stamp, hours in [(datetime(2026, 3, 8), 23), (datetime(2026, 11, 1), 25)]:
            snapshot = DailySnapshot(stamp.date(), DailyJson([], []), stamp.astimezone())
            self.assertEqual(snapshot.day_end - snapshot.day_start, timedelta(hours=hours))
            self.assertEqual(DailySnapshot.from_json(snapshot.to_json()), snapshot)

    def test_rejects_missing_naive_or_mismatched_day_boundaries(self):
        stamp = datetime.now().astimezone()
        payload = DailySnapshot(stamp.date(), DailyJson([], []), stamp).to_json()
        for change in ({"day_start": None}, {"day_start": stamp.replace(tzinfo=None).isoformat()},
                       {"day_end": payload["day_start"]}):
            with self.subTest(change=change), self.assertRaises((TypeError, ValueError)):
                DailySnapshot.from_json(payload | change)

    def test_rejects_ambiguous_or_invalid_times(self):
        stamp = datetime.now(timezone.utc)
        for change in ({"captured_at": stamp.replace(tzinfo=None)}, {"ranking_cutoff": stamp + timedelta(days=1)}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                DailySnapshot(stamp.date(), DailyJson([], []), **({"captured_at": stamp} | change))
