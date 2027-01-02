import os
import tempfile
import unittest
from datetime import date, datetime, timezone
from pathlib import Path
from unittest.mock import patch

from peeper import ErrorCode, PeeperError
from peeper.models import DailySnapshot, RankingData, SubmissionData, UserData
from peeper.storage import BoardKey, FileStorage, InstanceKey, MemoryStorage


class TestStorage(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())) / "store"
        self.board = BoardKey(handler="Hydro", url="https://example.org/d/a/", board_id="../x")
        self.key = InstanceKey(handler="Hydro", instance_id="../x")
        self.day = date(2026, 10, 1)
        self.stamp = datetime(2026, 10, 2, tzinfo=timezone.utc)

    def test_profile_round_trip(self):
        user = UserData(
            name="A",
            uid="001",
            register_at=42,
            avatar="avatar",
            status="status",
            progress="progress",
            mail="mail",
            qq="qq",
            qq_name="nick",
            description="bio",
        )
        source = DailySnapshot(
            day=self.day,
            submissions=[],
            rankings=[RankingData(user=user, accepted="2", rank="1", unrated=False)],
            captured_at=self.stamp,
        )
        for store in (MemoryStorage(), FileStorage(self.root)):
            store.write_snapshot(self.board, source)
            self.assertEqual(store.read_snapshot(self.board, self.day), source)

    def test_invalid_accepted_preserves_previous_snapshot(self):
        ranking = RankingData(user=UserData(name="A", uid="1", register_at=0), accepted="0", rank="1", unrated=False)
        source = DailySnapshot(day=self.day, submissions=[], rankings=[ranking], captured_at=self.stamp)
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

    def test_mutated_numeric_fields_do_not_overwrite_snapshot(self):
        row = SubmissionData(
            user=UserData(name="Alice", uid="1", register_at=0),
            score=100,
            verdict="Accepted",
            problem_id=1,
            problem_name="A",
            at=1.5,
        )
        source = DailySnapshot(day=self.day, submissions=[row], rankings=[], captured_at=self.stamp)
        for store in (MemoryStorage(), FileStorage(self.root)):
            store.write_snapshot(self.board, source)
            for field in ("score", "at", "problem_id", "register_at"):
                bad = store.read_snapshot(self.board, self.day)
                record = bad.submissions[0]
                setattr(record.user if field == "register_at" else record, field, True)
                with self.subTest(store=type(store).__name__, field=field), self.assertRaises(PeeperError) as error:
                    store.write_snapshot(self.board, bad)
                self.assertEqual(error.exception.code, ErrorCode.CACHE_IO)
                self.assertEqual(store.read_snapshot(self.board, self.day), source)

    def test_contract(self):
        for store in (MemoryStorage(), FileStorage(self.root)):
            with self.subTest(store=type(store).__name__):
                self.assertIsNone(store.read_snapshot(self.board, self.day))
                self.assertIsNone(store.read_state(self.key))
                self.assertFalse(self.root.exists())
                source = DailySnapshot(day=self.day, submissions=[], rankings=[], captured_at=self.stamp)
                store.write_snapshot(self.board, source)
                source.rankings.append(
                    RankingData(user=UserData(name="A", uid="1", register_at=0), accepted="2", rank="1", unrated=False)
                )
                copy = store.read_snapshot(self.board, self.day)
                self.assertEqual(copy.rankings, [])
                copy.rankings.extend(source.rankings)
                self.assertEqual(store.read_snapshot(self.board, self.day).rankings, [])
                other = BoardKey(handler="Hydro", url="https://example.org/d/b/", board_id="../x")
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
        source = DailySnapshot(day=self.day, submissions=[], rankings=[], captured_at=self.stamp)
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
        self.assertIs(config.copy(storage=config.storage).storage, config.storage)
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
