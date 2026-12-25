"""离线验证旧快照、用户和题目的身份键以及去重复杂度。"""

from unittest import TestCase
from unittest.mock import patch

from peeper.config import Config
from peeper.handlers.hydro import HydroHandler
from peeper.models import DailyJson, SubmissionData, UserData
from peeper.statistics.board import generate_board_data
from peeper.statistics.submission import get_most_popular_problem, rank_by_verdict


def submission(uid, name, pid, title, at=10, verdict="Accepted"):
    return SubmissionData(UserData(name, uid, 0), 100, verdict, pid, title, at)


class TestSubmissionIdentity(TestCase):
    def test_old_snapshot_uses_titles_without_colliding_with_ids(self):
        rows = [
            {
                "user": {"name": "甲", "uid": "1"},
                "score": 100,
                "verdict": "Accepted",
                "problem_name": name,
                "at": 10,
            }
            for name in ["P1", "P2", "P1"]
        ]
        daily = DailyJson.from_json({"submissions": rows, "rankings": []})
        daily.submissions.append(submission("1", "甲", "P1", "第三题"))
        board = generate_board_data(daily.submissions, "Accepted")
        self.assertEqual(board.total_board[0]["Accepted"], (10, 3))
        self.assertEqual(board.total_submits, 4)
        config = Config(
            ".",
            {
                "url": "https://example.invalid/",
                "exclude_uid": [],
                "exclude_reg_date": "2020-01-01",
            },
        )
        with patch(
            "peeper.handlers.hydro.handler.load_snapshot",
            return_value=(DailyJson([], []), 1),
        ):
            rankings = HydroHandler(config).calculate_ranking(daily.submissions)
        self.assertEqual(rankings[0].accepted, "3")

    def test_renamed_user_and_problem_keep_their_ids(self):
        rows = [
            submission("1", "旧名", "10", "旧标题", 1),
            submission("1", "新名", "10", "新标题", 2),
            submission("1", "新名", "10", "新标题", 3, "Wrong Answer"),
            submission("1", "旧名", "10", "旧标题", 1, "Wrong Answer"),
        ]
        for items in (rows, rows[::-1]):
            stats = generate_board_data(items, "Accepted")
            self.assertEqual(stats.users_submitted, 1)
            self.assertEqual(stats.popular_problem, ("新标题", 1))
            self.assertEqual(
                stats.total_board, [{"user": "新名", "Accepted": (1, 1), "rank": 1}]
            )
            self.assertEqual(rank_by_verdict(items)["Wrong Answer"], {"新名": (1, 2)})

    def test_distinct_users_and_problems_can_share_names(self):
        rows = [submission("1", "同名", "1", "题"), submission("2", "同名", "2", "题")]
        stats = generate_board_data(rows, "Accepted")
        self.assertEqual(stats.popular_problem, ("题", 1))
        self.assertEqual(stats.users_submitted, 2)
        self.assertEqual([r["rank"] for r in stats.total_board], [1, 1])
        labels = [r["user"] for r in stats.total_board]
        self.assertEqual(len(set(labels)), 2)
        rows.append(submission("3", labels[0], "1", "题"))
        self.assertEqual(len(rank_by_verdict(rows)["Accepted"]), 3)
        rows.append(submission("2", "同名", "1", "题"))
        self.assertEqual(get_most_popular_problem(rows), ("题", 3))

    def test_no_linear_membership_scan_per_submission(self):
        class Key(str):
            comparisons = 0
            __hash__ = str.__hash__

            def __eq__(self, other):
                Key.comparisons += 1
                return super().__eq__(other)

        rows = [submission(Key(str(i)), Key(str(i)), "1", "题") for i in range(100)]
        self.assertEqual(get_most_popular_problem(rows), ("题", 100))
        self.assertLess(Key.comparisons, 500)
        Key.comparisons = 0
        self.assertEqual(len(rank_by_verdict(rows)["Accepted"]), 100)
        self.assertLess(Key.comparisons, 500)
