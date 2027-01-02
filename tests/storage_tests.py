import os
import tempfile
import unittest
from datetime import date, datetime, timezone
from pathlib import Path
from unittest.mock import patch

from peeper import ErrorCode, PeeperError
from peeper.models import DailySnapshot, RankingData, UserData
from peeper.storage import BoardKey, FileStorage, InstanceKey, MemoryStorage


class TestStorage(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())) / "store"
        self.board = BoardKey("Hydro", "https://example.org/d/a/", "../x")
        self.key = InstanceKey("Hydro", "../x")
        self.day = date(2026, 10, 1)
        self.stamp = datetime(2026, 10, 2, tzinfo=timezone.utc)

    def test_profile_round_trip(self):
        user = UserData("A", "001", 42, "avatar", "status", "progress", "mail", "qq", "nick", "bio")
        source = DailySnapshot(self.day, [], [RankingData(user, "2", "1", False)], self.stamp)
        for store in (MemoryStorage(), FileStorage(self.root)):
            store.write_snapshot(self.board, source)
            self.assertEqual(store.read_snapshot(self.board, self.day), source)

    def test_invalid_accepted_preserves_previous_snapshot(self):
        ranking = RankingData(UserData("A", "1", 0), "0", "1", False)
        source = DailySnapshot(self.day, [], [ranking], self.stamp)
        for store in (MemoryStorage(), FileStorage(self.root)):
            store.write_snapshot(self.board, source)
            bad = store.read_snapshot(self.board, self.day)
            for count in ("-1", "１", "", 1):
                with self.subTest(store=type(store).__name__, count=count):
                    bad.rankings[0].accepted = count
                    with self.assertRaises(PeeperError) as caught:
                        store.write_snapshot(self.board, bad)
                    self.assertEqual(caught.exception.code, ErrorCode.CACHE_IO)
                    self.assertEqual(store.read_snapshot(self.board, self.day), source)

    def test_contract(self):
        for store in (MemoryStorage(), FileStorage(self.root)):
            with self.subTest(store=type(store).__name__):
                self.assertIsNone(store.read_snapshot(self.board, self.day))
                self.assertIsNone(store.read_state(self.key))
                self.assertFalse(self.root.exists())
                source = DailySnapshot(self.day, [], [], self.stamp)
                store.write_snapshot(self.board, source)
                source.rankings.append(RankingData(UserData("A", "1", 0), "2", "1", False))
                copy = store.read_snapshot(self.board, self.day)
                self.assertEqual(copy.rankings, [])
                copy.rankings.extend(source.rankings)
                self.assertEqual(store.read_snapshot(self.board, self.day).rankings, [])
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
        source = DailySnapshot(self.day, [], [], self.stamp)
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

    def test_config_identity_and_lifetime(self):
        from peeper.config import Config, Configs

        item = {"handler": "Hydro", "id": "demo", "url": "https://OJ.test:443/d/A"}
        config = Config(item)
        self.assertIs(config.copy().storage, config.storage)
        self.assertIsNot(config.storage, Config(item).storage)
        self.assertEqual(config.board_key.url, "https://oj.test/d/A/")
        self.assertNotEqual(config.board_key, Config(dict(item, namespace="bot")).board_key)
        import json
        for name in ("one", "two"):
            path = self.root.parent / name
            path.write_text(json.dumps([item, dict(item, id="second")]))
            a, b = Configs(path).get_configs()
            self.assertEqual(a.board_key, config.board_key)
            self.assertIs(a.storage, b.storage)
