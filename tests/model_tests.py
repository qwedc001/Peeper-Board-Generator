"""取数与排版互不依赖，这些用例不启动渲染器。"""

from datetime import date, datetime, timedelta
from decimal import Decimal
from unittest import TestCase
from unittest.mock import patch

from peeper.config import Config
from peeper.handlers.hydro import HydroHandler
from peeper.models import (
    DailyJson,
    RankingData,
    SubmissionData,
    UserData,
    UserProfileData,
)
from peeper.models.view import BoardViewDataModel, UserCardViewDataModel
from peeper.models.view.ranking import Omitted
from peeper.statistics.submission import get_most_popular_problem
from tests.rendering import long_board


def submission(uid="1", name="甲", pid="A", title="题目", at=10, verdict="Accepted", score=100):
    return SubmissionData(
        user=UserData(name=name, uid=uid, register_at=0),
        score=score,
        verdict=verdict,
        problem_id=pid,
        problem_name=title,
        at=at,
    )


def board(rows, rankings=(), **options):
    return BoardViewDataModel(data=DailyJson(submissions=rows, rankings=list(rankings)), target=date.today(), **options)


class TestIdentity(TestCase):
    def test_original_json_data_keyword_on_exported_models(self):
        user = {"name": "甲", "uid": "01"}
        ranked = {"user": user, "accepted": "1", "rank": "1", "unrated": False}
        sent = {"user": user, "score": 100, "verdict": "Accepted", "problem_name": "题", "at": 10}
        data = DailyJson.from_json(json_data={"submissions": [sent], "rankings": [ranked]})
        self.assertEqual(data.rankings, [RankingData.from_json(json_data=ranked)])
        self.assertEqual(data.submissions, [SubmissionData.from_json(json_data=sent)])
        self.assertEqual(data.rankings[0].user, UserData.from_json(json_data=user))
        self.assertEqual(data.submissions[0].user.uid, "01")

    def calculated(self, prior, rows):
        config = Config(
            {"handler": "Hydro", "id": "demo", "url": "https://example.invalid/", "exclude_reg_date": "2020-01-01"}
        )
        return HydroHandler(config).calculate_ranking(rows, prior, 1)

    def test_missing_problem_ids_never_collide_with_real_ids(self):
        entries = [
            {
                "user": {"name": "甲", "uid": 1},
                "score": 100,
                "verdict": "Accepted",
                "problem_name": title,
                "at": 10,
            }
            for title in ["P1", "P2", "P1"]
        ]
        data = DailyJson.from_json({"submissions": entries, "rankings": []})
        data.submissions.append(submission(pid="P1", title="第三题"))
        model = BoardViewDataModel(data=data, target=date.today())
        self.assertEqual(model.champion.value, 3)
        self.assertEqual(model.summary.total, 4)
        self.assertEqual(self.calculated(DailyJson(submissions=[], rankings=[]), data.submissions)[0].accepted, "3")

    def test_latest_names_do_not_rewrite_the_first_submission(self):
        rows = [
            submission("01", "旧名", "10", "旧标题", 1),
            submission("01", "新名", "10", "新标题", 2),
            submission("01", "新名", "10", "新标题", 3, "Wrong Answer"),
            submission("01", "旧名", "10", "旧标题", 1, "Wrong Answer"),
        ]
        for items in (rows, rows[::-1]):
            model = board(items)
            self.assertEqual(model.summary.users, 1)
            self.assertEqual(model.popular_problem, ("新标题", 1))
            self.assertEqual(
                (model.champion.user.uid, model.champion.user.name, model.champion.value), ("01", "新名", 1)
            )
            self.assertEqual(model.first_ac.user.name, "旧名")
            wa = board(items, verdict="Wrong Answer").champion
            self.assertEqual((wa.user.name, wa.first_at, wa.value), ("新名", 1, 2))

    def test_distinct_users_and_problems_can_share_names(self):
        rows = [submission("1", "同名", "1", "题"), submission("2", "同名", "2", "题")]
        model = board(rows)
        self.assertEqual(model.popular_problem, ("题", 1))
        self.assertEqual(model.summary.users, 2)
        self.assertTrue(model.tied_first)
        self.assertEqual([r.rank for r in model.daily_ranking.rows], [1, 1])
        rows = [
            *rows,
            submission("3", model.champion.user.text, "1", "题"),
            submission("2", "同名", "1", "题"),
        ]
        self.assertEqual(len({u.text for u in board(rows).names.values()}), 3)
        self.assertEqual(get_most_popular_problem(rows), ("题", 3))

    def test_one_identity_across_rankings_first_ac_and_champion(self):
        first = submission("1", "旧名", at=1)
        rows = [first, submission("2", "甲", "B", at=2), submission("1", "甲", "C", at=3)]
        rankings = [
            RankingData(user=UserData(name="旧名", uid=1, register_at=0), accepted="11", rank="1", unrated=False),
            RankingData(user=UserData(name="甲", uid="2", register_at=0), accepted="10", rank="2", unrated=False),
            RankingData(user=UserData(name="甲 (UID 1)", uid="3", register_at=0), accepted="9", rank="3", unrated=False),
        ]
        expected = {"1": "甲 (UID 1)*", "2": "甲 (UID 2)", "3": "甲 (UID 1)"}
        for mode in ("full", "now", "rank"):
            model = board(rows, rankings, mode=mode)
            self.assertEqual({row.user.uid: row.user.text for row in model.cumulative_ranking.rows}, expected)
            if mode != "rank":
                self.assertEqual([r.user.uid for r in model.daily_ranking.rows], ["1", "2"])
                self.assertIs(model.first_ac, first)
                self.assertIs(model.names[first.user.uid], model.champion.user)
                self.assertIs(model.leaders.rows[0].user, model.champion.user)
        self.assertEqual(first.user.name, "旧名")
        self.assertEqual(rankings[0].user.name, "旧名")

    def test_whitespace_and_real_suffixes(self):
        names = ["甲  乙", "甲\t乙", "甲  乙   (UID 1)", "  保留  原文 "]
        rows = [submission(str(i), name, at=i) for i, name in enumerate(names, 1)]
        self.assertEqual(
            [r.user.text for r in board(rows).daily_ranking.rows],
            ["甲 乙 (UID 1)*", "甲 乙 (UID 2)", *names[2:]],
        )
        self.assertEqual([row.user.name for row in rows], names)

    def test_duplicates_share_the_best_record_before_cutoff_and_increment(self):
        rankings = [
            RankingData(user=UserData(name="旧名", uid=1, register_at=0), accepted="9", rank="3", unrated=False),
            RankingData(user=UserData(name="甲", uid="1", register_at=0), accepted="10", rank="1", unrated=False),
            RankingData(user=UserData(name="重复", uid=1, register_at=0), accepted="010", rank="1", unrated=True),
            RankingData(user=UserData(name="乙", uid="2", register_at=0), accepted="8", rank="4", unrated=False),
        ]
        model = board([], rankings, mode="rank", limit=2)
        self.assertEqual(
            [(r.user.uid, r.user.text, r.rank) for r in model.cumulative_ranking.rows],
            [("1", "甲", 1), ("2", "乙", 2)],
        )
        updated = self.calculated(model.data, [submission()])
        self.assertEqual([(r.uid, r.accepted, r.rank) for r in updated], [("1", "11", "1"), ("2", "8", "2")])


