"""主题编辑器使用本地快照和内存草稿，无需浏览器或网络。"""

import json
import struct
from datetime import datetime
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
from peeper.themes import get_view
from studio.__main__ import MAX_BODY, Handler, StudioServer
from studio.preview import preview, theme_entries
from studio.samples import sample_input, presets
from studio.workspace import ConflictError, Workspace


def context(data):
    model, inputs = sample_input(data)
    kind = "user" if data.get("mode") == "card" else "daily"
    return get_view("misc", kind).bind(model, inputs).values


class TestStudio(TestCase):
    @classmethod
    def setUpClass(cls):
        _, cls.files = Workspace().snapshot()
        cls.samples = presets()

    def test_theme_smoke(self):
        for theme in ("misc", "horizon", "press", "garden"):
            for name in ("今日榜", "用户名片"):
                with self.subTest(theme=theme, sample=name):
                    result = preview(self.files, theme, self.samples[name], {})
                    self.assertTrue(result["png"].startswith(b"\x89PNG"))

    def test_simplified_and_raw_samples_preserve_millisecond_order(self):
        users = [{"uid": uid, "name": uid, "accepted": 1} for uid in ("1", "2")]
        rows = [
            {"uid": "1", "problem_id": 1, "problem": "A", "time": "10:00:00.100", "verdict": "AC"},
            {"uid": "2", "problem_id": 1, "problem": "A", "time": "10:00:00.200", "verdict": "AC"},
        ]
        sample = {"mode": "full", "date": "2026-01-21", "users": users, "submissions": rows}
        raw = {
            "date": sample["date"], "mode": "full", "rankings": [],
            "submissions": [
                {
                    "user": {"uid": row["uid"], "name": row["uid"]}, "score": 100,
                    "problem_id": row["problem_id"], "problem_name": row["problem"], "verdict": "Accepted",
                    "at": datetime.fromisoformat(sample["date"] + "T" + row["time"]).timestamp(),
                }
                for row in rows
            ],
        }
        expected, _ = sample_input(raw)
        preview_board, _ = sample_input(sample)
        self.assertEqual(preview_board.data.submissions, expected.data.submissions)
        self.assertEqual(preview_board.champion.user.uid, "1")
        self.assertFalse(preview_board.tied_first_time)

    def test_presets_match_the_documented_views(self):
        today = context(self.samples["今日榜"])["board"]
        wa = context(self.samples["WA 榜"])["board"]
        self.assertEqual(wa.data.submissions, today.data.submissions)
        self.assertEqual((today.summary.users, today.summary.total, wa.summary.verdicts[wa.verdict]), (9, 40, 10))
        self.assertEqual(context(self.samples["昨日全榜"])["board"].columns, 2)
        self.assertEqual(context(self.samples["三栏排名"])["board"].columns, 3)

        card = context(self.samples["用户名片"])["card"]
        rows = [row for row in today.data.submissions if row.user.uid == "1001"]
        self.assertEqual(card.handle, "李华")
        self.assertEqual(card.handle, rows[0].user.name)
        self.assertEqual(len(rows), 8)
        self.assertEqual(dict(card.metrics)["今日提交"], str(len(rows)))
        self.assertEqual(dict(card.metrics)["AC 率"], "62.50")
        latest = sorted(rows, key=lambda row: row.at, reverse=True)[:5]
        self.assertEqual(card.sections[0].verdicts, [row.verdict for row in latest])

    def test_presets_use_placeholder_data(self):
        for name, data in self.samples.items():
            with self.subTest(sample=name):
                self.assertEqual(data["source"], "YOUR Online Judge")
                if data["mode"] == "card":
                    self.assertEqual(data["platform_name"], data["source"])
                    self.assertEqual(data["handle"], "李华")
                    continue
                users = {row["uid"]: row["name"] for row in data["users"]}
                self.assertEqual(len(users), len(data["users"]))
                for row in data["submissions"]:
                    self.assertIn(row["uid"], users)
                    self.assertRegex(row["problem"], r"^示例题 [A-M]$")
        card = self.samples["用户名片"]
        self.assertEqual(card["social"], ["邮箱 lihua@example.invalid"])
        self.assertIn("UID 1001", card["timeline"][0])
        self.assertTrue(all(line.startswith("示例题 ") for line in card["sections"][0]["lines"]))

    def layout(self, body, css=""):
        """单独验证检查器的布局映射，不依赖内置主题的文案和元素层次。"""
        template = (
            f"{{% set canvas_width = 480 %}}<html><head><style>{css}</style></head><body>{body}</body></html>"
        )
        return preview({"demo/board.html": template}, "demo", self.samples["今日榜"], {})

    def test_png_matches_production_renderer_for_same_inputs(self):
        config = Config({"board_name": "Offline"})
        for theme, name in (
            ("misc", "今日榜"),
            ("garden", "用户名片"),
            ("horizon", "三栏排名"),
            ("press", "空榜"),
        ):
            with self.subTest(theme=theme):
                data = self.samples[name]
                model, inputs = sample_input(data)
                kind = "user" if data["mode"] == "card" else "daily"
                with patch.object(renderer, "_context", return_value=inputs):
                    expected = renderer.render(get_view(theme, kind), config, model)
                result = preview(self.files, theme, data, {})
                self.assertEqual(result["png"], expected.data)

    def test_workspace_uses_the_effective_theme_options(self):
        files = self.files | {"minimal/board.html": "<h1>Demo</h1>"}
        entries = theme_entries(files)
        self.assertEqual(entries["minimal"]["board.html"]["options"], ())
        self.assertEqual(entries["minimal"]["user_card.html"], entries["misc"]["user_card.html"])
        self.assertEqual(entries["minimal"]["user_card.html"]["options"], ("accent_color",))
        self.assertEqual(entries["horizon"]["board.html"]["options"], ("sky_time",))
        self.assertEqual(entries["misc"]["board.html"]["options"], ("gradient", "reverse"))
        self.assertEqual(set(theme_entries({"minimal/board.html": ""})["minimal"]), {"board.html"})

    def test_missing_entry_uses_misc_only_for_a_known_theme(self):
        for entry, sample in (("board", "用户名片"), ("user_card", "今日榜")):
            with self.subTest(entry=entry):
                files = self.files | {f"new/{entry}.html": self.files[f"horizon/{entry}.html"]}
                data = self.samples[sample]
                self.assertEqual(preview(files, "new", data, {}), preview(files, "misc", data, {}))
        with self.assertRaisesRegex(ValueError, "未知主题"):
            preview(self.files, "missing", self.samples["今日榜"], {})

    def test_scaled_boards_report_positions_in_output_pixels(self):
        def render():
            result = self.layout("<header>缩放</header>", "header { height: 500px; margin: 40px }")
            header = html.fromstring(result["html"]).find(".//header")
            return result, result["boxes"][header.get("data-studio")][4:]

        original, reference = render()
        with patch("peeper.rendering.engine._MAX_PIXELS", 100_000):
            result, bounds = render()
        ratio = result["ratio"]
        self.assertLess(ratio, 1)
        self.assertEqual(result["width"], round(original["width"] * ratio))
        self.assertEqual(struct.unpack_from(">II", result["png"], 16), (result["width"], result["height"]))
        for actual, css in zip(bounds, reference, strict=True):
            self.assertAlmostEqual(actual, css * ratio, delta=1)

    def test_inline_text_gets_its_own_run_without_extending_to_the_whole_heading(self):
        result = self.layout("<h2><span>标题</span></h2>")
        label = html.fromstring(result["html"]).xpath("//h2/span")[0]
        boxes = result["boxes"]
        heading = boxes[label.getparent().get("data-studio")]
        span = boxes[label.get("data-studio")]
        self.assertEqual(heading[4], span[4])
        self.assertLess(span[6], heading[6])
        self.assertGreater(span[7], 0)

    def test_hidden_siblings_and_pseudo_elements_do_not_shift_rotated_boxes(self):
        result = self.layout(
            "<header><span>隐藏</span></header><section>旋转</section>",
            'header::before { content: "x"; } span { display: none; } section { transform: rotate(30deg); }',
        )
        doc = html.fromstring(result["html"])
        hidden = doc.find(".//span")
        self.assertNotIn(hidden.get("data-studio"), result["boxes"])
        section = doc.find(".//section")
        box = result["boxes"][section.get("data-studio")]
        self.assertAlmostEqual(box[1], 0.5)
        self.assertAlmostEqual(box[2], -0.5)
        self.assertTrue(all(length > 0 for length in box[6:]))
        self.assertNotIn("matrix(1,0,", result["html"])

    def test_edits_are_transient_and_failed_edits_are_recoverable(self):
        data = self.samples["用户名片"]
        key = "misc/user_card.css"
        base = preview(self.files, "misc", data, {})
        edited = {key: self.files[key] + "\n.card { background: #123456; }"}
        draft = preview(self.files, "misc", data, edited)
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

    def test_external_workspace_never_imports_python_or_edits_installed_templates(self):
        before = Workspace().snapshot()
        (self.file.parent / "__init__.py").write_text("raise RuntimeError('must not run')")
        board = self.file.parent / "board.html"
        board.write_text("{% set canvas_width = 480 %}<h1>{{ board.title }}</h1>")
        files = self.workspace.snapshot()[1]
        self.assertEqual(set(files), {"demo/board.css", "demo/board.html"})
        self.assertTrue(preview(files, "demo", presets()["今日榜"], {})["png"].startswith(b"\x89PNG"))
        self.workspace.save("demo/board.html", files["demo/board.html"], "draft")
        self.assertEqual(board.read_text(), "draft")
        self.assertEqual(Workspace().snapshot(), before)
        with self.assertRaises(NotADirectoryError):
            Workspace(self.root / "missing")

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
