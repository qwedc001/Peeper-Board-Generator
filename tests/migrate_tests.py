"""FileStorage v1 → v2 的离线迁移和失败恢复。"""

import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import date, datetime, timedelta
from io import StringIO
from pathlib import Path
from unittest.mock import patch
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from peeper import Peeper
from peeper.cli.migrate import main
from peeper.migration.upgrade import upgrade_boards, upgrade_v1
from peeper.models.base.daily import local_day_bounds
from peeper.storage import BoardKey, FileStorage, InstanceKey


class TestMigration(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.store = FileStorage(self.root)
        self.key = BoardKey(handler="Hydro", url="https://example.invalid/", board_id="example")
        self.day = date(2024, 3, 10)
        start, end = local_day_bounds(self.day)
        self.path = self.store.snapshot_path(self.key, self.day)
        self.path.parent.mkdir(parents=True)
        self.backup = self.path.with_suffix(".v1.bak")
        user = dict(name="Alice", uid="002", register_at=0)
        self.value = dict(
            day=self.day.isoformat(), day_start=start.isoformat(), day_end=end.isoformat(),
            captured_at=(end + timedelta(minutes=5)).isoformat(), refresh_batch="batch1",
            ranking_started_at=end.isoformat(), ranking_cutoff=None, submissions_through=end.isoformat(),
            data=dict(
                submissions=[dict(user=user, problem_id="A", problem_name="题", verdict="Accepted",
                                  at=start.timestamp(), score=100)],
                rankings=[dict(user=user, accepted="123", rank="1", unrated=False)],
                estimated=False, incomplete=False, stale=False, snapshot_at=None, fallback_at=None,
            ),
        )
        self.original = json.dumps(dict(version=1, value=self.value)).encode()
        self.path.write_bytes(self.original)

    def run_cli(self, *args):
        with redirect_stderr(StringIO()), redirect_stdout(StringIO()):
            return main([str(self.root), *args])

    def test_core_reports_each_file_without_terminal_output(self):
        bad = self.path.with_name("2000-01-01.json")
        bad.write_text("{}")
        with redirect_stdout(StringIO()) as out, redirect_stderr(StringIO()) as err:
            results = list(upgrade_boards(self.root, zone=None, dry_run=True))
        self.assertEqual((out.getvalue(), err.getvalue()), ("", ""))
        self.assertEqual([item.level for item in results], ["error", "info"])
        with redirect_stdout(StringIO()) as out, redirect_stderr(StringIO()) as err:
            self.assertEqual(main([str(self.store.root), "--dry-run"]), 1)
        self.assertIn(str(bad), err.getvalue())
        self.assertIn(str(self.path), out.getvalue())
        self.assertEqual(self.path.read_bytes(), self.original)

    def test_missing_boards_is_an_argument_error(self):
        with redirect_stderr(StringIO()), self.assertRaises(SystemExit) as error:
            main([str(self.root / "missing")])
        self.assertEqual(error.exception.code, 2)

    def test_dry_run_backup_idempotence_and_instance_isolation(self):
        instance = InstanceKey(handler="Hydro", instance_id="instance")
        self.store.write_state(instance, {"batch": "existing"})
        state = self.store.state_path(instance)
        old_state = state.read_bytes()
        self.assertEqual(self.run_cli("--dry-run"), 0)
        self.assertFalse((self.root / ".locks").exists())
        self.assertFalse(self.backup.exists())
        self.assertEqual(self.path.read_bytes(), self.original)
        self.assertEqual(self.run_cli(), 0)
        saved = self.store.read_snapshot(self.key, self.day)
        self.assertEqual(saved.coverage, "complete")
        self.assertEqual(saved.refresh_batch, "batch1")
        client = Peeper({"handler": self.key.handler, "url": self.key.url, "id": self.key.board_id},
                        storage=self.store)
        daily = client.get_daily(self.day, cache_only=True)
        self.assertEqual(daily.fallback_at, saved.captured_at)
        self.assertEqual(daily.rankings[0].accepted, "123")
        self.assertEqual(saved.rankings[0].uid, "002")
        self.assertEqual(saved.submissions[0].problem_name, "题")
        current = self.path.read_bytes()
        self.assertNotIn("data", json.loads(current)["value"])
        self.assertEqual(self.run_cli(), 0)
        self.assertEqual(self.path.read_bytes(), current)
        self.assertEqual(self.backup.read_bytes(), self.original)
        self.assertEqual(state.read_bytes(), old_state)

    def test_coverage(self):
        for through, incomplete, expected in (
            (None, False, "partial"), ("day_start", False, "current"),
            ("day_end", True, "partial"), ("day_end", False, "complete"),
        ):
            self.value["submissions_through"] = self.value.get(through)
            self.value["data"]["incomplete"] = incomplete
            self.assertEqual(upgrade_v1(self.value)["coverage"], expected)

    def test_early_files_need_original_timezone(self):
        del self.value["day_start"], self.value["day_end"]
        self.path.write_text(json.dumps({"version": 1, "value": self.value}))
        self.assertEqual(self.run_cli(), 1)
        self.assertFalse(self.backup.exists())
        try:
            zone = ZoneInfo("America/New_York")
        except ZoneInfoNotFoundError:
            return  # 系统没有 IANA 时区库时仍需拒绝猜测日界。
        end = datetime(2024, 3, 11, tzinfo=zone)
        self.value["data"]["submissions"][0]["at"] = end.timestamp() - 1
        self.value.update(captured_at=end.isoformat(), ranking_started_at=end.isoformat(),
                          submissions_through=end.isoformat())
        original = json.dumps({"version": 1, "value": self.value}).encode()
        self.path.write_bytes(original)
        for args in (("--dry-run",), ()):
            self.assertEqual(self.run_cli("--timezone", "UTC", *args), 1)
            self.assertEqual(self.path.read_bytes(), original)
            self.assertFalse(self.backup.exists())
        self.assertEqual(self.run_cli("--timezone", "America/New_York"), 0)
        saved = self.store.read_snapshot(self.key, self.day)
        self.assertEqual(saved.day_end - saved.day_start, timedelta(hours=23))

    def test_explicit_day_bounds_exclude_end_and_earlier_submissions(self):
        start, end = local_day_bounds(self.day)
        for at in (start.timestamp() - 1, end.timestamp()):
            self.value["data"]["submissions"][0]["at"] = at
            self.check_rejected(1, self.value)

    def test_failed_replace_can_be_retried(self):
        with patch("peeper.utils.storage.os.replace", side_effect=OSError):
            self.assertEqual(self.run_cli(), 1)
        self.assertEqual(self.path.read_bytes(), self.original)
        self.assertEqual(self.backup.read_bytes(), self.original)
        self.assertEqual(self.run_cli(), 0)

    def test_conflicting_backup_and_busy_board_are_not_overwritten(self):
        with self.store.lock(self.key, timeout=0):
            self.assertEqual(self.run_cli(), 1)
        self.assertFalse(self.backup.exists())
        self.backup.write_bytes(b"other")
        for args in (("--dry-run",), ()):
            self.assertEqual(self.run_cli(*args), 1)
        self.assertEqual(self.path.read_bytes(), self.original)
        self.assertEqual(self.backup.read_bytes(), b"other")

    def test_unreadable_directory_does_not_block_other_boards(self):
        blocked = self.root / "boards" / "000-blocked"
        blocked.mkdir()
        iterdir = Path.iterdir

        def read_dir(path):
            if path == blocked:
                raise PermissionError("denied")
            return iterdir(path)

        with patch.object(Path, "iterdir", read_dir):
            self.assertEqual(self.run_cli("--dry-run"), 1)
            self.assertEqual(self.run_cli(), 1)
        self.assertEqual(self.backup.read_bytes(), self.original)

    def test_bad_file_does_not_block_other_dates(self):
        bad = self.path.with_name("2024-03-09.json")
        for raw in (b"{", b"[" * 10000 + b"]" * 10000):
            with self.subTest(size=len(raw)):
                bad.write_bytes(raw)
                self.path.write_bytes(self.original)
                self.assertEqual(self.run_cli(), 1)
                self.assertEqual(bad.read_bytes(), raw)
                self.assertEqual(self.store.read_snapshot(self.key, self.day).coverage, "complete")

    def test_invalid_or_derived_snapshots_stay_untouched(self):
        for version, changes in ((True, {}), (3, {}), (1, {"day": "2024-03-11"}),
                                 (1, {"day_start": None}), (1, {"captured_at": "bad"})):
            self.check_rejected(version, self.value | changes)
        for changes in ({"estimated": True}, {"stale": True}, {"incomplete": 1}, {"rankings": [{}]}):
            self.check_rejected(1, self.value | {"data": self.value["data"] | changes})

    def check_rejected(self, version, value):
        raw = json.dumps(dict(version=version, value=value)).encode()
        self.path.write_bytes(raw)
        self.assertEqual(self.run_cli(), 1)
        self.assertEqual(self.path.read_bytes(), raw)
        self.assertFalse(self.backup.exists())
