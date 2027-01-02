"""Verify platform selection without changing the host's filesystem semantics."""

import socket
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import tests as test
from tests import audit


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
            names = [case.id() for case in cases(suite)]
            self.assertEqual(len(names), len(set(names)))
            return set(names)

        generic = collect("generic")

        def pairs(platform, module):
            names = collect(platform)
            prefix = f"tests.{module}."
            self.assertEqual({name for name in names if not name.startswith(prefix)}, generic)
            return {name.removeprefix(prefix) for name in names - generic}

        posix = pairs("posix", "posix_tests")
        self.assertTrue(posix)
        self.assertEqual(posix, pairs("nt", "windows_tests"))
        self.assertFalse(any("live_hydro" in name or "visual_preview" in name for name in generic))
        self.assertTrue(
            any(name.endswith(".test_failed_publication_leaves_no_partial_write") for name in generic)
        )

    def test_timezone_cases_run_without_tzset(self):
        code = """
import time, unittest
if hasattr(time, 'tzset'):
    del time.tzset
suite = unittest.defaultTestLoader.loadTestsFromNames([
    'tests.snapshot_tests.TestDailySnapshot.test_dst_changes_length_of_local_day',
    'tests.hydro_snapshot_tests.TestHydroSnapshots.test_foreign_day_cannot_supply_local_baseline_or_submissions',
])
result = unittest.TextTestRunner().run(suite)
raise SystemExit(int(not result.wasSuccessful() or bool(result.skipped)))
"""
        result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=20)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_normal_loopback_traffic_is_blocked(self):
        # Exercise the hook directly, without creating sockets or recording a real attempt.
        with patch.object(audit, "blocked_events", set()):
            for family, host in [(socket.AF_INET, "127.0.0.1"), (socket.AF_INET6, "::1")]:
                for event in ("socket.connect", "socket.sendto"):
                    with self.subTest(host=host, event=event), self.assertRaises(AssertionError):
                        audit.forbid_network(event, (SimpleNamespace(family=family), (host, 1234)))

    def test_unexpected_skip_still_fails_audit(self):
        script = Path(__file__).with_name("audit.py").resolve()
        with tempfile.TemporaryDirectory() as root:
            Path(root, "test_probe.py").write_text(
                "import unittest\n"
                "class Probe(unittest.TestCase):\n"
                "    def test_skip(self):\n"
                "        self.skipTest('unexpected skip')\n",
                encoding="utf-8",
            )
            result = subprocess.run(
                [sys.executable, str(script)],
                cwd=root,
                text=True,
                capture_output=True,
                timeout=15,
                check=False,
            )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("unexpected skip", result.stderr)
        self.assertIn("no failures or skips", result.stderr)
