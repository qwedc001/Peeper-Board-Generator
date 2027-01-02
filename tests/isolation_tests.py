"""Exercise CLI writers in separate interpreters and cache readers in one work tree."""

import json
import shutil
import subprocess
import sys
from datetime import date, datetime
from hashlib import sha256

from PIL import Image

from peeper import ErrorCode, PeeperError, get_daily
from peeper.config import Configs
from peeper.models import DailyJson, DailySnapshot
from peeper.storage import FileStorage
from tests.offline_hydro import OfflineHydro


class Isolation(OfflineHydro):
    def setUp(self):
        super().setUp()
        self.default = self.root / "config.json"
        self.default.write_text(json.dumps([self.config.get_config()]))
        self.day = date(2024, 1, 1)
        self.args = ["--full", self.day.isoformat(), "--filestore", "history"]
        self.store = FileStorage(self.root / "history")
        captured_at = datetime(2024, 1, 2).astimezone()
        self.store.write_snapshot(self.config.board_key, DailySnapshot(self.day, DailyJson([], []), captured_at))
        self.cache = self.store.snapshot_path(self.config.board_key, self.day)

    def cli(self, *args):
        return subprocess.run(
            [sys.executable, "-m", "peeper", *args],
            cwd=self.root,
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )

    def test_moving_config_preserves_history_in_the_same_store(self):
        for folder in ("group1", "group2"):
            source = self.root / folder / "boards.json"
            source.parent.mkdir()
            shutil.copy(self.default, source)
            config = Configs(source, storage=FileStorage(self.root / "history")).get_configs()[0]
            self.assertEqual(get_daily(config, self.day, cache_only=True).submissions, [])
            result = self.cli(*self.args, "--config", str(source))
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue((self.root / "demo-output.png").exists())
            self.assertEqual(list(source.parent.iterdir()), [source])
        self.assertFalse(list(self.store.root.rglob("*.png")))
        self.assertEqual(self.paths, [])

    def test_custom_config_changed_domain_cannot_reuse_snapshot(self):
        for change in ({"url": "https://hydro.invalid/d/b/"}, {"namespace": "other"}):
            with self.subTest(change=change):
                source = self.root / "boards.json"
                source.write_text(json.dumps([dict(self.config.get_config(), **change)]))
                cfg = Configs(source, storage=self.store).get_configs()[0]
                with self.assertRaises(PeeperError) as error:
                    get_daily(cfg, self.day, cache_only=True)
                self.assertEqual(error.exception.code, ErrorCode.CACHE_MISS)
                self.assertEqual(self.cli(*self.args, "--config", str(source)).returncode, 1)
                self.assertFalse((self.root / "demo-output.png").exists())

    def test_history_requires_an_explicit_store(self):
        before = set(self.root.rglob("*"))
        result = self.cli("--full", self.day.isoformat())
        self.assertEqual(result.returncode, 1)
        self.assertEqual(before, set(self.root.rglob("*")))

    def test_failed_retry_preserves_old_managed_image(self):
        self.assertEqual(self.cli(*self.args).returncode, 0)
        image = self.root / "demo-output.png"
        original = image.read_bytes()
        self.cache.unlink()
        self.assertEqual(self.cli(*self.args).returncode, 1)
        self.assertEqual(image.read_bytes(), original)
        self.assertFalse((self.root / "last_traceback.log").exists())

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

    def test_failed_isolated_request_leaves_no_image_or_shared_status(self):
        self.cache.unlink()
        result = self.cli(*self.args, "--request-dir", "failed")
        self.assertEqual(result.returncode, 1)
        self.assertEqual(list((self.root / "failed").glob("*.png")), [])
        self.assertIn("[demo]", (self.root / "failed/last_traceback.log").read_text())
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

    def test_concurrent_cli_publishes_the_last_successful_image(self):
        # Pause one CLI just before generation. The other writer can finish independently.
        code = """
import hashlib, peeper, runpy, sys
original = peeper.generate_full
def paused(*args, **kwargs):
    print("ready", flush=True)
    sys.stdin.readline()
    image = original(*args, **kwargs)
    print(hashlib.sha256(image.data).hexdigest(), flush=True)
    return image
peeper.generate_full = paused
runpy.run_module("peeper", run_name="__main__")
"""
        image = self.root / "demo-output.png"
        with subprocess.Popen(
            [sys.executable, "-c", code, *self.args, "--theme", "garden"],
            cwd=self.root,
            text=True,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        ) as first:
            try:
                self.assertEqual(first.stdout.readline().strip(), "ready")
                second = self.cli(*self.args, "--theme", "misc")
                self.assertEqual(second.returncode, 0, second.stderr)
                with Image.open(image) as png:
                    png.verify()
                interim = image.read_bytes()
                independent = self.cli(*self.args, "--request-dir", "other")
                self.assertEqual(independent.returncode, 0, independent.stderr)
                self.assertTrue((self.root / "other/demo-output.png").exists())
            finally:
                digest, errors = first.communicate("\n", timeout=15)
            self.assertEqual(first.returncode, 0, errors)
        self.assertNotEqual(image.read_bytes(), interim)
        self.assertEqual(sha256(image.read_bytes()).hexdigest(), digest.strip())
        self.assertFalse((self.root / "last_traceback.log").exists())
        self.assertEqual(list(self.root.glob("*.png")), [image])
