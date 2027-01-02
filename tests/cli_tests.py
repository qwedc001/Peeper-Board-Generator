"""Console entry points and the filesystem side effects of an empty invocation."""

import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import chdir, redirect_stderr
from pathlib import Path
from unittest.mock import patch

from peeper.cli import main
from peeper.rendering.renderer import RenderedImage
from peeper.storage import FileStorage, MemoryStorage


class TestEntryPoints(unittest.TestCase):
    def run_command(self, argv, cwd):
        return subprocess.run(
            argv, cwd=cwd, capture_output=True, text=True, timeout=30, check=False
        )

    def test_both_entries_show_help_and_version_without_creating_files(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        module = [sys.executable, "-m", "peeper"]
        suffix = ".exe" if os.name == "nt" else ""
        script = Path(sys.executable).with_name("peeper" + suffix)
        self.assertTrue(script.is_file(), script)
        for argv in (
            [*module, "--help"],
            [str(script), "--help"],
            [*module, "--version"],
            [str(script), "--version"],
            [*module],
            [*module, "--now", "--full"],
            [*module, "--rank", "0", "--request-dir", "request", "--filestore", "cache"],
            [str(script), "--rank", "-1", "--filestore", "cache"],
            [*module, "--full", "2024-02-30"],
            [*module, "--now", "--filestore", ""],
            [*module, "--now", "--request-dir", " "],
            [*module, "--now", "--config", " "],
        ):
            with self.subTest(argv=argv):
                result = self.run_command(argv, root)
                if argv[-1] in ("--help", "--version"):
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertIn("Peeper-Board-Generator" if argv[-1] == "--version" else "--now", result.stdout)
                else:
                    self.assertEqual(result.returncode, 2, result.stderr)
                self.assertEqual(list(root.iterdir()), [])

    def test_empty_queries_leave_existing_files_untouched(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (root / "config.json").write_text('[{"handler":"Hydro","id":"demo"}]', encoding="utf-8")
        (root / "data").mkdir()
        for folder in (root, root / "data"):
            for suffix in ("user", "output"):
                (folder / f"demo-{suffix}.png").write_bytes(b"previous")

        def files():
            return {path: path.read_bytes() for path in root.rglob("*") if path.is_file()}

        before = files()
        for flag in ("--query_uid", "--query_name"):
            for query in ("", "   "):
                with self.subTest(flag=flag, query=query):
                    result = self.run_command([sys.executable, "-m", "peeper", flag, query], root)
                    self.assertEqual(result.returncode, 2, result.stderr)
                    self.assertIn(flag, result.stderr)
                    self.assertEqual(files(), before)

    def test_help_matches_between_both_entries(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        module = self.run_command([sys.executable, "-m", "peeper", "--help"], root)
        suffix = ".exe" if os.name == "nt" else ""
        script = Path(sys.executable).with_name("peeper" + suffix)
        console = self.run_command([str(script), "--help"], root)
        self.assertEqual(module.returncode, 0, module.stderr)
        self.assertEqual(console.returncode, 0, console.stderr)
        self.assertEqual(module.stdout, console.stdout)


class TestWorkspaceDefaults(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.enterContext(chdir(self.root))
        self.stderr = self.enterContext(redirect_stderr(io.StringIO()))
        self.generate = self.enterContext(
            patch("peeper.generate_now", return_value=RenderedImage(data=b"ok", width=1, height=1))
        )
        self.configure("demo")

    def configure(self, *ids):
        boards = [{"id": name, "handler": "Hydro", "url": "https://example.org/"} for name in ids]
        (self.root / "config.json").write_text(json.dumps(boards), encoding="utf-8")

    def test_default_only_creates_images_and_shares_memory_within_one_batch(self):
        self.configure("one", "two")
        for _ in range(2):
            self.assertEqual(main(["--now"]), 0)
        stores = [call.args[0].storage for call in self.generate.call_args_list]
        self.assertIsInstance(stores[0], MemoryStorage)
        self.assertIs(stores[0], stores[1])
        self.assertIsNot(stores[0], stores[2])
        self.assertEqual({p.name for p in self.root.iterdir()}, {"config.json", "one-output.png", "two-output.png"})

    def test_file_storage_does_not_select_output_directory(self):
        self.assertEqual(main(["--now", "--filestore", "history"]), 0)
        storage = self.generate.call_args.args[0].storage
        self.assertIsInstance(storage, FileStorage)
        self.assertEqual(storage.root, self.root / "history")
        self.assertTrue((self.root / "demo-output.png").is_file())

    def test_overwrite_single_image_and_preserve_on_failure(self):
        for name, options in (("demo-output.png", []), ("explicit.png", ["--output", "explicit.png"])):
            with self.subTest(name=name):
                path = self.root / name
                path.write_bytes(b"old")
                self.generate.side_effect = None
                self.assertEqual(main(["--now", *options]), 0)
                self.assertEqual(path.read_bytes(), b"ok")
                self.generate.side_effect = ValueError("fixture")
                self.assertEqual(main(["--now", *options]), 1)
                self.assertEqual(path.read_bytes(), b"ok")
                path.unlink()
                self.assertEqual(list(self.root.iterdir()), [self.root / "config.json"])

    def test_lazy_store_cannot_create_a_directory_at_an_output_path(self):
        for args in (["--filestore", "clash.png", "--output", "./clash.png"],
                     ["--filestore", "demo-output.png"],
                     ["--filestore", "demo-output.png/nested"]):
            with self.subTest(args=args):
                self.assertEqual(main(["--now", *args]), 1)
        self.configure("one", "two")
        self.assertEqual(main(["--now", "--filestore", "two-output.png"]), 1)
        self.generate.assert_not_called()
        self.assertEqual(list(self.root.iterdir()), [self.root / "config.json"])

    def test_directory_target_rejects_whole_batch_before_generation(self):
        target = self.root / "two-output.png"
        target.mkdir()
        self.assertEqual(main(["--now", "--output", str(target)]), 1)
        self.configure("one", "two")
        self.assertEqual(main(["--now"]), 1)
        self.generate.assert_not_called()
        self.assertTrue(target.is_dir())
        self.assertEqual({p.name for p in self.root.iterdir()}, {"config.json", target.name})

    def test_ambiguous_batch_output_fails_before_generation(self):
        self.configure("one", "two")
        self.assertEqual(main(["--now", "--output", "same.png"]), 1)
        self.generate.assert_not_called()
        self.assertEqual(list(self.root.iterdir()), [self.root / "config.json"])

    def test_colliding_output_names_are_rejected_before_generation(self):
        self.configure("Demo", "demo")
        with patch("peeper.cli.runner.sys.platform", "darwin"):
            self.assertEqual(main(["--now"]), 1)
        self.generate.assert_not_called()
        self.assertEqual(list(self.root.iterdir()), [self.root / "config.json"])

    def test_request_logs_are_scoped_and_batch_continues_after_failure(self):
        self.configure("first", "second")
        self.generate.side_effect = [ValueError("fixture"), RenderedImage(data=b"ok", width=1, height=1)]
        self.assertEqual(main(["--now", "--request-dir", "job", "--performance_statistics"]), 1)
        folder = self.root / "job"
        self.assertIn("[first]", (folder / "last_traceback.log").read_text(encoding="utf-8"))
        self.assertIn("[second]", (folder / "performance.log").read_text(encoding="utf-8"))
        self.assertFalse((folder / "first-output.png").exists())
        self.assertEqual((folder / "second-output.png").read_bytes(), b"ok")
        info = (folder / "info.log").read_bytes()
        self.generate.side_effect = None
        self.assertEqual(main(["--now", "--request-dir", "other"]), 0)
        self.assertEqual((folder / "info.log").read_bytes(), info)
        self.assertEqual({p.name for p in self.root.iterdir()}, {"config.json", "job", "other"})
