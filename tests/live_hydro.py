"""Explicit opt-in integration check. May submit real Hydro refresh tasks."""

import json
import os
import tempfile
import unittest
from pathlib import Path

from peeper import generate_full, generate_now, generate_user_card
from peeper.config import Config
from peeper.handlers.hydro import HydroHandler
from peeper.handlers.hydro.user import fetch_user


def first_hydro(path):
    for board in json.loads(Path(path).read_text(encoding="utf-8")):
        if board.get("handler") == "Hydro":
            return Config(board)
    raise ValueError("配置文件中没有 Hydro 榜单")


@unittest.skipUnless(os.getenv("PEEPER_LIVE_CONFIG"), "Set PEEPER_LIVE_CONFIG to a Hydro config file")
class TestLiveHydro(unittest.TestCase):
    def test_live_board(self):
        cfg = first_hydro(os.environ["PEEPER_LIVE_CONFIG"])
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.check_board(cfg, root, os.getenv("PEEPER_LIVE_UID"))

    def check_board(self, cfg, root, uid):
        with HydroHandler(cfg) as handler:
            handler.begin_session()
            config = Config(cfg.options, render=cfg.render, asset_root=root, storage=cfg.storage, session=handler.session)
            self.assertGreater(generate_full(config).width, 0)
            for verdict in ("AC", "WA"):
                self.assertGreater(generate_now(config, verdict=verdict).width, 0)
            if uid:
                user = fetch_user(handler, uid)
                self.assertTrue(user.qq)
                self.assertGreater(generate_user_card(config, uid=uid).width, 0)
