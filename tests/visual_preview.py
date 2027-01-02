"""Render offline preview images for visual review.

Run this file or its test from the IDE. Images are written to preview/offline/.
No Hydro site, local configuration or network request is required.
"""

import sys
import unittest
from datetime import date, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from peeper import render_daily, render_user_card
from peeper.config import Config
from peeper.models import DailyJson, RankingData, UserData
from studio.samples import SITE, sample_input, presets
from tests.rendering import long_board, sample_board

OUTPUT = ROOT / "preview" / "offline"
THEMES = ("misc", "press", "horizon", "garden")


def unrated_board() -> DailyJson:
    """打星行、打星省略条和并列省略条各有一组，便于检查颜色与折叠。"""
    rows = [
        RankingData(
            user=UserData(name=f"李华_{i:02}", uid=str(i), register_at=0),
            accepted=str(100 - i),
            rank=str(i + 1),
            unrated=True,
        )
        for i in range(10)
    ]
    rows += [
        RankingData(
            user=UserData(name=f"梨花_{i:02}", uid=str(100 + i), register_at=0), accepted="80", rank="1", unrated=False
        )
        for i in range(10)
    ]
    return DailyJson(submissions=[], rankings=rows)


class VisualPreviewTests(unittest.TestCase):
    def test_render_theme_previews(self):
        OUTPUT.mkdir(parents=True, exist_ok=True)
        card, _ = sample_input(presets()["用户名片"])
        yesterday = date.today() - timedelta(days=1)
        board = sample_board(yesterday)
        with TemporaryDirectory() as work_dir:
            config = Config({"board_name": SITE})
            for theme in THEMES:
                images = {
                    f"board-full-{theme}.png": render_daily(
                        board,
                        config,
                        target=yesterday,
                        mode="full",
                        theme=theme,
                    ),
                    f"board-rank-{theme}.png": render_daily(
                        long_board(30),
                        config,
                        target=date.today(),
                        mode="rank",
                        theme=theme,
                    ),
                    f"board-unrated-{theme}.png": render_daily(
                        unrated_board(),
                        config,
                        target=date.today(),
                        mode="rank",
                        limit=10,
                        theme=theme,
                    ),
                    f"card-{theme}.png": render_user_card(card, config, theme=theme),
                }
                for name, image in images.items():
                    path = OUTPUT / name
                    image.write_file(path)
                    self.assertGreater(image.width, 0)
                    print(f"Preview: {path}")


if __name__ == "__main__":
    unittest.main()