class TestViewData(TestCase):
    def test_rate_uses_the_same_scale_on_card_and_board(self):
        for passed, total, expected in [(4, 5, "80.00"), (23, 160, "14.38")]:
            rows = [submission()] * passed + [submission(verdict="Wrong Answer", score=0)] * (total - passed)
            card = UserCardViewDataModel(
                data=UserProfileData(user=rows[0].user, platform_name="Hydro", submissions=tuple(rows))
            )
            self.assertEqual(dict(card.metrics)["AC 率"], expected)
            self.assertEqual(dict(board(rows).metrics)["通过率"], expected)

    def test_empty_denominator_and_zero_verdict_count_are_distinct(self):
        empty = board([], verdict="Wrong Answer")
        zero = board([submission()], verdict="Wrong Answer")
        self.assertEqual([value for _, value in empty.verdict_metrics], ["0"])
        self.assertEqual([value for _, value in zero.verdict_metrics], ["1", "0.00"])

        rows = [submission(verdict="Wrong Answer", score=0)] * 23 + [submission()] * 137
        self.assertEqual(board(rows, verdict="Wrong Answer").verdict_metrics[-1][1], "14.38")

    def test_rank_after_folded_tie_counts_hidden_players(self):
        rows = [submission(str(i), pid=pid) for i in range(10) for pid in ("A", "B")]
        rows.append(submission("10"))
        ranking = board(rows).daily_ranking.rows
        self.assertTrue(any(isinstance(row, Omitted) for row in ranking))
        self.assertEqual(ranking[-1].rank, 11)

    def test_no_accepted_submissions_keeps_all_hours(self):
        model = board([submission(verdict=v, score=0) for v in ("Wrong Answer", "Unknown Error")])
        self.assertEqual(len(model.hourly), 24)
        self.assertEqual(sum(slot.total for slot in model.hourly), 2)
        self.assertFalse(any(slot.accepted for slot in model.hourly))
        self.assertIsNone(model.first_ac)
        self.assertEqual(model.breakdown, ["1WA", "1其他"])

    def test_expensive_properties_are_lazy_and_per_snapshot(self):
        rows = [submission()]
        with patch("peeper.models.view.board.summarize") as summarize:
            rank = board(rows, mode="rank")
            self.assertEqual(rank.columns, 1)
            self.assertIsNone(rank.daily_ranking)
            summarize.assert_not_called()
            full = board(rows, mode="full")
            self.assertIs(full.summary, full.summary)
            summarize.assert_called_once_with(rows)
            self.assertIs(full.daily_ranking, full.daily_ranking)
            _ = board([]).summary
            self.assertEqual(summarize.call_count, 2)

    def test_card_daily_metrics_exclude_recent_history(self):
        recent = submission(title="往日提交", at=1)
        user = UserData(name="甲", uid="1", register_at=0, status="UID: 1, 注册于 2020", description="一行\n\n二行")
        profile = UserProfileData(
            user=user, platform_name="Hydro", rating=Decimal("1234.50"), rank=25, solved=0, recent_submissions=(recent,)
        )
        card = UserCardViewDataModel(data=profile)
        self.assertEqual((card.rating, card.rank), ("1234.50", "No. 25"))
        self.assertEqual(card.timeline, ["UID 1 · 注册于 2020"])
        self.assertEqual(
            dict(card.metrics), {"通过题目": "0", "今日提交": "0", "平均分数": "—", "AC 率": "—"}
        )
        self.assertEqual(card.sections[0].verdicts, ["Accepted"])
        self.assertEqual(card.sections[1].lines, ["一行", "二行"])
        self.assertIn("往日提交", card.sections[0].lines[0])
        zero = UserCardViewDataModel(
            data=UserProfileData(
                user=user, platform_name="Hydro", submissions=(submission(verdict="Wrong Answer", score=0),)
            )
        )
        self.assertEqual(dict(zero.metrics)["AC 率"], "0.00")
        self.assertEqual(dict(zero.metrics)["平均分数"], "0.00")

    def test_hourly_peak_and_unknown_verdict_denominator(self):
        t = datetime.combine(date.today(), datetime.min.time())
        rows = [
            submission(at=int((t + timedelta(hours=h)).timestamp()), verdict=v)
            for h, v in [(2, "Accepted"), (2, "Accepted"), (17, "Cancelled"), (17, "Wrong Answer")]
        ]
        model = board(rows, verdict="Wrong Answer")
        self.assertEqual(model.breakdown, ["2AC", "1WA", "1其他"])
        self.assertEqual(model.summary.share("Wrong Answer"), 0.25)
        self.assertEqual(model.short_note, "WA · 共 1 次提交 · 占全部提交的 25.00%")
        self.assertEqual(board([], verdict="Wrong Answer").short_note, "WA · 共 0 次提交")
        self.assertEqual(model.tables, [("WA 排行榜", model.daily_ranking)])
        self.assertEqual(len(model.hourly), 24)
        self.assertEqual(model.hourly[2].accepted, 2)
        self.assertEqual((model.peak_hour.hour, model.peak_hour.rate), (17, 0))
        self.assertIsNone(model.cumulative_ranking)
        self.assertIsNone(board([]).peak_hour)

    def test_same_second_winners_are_tied(self):
        model = board([submission("1"), submission("2")], mode="full")
        self.assertTrue(model.tied_first_time)
        self.assertIn("并列第一", dict(model.details)["卷王判定"][0])

    def test_summary_keeps_tied_leaders_and_distinguishes_first_ac(self):
        rows = [submission(str(i), "同名", at=i) for i in range(1, 13)]
        full = board(rows[::-1], mode="full")
        self.assertEqual(full.feature.user.uid, "1")
        self.assertEqual(full.feature.detail, "过题 1 道")
        details = dict(full.details)
        self.assertIn("卷王判定", details)
        leaders = details["过题 Top 5"]
        self.assertEqual(len(leaders), 11)
        self.assertEqual(leaders[-1], "另有 2 人并列")
        self.assertIs(leaders[0].user, full.feature.user)
        self.assertTrue(leaders[0].user.ambiguous)
        now = board(rows)
        self.assertEqual(now.feature.label, "今日最速通过")
        self.assertEqual(dict(now.details)["首过题目"], ["题目"])
        self.assertFalse(board(rows, mode="rank").details)
        self.assertFalse(board([]).details)

    def test_history_and_estimate_notes(self):
        data = long_board(1)
        today = date.today()
        data.estimated = True
        self.assertIn("估算", BoardViewDataModel(data=data, target=today).note)
        self.assertIn("估算", BoardViewDataModel(data=data, target=today).short_note)
        data.fallback_at = datetime(2025, 1, 2, 0, 4)
        previous = BoardViewDataModel(data=data, target=today - timedelta(days=5), mode="full")
        self.assertIn("往期", previous.title)
        self.assertIn("2025-01-02 00:04", previous.note)
        self.assertIn("累计排名取自次日快照 · 2025-01-02 00:04", previous.short_note)
        self.assertIn("估算", previous.short_note)
        self.assertIn("估算", previous.note)
        empty = DailyJson(submissions=[], rankings=[])
        empty.estimated = True
        self.assertFalse(BoardViewDataModel(data=empty, target=today).note)

    def test_columns_follow_visible_rows(self):
        for count, cols in [(0, 1), (14, 1), (15, 2), (29, 2), (30, 3), (100, 3)]:
            with self.subTest(count=count):
                data = long_board(count)
                table = BoardViewDataModel(data=data, target=date.today(), mode="rank", limit=100).cumulative_ranking
                self.assertEqual(table.columns, cols)
                self.assertEqual(sum(map(len, table.chunks)), count)
                self.assertTrue(all(0 < table.fraction(row) <= 1 for row in table.rows))
                if count:
                    self.assertEqual(table.fraction(table.rows[0]), 1)

    def test_fold_before_column_selection_and_preserve_cutoff_ties(self):
        for n, limit, hidden in ((5, 10, 0), (6, 10, 2), (4, 5, 0), (5, 5, 1), (30, 10, 26)):
            start = 4 if limit == 5 else 0
            data = long_board(start + n)
            for row in data.rankings[start:]:
                row.accepted = "1"
            table = BoardViewDataModel(data=data, target=date.today(), mode="rank", limit=limit).cumulative_ranking
            self.assertEqual(sum(row.count for row in table.rows if isinstance(row, Omitted)), hidden)
            self.assertEqual(table.columns, 1)
            self.assertEqual(table.omitted, 0)

    def test_stars_do_not_displace_scored_users(self):
        data = long_board(200)
        for i, row in enumerate(data.rankings):
            row.unrated = i % 2 == 0
        for show in (True, False):
            model = BoardViewDataModel(data=data, target=date.today(), mode="rank", limit=100, show_unrated=show)
            table = model.cumulative_ranking
            self.assertEqual(len(table.rows), 100)
            self.assertEqual(table.omitted, 100 if show else 0)
            self.assertEqual([r.rank for r in table.rows], list(range(1, 101)))

    def test_rank_limit_keeps_ties_and_their_omission_marker(self):
        for count in (2, 9):
            data = long_board(99 + count)
            for item in data.rankings[99:]:
                item.accepted = "1"
            table = BoardViewDataModel(data=data, target=date.today(), mode="rank", limit=100).cumulative_ranking
            tied = [r for r in table.rows if not isinstance(r, Omitted) and r.rank == 100]
            self.assertEqual([r.user.uid for r in tied], [str(99 + i) for i in range(min(4, count))])
            self.assertEqual(sum(r.count for r in table.rows if isinstance(r, Omitted)), max(0, count - 4))
            self.assertEqual(table.omitted, 0)

    def test_interleaved_stars_do_not_split_tied_ranks(self):
        data = long_board(628)
        for i, row in enumerate(data.rankings[4:]):
            row.accepted = "1"
            row.unrated = i % 5 == 4
        for limit, expected in ((5, ["4", "5", "6", "7"]), (10, ["4", "5", "626", "627"])):
            table = BoardViewDataModel(data=data, target=date.today(), mode="rank", limit=limit).cumulative_ranking
            rated = [row for row in table.rows if not row.unrated]
            self.assertEqual(
                [r.user.uid for r in rated if not isinstance(r, Omitted) and r.rank == 5], expected
            )
            self.assertEqual([r.count for r in rated if isinstance(r, Omitted)], [496])
            self.assertEqual(
                sum(r.count if isinstance(r, Omitted) else 1 for r in table.rows if r.unrated), 124
            )
            self.assertEqual(table.omitted, 0)
            self.assertLessEqual(len(table.rows), 16)

    def test_full_daily_ranking_is_not_truncated_at_one_hundred(self):
        rows = [submission(str(i), f"选手{i}", str(j)) for i in range(101) for j in range(101 - i)]
        for mode in ("now", "full"):
            table = board(rows, mode=mode).daily_ranking
            self.assertEqual([r.rank for r in table.rows], list(range(1, 102)))
            self.assertEqual(table.rows[-1].user.uid, "100")
            self.assertEqual(table.omitted, 0)
