"""主题编辑器使用本地快照和内存草稿，无需浏览器或网络。"""

import json
import os
import struct
from http.client import HTTPMessage
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from jinja2 import TemplateSyntaxError, UndefinedError
from lxml import html

from peeper.config import Config
from peeper.rendering import renderer
from studio.__main__ import MAX_BODY, Handler, StudioServer
from studio.preview import preview
from studio.samples import context, presets
from studio.workspace import ConflictError, Workspace


class TestStudio(TestCase):
    @classmethod
    def setUpClass(cls):
        _, cls.files = Workspace().snapshot()
        cls.samples = presets()

    def test_all_presets_produce_measurable_layouts(self):
        for theme in ("misc", "night", "press", "garden"):
            for sample, data in self.samples.items():
                with self.subTest(theme=theme, sample=sample):
                    result = preview(self.files, theme, data, {})
                    entry = "user_card" if data["mode"] == "card" else "board"
                    self.assertIn(f"{theme}/{entry}.css", result["used"])
                    self.assertIn("shared/base.css", result["used"])
                    self.assertGreater(result["height"], 0)
                    self.assertEqual(
                        struct.unpack_from(">II", result["png"], 16), (result["width"], result["height"])
                    )
                    doc = html.fromstring(result["html"])
                    keys = doc.xpath("//body//*[@data-studio]/@data-studio")
                    self.assertCountEqual(keys, result["boxes"])
                    article = doc.find(".//article")
                    self.assertEqual(
                        result["boxes"][article.get("data-studio")][4:],
                        (32, 32, result["width"] - 64, result["height"] - 64),
                    )

    def test_png_matches_production_renderer_for_same_inputs(self):
        config = Config(self.enterContext(TemporaryDirectory()), {"board_name": "Offline"})
        for theme, name in (
            ("misc", "今日榜"),
            ("garden", "用户名片"),
            ("night", "三栏排名"),
            ("press", "空榜"),
        ):
            with self.subTest(theme=theme):
                data = self.samples[name]
                values = context(data)
                model = values.get("card") or values["board"]
                entry = "user_card" if "card" in values else "board"
                with patch.object(renderer, "_context", return_value=values):
                    expected = renderer.render(f"{theme}/{entry}.html", config, model)
                result = preview(self.files, theme, data, {})
                self.assertEqual(result["png"], expected.data)

    def test_missing_entry_uses_misc_only_for_a_known_theme(self):
        for entry, sample in (("board", "用户名片"), ("user_card", "今日榜")):
            with self.subTest(entry=entry):
                files = self.files | {f"new/{entry}.html": self.files[f"night/{entry}.html"]}
                data = self.samples[sample]
                self.assertEqual(preview(files, "new", data, {}), preview(files, "misc", data, {}))
        with self.assertRaisesRegex(ValueError, "未知主题"):
            preview(self.files, "missing", self.samples["今日榜"], {})

    def test_scaled_boards_report_positions_in_output_pixels(self):
        with patch("peeper.rendering.engine._MAX_PIXELS", 490_000):
            result = preview(self.files, "night", self.samples["今日榜"], {})
        ratio = result["ratio"]
        self.assertLess(ratio, 1)
        self.assertEqual(result["width"], round(1336 * ratio))
        self.assertEqual(struct.unpack_from(">II", result["png"], 16), (result["width"], result["height"]))
        header = html.fromstring(result["html"]).find(".//header")
        bounds = result["boxes"][header.get("data-studio")][4:]
        for actual, css in zip(bounds, (128, 124, 1080, 266), strict=True):
            self.assertAlmostEqual(actual, css * ratio, delta=0.1)

    def test_inline_text_gets_its_own_run_without_extending_to_the_whole_heading(self):
        result = preview(self.files, "press", self.samples["今日榜"], {})
        label = html.fromstring(result["html"]).xpath("//h2/span")[0]
        boxes = result["boxes"]
        heading = boxes[label.getparent().get("data-studio")]
        span = boxes[label.get("data-studio")]
        self.assertEqual(label.text_content(), "今日最速通过")
        self.assertEqual(heading[4], span[4])
        self.assertLess(span[6], heading[6])
        self.assertGreater(span[7], 0)

    def test_hidden_siblings_and_pseudo_elements_do_not_shift_rotated_boxes(self):
        key = "night/board.css"
        css = (
            self.files[key]
            + """
            header::before { content: "x"; }
            header .skyline { display: none; }
            .features { transform: rotate(30deg); }
        """
        )
        result = preview(self.files, "night", self.samples["今日榜"], {key: css})
        doc = html.fromstring(result["html"])
        hidden = doc.xpath('//*[@class="skyline"]')[0]
        self.assertNotIn(hidden.get("data-studio"), result["boxes"])
        section = doc.xpath('//*[@class="features"]')[0]
        box = result["boxes"][section.get("data-studio")]
        self.assertAlmostEqual(box[1], 0.5)
        self.assertAlmostEqual(box[2], -0.5)
        self.assertEqual(box[6:], (1080, 146))
        self.assertNotIn("matrix(1,0,", result["html"])

    def test_edits_are_transient_and_failed_edits_are_recoverable(self):
        data = self.samples["用户名片"]
        key = "misc/user_card.css"
        base = preview(self.files, "misc", data, {})
        edited = {key: self.files[key] + "\n.card { padding-top: 174px; }"}
        draft = preview(self.files, "misc", data, edited)
        self.assertEqual(draft["height"], base["height"] + 30)
        self.assertNotEqual(draft["png"], base["png"])
        self.assertEqual(struct.unpack_from(">II", draft["png"], 16), (draft["width"], draft["height"]))
        with self.assertRaises(TemplateSyntaxError):
            preview(self.files, "misc", data, {"shared/base.html": "{% if %}"})
        with self.assertRaises(UndefinedError):
            preview(self.files, "misc", data, {"shared/base.html": "{{ missing_field }}"})
        self.assertEqual(preview(self.files, "misc", data, {}), base)

    def test_data_is_escaped_and_raw_snapshots_are_accepted(self):
        data = dict(self.samples["用户名片"], handle="<script>alert(1)</script>")
        page = preview(self.files, "misc", data, {})["html"]
        self.assertIn("&lt;script&gt;", page)
        self.assertNotIn("<script>", page)
        rows = [{"uid": "001", "user_name": "小林", "rank": "1", "accepted": "60", "unrated": False}]
        values = context({"mode": "rank", "rankings": rows, "submissions": []})
        self.assertEqual(values["board"].cumulative_ranking.rows[0].user.uid, "001")
        self.assertEqual(context(self.samples["WA 榜"])["board"].alias, "WA")
        self.assertEqual(context(self.samples["昨日全榜"])["board"].day, "昨日")

    def test_card_images_are_local_and_bounded(self):
        base = self.samples["用户名片"]
        image = context(base)["avatar"]
        self.assertTrue(image.startswith("data:image/png;base64,"))
        self.assertEqual(context(dict(base, logo=image))["logo"], image)
        with self.assertRaisesRegex(ValueError, "本地"):
            context(dict(base, avatar="https://example.org/avatar.png"))

    def test_reject_unknown_files_and_bad_fields(self):
        with self.assertRaises(ValueError):
            preview(self.files, "misc", self.samples["空榜"], {"../other.css": "body {}"})
        with self.assertRaisesRegex(ValueError, "UID"):
            context(dict(self.samples["今日榜"], users=[]))
        with self.assertRaisesRegex(ValueError, "主题色"):
            context(dict(self.samples["精简名片"], accent_color="bad-color"))
        with self.assertRaisesRegex(ValueError, "编号"):
            context(dict(self.samples["今日榜"], gradient=0))


