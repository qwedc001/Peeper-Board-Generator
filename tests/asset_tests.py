"""Avatar downloads are bounded, decoded locally, and independent of rendering."""

from base64 import b64decode
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from importlib.resources import files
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
from peeper.rendering import assets, worker
from tests.rendering import inspect_render, long_board


class TestAssets(TestCase):
    def test_invalid_tips_fail_before_any_platform_request(self):
        from pathlib import Path
        from peeper import ErrorCode, PeeperError, generate_now

        folder = Path(self.enterContext(TemporaryDirectory()))
        config = Config({"board_name": "OJ", "tips": "tips.json"}, asset_root=folder)
        with patch("peeper.api.get_daily", side_effect=AssertionError("unexpected refresh")) as fetch:
            for text in ('{}', '[{}]', '[{"tips":"一句话"}]', '[{"tips":[123]}]', '[{"tips":[],"theme":1}]'):
                (folder / "tips.json").write_text(text, encoding="utf-8")
                with self.subTest(text=text):
                    with self.assertRaisesRegex(PeeperError, "提示语文件格式无效") as caught:
                        generate_now(config)
                    self.assertEqual(caught.exception.code, ErrorCode.INVALID_ARGUMENT)
            fetch.assert_not_called()

    def test_bundled_fonts_and_tips_are_package_resources(self):
        assets = files("peeper") / "assets"
        self.assertTrue((assets / "tips.json").is_file())
        for name in (
            "na1co-sans/ttf/Na1coSans-Regular.ttf",
            "na1co-sans/ttf/Na1coSans-Medium.ttf",
            "na1co-sans/ttf/Na1coSans-Bold.ttf",
            "na1co-sans/ttf/Na1coSans-Black.ttf",
            "SourceHanSerifCN/SourceHanSerifCN-Medium.otf",
            "SourceHanSerifCN/SourceHanSerifCN-Heavy.otf",
            "ResourceHanRoundedCN/ResourceHanRoundedCN-Medium.ttf",
            "ResourceHanRoundedCN/ResourceHanRoundedCN-Heavy.ttf",
        ):
            with self.subTest(name=name):
                self.assertTrue((assets / "fonts" / name).is_file())

    def test_vector_avatar_and_logo_are_distinct_pngs_in_every_theme(self):
        cfg = Config({"board_name": "OJ"})
        info = UserCardInfo(platform_name="Hydro", handle="李华", avatar_url="avatar", logo_url="logo")

        def fetch(url, deadline):
            color = "blue" if url == "avatar" else "red"
            svg = (
                '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1024 512">'
                f'<rect width="1024" height="512" fill="{color}"/></svg>'
            )
            source = BytesIO(svg.encode())
            source.seek(0, 2)  # 模拟 curl 写入后的文件位置
            return source

        with patch.object(assets, "_fetch_image", fetch):
            for url, expected in (("avatar", (0, 0, 255, 255)), ("logo", (255, 0, 0, 255))):
                uri = assets.download_image(url)
                self.assertTrue(uri.startswith("data:image/png;base64,"))
                with Image.open(BytesIO(b64decode(uri.split(",")[1]))) as image:
                    self.assertEqual(image.size, (512, 256))
                    self.assertEqual(image.getpixel((256, 128)), expected)
            for theme in ("misc", "press", "horizon", "garden"):
                with self.subTest(theme=theme), inspect_render() as pages:
                    image = render_user_card(info, cfg, theme=theme)
                    self.assertIn("data:image/png;base64,", pages[0].html)
                    self.assertNotIn("image/svg+xml", pages[0].html)
                    with Image.open(BytesIO(image.data)) as card:
                        card.verify()

    def test_svg_text_is_visible_and_independent_of_the_previous_theme(self):
        svg = (
            '<svg xmlns="http://www.w3.org/2000/svg" width="70" height="70">'
            '<text y="55" fill="red" font-size="50">甲</text></svg>'
        ).encode()
        worker.close_renderer()
        first = assets._thumbnail(BytesIO(svg))
        with Image.open(BytesIO(b64decode(first.split(",")[1]))) as image:
            self.assertIsNotNone(image.getbbox())
        for family in ("Na1coSans", "SourceHanSerifCN"):
            worker.run(lambda engine, family=family: engine.select_font(family))
            self.assertEqual(assets._thumbnail(BytesIO(svg)), first)

    def test_empty_svg_uses_the_missing_image_fallback(self):
        source = BytesIO(b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"></svg>')
        with (
            patch.object(assets, "_fetch_image", return_value=source),
            self.assertLogs(assets.__name__, level="WARNING"),
        ):
            self.assertIsNone(assets.download_image("https://example.invalid/blank"))

    def test_svg_absolute_units_and_single_sided_dimensions_preserve_aspect(self):
        for dimensions, expected in (
            ('width="32"', (32, 16)),
            ('height="32px"', (64, 32)),
            ('width="100%" height="32px"', (64, 32)),
            ('width="48pt" height="24pt"', (64, 32)),
            ('width="25.4mm" height="0.5in"', (96, 48)),
        ):
            svg = (
                f'<svg xmlns="http://www.w3.org/2000/svg" {dimensions} viewBox="0 0 512 256">'
                '<rect width="512" height="256" fill="red"/></svg>'
            ).encode()
            with self.subTest(dimensions=dimensions), assets._svg_thumbnail(svg) as image:
                self.assertEqual(image.size, expected)
                self.assertEqual(image.getbbox(), (0, 0, *expected))

    def test_svg_rejects_invalid_dimensions_and_external_resources_before_render(self):
        for markup in (
            '<svg viewBox="0 0 3000 3000"/>',
            '<svg width="NaN" height="20"/>',
            '<svg width="1in" viewBox="0 0 0 24"/>',
            '<svg height="1in" viewBox="0 0 99999 1"/>',
            '<svg width="10" height="10"><image href="https://example.invalid/a"/></svg>',
            '<svg width="10" height="10"><use href="https://example.invalid/b"/></svg>',
            '<svg width="10" height="10"><style>@import "https://example.invalid/c";</style></svg>',
            '<svg width="10" height="10"><rect fill="url(https://example.invalid/d)"/></svg>',
            '<!DOCTYPE svg><svg width="10" height="10"/>',
            '<svg width="10" height="10"><rect>',
        ):
            with (
                self.subTest(markup=markup),
                patch.object(assets, "_fetch_image", return_value=BytesIO(markup.encode())),
                patch.object(assets.worker, "run") as draw,
                self.assertLogs(assets.__name__, level="WARNING"),
            ):
                self.assertIsNone(assets.download_image("https://example.invalid/avatar"))
                draw.assert_not_called()

    def test_legacy_ppm_image(self):
        source = BytesIO(b"P6\n1 1\n255\n\x10\x30\x50")
        with patch.object(assets, "_fetch_image", return_value=source):
            uri = assets.download_image("https://example.invalid/logo")
        with Image.open(BytesIO(b64decode(uri.split(",")[1]))) as image:
            self.assertEqual(image.getpixel((0, 0)), (16, 48, 80, 255))

    def test_legacy_qoi_preserves_alpha(self):
        source = BytesIO()
        Image.new("RGBA", (3, 2), (3, 77, 86, 199)).save(source, format="QOI")
        with patch.object(assets, "_fetch_image", return_value=source):
            uri = assets.download_image("https://example.invalid/avatar")
        with Image.open(BytesIO(b64decode(uri.split(",")[1]))) as image:
            self.assertEqual(image.getpixel((1, 1)), (3, 77, 86, 199))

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

        config = Config({"board_name": "OJ"})
        info = UserCardInfo(platform_name="Hydro", handle="李华", avatar_url="https://example.invalid/photo")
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
