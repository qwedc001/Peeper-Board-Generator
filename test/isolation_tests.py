"""Exercise CLI writers in separate interpreters and cache readers in one work tree."""

import json
import os
import shutil
import subprocess
import sys
from datetime import date, datetime
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from peeper import ErrorCode, PeeperError, get_daily
from peeper.config import Configs
from peeper.utils.cache import get_daily_json_path
from test.offline_hydro import ROOT, OfflineHydro


class Isolation(OfflineHydro):
    def setUp(self):
        super().setUp()
        shutil.copy(ROOT / "main.py", self.root)
        shutil.copytree(ROOT / "peeper", self.root / "peeper", ignore=shutil.ignore_patterns("__pycache__", "fonts"))
        fonts = Path("peeper/fonts/na1co-sans/ttf")
        shutil.copytree(ROOT / fonts, self.root / fonts)
        self.enterContext(patch("peeper.config.__file__", str(self.root / "peeper/config.py")))
        self.default = self.root / "config.json"
        self.default.write_text(json.dumps([self.config.get_config()]))
        self.day = date(2024, 1, 1)
        self.args = ["--full", self.day.isoformat()]
        self.cache = self.root / "data/demo-2024-01-01.json"
        self.cache.write_text('{"submissions":[],"rankings":[]}')
        stamp = datetime(2024, 1, 2).timestamp()
        os.utime(self.cache, (stamp, stamp))

    def cli(self, *args):
        return subprocess.run(
            [sys.executable, "main.py", *args],
            cwd=self.root,
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )

    def test_custom_configs_never_fall_back_to_other_boards(self):
        configs = []
        for folder in ("group1", "group2"):
            source = self.root / folder / "boards.json"
            source.parent.mkdir()
            shutil.copy(self.default, source)
            config = Configs(source).get_configs()[0]
            configs.append(config)
            with self.assertRaises(PeeperError) as error:
                get_daily(config, self.day, cache_only=True)
            self.assertEqual(error.exception.code, ErrorCode.CACHE_MISS)
            self.paths.clear()
            self.records[0]["score"] = len(configs)
            get_daily(config, date.today())
            self.assertIn("/ranking", self.paths)
        paths = [Path(get_daily_json_path(cfg, False)) for cfg in configs]
        self.assertNotEqual(*paths)
        self.assertTrue(all(p.exists() for p in paths))
        self.assertCountEqual(self.scripts, ["problemStat", "rp"])
        self.assertFalse((self.root / f"data/demo-{date.today()}.json").exists())
        self.paths.clear()
        for score, cfg in enumerate(configs, 1):
            self.assertEqual(get_daily(cfg, date.today(), cache_only=True).submissions[0].score, score)
        reopened = Configs(source).get_configs()[0]
        self.assertEqual(len(get_daily(reopened, date.today(), cache_only=True).submissions), 3)
        self.assertEqual(self.paths, [])

    def test_custom_config_changed_domain_cannot_reuse_snapshot(self):
        source = self.root / "boards.json"
        shutil.copy(self.default, source)
        get_daily(Configs(source).get_configs()[0], date.today())
        source.write_text(json.dumps([dict(self.config.get_config(), url="https://hydro.invalid/d/b/")]))
        with self.assertRaises(PeeperError) as error:
            get_daily(Configs(source).get_configs()[0], date.today(), cache_only=True)
        self.assertEqual(error.exception.code, ErrorCode.CACHE_MISS)

    def test_failed_retry_cannot_leave_old_managed_image(self):
        self.assertEqual(self.cli(*self.args).returncode, 0)
        image = self.root / "data/demo-output.png"
        self.assertTrue(image.exists())
        self.cache.unlink()
        self.assertEqual(self.cli(*self.args).returncode, 1)
        self.assertFalse(image.exists())
        self.assertNotEqual((self.root / "last_traceback.log").read_text(), "ok")

    def test_request_directories_are_exclusive(self):
        folder = self.root / "job"
        first = self.cli(*self.args, "--request-dir", str(folder))
        self.assertEqual(first.returncode, 0, first.stderr)
        image = folder / "demo-output.png"
        original = image.read_bytes()
        with Image.open(image) as png:
            self.assertGreater(png.width, 0)
        self.assertNotEqual(self.cli(*self.args, "--request-dir", str(folder)).returncode, 0)
        self.assertEqual(image.read_bytes(), original)
        self.assertEqual((folder / "last_traceback.log").read_text(), "ok")
        self.assertFalse((self.root / "last_traceback.log").exists())

    def test_custom_history_and_output_use_same_namespace(self):
        source = self.root / "alternate.json"
        shutil.copy(self.default, source)
        cfg = Configs(source).get_configs()[0]
        cfg.board_dir.mkdir(parents=True)
        shutil.copy2(self.cache, cfg.board_dir / self.cache.name)
        self.cache.unlink()
        result = self.cli(*self.args, "--config", str(source))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue((cfg.board_dir / "demo-output.png").exists())
        self.assertFalse((self.root / "data/demo-output.png").exists())

    def test_failed_isolated_request_leaves_no_image_or_shared_status(self):
        self.cache.unlink()
        result = self.cli(*self.args, "--request-dir", "failed")
        self.assertEqual(result.returncode, 1)
        self.assertEqual(list((self.root / "failed").glob("*.png")), [])
        self.assertIn(self.cache.name, (self.root / "failed/last_traceback.log").read_text())
        self.assertFalse((self.root / "last_traceback.log").exists())

    def test_failed_explicit_output_preserves_caller_file_and_cleans_tmp(self):
        self.cache.unlink()
        target = self.root / "caller.png"
        target.write_bytes(b"previous")
        result = self.cli(*self.args, "--output", str(target), "--id", "demo")
        self.assertEqual(result.returncode, 1)
        self.assertEqual(target.read_bytes(), b"previous")
        self.assertEqual(list(self.root.glob("*.png")), [target])

    def test_invalid_board_id_cannot_escape_request_dir(self):
        self.default.write_text(json.dumps([dict(self.config.get_config(), id="../demo")]))
        outside = self.root / "demo-output.png"
        outside.write_bytes(b"keep")
        result = self.cli(*self.args, "--request-dir", "job")
        self.assertEqual(result.returncode, 1)
        self.assertEqual(outside.read_bytes(), b"keep")

    def test_concurrent_cli_cannot_replace_active_result(self):
        # Pause a real CLI process inside generate_full without relying on scheduling delays.
        code = """
import peeper, runpy, sys
original = peeper.generate_full
def paused(*args, **kwargs):
    print("ready", flush=True)
    sys.stdin.readline()
    return original(*args, **kwargs)
peeper.generate_full = paused
runpy.run_path("main.py", run_name="__main__")
"""
        with subprocess.Popen(
            [sys.executable, "-c", code, *self.args],
            cwd=self.root,
            text=True,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        ) as first:
            try:
                self.assertEqual(first.stdout.readline().strip(), "ready")
                conflict = self.cli(*self.args)
                self.assertNotEqual(conflict.returncode, 0)
                self.assertFalse((self.root / "data/demo-output.png").exists())
                independent = self.cli(*self.args, "--request-dir", "other")
                self.assertEqual(independent.returncode, 0, independent.stderr)
                self.assertTrue((self.root / "other/demo-output.png").exists())
            finally:
                _, errors = first.communicate("\n", timeout=15)
            self.assertEqual(first.returncode, 0, errors)
        self.assertEqual((self.root / "last_traceback.log").read_text(), "ok")
        self.assertTrue((self.root / "data/demo-output.png").exists())
