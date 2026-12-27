"""Avatar downloads are bounded, decoded locally, and independent of rendering."""

from base64 import b64decode
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from io import BytesIO
from tempfile import TemporaryDirectory
from threading import Barrier, BoundedSemaphore, Event
from unittest import TestCase
from unittest.mock import MagicMock, patch

import pycurl
from PIL import Image

from peeper import render_daily, render_user_card
from peeper.config import Config
from peeper.models import UserCardInfo
from peeper.rendering import assets
from test.rendering import long_board


class TestAssets(TestCase):
    def test_card_image_url_is_escaped_once_before_curl(self):
        request = MagicMock()
        request.getinfo.return_value = 200
        with patch.object(pycurl, "Curl", return_value=request):
            assets._fetch_image(
                "https://example.invalid/头像/avatar 01%20a.png?key=a%2Fb&size=1 2",
                assets.monotonic() + 10,
            )
        request.setopt.assert_any_call(
            pycurl.URL, "https://example.invalid/%E5%A4%B4%E5%83%8F/avatar%2001%20a.png?key=a%2Fb&size=1%202"
        )
        request.perform.assert_called_once()

    def test_card_image_stream_limit(self):
        options = {}
        request = MagicMock()
        request.setopt.side_effect = options.__setitem__

        def stream():
            write = options[pycurl.WRITEFUNCTION]
            self.assertEqual(write(b"123"), 3)
            self.assertEqual(write(b"45"), 0)
            raise pycurl.error(pycurl.E_WRITE_ERROR, "limit")

        request.perform.side_effect = stream
        with (
            patch.object(assets, "_IMAGE_LIMIT", 4),
            patch.object(pycurl, "Curl", return_value=request),
            patch.object(assets, "_thumbnail") as thumbnail,
            self.assertLogs(assets.__name__, level="WARNING"),
        ):
            self.assertIsNone(assets.download_image("https://example.invalid/image"))
        self.assertEqual(options[pycurl.MAXFILESIZE], 4)
        thumbnail.assert_not_called()
        request.close.assert_called_once()

    def test_image_slot_timeout(self):
        with (
            patch.object(assets, "_IMAGE_SLOTS", BoundedSemaphore(0)),
            patch.object(assets, "_IMAGE_TIMEOUT", 0.01),
            patch.object(assets, "_fetch_image") as fetch,
            self.assertLogs(assets.__name__, level="WARNING"),
        ):
            self.assertIsNone(assets.download_image("https://example.invalid/image"))
            fetch.assert_not_called()

    def test_image_transfer_uses_remaining_budget(self):
        options = {}
        request = MagicMock()
        request.setopt.side_effect = options.__setitem__
        request.perform.side_effect = pycurl.error(pycurl.E_OPERATION_TIMEDOUT, "timeout")
        with (
            patch.object(assets, "_IMAGE_SLOTS", BoundedSemaphore(1)),
            patch.object(assets, "_IMAGE_TIMEOUT", 10),
            patch.object(assets, "monotonic", side_effect=[20, 20, 28.5]),
            patch.object(pycurl, "Curl", return_value=request),
            self.assertLogs(assets.__name__, level="WARNING"),
        ):
            self.assertIsNone(assets.download_image("https://example.invalid/image"))
            self.assertTrue(assets._IMAGE_SLOTS.acquire(blocking=False))
        self.assertEqual(options[pycurl.TIMEOUT_MS], 1500)
        request.close.assert_called_once()

    def test_image_download_concurrency(self):
        started, release = Barrier(3), Event()

        def fetch(*args, **kwargs):
            started.wait(5)
            release.wait(5)
            raise TimeoutError

        with (
            patch.object(assets, "_fetch_image", fetch),
            self.assertLogs(assets.__name__, level="WARNING"),
            ThreadPoolExecutor(max_workers=2) as pool,
        ):
            images = [pool.submit(assets.download_image, "https://example.invalid/image") for _ in range(2)]
            try:
                started.wait(5)
                self.assertFalse(assets._IMAGE_SLOTS.acquire(blocking=False))
            finally:
                release.set()
            for image in images:
                self.assertIsNone(image.result(timeout=5))

    def test_rejected_image_response_is_closed(self):
        request = MagicMock()
        request.getinfo.return_value = 404
        with (
            patch.object(pycurl, "Curl", return_value=request),
            patch.object(assets, "_thumbnail") as thumbnail,
            self.assertLogs(assets.__name__, level="WARNING"),
        ):
            self.assertIsNone(assets.download_image("https://example.invalid/image"))
        request.close.assert_called_once()
        thumbnail.assert_not_called()

    def test_image_pixel_limit_precedes_decode(self):
        def fetch(url, deadline):
            source = BytesIO()
            Image.new("RGB", (65, 64)).save(source, format=url)
            return source

        with (
            patch.object(assets, "_PIXEL_LIMIT", 4096),
            patch.object(assets, "_fetch_image", fetch),
            patch.object(Image.Image, "thumbnail") as resize,
            self.assertLogs(assets.__name__, level="WARNING"),
        ):
            for fmt in ("PNG", "JPEG", "WEBP", "GIF", "BMP"):
                with self.subTest(fmt=fmt):
                    self.assertIsNone(assets.download_image(fmt))
        resize.assert_not_called()

    def test_buffers_and_slots_released_on_failure(self):
        invalid = BytesIO(b"invalid")
        valid = BytesIO()
        Image.new("RGBA", (1024, 512), (0, 255, 0, 128)).save(valid, format="PNG")
        with (
            patch.object(assets, "_IMAGE_SLOTS", BoundedSemaphore(1)),
            patch.object(assets, "_fetch_image", side_effect=[invalid, valid]),
            self.assertLogs(assets.__name__, level="WARNING"),
        ):
            self.assertIsNone(assets.download_image("bad"))
            self.assertTrue(assets._IMAGE_SLOTS.acquire(blocking=False))
            assets._IMAGE_SLOTS.release()
            data_uri = assets.download_image("good")
        self.assertTrue(valid.closed and invalid.closed)
        self.assertTrue(data_uri.startswith("data:image/png;base64,"))
        with Image.open(BytesIO(b64decode(data_uri.split(",")[1]))) as image:
            self.assertEqual(image.size, (512, 256))
            self.assertEqual(image.getpixel((0, 0))[-1], 128)

    def test_rank_can_render_while_card_waits_for_avatar(self):
        started, release = Event(), Event()

        def delayed_fetch(*args, **kwargs):
            started.set()
            release.wait(10)
            raise TimeoutError

        config = Config(self.enterContext(TemporaryDirectory()), {"handler": "Hydro", "board_name": "OJ"})
        info = UserCardInfo("Hydro", "李华", avatar_url="https://example.invalid/photo")
        with (
            patch("peeper.rendering.assets._fetch_image", delayed_fetch),
            self.assertLogs("peeper.rendering.assets", level="WARNING"),
            ThreadPoolExecutor(max_workers=2) as pool,
        ):
            card = pool.submit(render_user_card, info, config)
            try:
                self.assertTrue(started.wait(3))
                rank = pool.submit(render_daily, long_board(3), config, target=date.today(), mode="rank")
                self.assertGreater(rank.result(timeout=6).height, 0)
                self.assertFalse(card.done())
            finally:
                release.set()
            self.assertGreater(card.result(timeout=6).height, 0)
