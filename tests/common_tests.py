import argparse
import json
import os
import tempfile
import unittest
from datetime import date, datetime, timedelta

from peeper import ErrorCode, PeeperError, generate_user_card, get_daily, render_daily
from peeper.cli.parser import parse_full_date
from peeper.config import Config, Configs
from peeper.models import DailyJson, DailySnapshot
from peeper.models.view import BoardViewDataModel
from peeper.storage import FileStorage
from peeper.utils import rand_tips
from tests.offline_hydro import OfflineHydro


class TestSearch(OfflineHydro):
    def test_fuzzy(self):
        image = generate_user_card(self.config, name="Alic")
        self.assertIn("/user/2", self.paths)
        self.assertGreater(image.width, 0)

    def test_uid(self):
        image = generate_user_card(self.config, uid="2")
        self.assertIn("/user/2", self.paths)
        self.assertGreater(image.height, 0)

    def test_rand_tips(self):
        self.assertTrue(rand_tips(self.config))


# 单个 configs json 内可以包含多个 OJ 的配置，这里放一份用于测试的最小样例
MULTI_CONFIG_FIXTURE = [
    {
        "handler": "Hydro",
        "url": "http://example.com/",
        "id": "group-a",
        "board_name": "Group A Board",
    },
    {
        "handler": "Hydro",
        "url": "http://example.com/",
        "id": "group-b",
        "board_name": "Group B Board",
    },
]


class TestCLI(unittest.TestCase):
    # 对于群聊机器人的 configs 结构： configs 本身的 json 名称可以为群聊id，每个id里可以访问多个OJ
    def test_multiple_configs(self):
        filenames = ['test1.json', 'test2.json']
        data_dir = self.enterContext(tempfile.TemporaryDirectory())
        for file in filenames:
            config_path = os.path.join(data_dir, file)
            with open(config_path, "w", encoding="utf-8") as fixture:
                json.dump(MULTI_CONFIG_FIXTURE, fixture, ensure_ascii=False, indent=2)
            configs = Configs(config_path).get_configs()
            self.assertGreater(len(configs), 0, f"No configs found in {file}")
            for cfg in configs:
                self.assertIn('handler', cfg.get_config(), f"Handler not found in {file}")
                self.assertIn('url', cfg.get_config(), f"URL not found in {file}")


class TestCacheFreshTime(unittest.TestCase):
    """只看与榜单日对应的排名采集时间。修改文件时间不影响历史排名选择。"""

    DAY = date(2026, 7, 25)
    MIDNIGHT = datetime(2026, 7, 26).astimezone()

    def setUp(self):
        self.store = FileStorage(self.enterContext(tempfile.TemporaryDirectory()))
        self.config = Config({
            "handler": "Hydro", "exclude_uid": [], "exclude_reg_date": "2000-01-01",
            "url": "https://example.org/", "id": "history", "board_name": "Cache Test Board",
        }, storage=self.store)

    def observe(self, moment):
        self.store.write_snapshot(self.config.board_key, DailySnapshot(self.DAY, DailyJson([], []), moment))

    def test_fresh_time_is_capture_time_including_window_edges(self):
        for delta in (timedelta(hours=-4), timedelta(0), timedelta(minutes=5), timedelta(hours=4)):
            with self.subTest(delta=delta):
                self.observe(self.MIDNIGHT + delta)
                path = self.store.snapshot_path(self.config.board_key, self.DAY)
                os.utime(path, (1, 1))
                daily = get_daily(self.config, self.DAY, cache_only=True)
                if delta > timedelta(0):
                    self.assertEqual(daily.fallback_at, self.MIDNIGHT + delta)
                    self.assertIsNone(daily.snapshot_at)
                else:
                    self.assertEqual(daily.snapshot_at, self.MIDNIGHT + delta)
                    self.assertIsNone(daily.fallback_at)

    def test_stale_cache_without_following_snapshot_is_unusable(self):
        for delta in (timedelta(hours=-4, seconds=-1), timedelta(hours=4, seconds=1), timedelta(days=1)):
            with self.subTest(delta=delta):
                self.observe(self.MIDNIGHT + delta)
                path = self.store.snapshot_path(self.config.board_key, self.DAY)
                os.utime(path, (self.MIDNIGHT.timestamp(), self.MIDNIGHT.timestamp()))
                with self.assertRaises(PeeperError) as caught:
                    get_daily(self.config, self.DAY, cache_only=True)
                self.assertEqual(caught.exception.code, ErrorCode.CACHE_MISS)

    def test_missing_snapshot_does_not_create_files(self):
        with self.assertRaises(PeeperError) as caught:
            get_daily(self.config, self.DAY, cache_only=True)
        self.assertEqual(caught.exception.code, ErrorCode.CACHE_MISS)
        self.assertEqual(list(self.store.root.iterdir()), [])

    def test_falls_back_to_next_day_cache(self):
        self._write_daily(self.DAY, self.MIDNIGHT - timedelta(hours=6), {"alice": 5, "bob": 3})
        following = self.MIDNIGHT + timedelta(hours=5)
        self._write_daily(self.DAY + timedelta(days=1), following, {"alice": 7, "bob": 3, "carol": 1})
        daily = get_daily(self.config, self.DAY, cache_only=True)
        model = BoardViewDataModel(daily, self.DAY, mode="full", show_unrated=False)
        self.assertIsNone(daily.snapshot_at)
        self.assertEqual(daily.fallback_at, following)
        self.assertEqual([row.user.name for row in model.cumulative_ranking.rows], ["alice", "bob", "carol"])
        self.assertEqual(len(daily.submissions), 2)
        self.assertIn("次日", model.note)
        self.assertGreater(render_daily(daily, self.config, target=self.DAY, mode="full").width, 0)
        original = self.store.read_snapshot(self.config.board_key, self.DAY)
        self.assertEqual(len(original.data.rankings), 2)

    def _write_daily(self, day: date, moment: datetime, accepted: dict[str, int]):
        users = list(accepted)
        submissions = [{
            "user": {"name": name, "uid": str(idx + 1), "register_at": 0},
            "score": 100, "verdict": "Accepted", "problem_id": f"p{idx}",
            "problem_name": f"Problem {idx}", "at": datetime.combine(day, datetime.min.time()).timestamp() + idx,
        } for idx, name in enumerate(users)]
        rankings = [{
            "user": {"name": name, "uid": str(idx + 1), "register_at": 0},
            "accepted": str(cnt), "rank": str(idx + 1), "unrated": False,
        } for idx, (name, cnt) in enumerate(accepted.items())]
        daily = DailyJson.from_json({"submissions": submissions, "rankings": rankings})
        self.store.write_snapshot(self.config.board_key, DailySnapshot(day, daily, moment))


class TestParseFullDate(unittest.TestCase):
    """--full 的日期参数在解析阶段校验并规范化"""

    def test_normalize_date(self):
        self.assertEqual(parse_full_date("2026-9-1"), "2026-09-01")

    def test_bare_full_keeps_const(self):
        self.assertEqual(parse_full_date(""), "")

    def test_invalid_date(self):
        for value in ("2026-7-5x", "2026-13-01", "昨天"):
            with self.subTest(value=value):
                self.assertRaises(argparse.ArgumentTypeError, parse_full_date, value)


if __name__ == '__main__':
    unittest.main()
