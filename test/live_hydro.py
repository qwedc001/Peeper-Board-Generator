"""Explicit opt-in integration check. May submit real Hydro refresh tasks."""

import os
import shutil
import tempfile
import unittest
from pathlib import Path

from peeper import generate_full, generate_now, generate_user_card
from peeper.config import Config, Configs
from peeper.handlers.hydro import HydroHandler
from peeper.handlers.hydro.user import fetch_user

ROOT = Path(__file__).resolve().parents[1]


def first_hydro(path):
    for cfg in Configs(path).get_configs():
        if cfg.handler == "Hydro":
            return cfg
    raise ValueError("配置文件中没有 Hydro 榜单")


@unittest.skipUnless(os.getenv("PEEPER_LIVE_CONFIG"), "Set PEEPER_LIVE_CONFIG to a Hydro config file")
class TestLiveHydro(unittest.TestCase):
    def test_live_board(self):
        cfg = first_hydro(os.environ["PEEPER_LIVE_CONFIG"])
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (root / "data").mkdir()
        for name in ("logo.png", "tips.json"):
            shutil.copy(ROOT / "data" / name, root / "data")
        config = Config(str(root), cfg.get_config().copy())
        with HydroHandler(config) as handler:
            handler.begin_session()
            handler.reload_all()
            self.assertGreater(generate_full(handler.config).width, 0)
            for verdict in ("AC", "WA"):
                self.assertGreater(generate_now(handler.config, verdict=verdict).width, 0)
            uid = config.get_config().get("test", {}).get("user", {}).get("uid")
            if uid:
                user = fetch_user(handler.config, str(uid))
                self.assertTrue(user.qq)
                self.assertGreater(generate_user_card(handler.config, uid=str(uid)).width, 0)
