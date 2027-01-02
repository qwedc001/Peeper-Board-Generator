import asyncio
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from threading import Barrier
from unittest import TestCase
from unittest.mock import patch

from peeper import Config, HandlerConfig, Peeper, aio, get_daily, submit
from peeper.handlers import BasicHandler
from peeper.models import DailyJson
from peeper.registry import HANDLERS
from peeper.storage import MemoryStorage


class ClientTests(TestCase):
    def test_explicit_and_default_storage(self):
        config = Config(HandlerConfig(handler="Test", id="demo"))
        first, second = Peeper(config), Peeper(config)
        self.assertIsNot(first.storage, second.storage)
        storage = MemoryStorage()
        third = Peeper(config, storage=storage)
        seen = []

        class Handler(BasicHandler):
            def get_daily(self, target, *, cache_only=False):
                seen.append(self.config.storage)
                return DailyJson(submissions=[], rankings=[])

        with patch.dict(HANDLERS, Test=Handler):
            day = date.today()
            get_daily(config, day)
            get_daily(config, day)
            self.assertIsNot(seen[0], seen[1])
            seen.clear()
            first.get_daily(day)
            submit(first.get_daily, day).result(timeout=3)
            second.get_daily(day)
            third.get_daily(day)
            get_daily(config, day, storage=storage)
            asyncio.run(aio.get_daily(config, day, storage=storage))
        self.assertEqual(seen, [first.storage, first.storage, second.storage, storage, storage, storage])
        self.assertIsNot(config.storage, storage)

    def test_first_concurrent_requests_share_one_store(self):
        ready = Barrier(2)
        stores = []

        class Handler(BasicHandler):
            def get_daily(self, target, *, cache_only=False):
                ready.wait(timeout=5)
                stores.append(self.config.storage)
                return DailyJson(submissions=[], rankings=[])

        with patch.dict(HANDLERS, Test=Handler), patch("peeper.storage.MemoryStorage", wraps=MemoryStorage) as factory:
            client = Peeper({"handler": "Test", "id": "demo"})
            factory.assert_called_once_with()
            with ThreadPoolExecutor(max_workers=2) as pool:
                list(pool.map(client.get_daily, [date.today()] * 2))
            factory.assert_called_once_with()
        self.assertEqual(stores, [client.storage, client.storage])

    def test_render_only_uses_no_backend(self):
        with patch.dict(HANDLERS, clear=True), patch("peeper.storage.MemoryStorage", side_effect=AssertionError):
            client = Peeper({"board_name": "Demo"})
            self.assertIsNone(client.storage)
            image = client.render_daily(DailyJson(submissions=[], rankings=[]), target=date.today())
        self.assertTrue(image.data.startswith(b"\x89PNG"))
