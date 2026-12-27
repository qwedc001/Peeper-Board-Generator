"""Verify platform selection without changing the host's filesystem semantics."""

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import test


def cases(suite):
    for item in suite:
        if isinstance(item, unittest.TestSuite):
            yield from cases(item)
        else:
            yield item


class TestAuditDiscovery(unittest.TestCase):
    def test_platform_selection(self):
        def collect(platform):
            with patch.object(test, "OS_NAME", platform):
                suite = test.load_tests(unittest.TestLoader(), unittest.TestSuite(), None)
            return [case.id() for case in cases(suite)]

        posix = collect("posix")
        windows = collect("nt")
        self.assertEqual(len(posix), len(set(posix)))
        self.assertEqual(len(windows), len(set(windows)))
        self.assertEqual(set(windows) - set(posix), set())
        self.assertEqual(
            {name.split(".")[-1] for name in set(posix) - set(windows)},
            {
                "test_preserve_existing_modes_only",
                "test_snapshot_and_timestamp_from_same_file",
                "test_render_after_parent_warmup",
            },
        )
        self.assertTrue(
            any(name.endswith(".test_failed_publication_leaves_no_partial_write") for name in windows)
        )
        self.assertFalse(any("live_hydro" in name for name in posix))

    def test_unexpected_skip_still_fails_audit(self):
        audit = Path(__file__).with_name("audit.py").resolve()
        with tempfile.TemporaryDirectory() as root:
            Path(root, "test_probe.py").write_text(
                "import unittest\n"
                "class Probe(unittest.TestCase):\n"
                "    def test_skip(self):\n"
                "        self.skipTest('unexpected skip')\n",
                encoding="utf-8",
            )
            result = subprocess.run(
                [sys.executable, str(audit)],
                cwd=root,
                text=True,
                capture_output=True,
                timeout=15,
                check=False,
            )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("unexpected skip", result.stderr)
        self.assertIn("no failures or skips", result.stderr)
