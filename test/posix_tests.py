"""Publication contracts that require POSIX filesystem semantics."""

import json
import os
import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path
from unittest.mock import patch

from peeper import get_daily
from peeper.utils.storage import atomic_json
from test.refresh_tests import config


@unittest.skipUnless(os.name == "posix", "requires POSIX filesystem semantics")
class TestPosixPublication(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.path = self.root / "cache.json"

    def test_preserve_existing_modes_only(self):
        atomic_json(self.path, {})
        self.assertEqual(self.path.stat().st_mode & 0o077, 0)
        for mode in (0o640, 0o644, 0o600):
            with self.subTest(mode=mode):
                self.path.chmod(mode)
                atomic_json(self.path, {"version": 2})
                self.assertEqual(self.path.stat().st_mode & 0o777, mode)

    def test_snapshot_and_timestamp_from_same_file(self):
        cfg = config(self.root)
        path = self.root / "data/one-2024-01-01.json"
        atomic_json(path, {"submissions": [], "rankings": []})
        midnight = datetime(2024, 1, 2).timestamp()
        os.utime(path, (midnight, midnight))
        read = json.load

        def replace_after_read(stream):
            result = read(stream)
            atomic_json(path, {"submissions": [], "rankings": []})
            os.utime(path, (1, 1))
            return result

        with patch("json.load", replace_after_read):
            snapshot = get_daily(cfg, date(2024, 1, 1), cache_only=True)
        self.assertEqual(snapshot.snapshot_at, datetime(2024, 1, 2))
