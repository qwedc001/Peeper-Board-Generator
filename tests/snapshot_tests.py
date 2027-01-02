import json
from datetime import datetime, timedelta, timezone
from unittest import TestCase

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

    def test_rejects_ambiguous_or_invalid_times(self):
        stamp = datetime.now(timezone.utc)
        for change in ({"captured_at": stamp.replace(tzinfo=None)}, {"ranking_cutoff": stamp + timedelta(days=1)}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                DailySnapshot(stamp.date(), DailyJson([], []), **({"captured_at": stamp} | change))
