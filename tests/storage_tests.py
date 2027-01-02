import os
import tempfile
import unittest
from datetime import date, datetime, timezone
from pathlib import Path
from unittest.mock import patch

from peeper import ErrorCode, PeeperError
from peeper.models import DailyJson, DailySnapshot
from peeper.storage import BoardKey, FileStorage, InstanceKey, MemoryStorage


class TestStorage(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())) / "store"
        self.board = BoardKey("Hydro", "https://example.org/d/a/", "../x")
        self.key = InstanceKey("Hydro", "../x")
        self.day = date(2026, 10, 1)
        self.stamp = datetime(2026, 10, 2, tzinfo=timezone.utc)

    def test_contract(self):
        for store in (MemoryStorage(), FileStorage(self.root)):
            with self.subTest(store=type(store).__name__):
                self.assertIsNone(store.read_snapshot(self.board, self.day))
                self.assertIsNone(store.read_state(self.key))
                self.assertFalse(self.root.exists())
                source = DailySnapshot(self.day, DailyJson([], []), self.stamp)
                store.write_snapshot(self.board, source)
                source.data.stale = True
                copy = store.read_snapshot(self.board, self.day)
                self.assertFalse(copy.data.stale)
                copy.data.estimated = True
                self.assertFalse(store.read_snapshot(self.board, self.day).data.estimated)
                other = BoardKey("Hydro", "https://example.org/d/b/", "../x")
                self.assertIsNone(store.read_snapshot(other, self.day))
                state = {"rp": {"status": "running"}}
                store.write_state(self.key, state)
                state["rp"].clear()
                store.read_state(self.key)["rp"].clear()
                self.assertEqual(store.read_state(self.key)["rp"]["status"], "running")
                with store.lock(self.board, timeout=0), store.lock(self.key, timeout=0):
                    with self.assertRaises(PeeperError) as caught:
                        with store.lock(self.key, timeout=0):
                            self.fail("重复拿锁")
                    self.assertEqual(caught.exception.code, ErrorCode.LOCK_TIMEOUT)
                with store.lock(self.key, timeout=0):
                    pass

    def test_restart_ignores_mtime_and_preserves_previous_on_failure(self):
        store = FileStorage(self.root)
        source = DailySnapshot(self.day, DailyJson([], []), self.stamp)
        store.write_snapshot(self.board, source)
        path = store.snapshot_path(self.board, self.day)
        self.assertTrue(path.resolve().is_relative_to(self.root.resolve()))
        os.utime(path, (1, 1))
        with patch("peeper.utils.storage.os.replace", side_effect=OSError), self.assertRaises(PeeperError):
            store.write_snapshot(self.board, source)
        self.assertEqual(FileStorage(self.root).read_snapshot(self.board, self.day), source)
        self.assertEqual(list(path.parent.iterdir()), [path])
        for invalid in ("{", '{"version": 99, "value": {}}', 'null'):
            path.write_text(invalid)
            with self.assertRaises(PeeperError) as caught:
                store.read_snapshot(self.board, self.day)
            self.assertEqual(caught.exception.code, ErrorCode.CACHE_IO)
