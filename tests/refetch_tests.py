from contextlib import chdir, redirect_stderr
from datetime import date, timedelta
from io import StringIO
import json
from unittest.mock import patch

from peeper import ErrorCode, PeeperError, get_daily
from peeper.cli import main
from peeper.storage import FileStorage, MemoryStorage
from tests.offline_hydro import OfflineHydro, configured


class TestRefetchRanking(OfflineHydro):
    def test_reread_without_resubmitting_or_replacing_yesterdays_observation(self):
        today = date.today()
        yesterday = today - timedelta(days=1)
        original = self.respond

        def updated(session, request):
            page = original(session, request)
            if isinstance(page, str) and "/ranking?" in request.url:
                return page.replace(">11<", ">14<")
            return page

        for store in (MemoryStorage(), FileStorage(self.root / "history")):
            self.scripts.clear()
            cfg = self.config.copy(storage=store)
            self.assertEqual(get_daily(cfg, today).rankings[0].accepted, "11")
            before = store.read_snapshot(cfg.board_key, yesterday)
            with patch.object(self, "respond", updated):
                self.paths.clear()
                self.assertEqual(get_daily(cfg, today).rankings[0].accepted, "11")
                self.assertNotIn("/ranking", self.paths)
                cfg = configured(cfg, refetch_ranking=True)
                self.assertEqual(get_daily(cfg, today, cache_only=True).rankings[0].accepted, "11")
                self.assertNotIn("/ranking", self.paths)
                self.assertEqual(get_daily(cfg, today).rankings[0].accepted, "14")
                self.assertIn("/ranking", self.paths)
            self.assertEqual(self.scripts, ["problemStat", "rp"])
            self.assertEqual(store.read_snapshot(cfg.board_key, yesterday), before)
            cfg = configured(cfg, refetch_ranking=False)
            self.assertEqual(get_daily(cfg, today).rankings[0].accepted, "14")

    def test_cli_rejects_unrelated_modes_and_refetches_only_on_request(self):
        with chdir(self.root), redirect_stderr(StringIO()):
            (self.root / "config.json").write_text(json.dumps([self.values]))
            for args in (["--full", "2026-09-01"], ["--now", "--verdict", "WA"], ["--version"]):
                self.assertEqual(main([*args, "--refetch-ranking"]), 2)
            self.assertEqual(self.paths, [])
            args = ["--rank", "--filestore", "history"]
            self.assertEqual(main(args), 0)
            self.paths.clear()
            self.assertEqual(main([*args, "--refetch-ranking"]), 0)
            self.assertIn("/ranking", self.paths)
            self.assertEqual(self.scripts, ["problemStat", "rp"])

    def test_refetch_flag_must_be_boolean(self):
        with self.assertRaises(PeeperError) as error:
            self.config = configured(self.config, refetch_ranking="false")
            get_daily(self.config, date.today())
        self.assertEqual(error.exception.code, ErrorCode.INVALID_ARGUMENT)
        self.assertEqual(self.paths, [])
