import asyncio
import tempfile
import threading
import unittest
from datetime import date, datetime
from pathlib import Path
from unittest.mock import patch

import requests
from jinja2 import TemplateNotFound

from peeper import (
    ErrorCode,
    PeeperError,
    aio,
    get_daily,
    render_daily,
    render_user_card,
    submit,
)
from peeper.config import Config
from peeper.handlers import BasicHandler
from peeper.models import DailyJson, UserCardInfo
from peeper import HandlerConfig, RenderConfig
from peeper.registry import HANDLERS, THEMES
from peeper.rendering import close_renderer
from peeper.utils.http import fetch_url


def config():
    return Config(HandlerConfig(handler="Fake", id="demo"), render=RenderConfig(board_name="Demo"))


class TestAsync(unittest.IsolatedAsyncioTestCase):
    async def test_nonblocking_and_callback(self):
        loop = asyncio.get_running_loop()
        entered = asyncio.Event()
        release = threading.Event()
        closed = threading.Event()

        class Slow(BasicHandler):
            def get_daily(self, target, *, cache_only=False):
                loop.call_soon_threadsafe(entered.set)
                if not release.wait(3):
                    raise TimeoutError("event loop stalled")
                return DailyJson(submissions=[], rankings=[])

            def close(self):
                closed.set()

        with patch.dict(HANDLERS, Fake=Slow):
            done = loop.create_future()
            task = asyncio.create_task(aio.generate_now(config()))
            task.add_done_callback(lambda t: done.set_result((t, threading.get_ident())))
            try:
                await asyncio.wait_for(entered.wait(), 2)
                self.assertFalse(task.done())
            finally:
                release.set()
            image = await task
            completed, thread = await done
            self.assertIs(completed.result(), image)
            self.assertGreater(image.width, 0)
            self.assertEqual(thread, threading.get_ident())
            self.assertTrue(closed.is_set())

    async def test_mixed_render_callers_receive_their_own_png(self):
        cfg = config()
        cards = [UserCardInfo(platform_name="OJ", handle=f"选手 {i}", accent_color="#238c70") for i in range(4)]
        with patch("peeper.rendering.renderer.datetime") as clock:
            clock.now.return_value = datetime(2026, 1, 1)
            expected = [await aio.render_user_card(card, cfg) for card in cards]
            self.assertEqual(len({image.data for image in expected}), len(cards))
            actual = await asyncio.gather(
                aio.render_user_card(cards[0], cfg),
                asyncio.to_thread(render_user_card, cards[1], cfg),
                asyncio.wrap_future(submit(render_user_card, cards[2], cfg)),
                aio.render_user_card(cards[3], cfg),
            )
        self.assertEqual(actual, expected)

    async def test_concurrent_theme_switches_match_fresh_renderers(self):
        cfg = config()
        card = UserCardInfo(platform_name="OJ", handle="李华 · AV", accent_color="#238c70", rating="1500", rank="3")
        themes = ("misc", "garden", "horizon", "press")
        with patch("peeper.rendering.renderer.datetime") as clock:
            clock.now.return_value = datetime(2026, 1, 1)
            expected = {}
            for theme in themes:
                close_renderer()
                expected[theme] = await aio.render_user_card(card, cfg, theme=theme)
            self.assertEqual(len({image.data for image in expected.values()}), len(themes))
            actual = await asyncio.gather(*(aio.render_user_card(card, cfg, theme=t) for t in themes * 2))
        self.assertEqual(actual, [expected[t] for t in themes * 2])

    async def test_callback_error_and_cause(self):
        loop = asyncio.get_running_loop()
        done = loop.create_future()
        with tempfile.TemporaryDirectory() as root:
            cfg = Config({"handler": "Hydro", "url": "https://example.org/", "id": "test"})
            task = asyncio.create_task(aio.get_daily(cfg, date.today(), cache_only=True))
            task.add_done_callback(lambda t: done.set_result(t.exception()))
            with self.assertRaises(PeeperError) as caught:
                await task
            self.assertIs(await done, caught.exception)
            self.assertEqual(caught.exception.code, ErrorCode.CACHE_MISS)
            self.assertEqual(list(Path(root).iterdir()), [])

    async def test_cancel_running_task_still_closes_handler(self):
        loop = asyncio.get_running_loop()
        entered = asyncio.Event()
        closed = asyncio.Event()
        release = threading.Event()

        class Slow(BasicHandler):
            def get_daily(self, target, *, cache_only=False):
                loop.call_soon_threadsafe(entered.set)
                release.wait(3)
                return DailyJson(submissions=[], rankings=[])

            def close(self):
                loop.call_soon_threadsafe(closed.set)

        with patch.dict(HANDLERS, Fake=Slow):
            task = asyncio.create_task(aio.get_daily(config(), date.today()))
            try:
                await asyncio.wait_for(entered.wait(), 2)
                task.cancel()
                with self.assertRaises(asyncio.CancelledError):
                    await task
            finally:
                release.set()
            await asyncio.wait_for(closed.wait(), 2)


class TestBackground(unittest.TestCase):
    def test_callback_without_loop(self):
        done = threading.Event()
        future = submit(get_daily, config(), date.today())
        future.add_done_callback(lambda _: done.set())
        self.assertTrue(done.wait(2))
        self.assertEqual(future.exception().code, ErrorCode.UNKNOWN_HANDLER)

    def test_render_error(self):
        with patch.dict(THEMES, broken={"daily": "broken/missing.html"}), self.assertRaises(PeeperError) as caught:
            render_daily(DailyJson(submissions=[], rankings=[]), config(), target=date.today(), theme="broken")
        self.assertEqual(caught.exception.code, ErrorCode.RENDER)
        self.assertIsInstance(caught.exception.__cause__, TemplateNotFound)

    def test_timeout_does_not_expose_request_details(self):
        with (
            patch("requests.get", side_effect=requests.Timeout("private")),
            self.assertRaises(PeeperError) as caught,
        ):
            fetch_url("https://example.org/", method="get")
        self.assertEqual(caught.exception.to_dict(), {"code": "timeout", "message": "平台请求超时"})
        self.assertIsInstance(caught.exception.__cause__, requests.Timeout)
