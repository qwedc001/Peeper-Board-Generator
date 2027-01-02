"""2.0.0 data/ 导入与 Hydro 的只读、在线路径。"""

import json
import time
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timedelta
from datetime import time as clock
from io import StringIO

from peeper import Peeper, PeeperError
from peeper.cli.migrate import main
from peeper.handlers.hydro import HydroHandler
from peeper.migration.legacy import import_data
from peeper.storage import DailySnapshot, FileStorage
from peeper.utils.lock import resource_key
from tests.offline_hydro import OfflineHydro


class TestLegacyImport(OfflineHydro):
    def setUp(self):
        super().setUp()
        self.source = self.root / "data"
        self.store = FileStorage(self.root / "history")
        self.cfg = self.root / "config.json"
        self.cfg.write_text(json.dumps([self.values]))
        self.client = Peeper(self.config, storage=self.store)
        self.key = self.config.board_key
        self.instance = HydroHandler(self.config).instance_key
        self.old_state = self.source / ".refresh" / (resource_key("Hydro", self.instance.instance_id) + ".json")
        self.day = self.today - timedelta(days=4)
        self.user = {"uid": "2", "name": "Alice", "register_at": 0}
        self.payload = {
            "rankings": [{"user": self.user, "rank": "1", "accepted": "42", "unrated": False}],
            "submissions": [{"user": self.user, "score": 100, "verdict": "Accepted", "problem_id": "1",
                             "problem_name": "A", "at": 0}],
        }

    def write_day(self, day, source=None):
        path = (source or self.source) / f"demo-{day}.json"
        self.payload["submissions"][0]["at"] = int(datetime.combine(day, clock(12)).timestamp())
        path.write_text(json.dumps(self.payload))
        return path

    def migrate(self, *extra, source=None):
        # 使用宿主业务日，测试不依赖 Windows 上可选的 IANA 数据库。
        args = [str(self.store.root), "--from-data", str(source or self.source), "--config", str(self.cfg)]
        with redirect_stdout(StringIO()), redirect_stderr(StringIO()):
            return main([*args, *extra])

    def test_skipped_board_warns_without_failing_the_import(self):
        path = self.write_day(self.day)
        skipped = self.source / "another-2026-01-02.json"
        skipped.write_bytes(path.read_bytes())
        with redirect_stdout(StringIO()) as out, redirect_stderr(StringIO()) as err:
            results = list(import_data(self.source, self.store.root, self.cfg, zone=None, dry_run=True))
        self.assertEqual((out.getvalue(), err.getvalue()), ("", ""))
        self.assertEqual([item.level for item in results], ["warning", "info"])
        with redirect_stdout(StringIO()) as out, redirect_stderr(StringIO()) as err:
            code = main([str(self.store.root), "--from-data", str(self.source), "--config", str(self.cfg), "--dry-run"])
        self.assertEqual(code, 0)
        self.assertIn(str(skipped), err.getvalue())
        self.assertIn(str(path), out.getvalue())
        self.assertFalse(self.store.root.exists())

    def test_read_only_import_and_repeat(self):
        path = self.write_day(self.day)
        original = path.read_bytes()
        (self.source / "tips.json").write_text("unrelated")
        self.assertEqual(self.migrate("--dry-run"), 0)
        self.assertFalse(self.store.root.exists())
        self.assertEqual(self.migrate(), 0)
        dest = self.store.snapshot_path(self.key, self.day)
        saved = dest.stat().st_mtime_ns
        self.assertEqual(self.migrate(), 0)
        self.assertEqual(dest.stat().st_mtime_ns, saved)
        self.assertEqual(path.read_bytes(), original)
        daily = self.client.get_daily(self.day, cache_only=True)
        self.assertTrue(daily.incomplete and daily.estimated)
        self.assertIsNone(daily.snapshot_at)
        self.assertIsNone(daily.fallback_at)
        self.assertEqual(daily.rankings[0].accepted, "42")
        self.assertEqual(daily.submissions[0].problem_name, "A")
        self.assertTrue(self.client.generate_full(target=self.day).data.startswith(b"\x89PNG"))
        self.assertFalse(self.paths)

    def test_original_ranking_is_fetched_but_completed_scripts_are_not_reposted(self):
        self.write_day(self.today)
        self.write_day(self.yesterday)
        self.old_state.parent.mkdir()
        state = {name: {"status": "completed", "completed_at": time.time()} for name in ("problemStat", "rp")}
        self.old_state.write_text(json.dumps(state))
        self.assertEqual(self.migrate(), 0)
        self.assertEqual(self.store.read_state(self.instance), state)
        self.assertEqual(self.client.get_daily(self.today, cache_only=True).rankings[0].accepted, "42")
        actual = self.client.get_daily(self.today)
        self.assertIn("/ranking", self.paths)
        self.assertFalse(self.scripts)
        self.assertEqual(actual.rankings[0].accepted, "11")
        self.assertFalse(actual.estimated)
        archived = self.client.get_daily(self.yesterday, cache_only=True)
        self.assertEqual(archived.rankings[0].accepted, "11")
        self.assertIsNotNone(archived.fallback_at)
        self.assertEqual(self.migrate(), 1)
        self.assertEqual(self.client.get_daily(self.today, cache_only=True), actual)

    def test_flat_ranking_and_older_submissions_without_problem_id(self):
        self.payload["rankings"] = [
            {"user_name": "Alice", "uid": 2, "rank": "1", "accepted": "42", "unrated": False},
        ]
        del self.payload["submissions"][0]["problem_id"]
        self.write_day(self.day)
        self.assertEqual(self.migrate(), 0)
        daily = self.client.get_daily(self.day, cache_only=True)
        self.assertEqual(daily.rankings[0].uid, "2")
        self.assertEqual(daily.submissions[0].problem_key, ("title", "A"))

    def test_custom_directory_and_old_site_timestamps(self):
        folder = self.source / ".boards" / "old-key"
        folder.mkdir(parents=True)
        self.write_day(self.day, folder)
        state = {"https://other.invalid/": {"rp": 100}, "https://hydro.invalid/d/demo/": {"rp": 2}}
        (self.source / "reload_cache.json").write_text(json.dumps(state))
        self.assertEqual(self.migrate(source=folder), 0)
        self.assertEqual(self.store.read_state(self.instance)["rp"]["completed_at"], 2)
        self.assertTrue(self.store.read_snapshot(self.key, self.day))

    def test_running_task_cannot_be_resubmitted_or_sent_to_an_unverified_domain(self):
        self.write_day(self.day)
        self.old_state.parent.mkdir()
        self.old_state.write_text(json.dumps({"rp": {"status": "running", "record_id": "abc"}}))
        self.assertEqual(self.migrate(), 0)
        with self.assertRaises(PeeperError):
            self.client.get_daily(self.today)
        self.assertFalse(self.scripts)
        self.assertNotIn("/record/abc", self.paths)

    def test_conflicting_refresh_state_is_preserved(self):
        self.write_day(self.day)
        self.old_state.parent.mkdir()
        self.old_state.write_text(json.dumps({"rp": {"status": "completed", "completed_at": 1}}))
        state = {"rp": {"status": "unknown"}}
        self.store.write_state(self.instance, state)
        self.assertEqual(self.migrate(), 1)
        self.assertEqual(self.store.read_state(self.instance), state)
        self.assertIsNone(self.store.read_snapshot(self.key, self.day))

    def test_invalid_rows_do_not_block_other_dates(self):
        self.write_day(self.day)
        self.payload["rankings"][0]["user"]["uid"] = "+2"
        bad = self.day - timedelta(days=1)
        self.write_day(bad)
        self.assertEqual(self.migrate(), 1)
        self.assertIsNone(self.store.read_snapshot(self.key, bad))
        self.assertTrue(self.store.read_snapshot(self.key, self.day))
        self.assertFalse(self.paths)

    def test_wrong_day_and_unmatched_files(self):
        path = self.write_day(self.day)
        path.rename(self.source / f"demo-{self.today}.json")
        self.assertEqual(self.migrate(), 1)
        self.assertFalse(self.store.root.exists())
        self.cfg.write_text("[]")
        self.assertEqual(self.migrate(), 1)

    def test_unobserved_rankings_cannot_be_marked_complete_or_reused(self):
        with self.assertRaises(ValueError):
            DailySnapshot(day=self.day, submissions=[], rankings=[], captured_at=None)
        self.write_day(self.day)
        self.assertEqual(self.migrate(), 0)
        value = self.store.read_snapshot(self.key, self.day).to_json()
        with self.assertRaises(ValueError):
            DailySnapshot.from_json(value | {"refresh_batch": "live"})
