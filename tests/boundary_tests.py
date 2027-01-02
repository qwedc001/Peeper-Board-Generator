"""Offline contract tests for recovery, publication, data ordering and public entry points."""

import itertools
import json
import tempfile
import unittest
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from unittest.mock import patch

from peeper import ErrorCode, PeeperError, generate_rank, generate_user_card, get_daily, render_daily
from peeper.handlers.hydro import HydroHandler
from peeper.handlers.hydro.errors import HydroErrorCode
from peeper.handlers.hydro.refresh import HydroRefresh
from peeper.handlers.hydro.submission import fetch_submissions
from peeper.models import DailyJson, SubmissionData, UserData
from peeper.models.view import BoardViewDataModel
from peeper.statistics.submission import get_first_ac
from peeper.utils.storage import atomic_json
from tests import live_hydro
from tests.offline_hydro import OfflineHydro, configured
from tests.refresh_tests import HTTP, config, reply


class TestRecovery(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.owner = HydroHandler(config(self.root, "a", refresh_timeout=0))
        self.other = HydroHandler(config(self.root, "b", refresh_timeout=0))
        self.storage = self.owner.config.storage
        self.midnight = datetime.combine(date.today(), time.min).astimezone()
        self.enterContext(
            patch(
                "requests.Session.send", side_effect=AssertionError("unexpected HTTP")
            )
        )

    def pending(self):
        with (
            patch(HTTP, side_effect=[reply(rid="abc"), reply(rdoc={"status": 20})]),
            self.assertRaises(PeeperError) as caught,
        ):
            self.owner.reload_all(("rp",))
        self.assertEqual(caught.exception.detail_code, HydroErrorCode.REFRESH_TIMEOUT)

    def test_domain_takeover(self):
        self.pending()
        with patch(HTTP, return_value=reply(rdoc={"status": 1})) as http:
            self.other.reload_all(("rp",))
            self.other.reload_all(("rp",))
        http.assert_called_once()
        self.assertEqual(http.call_args.args[0], "https://example.org/d/a/record/abc")

    def test_different_origin_must_not_receive_cookies(self):
        self.pending()
        cfg = self.other.config
        cfg = configured(cfg, url="https://alias.invalid/d/b/")
        cfg = configured(cfg, instance_id=self.owner.instance_id)
        self.other = HydroHandler(cfg)
        with (
            patch(HTTP, return_value=reply(rdoc={"status": 1})) as http,
            self.assertRaises(PeeperError),
        ):
            self.other.reload_all(("rp",))
        http.assert_not_called()
        self.assertEqual(self.storage.read_state(self.owner.instance_key)["rp"]["status"], "running")

    def test_resume_across_midnight(self):
        previous = self.midnight - timedelta(seconds=1)
        for stamp, reuse in [
            (previous.astimezone(UTC).isoformat(), False),
            (self.midnight.astimezone(UTC).isoformat(), True),
        ]:
            with self.subTest(stamp=stamp):
                self.storage.write_state(
                    self.owner.instance_key,
                    {
                        "rp": {
                            "status": "running",
                            "source_url": self.owner.url,
                            "started_at": previous.timestamp() - 10,
                            "record_id": "old",
                        }
                    },
                )
                responses = [
                    reply(rdoc={"status": 1, "judgeAt": stamp}),
                    reply(rid="new"),
                    reply(rdoc={"status": 1}),
                ]
                with patch(HTTP, side_effect=responses) as http:
                    self.owner.reload_all(("rp",))
                    self.owner.reload_all(("rp",))
                self.assertEqual(http.call_count, 1 if reuse else 3)
                if not reuse:
                    self.assertEqual(http.call_args_list[1].kwargs["json"]["id"], "rp")

    def test_malformed_status_is_not_success_or_a_reason_to_repost(self):
        self.pending()
        for rdoc in [{"status": True}, {"status": 1.0}, {"status": 999}, {}, None]:
            with (
                self.subTest(rdoc=rdoc),
                patch(HTTP, return_value=reply(rdoc=rdoc)) as http,
            ):
                with self.assertRaises(PeeperError) as caught:
                    self.owner.reload_all(("rp",))
                self.assertEqual(
                    caught.exception.detail_code, HydroErrorCode.REFRESH_UNKNOWN
                )
                self.assertEqual(
                    http.call_args.args[0], "https://example.org/d/a/record/abc"
                )
                self.assertEqual(
                    self.storage.read_state(self.owner.instance_key)["rp"]["status"], "running"
                )

    def test_bad_state_fails_closed_before_http(self):
        for entry in [
            None,
            [],
            {"status": "running"},
            {"status": "completed", "completed_at": "bad"},
            {"status": "undated", "record_id": "old"},
            {"status": "undated", "record_id": "old", "observed_at": False},
        ]:
            with self.subTest(entry=entry), patch(HTTP) as http:
                self.storage.write_state(self.owner.instance_key, {"rp": entry})
                with self.assertRaises(PeeperError) as caught:
                    self.owner.reload_all(("rp",))
                self.assertEqual(caught.exception.code, ErrorCode.CACHE_IO)
                http.assert_not_called()

    def test_failed_resume_can_be_retried_from_original_domain(self):
        self.pending()
        with patch(HTTP, side_effect=PeeperError(ErrorCode.AUTH, "denied")) as http:
            with self.assertRaises(PeeperError):
                self.other.reload_all(("rp",))
            self.assertEqual(
                http.call_args.args[0], "https://example.org/d/a/record/abc"
            )
        with patch(HTTP, return_value=reply(rdoc={"status": 1})) as http:
            self.owner.reload_all(("rp",))
            self.assertEqual(http.call_count, 1)
            self.assertEqual(http.call_args.kwargs["method"], "get")

    def test_partial_recovery_does_not_repeat_other_script(self):
        yesterday = self.midnight - timedelta(hours=1)
        self.storage.write_state(
            self.owner.instance_key,
            {
                "problemStat": {
                    "status": "completed",
                    "completed_at": self.midnight.timestamp(),
                },
                "rp": {
                    "status": "running",
                    "record_id": "old",
                    "source_url": self.owner.url,
                    "started_at": yesterday.timestamp(),
                },
            },
        )
        with patch(
            HTTP,
            side_effect=[
                reply(rdoc={"status": 1, "judgeAt": yesterday.isoformat()}),
                reply(rid="new"),
                reply(rdoc={"status": 1}),
            ],
        ) as http:
            self.owner.reload_all()
            self.other.reload_all()
        self.assertEqual(
            [c.kwargs["json"]["id"] for c in http.call_args_list if "json" in c.kwargs],
            ["rp"],
        )

    def test_invalid_record_id_cannot_be_polled_or_reposted(self):
        with patch(HTTP, return_value=reply(rid=True)) as http:
            for _ in range(2):
                with self.assertRaises(PeeperError) as caught:
                    self.owner.reload_all(("rp",))
                self.assertEqual(
                    caught.exception.detail_code, HydroErrorCode.REFRESH_UNKNOWN
                )
            http.assert_called_once()

    def test_independent_instances_do_not_inherit_legacy_refresh(self):
        legacy = self.root / "data/reload_cache.json"
        stamp = self.midnight.timestamp()
        atomic_json(legacy, {self.owner.url: {"problemStat": stamp, "rp": stamp}})
        original = legacy.read_bytes()
        for domain in ("a", "b"):
            with self.subTest(domain=domain), HydroHandler(
                config(self.root, domain, instance_id=f"independent-{domain}")
            ) as handler:
                refresh = HydroRefresh(handler)
                self.assertEqual(refresh._load(), {})
                self.assertIsNone(self.storage.read_state(handler.instance_key))
                with patch(HTTP, side_effect=[
                    reply(rid="1"), reply(rdoc={"status": 1}),
                    reply(rid="2"), reply(rdoc={"status": 1}),
                ]) as http:
                    handler.reload_all()
                    handler.reload_all()
                submitted = [c.kwargs["json"]["id"] for c in http.call_args_list if "json" in c.kwargs]
                self.assertEqual(submitted, ["problemStat", "rp"])
        self.assertEqual(legacy.read_bytes(), original)
        self.assertEqual(HydroRefresh(self.other)._load(), {})

    def test_no_implicit_import_of_an_unrelated_legacy_file(self):
        legacy = self.root / "data/reload_cache.json"
        legacy.parent.mkdir(exist_ok=True)
        legacy.write_text("{", encoding="utf-8")
        self.assertEqual(HydroRefresh(self.owner)._load(), {})


class TestPublication(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.path = self.root / "cache.json"

    def test_failed_publication_leaves_no_partial_write(self):
        atomic_json(self.path, {"version": 1})
        for operation in ("fsync", "replace"):
            with (
                self.subTest(operation=operation),
                patch("os." + operation, side_effect=OSError),
            ):
                with self.assertRaises(PeeperError) as caught:
                    atomic_json(self.path, {"version": 2})
                self.assertEqual(caught.exception.code, ErrorCode.CACHE_IO)
                self.assertEqual(json.loads(self.path.read_text()), {"version": 1})
                self.assertEqual(list(self.root.iterdir()), [self.path])


class TestContracts(OfflineHydro):
    def test_first_ac_is_order_independent_and_input_is_unchanged(self):
        def row(name, stamp, verdict="Accepted"):
            return SubmissionData(
                user=UserData(name=name, uid=name, register_at=0),
                score=100,
                verdict=verdict,
                problem_id="1",
                problem_name="A",
                at=stamp,
            )

        rows = [row("Alice", 900), row("Bob", 1000), row("Carol", 500, "Wrong Answer")]
        for order in itertools.permutations(rows):
            items = list(order)
            self.assertIs(
                BoardViewDataModel(data=DailyJson(submissions=items, rankings=[]), target=date.today()).first_ac,
                rows[0],
            )
            self.assertEqual(tuple(items), order)
        self.assertIsNone(get_first_ac([rows[-1]]))

    def test_filtered_board_keeps_totals_when_no_verdict_matches(self):
        row = SubmissionData(
            user=UserData(name="Alice", uid="1", register_at=0),
            score=100,
            verdict="Accepted",
            problem_id="1",
            problem_name="A",
            at=900,
        )
        stats = BoardViewDataModel(
            data=DailyJson(submissions=[row], rankings=[]), target=date.today(), verdict="Wrong Answer"
        )
        self.assertEqual(stats.daily_ranking.rows, ())
        self.assertEqual(stats.summary.total, 1)
        self.assertEqual(stats.summary.ac_rate, 1)
        self.assertEqual(stats.summary.verdicts, {"Accepted": 1})
        self.assertEqual(stats.summary.users, 1)

    def test_duplicate_ac_counts_once_but_preserves_submit_count(self):
        alice = UserData(name="Alice", uid="1", register_at=0)
        rows = [
            SubmissionData(user=alice, score=100, verdict="Accepted", problem_id="1", problem_name="A", at=t)
            for t in (100, 500)
        ]
        for submissions in (rows, rows[::-1]):
            stats = BoardViewDataModel(data=DailyJson(submissions=submissions, rankings=[]), target=date.today())
            self.assertEqual(stats.summary.total, 2)
            first = stats.daily_ranking.rows[0]
            self.assertEqual((first.first_at, first.value), (100, 1))
            self.assertEqual(stats.summary.ac_rate, 1)

    def test_no_ac_and_empty_snapshot_are_distinct(self):
        row = SubmissionData(
            user=UserData(name="Alice", uid="1", register_at=0),
            score=0,
            verdict="Wrong Answer",
            problem_id="1",
            problem_name="A",
            at=900,
        )
        for rows in ([], [row]):
            with self.subTest(count=len(rows)):
                stats = BoardViewDataModel(data=DailyJson(submissions=rows, rankings=[]), target=date.today())
                self.assertEqual(stats.summary.total, len(rows))
                self.assertEqual(stats.daily_ranking.rows, ())
                self.assertIsNone(stats.first_ac)
                self.assertEqual(stats.summary.ac_rate, 0 if rows else None)
                self.assertGreater(
                    render_daily(
                        DailyJson(submissions=rows, rankings=[]), self.config, target=date.today()
                    ).width,
                    0,
                )
        self.assertFalse(self.paths)

    def test_invalid_refresh_parameters_do_not_login(self):
        with self.assertRaises(PeeperError):
            HydroHandler(self.config).reload_all(("no-such-script",))
        self.assertFalse(self.paths)
        with self.assertRaises(PeeperError):
            self.config = configured(self.config, lock_timeout=True)
            get_daily(self.config, date.today())
        self.assertFalse(self.paths)

    def test_rollover_after_fetch_does_not_publish_today(self):
        class Tomorrow(date):
            @classmethod
            def today(cls):
                return date.today() + timedelta(days=1)

        def fetch(*args):
            self.enterContext(
                patch("peeper.handlers.hydro.handler.datetime.date", Tomorrow)
            )
            return []

        with (
            patch("peeper.handlers.hydro.handler.fetch_submissions", side_effect=fetch),
            self.assertRaises(PeeperError) as caught,
        ):
            get_daily(self.config, date.today())
        self.assertEqual(caught.exception.code, ErrorCode.SOURCE)
        self.assertIsNone(self.config.storage.read_snapshot(self.config.board_key, date.today()))

    def test_invalid_hydro_uid_never_refreshes(self):
        for uid in ("foo", "1_2", " 42", "2/3", "1?x=2"):
            with self.subTest(uid=uid), self.assertRaises(PeeperError) as caught:
                generate_user_card(self.config, uid=uid)
            self.assertEqual(caught.exception.code, ErrorCode.INVALID_ARGUMENT)
        self.assertFalse(self.paths)
        self.assertFalse(self.scripts)

    def test_invalid_arguments_never_fetch(self):
        for call in [
            lambda: render_daily(None, self.config, target=date.today()),
            lambda: render_daily({}, self.config, target=date.today()),
            lambda: generate_rank(self.config, limit=True),
            lambda: generate_rank(self.config, limit=0),
            lambda: generate_rank(self.config, limit=-1),
            lambda: render_daily(
                DailyJson(submissions=[], rankings=[]), self.config, target=date.today(), verdict=[]
            ),
        ]:
            with self.subTest(call=call), patch("peeper.api.get_handler") as handler:
                with self.assertRaises(PeeperError) as caught:
                    call()
                self.assertEqual(caught.exception.code, ErrorCode.INVALID_ARGUMENT)
                handler.assert_not_called()

    def test_fractional_final_second_of_yesterday(self):
        midnight = datetime.combine(date.today(), time.min)
        stamp = midnight - timedelta(milliseconds=1)
        self.records = [
            dict(self.records[0], judgeAt=t.isoformat()) for t in (midnight, stamp)
        ]
        with HydroHandler(self.config) as handler:
            handler.begin_session()
            rows = fetch_submissions(handler, True)
        self.assertEqual([r.at for r in rows], [stamp.timestamp()])

    def test_live_sequence_shares_session_and_refresh(self):
        live_hydro.TestLiveHydro().check_board(self.config, self.root, "2")
        self.assertEqual(self.paths.count("/login"), 1)
        self.assertEqual(self.scripts, ["problemStat", "rp"])
        self.assertIn("/user/2", self.paths)

    def test_live_config_selection_without_live_requests(self):
        path = self.root / "boards.json"
        first = {"handler": "Hydro", "id": "first", "url": "https://example.invalid"}
        other = {"handler": "Codeforces"}
        for items in ([first, other], [other, first, dict(first, id="last")]):
            path.write_text(json.dumps(items))
            self.assertEqual(live_hydro.first_hydro(path).board_id, "first")
        for items in ([], [other]):
            path.write_text(json.dumps(items))
            with self.assertRaisesRegex(ValueError, "Hydro"):
                live_hydro.first_hydro(path)
        self.assertFalse(self.paths)
