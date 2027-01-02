import asyncio
from datetime import date
from unittest import TestCase
from unittest.mock import patch

from peeper import Config, Peeper, aio, get_daily, submit
from peeper.handlers import BasicHandler
from peeper.models import DailyJson
from peeper.registry import HANDLERS
from peeper.storage import MemoryStorage


class ClientTests(TestCase):
    def test_explicit_and_default_storage(self):
        config = Config({"handler": "Test"})
        first, second = Peeper(config), Peeper(config)
        self.assertIsNot(first.storage, second.storage)
        storage = MemoryStorage()
        third = Peeper(config, storage=storage)
        seen = []

        class Handler(BasicHandler):
            def get_daily(self, target, *, cache_only=False):
                seen.append(self.config.storage)
                return DailyJson([], [])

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

    def test_render_only_uses_no_backend(self):
        client = Peeper({"board_name": "Demo"})
        with patch.dict(HANDLERS, clear=True), patch.object(Config, "storage", new=None):
            image = client.render_daily(DailyJson([], []), target=date.today())
        self.assertTrue(image.data.startswith(b"\x89PNG"))
