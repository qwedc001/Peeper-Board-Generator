"""Offline contract tests for recovery, publication, data ordering and public entry points."""

import itertools
import json
import tempfile
import unittest
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from unittest.mock import patch

from peeper import ErrorCode, PeeperError, generate_rank, get_daily, render_daily
from peeper.handlers.hydro import HydroHandler
from peeper.handlers.hydro.errors import HydroErrorCode
from peeper.handlers.hydro.refresh import HydroRefresh
from peeper.handlers.hydro.submission import fetch_submissions
from peeper.models import DailyJson, SubmissionData, UserData
from peeper.models.view import BoardViewDataModel
from peeper.statistics.submission import get_first_ac
from peeper.utils.storage import atomic_json
from tests import live_hydro
from tests.offline_hydro import OfflineHydro
from tests.refresh_tests import HTTP, config, reply


class TestRecovery(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.owner = HydroHandler(config(self.root, "a", refresh_timeout=0))
        self.other = HydroHandler(config(self.root, "b", refresh_timeout=0))
        self.state = HydroRefresh(self.owner).path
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
        self.other.url = "https://alias.invalid/d/b/"
        self.other.config.set_config("instance_id", self.owner.instance_id)
        with (
            patch(HTTP, return_value=reply(rdoc={"status": 1})) as http,
            self.assertRaises(PeeperError),
        ):
            self.other.reload_all(("rp",))
        http.assert_not_called()
        self.assertEqual(json.loads(self.state.read_text())["rp"]["status"], "running")

    def test_resume_across_midnight(self):
        previous = self.midnight - timedelta(seconds=1)
        for stamp, reuse in [
            (previous.astimezone(UTC).isoformat(), False),
            (self.midnight.astimezone(UTC).isoformat(), True),
            (None, False),
            ("not a timestamp", False),
        ]:
            with self.subTest(stamp=stamp):
                atomic_json(
                    self.state,
                    {
                        "rp": {
                            "status": "running",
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
                    json.loads(self.state.read_text())["rp"]["status"], "running"
                )

    def test_bad_state_fails_closed_before_http(self):
        for entry in [
            None,
            [],
            {"status": "running"},
            {"status": "completed", "completed_at": "bad"},
        ]:
            with self.subTest(entry=entry), patch(HTTP) as http:
                atomic_json(self.state, {"rp": entry})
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
        atomic_json(
            self.state,
            {
                "problemStat": {
                    "status": "completed",
                    "completed_at": self.midnight.timestamp(),
                },
                "rp": {
                    "status": "running",
                    "record_id": "old",
                    "started_at": yesterday.timestamp(),
                },
            },
        )
        with patch(
            HTTP,
            side_effect=[
                reply(rdoc={"status": 1}),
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

    def test_legacy_running_task_without_times_is_not_reused_as_today(self):
        atomic_json(self.state, {"rp": {"status": "running", "record_id": "old"}})
        with patch(
            HTTP,
            side_effect=[
                reply(rdoc={"status": 1}),
                reply(rid="new"),
                reply(rdoc={"status": 1}),
            ],
        ) as http:
            self.owner.reload_all(("rp",))
        self.assertEqual(http.call_count, 3)
        self.assertTrue(http.call_args_list[0].args[0].endswith("record/old"))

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
                self.assertFalse(refresh.path.exists())
                with patch(HTTP, side_effect=[
                    reply(rid="1"), reply(rdoc={"status": 1}),
                    reply(rid="2"), reply(rdoc={"status": 1}),
                ]) as http:
                    handler.reload_all()
                    handler.reload_all()
                submitted = [c.kwargs["json"]["id"] for c in http.call_args_list if "json" in c.kwargs]
                self.assertEqual(submitted, ["problemStat", "rp"])
        self.assertEqual(legacy.read_bytes(), original)
        with patch(HTTP) as http:
            self.other.reload_all()
            http.assert_not_called()

    def test_independent_instance_ignores_corrupt_legacy_file(self):
        legacy = self.root / "data/reload_cache.json"
        legacy.parent.mkdir(exist_ok=True)
        legacy.write_text("{", encoding="utf-8")
        with HydroHandler(config(self.root, instance_id="independent")) as handler:
            self.assertEqual(HydroRefresh(handler)._load(), {})
        with self.assertRaises(PeeperError) as error:
            HydroRefresh(self.owner)._load()
        self.assertEqual(error.exception.code, ErrorCode.CACHE_IO)

    def test_legacy_import_uses_latest_per_script(self):
        atomic_json(
            self.root / "data/reload_cache.json",
            {
                self.owner.url: {"rp": self.midnight.timestamp()},
                self.other.url: {"rp": 1},
            },
        )
        with patch(
            HTTP, side_effect=[reply(rid="extra"), reply(rdoc={"status": 1})]
        ) as http:
            self.owner.reload_all(("rp",))
        http.assert_not_called()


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
                UserData(name, name, 0), 100, verdict, "1", "A", stamp
            )

        rows = [row("Alice", 900), row("Bob", 1000), row("Carol", 500, "Wrong Answer")]
        for order in itertools.permutations(rows):
            items = list(order)
            self.assertIs(BoardViewDataModel(DailyJson(items, []), date.today()).first_ac, rows[0])
            self.assertEqual(tuple(items), order)
        self.assertIsNone(get_first_ac([rows[-1]]))

    def test_filtered_board_keeps_totals_when_no_verdict_matches(self):
        row = SubmissionData(UserData("Alice", "1", 0), 100, "Accepted", "1", "A", 900)
        stats = BoardViewDataModel(DailyJson([row], []), date.today(), verdict="Wrong Answer")
        self.assertEqual(stats.daily_ranking.rows, ())
        self.assertEqual(stats.summary.total, 1)
        self.assertEqual(stats.summary.ac_rate, 1)
        self.assertEqual(stats.summary.verdicts, {"Accepted": 1})
        self.assertEqual(stats.summary.users, 1)

    def test_duplicate_ac_counts_once_but_preserves_submit_count(self):
        alice = UserData("Alice", "1", 0)
        rows = [SubmissionData(alice, 100, "Accepted", "1", "A", t) for t in (100, 500)]
        for submissions in (rows, rows[::-1]):
            stats = BoardViewDataModel(DailyJson(submissions, []), date.today())
            self.assertEqual(stats.summary.total, 2)
            first = stats.daily_ranking.rows[0]
            self.assertEqual((first.first_at, first.value), (100, 1))
            self.assertEqual(stats.summary.ac_rate, 1)

    def test_no_ac_and_empty_snapshot_are_distinct(self):
        row = SubmissionData(
            UserData("Alice", "1", 0), 0, "Wrong Answer", "1", "A", 900
        )
        for rows in ([], [row]):
            with self.subTest(count=len(rows)):
                stats = BoardViewDataModel(DailyJson(rows, []), date.today())
                self.assertEqual(stats.summary.total, len(rows))
                self.assertEqual(stats.daily_ranking.rows, ())
                self.assertIsNone(stats.first_ac)
                self.assertEqual(stats.summary.ac_rate, 0 if rows else None)
                self.assertGreater(
                    render_daily(
                        DailyJson(rows, []), self.config, target=date.today()
                    ).width,
                    0,
                )
        self.assertFalse(self.paths)

    def test_invalid_refresh_parameters_do_not_login(self):
        with self.assertRaises(PeeperError):
            HydroHandler(self.config).reload_all(("no-such-script",))
        self.assertFalse(self.paths)
        self.config.set_config("lock_timeout", True)
        with self.assertRaises(PeeperError):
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
            patch.object(HydroHandler, "_ensure_yesterday"),
            patch("peeper.handlers.hydro.handler.fetch_submissions", side_effect=fetch),
            self.assertRaises(PeeperError) as caught,
        ):
            get_daily(self.config, date.today())
        self.assertEqual(caught.exception.code, ErrorCode.SOURCE)
        self.assertEqual(list((self.root / "data").glob("demo-*.json")), [])

    def test_invalid_arguments_never_fetch(self):
        for call in [
            lambda: render_daily(None, self.config, target=date.today()),
            lambda: render_daily({}, self.config, target=date.today()),
            lambda: generate_rank(self.config, limit=True),
            lambda: render_daily(
                DailyJson([], []), self.config, target=date.today(), verdict=[]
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
            rows = fetch_submissions(handler.config, True)
        self.assertEqual([r.at for r in rows], [int(stamp.timestamp())])

    def test_live_config_selection_without_live_requests(self):
        path = self.root / "boards.json"
        first = {"handler": "Hydro", "id": "first"}
        other = {"handler": "Codeforces"}
        for items in ([first, other], [other, first, dict(first, id="last")]):
            path.write_text(json.dumps(items))
            self.assertEqual(live_hydro.first_hydro(path).get_config()["id"], "first")
        for items in ([], [other]):
            path.write_text(json.dumps(items))
            with self.assertRaisesRegex(ValueError, "Hydro"):
                live_hydro.first_hydro(path)
        self.assertFalse(self.paths)
