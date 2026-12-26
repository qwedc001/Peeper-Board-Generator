"""离线验证旧快照、用户和题目的身份键以及去重复杂度。"""

from datetime import date
from unittest import TestCase
from unittest.mock import patch

from peeper.config import Config
from peeper.handlers.hydro import HydroHandler
from peeper.models import DailyJson, RankingData, SubmissionData, UserData
from peeper.statistics.board import build_board, generate_board_data
from peeper.statistics.ranking import pack_rank_data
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
                stats.total_board, [{"uid": "1", "user": "新名", "Accepted": (1, 1), "rank": 1}]
            )
            self.assertEqual(stats.first_ac_name, "新名")
            self.assertEqual(stats.first_ac.user.name, "旧名")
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

    def test_one_identity_across_rankings_first_ac_and_champion(self):
        first = submission("1", "旧名", "A", "A", at=1)
        submissions = [
            first,
            submission("2", "甲", "B", "B", at=2),
            submission("1", "甲", "C", "C", at=3),
        ]
        rankings = [
            RankingData(UserData("旧名", 1, 0), "11", "1", False),
            RankingData(UserData("甲", "2", 0), "10", "2", False),
            RankingData(UserData("甲 (UID 1)", "3", 0), "9", "3", False),
        ]
        expected = {"1": "甲 (UID 1)*", "2": "甲 (UID 2)", "3": "甲 (UID 1)"}
        for mode in ("full", "now", "rank"):
            daily = DailyJson(submissions, rankings)
            model = build_board(daily, date.today(), mode, "Accepted", 10, True)
            self.assertEqual({row["uid"]: row["user"] for row in model.rankings}, expected)
            if mode != "rank":
                stats = model.stats
                self.assertEqual([r["uid"] for r in stats.total_board], ["1", "2"])
                self.assertEqual([r["user"] for r in stats.top_five], [expected["1"], expected["2"]])
                self.assertIs(stats.first_ac, first)
                self.assertEqual(stats.first_ac_name, expected["1"])
                self.assertEqual(stats.play_of_the_oj_uid, "1")
                self.assertEqual(stats.play_of_the_oj, expected["1"])
        self.assertEqual(first.user.name, "旧名")
        self.assertEqual(rankings[0].user.name, "旧名")

    def test_rank_only_snapshot_disambiguates_names_without_submissions(self):
        rankings = [RankingData(UserData("甲", uid, 0), "10", "1", False) for uid in ("1", "2")]
        rows = pack_rank_data(rankings, 1, True)
        self.assertEqual([row["user"] for row in rows], ["甲 (UID 1)", "甲 (UID 2)"])
        self.assertEqual([row["rank"] for row in rows], [1, 1])

    def test_visible_names_disambiguate_whitespace_and_real_suffixes(self):
        names = ["甲  乙", "甲\t乙", "甲  乙   (UID 1)", "  保留  原文 "]
        rows = [submission(str(i), name, str(i), "题") for i, name in enumerate(names, 1)]
        board = generate_board_data(rows, "Accepted")
        self.assertEqual(
            [row["user"] for row in board.total_board],
            ["甲 乙 (UID 1)*", "甲 乙 (UID 2)", *names[2:]],
        )
        self.assertEqual([row.user.name for row in rows], names)

    def test_duplicate_rankings_share_the_best_record_before_cutoff_and_increment(self):
        rankings = [
            RankingData(UserData("旧名", 1, 0), "9", "3", False),
            RankingData(UserData("甲", "1", 0), "10", "1", False),
            RankingData(UserData("重复", 1, 0), "010", "1", True),
            RankingData(UserData("乙", "2", 0), "8", "4", False),
        ]
        daily = DailyJson([], rankings)
        model = build_board(daily, date.today(), "rank", "Accepted", 2, True)
        self.assertEqual(pack_rank_data(rankings, 2, True), model.rankings)
        self.assertEqual(
            [(r["uid"], r["user"], r["rank"]) for r in model.rankings], [("1", "甲", 1), ("2", "乙", 2)]
        )
        config = Config(
            ".", {"url": "https://example.invalid/", "exclude_uid": [], "exclude_reg_date": "2020-01-01"}
        )
        with patch("peeper.handlers.hydro.handler.load_snapshot", return_value=(daily, 1)):
            updated = HydroHandler(config).calculate_ranking([submission("1", "甲", "A", "题")])
        self.assertEqual(
            [(r.uid, r.accepted, r.rank) for r in updated], [("1", "11", "1"), ("2", "8", "2")]
        )
        self.assertIs(updated[0], rankings[1])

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
