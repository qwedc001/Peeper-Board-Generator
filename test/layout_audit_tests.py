"""渲染并发、主题入口和排名的离线回归。"""

from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier, BoundedSemaphore, Event, Lock
from unittest import TestCase
from unittest.mock import MagicMock, patch
from xml.etree import ElementTree

import pixie
import pycurl
from PIL import Image
from easy_pixie import apply_tint, inflate, square_image

from peeper import generate_user_card, render_daily
from peeper.config import Config
from peeper.models import UserCardInfo
from peeper.registry import THEMES, discover_themes, get_view
from peeper.statistics.ranking import pack_verdict_rank_data
from peeper.views import ROOT
from peeper.views import user_card_layout as cards
from test.preview import long_board


class LayoutAuditTests(TestCase):
    def test_custom_view_can_preload_outside_render_lock(self):
        lock = Lock()
        stages = []

        class Preview:
            def __init__(self, _cfg, _model, _logo, *, separate_columns):
                stages.append(("create", lock.locked()))

            def preload(self):
                stages.append(("preload", lock.locked()))

            def render(self):
                stages.append(("render", lock.locked()))
                return pixie.Image(2, 2)

        config = Config(self.enterContext(TemporaryDirectory()), {"board_name": "OJ"})
        with patch.dict(THEMES, preview={"rank": Preview}), patch("peeper.views.RENDER_LOCK", lock):
            render_daily(long_board(2), config, target=date.today(), mode="rank", theme="preview")
        self.assertEqual(stages, [("create", True), ("preload", False), ("render", True)])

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
            patch.object(cards, "_IMAGE_LIMIT", 4),
            patch.object(pycurl, "Curl", return_value=request),
            patch.object(cards, "_thumbnail") as thumbnail,
            self.assertLogs(cards.__name__, level="WARNING"),
        ):
            self.assertIsNone(cards.download_image("https://example.invalid/image"))
        self.assertEqual(options[pycurl.MAXFILESIZE], 4)
        thumbnail.assert_not_called()
        request.close.assert_called_once()

    def test_image_slot_timeout(self):
        with (
            patch.object(cards, "_IMAGE_SLOTS", BoundedSemaphore(0)),
            patch.object(cards, "_IMAGE_TIMEOUT", 0.01),
            patch.object(cards, "_fetch_image") as fetch,
            self.assertLogs(cards.__name__, level="WARNING"),
        ):
            self.assertIsNone(cards.download_image("https://example.invalid/image"))
            fetch.assert_not_called()

    def test_image_transfer_uses_remaining_budget(self):
        options = {}
        request = MagicMock()
        request.setopt.side_effect = options.__setitem__
        request.perform.side_effect = pycurl.error(pycurl.E_OPERATION_TIMEDOUT, "timeout")
        with (
            patch.object(cards, "_IMAGE_SLOTS", BoundedSemaphore(1)),
            patch.object(cards, "_IMAGE_TIMEOUT", 10),
            patch.object(cards, "monotonic", side_effect=[20, 20, 28.5]),
            patch.object(pycurl, "Curl", return_value=request),
            self.assertLogs(cards.__name__, level="WARNING"),
        ):
            self.assertIsNone(cards.download_image("https://example.invalid/image"))
            self.assertTrue(cards._IMAGE_SLOTS.acquire(blocking=False))
        self.assertEqual(options[pycurl.TIMEOUT_MS], 1500)
        request.close.assert_called_once()

    def test_image_download_concurrency(self):
        started, release = Barrier(3), Event()

        def fetch(*args, **kwargs):
            started.wait(5)
            release.wait(5)
            raise TimeoutError

        with (
            patch.object(cards, "_fetch_image", fetch),
            self.assertLogs(cards.__name__, level="WARNING"),
            ThreadPoolExecutor(max_workers=2) as pool,
        ):
            images = [pool.submit(cards.download_image, "https://example.invalid/image") for _ in range(2)]
            try:
                started.wait(5)
                self.assertFalse(cards._IMAGE_SLOTS.acquire(blocking=False))
            finally:
                release.set()
            for image in images:
                self.assertIsNone(image.result(timeout=5))

    def test_rejected_image_response_is_closed(self):
        request = MagicMock()
        request.getinfo.return_value = 404
        with (
            patch.object(pycurl, "Curl", return_value=request),
            patch.object(cards, "_thumbnail") as thumbnail,
            self.assertLogs(cards.__name__, level="WARNING"),
        ):
            self.assertIsNone(cards.download_image("https://example.invalid/image"))
        request.close.assert_called_once()
        thumbnail.assert_not_called()

    def test_image_pixel_limit_precedes_decode_and_render_lock(self):
        def fetch(url, path, _deadline):
            Image.new("RGB", (65, 64)).save(path, format=url)

        with (
            patch.object(cards, "_PIXEL_LIMIT", 4096),
            patch.object(cards, "_fetch_image", fetch),
            patch.object(Image.Image, "thumbnail") as resize,
            patch.object(cards, "RENDER_LOCK") as lock,
            patch.object(pixie, "read_image") as decode,
            self.assertLogs(cards.__name__, level="WARNING"),
        ):
            for fmt in ("PNG", "JPEG", "WEBP", "GIF", "BMP"):
                with self.subTest(fmt=fmt):
                    self.assertIsNone(cards.download_image(fmt))
        resize.assert_not_called()
        lock.__enter__.assert_not_called()
        decode.assert_not_called()

    def test_image_slots_and_file_released_after_failure(self):
        paths = []

        def fetch(url, path, _deadline):
            paths.append(path)
            if url == "bad":
                path.write_bytes(b"invalid")
            else:
                Image.new("RGBA", (1024, 512), (0, 255, 0, 128)).save(path)

        with (
            patch.object(cards, "_IMAGE_SLOTS", BoundedSemaphore(1)),
            patch.object(cards, "_fetch_image", fetch),
            self.assertLogs(cards.__name__, level="WARNING"),
        ):
            self.assertIsNone(cards.download_image("bad"))
            self.assertTrue(cards._IMAGE_SLOTS.acquire(blocking=False))
            cards._IMAGE_SLOTS.release()
            image = cards.download_image("good")
        self.assertEqual((image.width, image.height), (512, 256))
        self.assertAlmostEqual(image.get_color(0, 0).a, 128/255, places=2)
        self.assertFalse(any(path.exists() for path in paths))

    def test_rank_can_render_while_card_waits_for_avatar(self):
        started, release = Event(), Event()

        def delayed_fetch(*args, **kwargs):
            started.set()
            release.wait(10)
            raise TimeoutError

        config = Config(self.enterContext(TemporaryDirectory()), {"handler": "Hydro", "board_name": "OJ"})
        info = UserCardInfo("Hydro", "李华", avatar_url="https://example.invalid/photo")
        with (
            patch("peeper.api.get_handler") as handler,
            patch("peeper.views.user_card_layout._fetch_image", delayed_fetch),
            self.assertLogs("peeper.views.user_card_layout", level="WARNING"),
            ThreadPoolExecutor(max_workers=2) as pool,
        ):
            handler.return_value.__enter__.return_value.get_user.return_value = info
            card = pool.submit(generate_user_card, config, uid="1", theme="night")
            try:
                self.assertTrue(started.wait(3))
                rank = pool.submit(
                    render_daily, long_board(3), config, target=date.today(), mode="rank", theme="night"
                )
                self.assertGreater(rank.result(timeout=3).height, 0)
                self.assertFalse(card.done())
            finally:
                release.set()
            self.assertGreater(card.result(timeout=3).height, 0)

    def test_prefetch_only_applies_to_the_next_render(self):
        info = UserCardInfo("Hydro", "李华", avatar_url="first")
        layout = get_view("night", "user")(None, info)
        with patch("peeper.views.user_card_layout.download_image", return_value=None) as download:
            layout.load_images()
            layout.render()
            info.avatar_url = "second"
            layout.render()
        self.assertEqual([call.args[0] for call in download.call_args_list], ["first", "", "second", ""])

    def test_missing_theme_entry_uses_misc(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        for name, entry in (("board", "BoardView"), ("card", "UserCardView")):
            folder = root / name
            folder.mkdir()
            (folder / f"{name}.xml").write_text(
                f'<View name="{entry}"><Spacer height="3"/></View>', encoding="utf-8"
            )
        broken = root / "broken"
        broken.mkdir()
        (broken / "broken.xml").write_text("<Views>", encoding="utf-8")
        with self.assertLogs("peeper.registry", level="WARNING"):
            themes = discover_themes(root)
        self.assertNotIn("broken", themes)
        with patch.dict(THEMES, themes):
            self.assertEqual(set(THEMES["board"]), {"daily", "rank"})
            self.assertEqual(set(THEMES["card"]), {"user"})
            for theme, kind in (("board", "user"), ("card", "rank"), ("card", "daily")):
                self.assertIs(get_view(theme, kind), get_view("misc", kind))

    def test_verdict_rank_preserves_ties_in_one_pass(self):
        class Scores(dict):
            def keys(self):
                raise AssertionError("不应重新构造用户名列表")

        scores = Scores(a=(1, 7), b=(2, 7), c=(3, 5), d=(4, 5), e=(5, 2))
        rows = pack_verdict_rank_data(scores, "Wrong Answer", 3)
        self.assertEqual([(r["user"], r["rank"]) for r in rows], [("a", 1), ("b", 1), ("c", 3), ("d", 3)])

    def test_misc_image_nodes_match_previous_processing(self):
        root = ElementTree.parse(ROOT / "misc/misc.xml")
        source = pixie.Image(91, 32)
        source.fill(pixie.Color(0, 0, 1, 0.4))
        for y in range(source.height):
            source.set_color(y, y, pixie.Color(1, 1, 0, 1))
        accent = pixie.Color(0.12, 0.73, 0.95, 1)
        folder = Path(self.enterContext(TemporaryDirectory()))

        def png(image):
            path = folder / "tile.png"
            image.write_file(str(path))
            return path.read_bytes()

        for key in ("avatar", "icon"):
            node = root.find(f".//Image[@id='{key}']")
            node.attrib.pop("margin", None)
            image = inflate(ElementTree.tostring(node, encoding="unicode"), {key: source, "accent": accent})
            expected = (
                square_image(source, 176, 44, crop=False)
                if key == "avatar"
                else apply_tint(square_image(source, 44, crop=False), accent)
            )
            with self.subTest(key=key):
                self.assertEqual(png(image.render()), png(expected))
