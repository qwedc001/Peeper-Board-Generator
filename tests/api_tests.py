import subprocess
import sys
import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path
from unittest.mock import patch

from peeper import (
    ErrorCode,
    PeeperError,
    generate_full,
    generate_now,
    generate_rank,
    generate_user_card,
    get_daily,
    render_daily,
)
from peeper.config import Config
from peeper.handlers import BasicHandler
from peeper.handlers.hydro import HydroHandler
from peeper.models import DailySnapshot, DailyJson, RankingData, SubmissionData, UserCardInfo, UserData
from peeper.registry import HANDLERS, THEMES, get_view



class TestAPI(unittest.TestCase):
    def setUp(self):
        user = UserData(name="Alice", uid="1", register_at=0)
        daily = DailyJson(
            submissions=[
                SubmissionData(
                    user=user, score=100, verdict="Accepted", problem_id="1", problem_name="A", at=1234567890
                ),
                SubmissionData(
                    user=user, score=0, verdict="Wrong Answer", problem_id="2", problem_name="B", at=1234567880
                ),
            ],
            rankings=[RankingData(user=user, accepted="10", rank="1", unrated=False)],
        )
        self.daily = daily
        events = self.events = []

        class Demo(BasicHandler):
            def get_daily(self, target, *, cache_only=False):
                events.append((target, cache_only))
                return daily

            def get_user(self, *, uid=None, name=None):
                return UserCardInfo(platform_name="Demo", handle=name or uid)

            def close(self):
                events.append("closed")

        self.enterContext(patch.dict(HANDLERS, Demo=Demo))
        self.config = Config({"id": "demo", "handler": "Demo", "board_name": "Demo"})

    def test_version_writes_only_the_requested_output(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        output = root / "version.txt"
        result = subprocess.run(
            [sys.executable, "-m", "peeper", "--version", "--output", str(output)],
            cwd=root, capture_output=True, text=True, check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(output.read_text(), result.stdout.strip())
        self.assertEqual([path.name for path in root.iterdir()], ["version.txt"])

    def test_invalid_render_date(self):
        for target in ("2025-01-01", datetime(2025, 1, 1), None):
            with self.subTest(target=target), self.assertRaises(PeeperError) as caught:
                render_daily(self.daily, self.config, target=target)
            self.assertEqual(caught.exception.code, ErrorCode.INVALID_ARGUMENT)

    def test_generated_images(self):
        for function, kwargs in [
            (generate_now, {}),
            (generate_now, {"verdict": "WA"}),
            (generate_rank, {}),
            (generate_user_card, {"uid": "1"}),
        ]:
            with self.subTest(function=function.__name__, kwargs=kwargs):
                self.assertGreater(function(self.config, **kwargs).width, 0)
                self.assertEqual(self.events[-1], "closed")

    def test_render_without_handler(self):
        with patch.dict(HANDLERS, clear=True):
            image = render_daily(self.daily, self.config, target=date.today())
            self.assertGreater(image.height, 0)
            self.assertEqual(self.events, [])

    def test_lazy_statistics_keep_public_error_code(self):
        self.daily.rankings[0].accepted = "—"
        with self.assertRaises(PeeperError) as caught:
            render_daily(self.daily, self.config, target=date.today(), mode="rank")
        self.assertEqual(caught.exception.code, ErrorCode.INTERNAL)
        self.assertIsInstance(caught.exception.__cause__, ValueError)
        self.daily.rankings.clear()
        self.daily.submissions[0].score = None
        with self.assertRaises(PeeperError) as caught:
            render_daily(self.daily, self.config, target=date.today(), theme="horizon")
        self.assertEqual(caught.exception.code, ErrorCode.INTERNAL)
        self.assertIsInstance(caught.exception.__cause__, TypeError)
        self.assertEqual(self.events, [])

    def test_invalid_submission_time_is_a_data_error_in_every_theme(self):
        for i, row in enumerate(self.daily.submissions):
            row.verdict = "Accepted"
            row.user = UserData(name=f"User{i}", uid=str(i), register_at=0)
            row.at = str(row.at)
        for theme in ("misc", "press", "horizon", "garden"):
            for mode in ("now", "full"):
                with self.subTest(theme=theme, mode=mode):
                    with self.assertRaises(PeeperError) as caught:
                        render_daily(self.daily, self.config, target=date.today(), theme=theme, mode=mode)
                    self.assertEqual(caught.exception.code, ErrorCode.INTERNAL)
                    self.assertIsInstance(caught.exception.__cause__, ValueError)

    def test_theme_override_and_fallback(self):
        with (
            patch.dict(THEMES, custom={"daily": "custom/board.html"}),
            patch("peeper.api.render", side_effect=lambda template, config, model: model) as render,
        ):
            target = date(2025, 1, 1)
            model = generate_full(self.config, target=target, theme="custom")
            self.assertEqual(self.events, [(target, True), "closed"])
            self.assertEqual(render.call_args.args[0].template, "custom/board.html")
            self.assertEqual(model.summary.total, 2)
            self.assertEqual(model.target, target)
            self.assertEqual(get_view("custom", "user"), get_view("misc", "user"))
        with self.assertRaises(PeeperError) as caught:
            get_view("missing", "daily")
        self.assertEqual(caught.exception.code, ErrorCode.UNKNOWN_THEME)

    def test_invalid_display_options_are_rejected_before_fetch(self):
        for invalid in ([], ["horizon"], False, ""):
            for call in (generate_now, generate_user_card):
                options = {"uid": "1"} if call is generate_user_card else {}
                with self.subTest(theme=invalid, call=call):
                    with self.assertRaises(PeeperError) as caught:
                        call(self.config, theme=invalid, **options)
                    self.assertEqual(caught.exception.code, ErrorCode.INVALID_ARGUMENT)
        with self.assertRaises(PeeperError) as caught:
            generate_rank(self.config, separate_columns="false")
        self.assertEqual(caught.exception.code, ErrorCode.INVALID_ARGUMENT)
        self.assertEqual(self.events, [])

    def test_fresh_snapshot_without_following_day(self):
        with tempfile.TemporaryDirectory() as folder:
            config = Config({"handler": "Hydro", "url": "https://example.org/", "id": "demo"})
            config.storage.write_snapshot(
                config.board_key,
                DailySnapshot(
                    day=date(2025, 1, 1),
                    submissions=[],
                    rankings=self.daily.rankings,
                    captured_at=datetime(2025, 1, 2).astimezone(),
                ),
            )
            with patch.object(HydroHandler, "begin_session", side_effect=AssertionError):
                result = get_daily(config, date(2025, 1, 1), cache_only=True, storage=config.storage)
            self.assertIsNotNone(result.fallback_at)
            self.assertEqual(result.rankings[0].uid, "1")

    def test_cleanup_on_failure(self):
        with (
            patch.object(HANDLERS["Demo"], "get_daily", side_effect=OSError),
            self.assertRaises(PeeperError) as caught,
        ):
            generate_now(self.config)
        self.assertEqual(caught.exception.code, ErrorCode.SOURCE)
        self.assertIsInstance(caught.exception.__cause__, OSError)
        self.assertEqual(self.events, ["closed"])

    def test_hydro_refresh_owns_session_and_sorts_numerically(self):
        with tempfile.TemporaryDirectory() as folder:
            data_dir = Path(folder) / "data"
            data_dir.mkdir()
            config = Config(
                {
                    "handler": "Hydro",
                    "id": "demo",
                    "url": "https://example.org/",
                    "credentials": {"uname": "demo", "password": "fixture"},
                    "exclude_uid": [],
                    "exclude_reg_date": "2000-01-01",
                },
            )
            ranks = [
                RankingData(user=UserData(name=n, uid=n, register_at=0), accepted=n, rank="1", unrated=False)
                for n in ("9", "100", "10")
            ]
            with (
                patch.object(HydroHandler, "login") as login,
                patch("peeper.handlers.hydro.handler.HydroRefresh.ensure_locked", return_value="batch"),
                patch("peeper.handlers.hydro.handler.fetch_rankings", return_value=ranks),
                patch("peeper.handlers.hydro.handler.fetch_submissions", return_value=[]),
            ):
                result = get_daily(config, date.today())
            login.return_value.close.assert_called_once()
            self.assertNotIn("session", config.options.model_dump())
            self.assertFalse(result.estimated)
            self.assertEqual([row.accepted for row in result.rankings], ["100", "10", "9"])
            self.assertEqual(list(data_dir.iterdir()), [])
