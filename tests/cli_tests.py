"""Console entry points and the filesystem side effects of an empty invocation."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import chdir
from pathlib import Path

from peeper.config import Configs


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
            [*module, "--full", "2024-02-30"],
        ):
            with self.subTest(argv=argv):
                result = self.run_command(argv, root)
                if argv[-1] in ("--help", "--version"):
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertIn("Peeper-Board-Generator" if argv[-1] == "--version" else "--now", result.stdout)
                else:
                    self.assertEqual(result.returncode, 2, result.stderr)
                self.assertEqual(list(root.iterdir()), [])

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
    def test_configs_default_workspace_is_the_current_directory(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (root / "config.json").write_text(
            json.dumps([{"handler": "Hydro", "id": "demo", "url": "https://example.org/"}]),
            encoding="utf-8",
        )
        with chdir(root):
            configs = Configs("config.json")
            config = configs.get_configs()[0]
        self.assertEqual(Path(configs.work_dir).resolve(), root.resolve())
        self.assertIsNone(config.source)
        self.assertEqual(config.board_dir, root.resolve() / "data")
