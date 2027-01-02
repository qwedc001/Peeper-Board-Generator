"""Public model and configuration boundaries, independent of an OJ account."""

import json
import unittest
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Literal
from unittest.mock import patch

from pydantic import ValidationError

from peeper import (
    Config,
    DailyJson,
    ErrorCode,
    HandlerConfig,
    Peeper,
    PeeperError,
    RenderConfig,
    UserCardInfo,
    UserData,
    get_daily,
    render_daily,
    render_user_card,
)
from peeper.handlers import BasicHandler
from peeper.handlers.hydro import HydroConfig, HydroHandler
from peeper.models import DailySnapshot
from peeper.registry import HANDLERS
from peeper.storage import BoardKey, FileStorage, InstanceKey


class TestConfigModels(unittest.TestCase):
    def test_offline_without_platform_or_storage(self):
        with patch.dict(HANDLERS, clear=True), patch("peeper.storage.MemoryStorage", side_effect=AssertionError):
            cfg = RenderConfig(board_name="Demo", remote_images=False)
            data = DailyJson(submissions=[], rankings=[])
            self.assertGreater(Peeper(cfg).render_daily(data, target=date.today()).width, 0)
            self.assertGreater(render_daily(data, cfg, target=date.today()).height, 0)
            card = render_user_card(
                UserCardInfo(platform_name="Demo", handle="Alice"), RenderConfig(remote_images=False)
            )
            self.assertTrue(card.data.startswith(b"\x89PNG"))
            with self.assertRaises(PeeperError) as error:
                render_daily(data, RenderConfig(), target=date.today())
            self.assertEqual(error.exception.code, ErrorCode.INVALID_ARGUMENT)

    def test_other_platform_has_no_hydro_or_render_requirements(self):
        class Contest(HandlerConfig):
            handler: Literal["Contest"]
            contest_id: int

        class Demo(BasicHandler):
            config_model = Contest

            def get_daily(self, target, *, cache_only=False):
                return DailyJson(submissions=[], rankings=[], estimated=self.options.contest_id == 123)

        with patch.dict(HANDLERS, Contest=Demo):
            options = Contest(handler="Contest", id="demo", contest_id=123)
            self.assertTrue(get_daily(options, date.today()).estimated)
            self.assertTrue(Peeper(options).get_daily(date.today()).estimated)
            with self.assertRaisesRegex(PeeperError, "contest_id"):
                Peeper({"handler": "Contest", "id": "demo", "contest_id": True}).get_daily(date.today())

    def test_strict_types_and_secret_redaction(self):
        options = dict(handler="Hydro", id="demo", url="https://demo.invalid")
        for bad in (
            {"submission_page_limit": True},
            {"refresh_timeout": float("inf")},
            {"submit_page_limit": 3},
            {"exclude_reg_date": "2025-02-29"},
        ):
            with self.subTest(bad=bad), self.assertRaises(ValidationError):
                HydroConfig(**options, **bad)
        for url in ("nourl", "https://demo.invalid:bad"):
            with self.assertRaises(ValidationError):
                HydroConfig(**dict(options, url=url))
            with self.assertRaisesRegex(PeeperError, "url"):
                Config(dict(options, url=url))
        with self.assertRaises(ValidationError):
            RenderConfig(remote_images="false")
        secret = "fixture-secret"
        with self.assertRaisesRegex(PeeperError, "credentials.uname") as error:
            Config(dict(options, credentials={"password": secret}))
        self.assertNotIn(secret, str(error.exception.__cause__))
        cfg = HydroConfig(**options, credentials={"uname": "demo", "password": secret})
        self.assertNotIn(secret, repr(cfg))
        self.assertNotIn(secret, cfg.model_dump_json())
        with patch.object(HydroHandler, "login") as login, HydroHandler(Config(cfg)) as handler:
            handler.begin_session()
            login.assert_called_once_with({"uname": "demo", "password": secret})
            self.assertNotIn("session", handler.config.options.model_dump())
        login.return_value.close.assert_called_once()

    def test_render_input_is_validated_once_and_detached(self):
        raw = {"remote_images": False}
        client = Peeper(raw)
        raw["remote_images"] = True
        with self.assertRaises(ValidationError):
            client.config.render.remote_images = True
        with patch("peeper.rendering.renderer.download_image") as fetch:
            client.render_user_card(
                UserCardInfo(platform_name="Demo", handle="Alice", avatar_url="https://example.invalid/photo")
            )
            fetch.assert_not_called()
        with self.assertRaisesRegex(PeeperError, "remote_image"):
            Peeper({"remote_image": False})

    def test_platform_and_render_models_can_be_combined(self):
        platform = HydroConfig(handler="Hydro", id="demo", url="https://example.invalid")
        render = RenderConfig(board_name="Demo", remote_images=False)
        for invalid in (False, {"remote_image": False}):
            with self.assertRaisesRegex(PeeperError, "RenderConfig"):
                Config(platform, render=invalid)
        client = Peeper(Config(platform, render=render))
        self.assertEqual(client.config.options, platform)
        self.assertEqual(client.config.render, render)
        with self.assertRaisesRegex(PeeperError, "test"):
            Config({"handler": "Hydro", "id": "demo", "url": platform.url, "test": {}})

    def test_exclusion_list_is_detached_and_read_only(self):
        ids = [1, 2]
        site = HydroConfig(handler="Hydro", id="demo", url="https://example.invalid", exclude_uid=ids)
        ids.clear()
        self.assertEqual(site.exclude_uid, (1, 2))
        self.assertEqual(site.model_dump(mode="json")["exclude_uid"], [1, 2])
        with self.assertRaises(ValidationError):
            HydroConfig(handler="Hydro", id="demo", url=site.url, exclude_uid=[True])

    def test_example_config(self):
        for item in json.loads(Path("examples/config.json").read_text()):
            config = Config(item)
            self.assertEqual(config.render.board_name, item["board_name"])
            self.assertEqual(config.options.id, item["id"])

    def test_model_constructor_and_snapshot_compatibility(self):
        self.assertEqual(UserData(name="Alice", uid=1, register_at=0).uid, "1")
        with self.assertRaises(TypeError):
            DailyJson([], [])
        now = datetime.now(timezone.utc)
        with self.assertRaises(TypeError):
            DailySnapshot(now.date(), [], [], now)
        obj = DailySnapshot(day=now.date(), submissions=[], rankings=[], captured_at=now)
        self.assertEqual(DailySnapshot.from_json(obj.to_json()), obj)
        self.assertEqual(DailySnapshot.model_validate_json(obj.model_dump_json()), obj)
        corrupt = obj.to_json()
        corrupt["rankings"] = [
            {"user": {"uid": 1, "name": "Alice", "register_at": 0}, "accepted": "1", "rank": "1", "unrated": False}
        ]
        with self.assertRaises(ValueError):
            DailySnapshot.from_json(corrupt)

    def test_storage_identifiers_match_pre_migration_files(self):
        store = FileStorage("history")
        board = BoardKey(handler="Hydro", url="https://demo.invalid/", board_id="demo", namespace="test")
        instance = InstanceKey(handler="Hydro", instance_id="https://demo.invalid")
        self.assertEqual(
            store.snapshot_path(board, date.today()).parent.name,
            "73984258e345e08a1f675f6240ac09108f81d0e6777bf51a34faf7540d165fb9",
        )
        self.assertEqual(
            store.state_path(instance).stem, "b3af6723d341a81d7d171bf34233194d5ba235a8339fa40f03957a665614d44d"
        )
