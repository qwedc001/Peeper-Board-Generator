"""Synthetic Hydro responses. No local config, credentials or network required."""

import json
import random
import tempfile
import time
import unittest
from datetime import datetime, timedelta
from io import BytesIO
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit

import requests
from PIL import Image

from peeper.config import Config
from peeper.storage import FileStorage, MemoryStorage

ROOT = Path(__file__).resolve().parents[1]


def configured(cfg: Config, **changes) -> Config:
    values = cfg.options.model_dump(exclude_unset=True) | cfg.render.model_dump(exclude_unset=True)
    return Config(values | changes, session=cfg.session, storage=cfg.storage, asset_root=cfg.asset_root)


class OfflineHydro(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (self.root / "data").mkdir()
        self.values = {
            "id": "demo",
            "board_name": "Offline OJ",
            "handler": "Hydro",
            "url": "https://hydro.invalid/",
            "credentials": {"uname": "fixture", "password": "fixture"},
            "exclude_uid": [],
            "exclude_reg_date": "2000-01-01",
        }
        self.config = Config(self.values, asset_root=self.root, storage=MemoryStorage())
        self.scripts = []
        self.paths = []
        self.jitter = random.Random(185)
        self.records = []
        midnight = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
        self.midnight = midnight.astimezone()
        self.today = midnight.date()
        self.yesterday = self.today - timedelta(days=1)
        for day in (midnight, midnight - timedelta(days=1)):
            for uid, status in [(2, 2), (3, 1), (2, 1)]:
                self.records.append(
                    {
                        "uid": uid,
                        "pid": 1,
                        "lang": "py",
                        "judgeAt": day.isoformat(),
                        "status": status,
                        "score": 100 if status == 1 else 0,
                    }
                )

        def send(session, request, **kwargs):
            response = requests.Response()
            response.status_code = 200
            response.encoding = "utf-8"
            response.url = request.url
            response.request = request
            body = self.respond(session, request)
            if not isinstance(body, (str, bytes)):
                body = json.dumps(body)
            response.raw = BytesIO(body if isinstance(body, bytes) else body.encode())
            if not kwargs.get("stream"):
                _ = response.content
            return response

        def fetch_image(url, _deadline):
            request = requests.Request("GET", url).prepare()
            return BytesIO(self.respond(None, request))

        self.enterContext(patch("peeper.rendering.assets._fetch_image", fetch_image))
        self.enterContext(patch.object(requests.Session, "send", send))

    def configs(self):
        """同一场景分别验证客户端内存和文件快照。"""
        for store in (MemoryStorage(), FileStorage(self.root / "snapshots")):
            self.paths.clear()
            self.scripts.clear()
            yield self.config.copy(storage=store)

    def respond(self, session, request):
        url = urlsplit(request.url)
        self.assertEqual(url.hostname, "hydro.invalid")
        path = url.path
        self.paths.append(path)
        if path == "/login":
            session.cookies.update({"sid": "mock", "sid.sig": "mock"})
            return {}
        if path == "/favicon-96x96.png":
            icon = BytesIO()
            Image.new("RGB", (16, 16), "navy").save(icon, format="PNG")
            return icon.getvalue()
        self.assertEqual(request.headers.get("Cookie"), "sid=mock;sid.sig=mock;")
        if path == "/manage/script":
            script = json.loads(request.body)["id"]
            self.scripts.append(script)
            return {"rid": script}
        if path in ("/record/rp", "/record/problemStat"):
            # Simulate variable refresh latency without relying on timing for correctness.
            time.sleep(self.jitter.uniform(0.002, 0.015))
            return {"rdoc": {"status": 1}}
        users = {
            str(uid): {"_id": uid, "uname": name, "regat": "2021-01-01T00:00:00Z"}
            for uid, name in [(2, "Alice"), (3, "Bob")]
        }
        if path == "/record":
            return {
                "rdocs": self.records if url.query.endswith("page=1") else [],
                "udict": users,
                "pdict": {"1": {"title": "A+B"}},
            }
        if path == "/ranking":
            first = url.query == "page=1"
            if request.headers.get("Accept") == "application/json":
                return {"udocs": list(users.values()) if first else []}
            if not first:
                return '<div class="nothing-icon"></div>'
            rows = "".join(
                f'<tr><td class="col--rank">{rank}</td><td class="col--ac">{12 - rank}</td>'
                f'<td class="col--user"><span><a class="user-profile-name" href="/user/{uid}">'
                "</a></span></td></tr>"
                for rank, uid in enumerate(users, 1)
            )
            return f'<table class="data-table"><tbody>{rows}</tbody></table>'
        if path == "/user/2":
            return (
                '<div class="media__body profile-header__main"><h1>Alice</h1>'
                "<p>解决了 11 道题目 RP: 123 No. 1</p></div>"
                '<a data-tooltip="复制QQ号" data-copy="MTIzNDU2"></a>'
            )
        self.fail(f"Unexpected request: {request.url}")
