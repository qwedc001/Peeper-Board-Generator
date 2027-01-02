"""POSIX counterparts for the filesystem, process and socketpair contracts."""

import asyncio
import json
import multiprocessing
import os
import socket
import tempfile
import unittest
from datetime import date, datetime
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from peeper import aio, get_daily, render_user_card, submit
from peeper.models import DailySnapshot, UserCardInfo
from peeper.rendering import assets, close_renderer, renderer
from peeper.utils.storage import atomic_json
from studio.workspace import Workspace
from tests.refresh_tests import config


class TestProcesses(unittest.TestCase):
    def test_render_after_parent_warmup(self):
        cfg = config(Path(self.enterContext(tempfile.TemporaryDirectory())))
        card = UserCardInfo(platform_name="OJ", handle="李华", accent_color="#238c70")
        clock = self.enterContext(patch("peeper.rendering.renderer.datetime"))
        clock.now.return_value = datetime(2026, 1, 1)
        expected = submit(render_user_card, card, cfg).result(timeout=10)
        parent_cache = renderer._templates.cache

        def pixels(image):
            with Image.open(BytesIO(image.data)) as png:
                self.assertEqual(png.format, "PNG")
                return png.size, png.convert("RGBA").tobytes()

        def child():
            # The parent owns both download slots and has already started both pools.
            self.assertIsNot(renderer._templates.cache, parent_cache)
            self.assertTrue(assets._IMAGE_SLOTS.acquire(blocking=False))
            assets._IMAGE_SLOTS.release()
            self.assertEqual(pixels(render_user_card(card, cfg)), pixels(expected))
            close_renderer()
            self.assertEqual(pixels(asyncio.run(aio.render_user_card(card, cfg))), pixels(expected))
            close_renderer()

        process = multiprocessing.get_context("fork").Process(target=child)
        with assets._IMAGE_SLOTS, assets._IMAGE_SLOTS:
            process.start()
            try:
                process.join(timeout=20)
                self.assertEqual(process.exitcode, 0)
            finally:
                if process.is_alive():
                    process.kill()
                    process.join()
                process.close()
        self.assertEqual(render_user_card(card, cfg), expected)


class TestPublication(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.path = self.root / "cache.json"

    def test_update_respects_file_permissions(self):
        atomic_json(self.path, {})
        self.assertEqual(self.path.stat().st_mode & 0o077, 0)
        for mode in (0o640, 0o644, 0o600):
            with self.subTest(mode=mode):
                self.path.chmod(mode)
                atomic_json(self.path, {"version": 2})
                self.assertEqual(self.path.stat().st_mode & 0o777, mode)

    def test_snapshot_and_timestamp_from_same_file(self):
        cfg = config(self.root)
        day = date(2024, 1, 1)
        midnight = datetime(2024, 1, 2).astimezone()
        snapshot = DailySnapshot(day=day, submissions=[], rankings=[], captured_at=midnight)
        cfg.storage.write_snapshot(cfg.board_key, snapshot)
        path = cfg.storage.snapshot_path(cfg.board_key, day)
        os.utime(path, (1, 1))
        read = json.load

        def replace_after_read(stream):
            result = read(stream)
            atomic_json(path, {})
            return result

        with patch("json.load", replace_after_read):
            result = get_daily(cfg, day, cache_only=True)
        self.assertEqual(result.fallback_at, midnight)


class TestWorkspacePaths(unittest.TestCase):
    def test_exclude_linked_sources(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        css = root / "demo/board.css"
        css.parent.mkdir()
        css.touch()
        (css.parent / "link.css").symlink_to(css)
        self.assertNotIn("demo/link.css", Workspace(root).snapshot()[1])


class TestOfflineLoop(unittest.TestCase):
    def test_event_loop_internal_pair(self):
        a, b = socket.socketpair()
        with a, b:
            self.assertEqual(a.family, socket.AF_UNIX)
