"""Windows counterparts for the filesystem, process and socketpair contracts."""

import json
import multiprocessing
import os
import socket
import stat
import subprocess
import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path
from unittest.mock import patch

from peeper import ErrorCode, PeeperError, get_daily, render_user_card
from peeper.models import DailySnapshot, UserCardInfo
from peeper.utils.storage import atomic_json
from studio.workspace import Workspace
from tests.refresh_tests import config


def _render(root, out):
    card = UserCardInfo(platform_name="OJ", handle="李华", accent_color="#238c70")
    with patch("peeper.rendering.renderer.datetime") as clock:
        clock.now.return_value = datetime(2026, 1, 1)
        render_user_card(card, config(root)).write_file(out)


class TestProcesses(unittest.TestCase):
    def test_render_after_parent_warmup(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        _render(root, root / "before.png")
        proc = multiprocessing.get_context("spawn").Process(target=_render, args=(root, root / "child.png"))
        proc.start()
        try:
            proc.join(timeout=20)
            self.assertEqual(proc.exitcode, 0)
        finally:
            if proc.is_alive():
                proc.kill()
                proc.join()
            proc.close()
        _render(root, root / "after.png")
        for name in ("before.png", "child.png", "after.png"):
            self.assertTrue((root / name).read_bytes().startswith(b"\x89PNG"))


class TestPublication(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def test_update_respects_file_permissions(self):
        path = self.root / "cache.json"
        atomic_json(path, {"version": 1})
        path.chmod(stat.S_IREAD)
        self.addCleanup(path.chmod, stat.S_IWRITE)
        with self.assertRaises(PeeperError) as raised:
            atomic_json(path, {"version": 2})
        self.assertEqual(raised.exception.code, ErrorCode.CACHE_IO)
        self.assertEqual(json.loads(path.read_text()), {"version": 1})

    def test_snapshot_and_timestamp_from_same_file(self):
        cfg = config(self.root)
        day = date(2024, 1, 1)
        midnight = datetime(2024, 1, 2).astimezone()
        snapshot = DailySnapshot(day=day, submissions=[], rankings=[], captured_at=midnight)
        cfg.storage.write_snapshot(cfg.board_key, snapshot)
        path = cfg.storage.snapshot_path(cfg.board_key, day)
        os.utime(path, (1, 1))
        with path.open("rb") as held:
            with self.assertRaises(PeeperError) as exc:
                cfg.storage.write_snapshot(cfg.board_key, snapshot)
            self.assertEqual(exc.exception.code, ErrorCode.CACHE_IO)
            self.assertEqual(json.load(held)["value"], snapshot.to_json())
            self.assertEqual(get_daily(cfg, day, cache_only=True).fallback_at, midnight)
        cfg.storage.write_snapshot(cfg.board_key, snapshot)


class TestWorkspacePaths(unittest.TestCase):
    def test_exclude_linked_sources(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        workspace = root / "views"
        target = root / "assets"
        target.mkdir()
        (target / "board.css").touch()
        link = workspace / "demo"
        workspace.mkdir()
        subprocess.run(["cmd.exe", "/d", "/c", "mklink", "/j", str(link), str(target)], check=True)
        self.addCleanup(link.rmdir)
        self.assertNotIn("demo/board.css", Workspace(workspace).snapshot()[1])


class TestOfflineLoop(unittest.TestCase):
    def test_event_loop_internal_pair(self):
        a, b = socket.socketpair(socket.AF_INET)
        with a, b:
            self.assertEqual(a.getpeername(), b.getsockname())
