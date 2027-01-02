"""损坏的历史记录不能作为空榜复用，也不能在下一次在线查询中被覆盖。"""

import json
from datetime import date, timedelta

from peeper import ErrorCode, PeeperError, get_daily
from peeper.storage import FileStorage
from tests.offline_hydro import OfflineHydro, configured


class TestCorruptSnapshot(OfflineHydro):
    def setUp(self):
        super().setUp()
        self.store = FileStorage(self.root / "store")
        self.config = self.config.copy(storage=self.store)
        self.day = date.today()
        get_daily(self.config, self.day)
        self.paths.clear()

    def test_bad_containers_stop_before_refresh_and_preserve_both_files(self):
        paths = [self.store.snapshot_path(self.config.board_key, self.day - timedelta(days=d)) for d in (0, 1)]
        for path in paths:
            original = path.read_bytes()
            for name in ("submissions", "rankings"):
                payload = json.loads(original)
                payload["value"][name] = {}
                path.write_text(json.dumps(payload))
                before = [item.read_bytes() for item in paths]
                for only in (True, False):
                    with self.subTest(path=path, name=name, only=only), self.assertRaises(PeeperError) as error:
                        get_daily(self.config, date.fromisoformat(path.stem), cache_only=only)
                    self.assertEqual(error.exception.code, ErrorCode.CACHE_IO)
                    self.assertEqual([item.read_bytes() for item in paths], before)
                    self.assertEqual(self.paths, [])
            path.write_bytes(original)

    def test_v2_extensions_are_ignored_only_on_read(self):
        path = self.store.snapshot_path(self.config.board_key, self.day)
        expected = self.store.read_snapshot(self.config.board_key, self.day)
        record = json.loads(path.read_bytes())
        for key in ("rankings", "submissions"):
            row = record["value"][key][0]
            row["legacyExtra"] = 42
            row["user"]["legacyExtra"] = True
        path.write_text(json.dumps(record))
        self.assertEqual(self.store.read_snapshot(self.config.board_key, self.day), expected)
        self.assertEqual(json.loads(path.read_bytes()), record)
        del record["value"]["rankings"][0]["user"]["register_at"]
        path.write_text(json.dumps(record))
        with self.assertRaises(PeeperError) as caught:
            self.store.read_snapshot(self.config.board_key, self.day)
        self.assertEqual(caught.exception.code, ErrorCode.CACHE_IO)

    def test_invalid_rows_coverage_and_version(self):
        path = self.store.snapshot_path(self.config.board_key, self.day)
        original = path.read_bytes()
        for keys, bad in (
            (("version",), True),
            (("value", "rankings", 0, "accepted"), "—"),
            (("value", "rankings", 0, "unrated"), 0),
            (("value", "rankings", 0, "user", "uid"), None),
            (("value", "submissions", 0, "score"), True),
            (("value", "submissions", 0, "at"), float("nan")),
            (("value", "submissions", 0, "problem_id"), []),
            (("value", "coverage"), "unknown"),
        ):
            payload = json.loads(original)
            obj = payload
            for key in keys[:-1]:
                obj = obj[key]
            obj[keys[-1]] = bad
            path.write_text(json.dumps(payload))
            with self.subTest(keys=keys), self.assertRaises(PeeperError) as error:
                self.store.read_snapshot(self.config.board_key, self.day)
            self.assertEqual(error.exception.code, ErrorCode.CACHE_IO)

    def test_hydro_checks_platform_fields_before_starting_a_new_batch(self):
        path = self.store.snapshot_path(self.config.board_key, self.day)
        original = path.read_bytes()
        self.config = configured(self.config, instance_id="unrefreshed")
        for table, field, value in (("rankings", "uid", "oops"), ("rankings", "rank", "-2"),
                                    ("submissions", "uid", "bad"), ("submissions", "at", 0)):
            payload = json.loads(original)
            row = payload["value"][table][0]
            target = row["user"] if field == "uid" else row
            target[field] = value
            bad = json.dumps(payload).encode()
            path.write_bytes(bad)
            for only in (True, False):
                with self.subTest(field=field, table=table, only=only), self.assertRaises(PeeperError) as caught:
                    get_daily(self.config, self.day, cache_only=only)
                self.assertEqual(caught.exception.code, ErrorCode.CACHE_IO)
                self.assertEqual(path.read_bytes(), bad)
                self.assertEqual(self.paths, [])

    def test_old_snapshot_stops_before_network_without_overwriting(self):
        path = self.store.snapshot_path(self.config.board_key, self.day)
        old = b'{"version": 1, "value": {"data": {}}}'
        path.write_bytes(old)
        with self.assertRaises(PeeperError) as caught:
            get_daily(self.config, self.day)
        self.assertEqual(caught.exception.code, ErrorCode.CACHE_IO)
        self.assertEqual(path.read_bytes(), old)
        self.assertFalse(self.paths)

    def test_invalid_write_preserves_good_snapshot(self):
        key = self.config.board_key
        before = self.store.read_snapshot(key, self.day)
        bad = self.store.read_snapshot(key, self.day)
        bad.rankings[0].accepted = "-1"
        with self.assertRaises(PeeperError) as error:
            self.store.write_snapshot(key, bad)
        self.assertEqual(error.exception.code, ErrorCode.CACHE_IO)
        self.assertEqual(self.store.read_snapshot(key, self.day), before)