class TestWorkspace(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.workspace = Workspace(self.root)
        self.name = "demo/board.css"
        self.file = self.root / self.name
        self.file.parent.mkdir()
        self.file.write_bytes(b"header {}\r\n")

    def test_revision_save_conflict_and_newlines(self):
        old, files = self.workspace.snapshot()
        self.workspace.save(self.name, files[self.name], "header { color: red; }\n")
        self.assertEqual(self.file.read_bytes(), b"header { color: red; }\r\n")
        self.assertNotEqual(self.workspace.snapshot()[0], old)
        with self.assertRaises(ConflictError):
            self.workspace.save(self.name, files[self.name], "old draft")
        self.assertEqual(self.file.read_bytes(), b"header { color: red; }\r\n")
        self.assertEqual(list(self.file.parent.iterdir()), [self.file])

    def test_only_existing_theme_sources_are_editable(self):
        (self.file.parent / "private.py").write_text("private")
        (self.file.parent / ".hidden.html").touch()
        if os.name == "posix":
            (self.file.parent / "link.css").symlink_to(self.file)
        self.assertEqual(list(self.workspace.snapshot()[1]), [self.name])
        for path in ("demo/new.css", "demo/link.css", "demo/private.py", "../board.css", str(self.file)):
            with self.subTest(path=path), self.assertRaises(ValueError):
                self.workspace.save(path, "header {}\n", "changed")

    def test_server_host_matches_browser_default_port(self):
        for port, host in ((80, "127.0.0.1"), (8765, "127.0.0.1:8765")):
            with (
                self.subTest(port=port),
                patch("studio.__main__.ThreadingHTTPServer.__init__", return_value=None),
                patch.object(StudioServer, "server_port", port, create=True),
            ):
                self.assertEqual(StudioServer(port, self.workspace).host, host)

    def test_http_rejects_cross_origin_writes_before_handling_input(self):
        # 直接喂给请求处理器，离线测试不绑定端口。
        host = "127.0.0.1:8765"
        body = json.dumps({"name": self.name, "original": "header {}\n", "content": "p {}"}).encode()
        for name, origin, mime, length, status in (
            ("other", "http://" + host, "application/json", len(body), 403),
            (host, "https://example.org", "application/json", len(body), 403),
            (host, "http://" + host, "text/plain", len(body), 403),
            (host, "http://" + host, "application/json", MAX_BODY + 1, 413),
            (host, "http://" + host, "application/json", len(body), 200),
            (host, "http://" + host, "application/json", len(body), 409),
        ):
            handler = Handler.__new__(Handler)
            handler.server = SimpleNamespace(host=host, workspace=self.workspace)
            handler.headers = HTTPMessage()
            handler.headers["Host"] = name
            handler.headers["Origin"] = origin
            handler.headers["Content-Type"] = mime
            handler.headers["Content-Length"] = str(length)
            handler.path = "/save"
            handler.rfile = BytesIO(body)
            with patch.object(handler, "_send") as response:
                handler.do_POST()
            self.assertEqual(response.call_args.kwargs.get("status", 200), status)
            if status in (403, 413):
                self.assertEqual(self.file.read_bytes(), b"header {}\r\n")
