"""Render offline preview images for visual review.

Run this file or its test from the IDE. Images are written to preview/offline/.
No Hydro site, local configuration or network request is required.
"""

import shutil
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
from peeper.models import DailyJson, RankingData, UserCardInfo, UserCardSection, UserData
from test.misc_layout_tests import sample_board
from test.rendering import long_board

OUTPUT = ROOT / "preview" / "offline"
THEMES = ("misc", "press", "night", "garden")


def unrated_board() -> DailyJson:
    """打星行、打星省略条和并列省略条各有一组，便于检查颜色与折叠。"""
    rows = [
        RankingData(UserData(f"星标用户{i}", str(i), 0), str(100 - i), str(i + 1), True)
        for i in range(10)
    ]
    rows += [
        RankingData(UserData(f"并列用户{i}", str(100 + i), 0), "80", "1", False)
        for i in range(10)
    ]
    return DailyJson([], rows)


class VisualPreviewTests(unittest.TestCase):
    def test_render_theme_previews(self):
        OUTPUT.mkdir(parents=True, exist_ok=True)
        card = UserCardInfo(
            "Hydro",
            "李华 / Li Hua",
            rating="1842",
            rank="No. 1",
            social=["邮箱 lihua@example.org"],
            timeline=["UID 17"],
            metrics=[
                ("通过题目", "170"),
                ("昨日提交", "12"),
                ("平均分数", "58.33"),
                ("AC 率", "41.67%"),
            ],
            sections=[
                UserCardSection("最近提交", ["甲", "乙", "丙"]),
                UserCardSection("用户描述", ["一", "二"]),
            ],
        )
        with TemporaryDirectory() as work_dir:
            data = Path(work_dir) / "data"
            data.mkdir()
            shutil.copy(ROOT / "data/tips.json", data / "tips.json")
            config = Config(work_dir, {"board_name": "Preview Online Judge"})
            for theme in THEMES:
                images = {
                    f"board-full-{theme}.png": render_daily(
                        sample_board(),
                        config,
                        target=date.today() - timedelta(days=1),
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
