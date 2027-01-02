"""Exercise the entry points and observable effects in isolated work directories."""

import io
import json
import logging
from concurrent.futures import ThreadPoolExecutor
from contextlib import chdir, redirect_stderr, redirect_stdout
from contextvars import ContextVar
from datetime import date, datetime, timedelta
from threading import Event
from unittest.mock import patch

from lxml import html
from PIL import Image

from peeper import aio, generate_now, generate_user_card, get_daily, render_daily
from peeper.cli import main as cli_main
from peeper.errors import ErrorCode, PeeperError
from peeper.handlers.hydro import HydroHandler
from peeper.handlers.hydro.ranking import fetch_rankings
from peeper.handlers.hydro.submission import fetch_recent_submissions, fetch_submissions
from peeper.models import (
    DailyJson,
    DailySnapshot,
    RankingData,
    SubmissionData,
    UserCardInfo,
    UserCardMetric,
    UserData,
)
from peeper.models.base.verdict import ALIAS_MAP
from peeper.models.view import BoardViewDataModel, UserCardViewDataModel
from peeper.registry import get_view
from peeper.rendering.renderer import render
from peeper.storage import FileStorage
from tests.offline_hydro import OfflineHydro
from tests.rendering import inspect_render, long_board


class CommandPaths(OfflineHydro):
    def setUp(self):
        super().setUp()
        self.status = self.root / "last_traceback.log"
        self.configure("demo")

    def configure(self, *ids):
        boards = [dict(self.values, id=board) for board in ids]
        (self.root / "config.json").write_text(json.dumps(boards), encoding="utf-8")

    def invoke(self, *args):
        logger = logging.getLogger()
        level, handlers = logger.level, logger.handlers.copy()
        output = io.StringIO()
        with chdir(self.root), redirect_stderr(output), redirect_stdout(output):
            code = cli_main(args)
        self.assertEqual(logger.level, level)
        self.assertEqual(logger.handlers, handlers)
        self.output = output.getvalue()
        return code

    def test_modes_write_readable_images_and_share_refresh(self):
        for flags, suffix in [
            (("--now", "--verdict", "WA"), "output"),
            (("--rank",), "output"),
            (("--rank", "101"), "output"),
            (("--full",), "output"),
            (("--query_uid", "2"), "user"),
            (("--query_name", "Alice"), "user"),
        ]:
            with self.subTest(flags=flags):
                image = self.root / f"demo-{suffix}.png"
                image.unlink(missing_ok=True)
                self.assertEqual(self.invoke(*flags, "--no-separate_cols", "--filestore", "history"), 0)
                with Image.open(image) as png:
                    self.assertGreater(png.width, 0)
                self.assertFalse(self.status.exists())
        self.assertCountEqual(self.scripts, ["rp", "problemStat"])

    def test_default_online_batch_writes_only_pngs_and_shares_one_refresh(self):
        self.configure("demo", "another")
        work = self.root / "clean"
        work.mkdir()
        # OfflineHydro also provides a legacy data fixture outside this clean workspace.
        with chdir(work), redirect_stderr(io.StringIO()):
            code = cli_main(["--now", "--config", str(self.root / "config.json")])
        self.assertEqual(code, 0)
        self.assertEqual(self.scripts, ["problemStat", "rp"])
        self.assertEqual({p.name for p in work.iterdir()}, {"demo-output.png", "another-output.png"})
        for png in work.iterdir():
            with Image.open(png) as image:
                image.verify()

    def test_explicit_history_selection_and_partial_batch(self):
        self.configure("demo", "missing")
        day = date(2024, 1, 1)
        store = FileStorage(self.root / "history")
        stamp = datetime(2024, 1, 2).astimezone()
        store.write_snapshot(
            self.config.board_key, DailySnapshot(day=day, submissions=[], rankings=[], captured_at=stamp)
        )
        flags = ("--full", day.isoformat(), "--filestore", "history")
        chosen = self.root / "chosen.png"
        self.assertEqual(
            self.invoke(*flags, "--id", "demo", "--output", str(chosen), "--performance_statistics"), 0
        )
        self.assertTrue(chosen.exists())
        self.assertRegex(self.output, r"\[demo\] \d+\.\d+s")
        self.assertFalse((self.root / "performance.log").exists())
        self.assertEqual(self.invoke(*flags), 1)
        self.assertIn("[missing]", self.output)
        self.assertFalse(self.status.exists())
        self.assertTrue((self.root / "demo-output.png").exists())
        self.assertFalse((self.root / "missing-output.png").exists())
        self.assertEqual(self.paths, [])

    def test_no_board_or_ambiguous_id(self):
        for ids in [(), ("demo", "demo")]:
            with self.subTest(ids=ids):
                self.configure(*ids)
                self.assertEqual(self.invoke("--now"), 1)
                self.assertEqual(self.paths, [])
                self.assertFalse(self.status.exists())

    def test_invalid_invocation_after_success(self):
        for flags in [
            ("--now", "--rank"),
            ("--full", "2024-02-30"),
            ("--full", ""),
            ("--rank", "--verdict", "WA"),
            ("--id", "", "--now"),
        ]:
            with self.subTest(flags=flags):
                self.assertEqual(self.invoke("--version"), 0)
                self.assertEqual(self.invoke(*flags), 2)
                self.assertFalse(self.status.exists())
                self.assertFalse((self.root / "info.log").exists())
                self.assertFalse((self.root / "data/.locks/cli.lock").exists())
                self.assertEqual(self.paths, [])

    def test_cli_theme_override(self):
        with patch("peeper.generate_now", wraps=generate_now) as generate:
            for theme in ("misc", "press", "horizon", "garden"):
                with self.subTest(theme=theme):
                    self.assertEqual(self.invoke("--now", "--theme", theme), 0)
                    self.assertEqual(generate.call_args.kwargs["theme"], theme)
            generate.reset_mock()
            self.assertEqual(self.invoke("--now", "--theme", "unknown"), 2)
            generate.assert_not_called()

    def test_explicit_image_path_is_checked_before_refresh(self):
        target = self.root / "chosen.jpg"
        target.write_bytes(b"previous")
        for path in (target, self.root / "no-extension", self.root / "board.png.txt"):
            with self.subTest(path=path):
                self.assertEqual(self.invoke("--now", "--id", "demo", "--output", str(path)), 2)
                self.assertIn(".png", self.output)
                self.assertEqual(self.paths, [])
        self.assertEqual(target.read_bytes(), b"previous")
        png = self.root / "chosen.PNG"
        self.assertEqual(self.invoke("--now", "--id", "demo", "--output", str(png)), 0)
        with Image.open(png) as decoded:
            self.assertEqual(decoded.format, "PNG")

    def test_invalid_output_extension_does_not_refresh_or_invalidate_a_batch(self):
        self.configure("demo", "another")
        outputs = [self.root / f"{board}-output.png" for board in ("demo", "another")]
        for path in outputs:
            path.write_bytes(b"previous")
        self.assertEqual(self.invoke("--now", "--output", "chosen.jpg"), 2)
        self.assertIn(".png", self.output)
        self.assertEqual(self.paths, [])
        self.assertEqual([path.read_bytes() for path in outputs], [b"previous", b"previous"])

    def test_cli_native_cards_and_column_switch(self):
        with patch("peeper.api.get_view", wraps=get_view) as view:
            self.assertEqual(self.invoke("--query_name", "Alice", "--theme", "misc"), 0)
            view.assert_called_once_with("misc", "user")
            with Image.open(self.root / "demo-user.png") as card:
                self.assertGreater(card.width, 0)
        output = self.root / "demo-output.png"
        args = ("--rank", "30", "--theme", "misc")
        with patch.object(HydroHandler, "get_daily", return_value=long_board(30)):
            self.assertEqual(self.invoke(*args), 0)
            with Image.open(output) as split:
                split_size = split.size
            self.assertEqual(self.invoke(*args, "--no-separate_cols"), 0)
            with Image.open(output) as single:
                self.assertGreater(split_size[0], single.width)
                self.assertLess(split_size[1], single.height)

    def test_custom_config_and_failed_output(self):
        custom = self.root / "custom.json"
        (self.root / "config.json").rename(custom)
        args = ("--config", str(custom), "--now", "--id")
        self.assertEqual(self.invoke(*args, "absent"), 1)
        self.assertEqual(self.paths, [])
        self.assertEqual(self.invoke(*args, "demo", "--output", str(self.root / "missing/out.png")), 1)
        self.assertFalse(self.status.exists())
        self.assertFalse((self.root / "demo-output.png").exists())


class PlatformPaths(OfflineHydro):
    def test_unsuffixed_short_name_never_falls_through_to_a_similar_user(self):
        daily = long_board(30)
        daily.rankings[1].user.name = "春季算法集训提高班甲组程序设计训练队员"
        daily.rankings[2].user.name = "春季算乙练队员"
        with (
            HydroHandler(self.config) as handler,
            patch.object(handler, "get_daily", return_value=daily),
            patch.object(handler, "_user_info", side_effect=lambda uid, data: uid) as fetch,
        ):
            with inspect_render() as pages:
                render_daily(daily, self.config, target=date.today(), theme="horizon", mode="rank", limit=30)
            doc = html.fromstring(pages[0].html)
            label = doc.xpath('//span[@class="username" and @data-uid="1"]')[0].text_content().strip()
            self.assertEqual(label, "春季算…练队员")
            with self.assertRaisesRegex(PeeperError, "UID"):
                handler.get_user(name=label)
            self.assertIsNone(handler.get_user(name="春季算…练队乙"))
            fetch.assert_not_called()
            daily.rankings[2].user.name = "春季算乙练队甲"
            self.assertEqual(handler.get_user(name=label), "1")

    def test_invisible_characters_cannot_redirect_a_qualified_name(self):
        daily = long_board(4)
        daily.rankings[2].user.name = "Alice"
        daily.rankings[3].user.name = "Alice (UID 1)"
        with (
            HydroHandler(self.config) as handler,
            patch.object(handler, "get_daily", return_value=daily),
            patch.object(handler, "_user_info", side_effect=lambda uid, data: uid),
        ):
            for mark in ("\u200b", "\u2060", "\u2063", "\u00ad", "\ufeff", "\u200d", "\ufe0f"):
                with self.subTest(mark=repr(mark)):
                    daily.rankings[1].user.name = "Alice" + mark
                    model = BoardViewDataModel(data=daily, target=date.today(), mode="rank")
                    self.assertEqual(model.names["1"].uid_suffix, " (UID 1)*")
                    self.assertEqual(handler.get_user(name=model.names["1"].qualified), "1")
                    self.assertEqual(handler.get_user(name="Alice (UID 1)*"), "1")
                    self.assertEqual(handler.get_user(name="Alice (UID 1)"), "3")
                    self.assertEqual(handler.get_user(name="Alice (UID 2)"), "2")
            daily.rankings[1].user.name = "👩🏾‍🚀" * 10
            daily.rankings[2].user.name = daily.rankings[1].user.name
            model = BoardViewDataModel(data=daily, target=date.today(), mode="rank")
            self.assertEqual(model.names["1"].visible, daily.rankings[1].user.name)
            self.assertEqual(handler.get_user(name="👩🏾‍🚀…👩🏾‍🚀 (UID 1)"), "1")

    def test_typed_short_names_ignore_invisible_joiners_without_redirecting(self):
        daily = long_board(31)
        daily.rankings[30].user.name = "春季算乙练队员"
        with (
            HydroHandler(self.config) as handler,
            patch.object(handler, "get_daily", return_value=daily),
            patch.object(handler, "_user_info", side_effect=lambda uid, data: uid) as fetch,
        ):
            for mark in ("\u200d", "\ufe0f"):
                daily.rankings[1].user.name = f"春{mark}季算法集训提高班甲组程序设计训练队员"
                fetch.reset_mock()
                with self.subTest(mark=repr(mark)), self.assertRaisesRegex(PeeperError, "UID"):
                    handler.get_user(name="春季算…练队员")
                fetch.assert_not_called()
                self.assertEqual(handler.get_user(name="春季…队员(UID 1)"), "1")

    def test_shortened_name_can_end_with_a_literal_uid(self):
        daily = long_board(4)
        daily.rankings[3].user.name = "春季集训程序设计与数据结构算法基础班学生代表李小明 (UID 1)"
        with inspect_render() as pages:
            render_daily(daily, self.config, target=date.today(), mode="rank", theme="misc")
        doc = html.fromstring(pages[0].html)
        label = doc.xpath('//span[@class="username" and @data-uid="3"]')[0].text_content().strip()
        self.assertIn("…", label)
        self.assertTrue(label.endswith(" (UID 1)"))
        with (
            HydroHandler(self.config) as handler,
            patch.object(handler, "get_daily", return_value=daily),
            patch.object(handler, "_user_info", side_effect=lambda uid, data: uid) as fetch,
        ):
            self.assertEqual(handler.get_user(name=label), "3")
            daily.rankings[1].user.name = label.removesuffix(" (UID 1)")
            fetch.reset_mock()
            with self.assertRaisesRegex(PeeperError, "UID"):
                handler.get_user(name=label)
            fetch.assert_not_called()

    def test_wide_graphemes_keep_both_ends_or_show_uid(self):
        daily = long_board(30)
        symbol = "🧑🏿‍🤝‍🧑🏼"
        daily.rankings[3].user.name = symbol + "队长" + symbol
        daily.rankings[4].user.name = "👩🏽‍" * 37 + "👩🏽组员"
        with (
            HydroHandler(self.config) as handler,
            patch.object(handler, "get_daily", return_value=daily),
            patch.object(handler, "_user_info", side_effect=lambda uid, data: uid),
        ):
            for theme in ("horizon", "garden", "press"):
                with self.subTest(theme=theme), inspect_render() as pages:
                    render_daily(daily, self.config, target=date.today(), mode="rank", theme=theme, limit=30)
                    labels = [r.text for r in pages[0].runs()]
                    shown = symbol + "…" + symbol
                    self.assertIn(shown, labels)
                    self.assertEqual(handler.get_user(name=shown), "3")
                    self.assertEqual(handler.get_user(name=shown.replace("\u200d", "")), "3")
                    self.assertIn("(UID 4)", labels)

    def test_copied_short_names_require_matching_ends_and_uid_suffix(self):
        daily = long_board(30)
        uids = ("100001", "10000002")
        for i, group in enumerate(("甲", "乙"), 1):
            daily.rankings[i].user.uid = uids[i - 1]
            daily.rankings[i].user.name = "春季算法集训提高班" * 2 + group + "程序设计训练队员" * 2
        with (
            HydroHandler(self.config) as handler,
            patch.object(handler, "get_daily", return_value=daily),
            patch.object(handler, "_user_info", side_effect=lambda uid, data: uid),
        ):
            for theme in ("misc", "press", "horizon", "garden"):
                with self.subTest(theme=theme), inspect_render() as pages:
                    render_daily(daily, self.config, target=date.today(), theme=theme, mode="rank", limit=30)
                    doc = html.fromstring(pages[0].html)
                    for uid in uids:
                        label = doc.xpath(f'//span[@class="username" and @data-uid="{uid}"]')[0]
                        query = " ".join(label.text_content().split())
                        self.assertRegex(query, "春.*….*员")
                        self.assertIn(f"(UID {uid})", [run.text for run in pages[0].runs()])
                        self.assertEqual(handler.get_user(name=query), uid)
                        self.assertIsNone(handler.get_user(name="假" + query[1:]))
                        self.assertIsNone(handler.get_user(name=query + "*"))
            self.assertIsNone(handler.get_user(name="… (UID 100001)"))
            literal = "春季…队员 (UID 10000002)"
            daily.rankings[4].user.name = literal
            with self.assertRaisesRegex(PeeperError, "UID"):
                handler.get_user(name=literal)

    def test_layout_added_uid_beats_similar_name_and_avoids_literal_suffixes(self):
        name = "春季算法集训提高班" * 3 + "甲组" + "程序设计训练队员" * 3
        daily = long_board(30)
        daily.rankings[1].user.name = name
        daily.rankings[2].user.name = name.replace("甲", "乙")
        daily.rankings[3].user.name = f"{name} (1)"
        for i, row in enumerate(daily.rankings):
            for problem in range(30 - i):
                daily.submissions.append(
                    SubmissionData(
                        user=row.user, score=100, verdict="Accepted", problem_id=str(problem), problem_name="题", at=i
                    )
                )

        def check_suffix(expected):
            with inspect_render() as pages:
                render_daily(daily, self.config, target=date.today())
            doc = html.fromstring(pages[0].html)
            labels = doc.xpath('//span[@class="username" and @data-uid="1"]')
            self.assertEqual(len(labels), 2)
            for label in labels:
                self.assertIn("…", label.findtext('span[@class="handle"]'))
                self.assertEqual(label.xpath('./span[@class="suffix" and not(@hidden)]/text()'), [expected])
            self.assertEqual(sum(run.text == expected for run in pages[0].runs()), 2)

        label = f"{name} (UID 1)"
        with (
            HydroHandler(self.config) as handler,
            patch.object(handler, "get_daily", return_value=daily),
            patch.object(handler, "_user_info", side_effect=lambda uid, data: uid),
        ):
            check_suffix("(UID 1)")
            self.assertEqual(handler.get_user(name=label), "1")
            self.assertIsNone(handler.get_user(name=f"{name} (UID 99)"))
            daily.rankings.append(
                RankingData(user=UserData(name=label, uid="30", register_at=0), accepted="0", rank="31", unrated=False)
            )
            check_suffix("(UID 1)*")
            self.assertEqual(handler.get_user(name=label), "30")
            self.assertEqual(handler.get_user(name=label + "*"), "1")

    def test_rendered_whitespace_is_matched_before_similar_raw_names(self):
        daily = DailyJson(
            submissions=[],
            rankings=[
                RankingData(
                    user=UserData(name="甲   乙 (abc)", uid="1", register_at=0), accepted="2", rank="1", unrated=False
                ),
                RankingData(
                    user=UserData(name="甲 乙 (abcd)", uid="2", register_at=0), accepted="1", rank="2", unrated=False
                ),
            ],
        )
        with (
            HydroHandler(self.config) as handler,
            patch.object(handler, "get_daily", return_value=daily),
            patch.object(handler, "_user_info", side_effect=lambda uid, data: uid),
        ):
            self.assertEqual(handler.get_user(name="甲 乙 (abc)"), "1")
            self.assertEqual(handler.get_user(name="甲   乙 (abc)"), "1")
            daily.rankings.append(
                RankingData(
                    user=UserData(name="甲 乙 (abc)", uid="2", register_at=0), accepted="0", rank="3", unrated=False
                )
            )
            with self.assertRaisesRegex(PeeperError, "UID"):
                handler.get_user(name="甲 乙 (abc)")

    def test_board_labels_match_before_fuzzy_lookup_and_respect_old_names(self):
        daily = DailyJson(
            submissions=[
                SubmissionData(
                    user=UserData(name="甲", uid="1", register_at=0),
                    score=100,
                    verdict="Accepted",
                    problem_id="A",
                    problem_name="A",
                    at=1,
                )
            ],
            rankings=[
                RankingData(user=UserData(name="旧名", uid="1", register_at=0), accepted="3", rank="1", unrated=False),
                RankingData(user=UserData(name="甲", uid="2", register_at=0), accepted="2", rank="2", unrated=False),
                RankingData(
                    user=UserData(name="甲 (UID 1)", uid="3", register_at=0), accepted="1", rank="3", unrated=False
                ),
                RankingData(
                    user=UserData(name="重复记录", uid="2", register_at=0), accepted="0", rank="4", unrated=False
                ),
            ],
        )
        model = BoardViewDataModel(data=daily, target=date.today(), mode="rank")
        with (
            HydroHandler(self.config) as handler,
            patch.object(handler, "get_daily", return_value=daily),
            patch.object(handler, "_user_info", side_effect=lambda uid, data: uid) as fetch,
        ):
            for row in model.cumulative_ranking.rows:
                self.assertEqual(handler.get_user(name=row.user.text), row.user.uid)
            daily.rankings.append(
                RankingData(
                    user=UserData(name="甲 (UID 1)*", uid="2", register_at=0), accepted="0", rank="5", unrated=False
                )
            )
            fetch.reset_mock()
            with self.assertRaisesRegex(PeeperError, "UID"):
                handler.get_user(name="甲 (UID 1)*")
            fetch.assert_not_called()

    def test_ambiguous_name_never_fetches_an_arbitrary_profile(self):
        daily = DailyJson(
            submissions=[
                SubmissionData(
                    user=UserData(name="Alice", uid="1", register_at=0),
                    score=100,
                    verdict="Accepted",
                    problem_id="A",
                    problem_name="A",
                    at=1,
                )
            ],
            rankings=[
                RankingData(user=UserData(name="Alice", uid=uid, register_at=0), accepted="1", rank="1", unrated=False)
                for uid in ("1", "2")
            ],
        )
        with (
            patch.object(HydroHandler, "get_daily", return_value=daily),
            patch.object(HydroHandler, "_user_info") as fetch,
        ):
            for name in ("Alice", "Alic"):
                for _ in range(2):
                    with self.assertRaisesRegex(PeeperError, "UID") as caught:
                        generate_user_card(self.config, name=name)
                    self.assertEqual(caught.exception.code, ErrorCode.INVALID_ARGUMENT)
                    daily.rankings.reverse()
            fetch.assert_not_called()
            with HydroHandler(self.config) as handler:
                handler.get_user(uid="2")
            fetch.assert_called_once_with("2", daily)

    def test_repeated_and_historical_names_of_one_user_are_unambiguous(self):
        daily = DailyJson(
            submissions=[
                SubmissionData(
                    user=UserData(name=name, uid="1", register_at=0),
                    score=100,
                    verdict="Accepted",
                    problem_id="A",
                    problem_name="A",
                    at=i,
                )
                for i, name in enumerate(("旧名", "新名", "新名"))
            ],
            rankings=[
                RankingData(user=UserData(name="旧名", uid=1, register_at=0), accepted="1", rank="1", unrated=False)
            ],
        )
        with (
            HydroHandler(self.config) as handler,
            patch.object(handler, "get_daily", return_value=daily),
            patch.object(handler, "_user_info", side_effect=lambda uid, data: uid),
        ):
            self.assertEqual(handler.get_user(name="旧名"), "1")
            self.assertEqual(handler.get_user(name="新名"), "1")

    def test_fuzzy_ties_require_a_single_uid_across_all_best_matches(self):
        daily = DailyJson(
            submissions=[
                SubmissionData(
                    user=UserData(name="Alex3", uid="2", register_at=0),
                    score=100,
                    verdict="Accepted",
                    problem_id="A",
                    problem_name="A",
                    at=1,
                )
            ],
            rankings=[
                RankingData(
                    user=UserData(name=f"Alex{uid}", uid=uid, register_at=0), accepted="1", rank="1", unrated=False
                )
                for uid in ("1", "2")
            ],
        )
        with (
            HydroHandler(self.config) as handler,
            patch.object(handler, "get_daily", return_value=daily),
            patch.object(handler, "_user_info") as fetch,
        ):
            with self.assertRaisesRegex(PeeperError, "UID") as caught:
                handler.get_user(name="Alex")
            self.assertEqual(caught.exception.code, ErrorCode.INVALID_ARGUMENT)
            fetch.assert_not_called()
            daily.rankings.pop(0)
            handler.get_user(name="Alex")
            fetch.assert_called_once_with("2", daily)

    def test_metric_role_survives_relabeling_and_legacy_pairs(self):
        info = UserCardInfo(
            platform_name="OJ", handle="Alice",
            metrics=[
                UserCardMetric(label="通过题目", value="0"),
                UserCardMetric(label="Solved", value="10", role="accepted"),
                ("AC 率", "80"),
            ],
        )
        self.assertEqual(dict(info.metrics), {"通过题目": "0", "Solved": "10", "AC 率": "80"})
        self.assertEqual(info.metrics[1][1], "10")
        self.assertEqual([m.role == "accepted" for m in info.iter_metrics()], [False, True, True])
        info.accepted_metrics = {"通过题目"}
        self.assertEqual([m.role == "accepted" for m in info.iter_metrics()], [False, True, False])

    def test_hydro_provides_structured_card_metrics(self):
        user = UserData(name="Alice", uid="1", register_at=0)
        user.progress = "解决了 8 道题目"
        daily = DailyJson(
            submissions=[
                SubmissionData(user=user, score=100, verdict="Accepted", problem_id="A", problem_name="A", at=1)
            ],
            rankings=[],
        )
        with (
            HydroHandler(self.config) as handler,
            patch.object(handler, "get_daily", return_value=daily),
            patch("peeper.handlers.hydro.handler.fetch_user", return_value=user),
            patch("peeper.handlers.hydro.handler.fetch_recent_submissions", return_value=[]),
        ):
            info = UserCardViewDataModel(data=handler.get_user(uid="1"))
        self.assertEqual(dict(info.metrics)["通过题目"], "8")
        self.assertEqual([item.role for item in info.metrics], ["accepted", "normal", "normal", "accepted"])

    def test_exact_submission_name_beats_similar_ranked_name(self):
        daily = DailyJson(
            submissions=[
                SubmissionData(
                    user=UserData(name="Alicia", uid="4", register_at=0),
                    score=0,
                    verdict="Wrong Answer",
                    problem_id="1",
                    problem_name="A",
                    at=0,
                )
            ],
            rankings=[
                RankingData(user=UserData(name="Alice", uid="2", register_at=0), accepted="1", rank="1", unrated=False)
            ],
        )
        with (
            HydroHandler(self.config) as handler,
            patch.object(handler, "get_daily", return_value=daily),
            patch.object(handler, "_user_info", side_effect=lambda uid, data: uid),
        ):
            self.assertEqual(handler.get_user(name="Alicia"), "4")
            self.assertEqual(handler.get_user(name="Alic"), "2")
            self.assertIsNone(handler.get_user(name="ZZZZ"))

    def test_mixed_uid_recent_response(self):
        self.records[1]["status"] = 7
        with HydroHandler(self.config) as handler:
            handler.begin_session()
            rows = fetch_recent_submissions(handler, "2")
        self.assertEqual(len(rows), 4)
        self.assertNotIn("Compile Error", [row.verdict for row in rows])

    def test_old_row_does_not_hide_later_rows_on_same_page(self):
        self.records.insert(1, self.records.pop())
        with HydroHandler(self.config) as handler:
            handler.begin_session()
            self.assertEqual(len(fetch_submissions(handler, False)), 3)

    def test_historical_ties_at_cutoff(self):
        rows = [
            RankingData(user=UserData(name=str(i), uid=str(i), register_at=0), accepted=n, rank="1", unrated=False)
            for i, n in enumerate(["10", "010", "9"])
        ]
        model = BoardViewDataModel(
            data=DailyJson(submissions=[], rankings=rows), target=date.today(), mode="rank", limit=1
        )
        self.assertEqual([r.user.name for r in model.cumulative_ranking.rows], ["0", "1"])

    def test_invalid_query_and_cache_policy_fail_before_login(self):
        for call in [
            lambda: generate_user_card(self.config, uid=" "),
            lambda: generate_user_card(self.config, name="", uid="2"),
            lambda: generate_user_card(self.config, uid=2),
            lambda: get_daily(self.config, date.today(), cache_only=None),
        ]:
            with self.subTest(call=call):
                with self.assertRaises(PeeperError) as error:
                    call()
                self.assertEqual(error.exception.code, ErrorCode.INVALID_ARGUMENT)
        self.assertEqual(self.paths, [])

    def test_pending_then_completed_and_reused(self):
        respond = self.respond

        def pending(session, request):
            body = respond(session, request)
            if request.url.endswith("/record/rp") and self.paths.count("/record/rp") == 1:
                return {"rdoc": {"status": 20}}
            return body

        with (
            patch.object(self, "respond", pending),
            patch("peeper.handlers.hydro.refresh.time.sleep"),
            HydroHandler(self.config) as handler,
        ):
            handler.reload_all(["rp"])
            handler.reload_all(["rp"])
        self.assertEqual(self.scripts, ["rp"])
        self.assertEqual(self.paths.count("/record/rp"), 2)

    def test_queued_cancel_has_no_side_effect_and_worker_reuses_context_safely(self):
        marker = ContextVar("caller", default="outside")
        gate = Event()
        with ThreadPoolExecutor(1) as pool, patch.object(aio, "_worker", pool):
            blocker = aio.submit(gate.wait, 5)
            try:
                job = aio.submit(get_daily, self.config, date.today())
                self.assertTrue(job.cancel())
                token = marker.set("inside")
                try:
                    captured = aio.submit(marker.get)
                finally:
                    marker.reset(token)
            finally:
                gate.set()
            self.assertTrue(blocker.result(timeout=5))
            self.assertEqual(captured.result(timeout=5), "inside")
            self.assertEqual(aio.submit(marker.get).result(timeout=5), "outside")
            self.assertEqual(self.paths, [])

    def test_all_verdict_aliases_render_with_and_without_matches(self):
        for alias, verdict in ALIAS_MAP.items():
            for match in (True, False):
                other = "Accepted" if alias != "AC" else "Wrong Answer"
                row = SubmissionData(
                    user=UserData(name="Bob", uid="3", register_at=0),
                    score=0,
                    verdict=verdict if match else other,
                    problem_id="1",
                    problem_name="A",
                    at=0,
                )
                with (
                    self.subTest(alias=alias, match=match),
                    patch("peeper.api.render", wraps=render) as capture,
                ):
                    image = render_daily(
                        DailyJson(submissions=[row], rankings=[]), self.config, target=date.today(), verdict=alias
                    )
                    model = capture.call_args.args[2]
                    self.assertEqual(model.verdict, verdict)
                    self.assertEqual(model.summary.total, 1)
                    self.assertEqual(len(model.daily_ranking.rows), int(match))
                    self.assertGreater(image.height, 0)
        self.assertEqual(self.paths, [])

    def test_missing_user_returns_notice(self):
        with patch.object(HydroHandler, "get_user", return_value=None), patch("peeper.api.render") as view:
            generate_user_card(self.config, uid="404")
            info = view.call_args.args[2]
            self.assertTrue(info.missing)
            self.assertEqual(info.handle, "用户不存在")
            self.assertIn("404", info.timeline[0])

    def test_login_without_cookies_does_not_submit(self):
        with patch.object(self, "respond", return_value={}), self.assertRaises(PeeperError) as caught:
            get_daily(self.config, date.today())
        self.assertEqual(caught.exception.code, ErrorCode.AUTH)
        self.assertEqual(self.scripts, [])
        get_daily(self.config, date.today())
        self.assertCountEqual(self.scripts, ["problemStat", "rp"])

    def test_retry_after_today_fetch_failure_reuses_yesterday(self):
        real = fetch_submissions

        def fail_today(config, yesterday):
            if not yesterday:
                raise PeeperError(ErrorCode.TIMEOUT, "fixture")
            return real(config, yesterday)

        with (
            patch("peeper.handlers.hydro.handler.fetch_submissions", fail_today),
            self.assertRaises(PeeperError),
        ):
            get_daily(self.config, date.today())
        self.assertIsNotNone(self.config.storage.read_snapshot(self.config.board_key, date.today() - timedelta(days=1)))
        self.paths.clear()
        self.assertEqual(len(get_daily(self.config, date.today()).submissions), 3)
        self.assertNotIn("/ranking", self.paths)
        self.assertCountEqual(self.scripts, ["problemStat", "rp"])

    def test_ranking_without_end_marker_or_progress_aborts(self):
        original = self.respond
        for repeated in [True, False]:

            def broken(session, request, repeated=repeated):
                if "/ranking?" in request.url:
                    if self.paths.count("/ranking") >= 6:
                        raise RuntimeError("unbounded pagination")
                    request.url = request.url.split("?")[0] + "?page=1"
                    page = original(session, request)
                    if not repeated and isinstance(page, str):
                        return "<html>login</html>"
                    return page
                return original(session, request)

            self.paths.clear()
            with (
                self.subTest(repeated=repeated),
                patch.object(self, "respond", broken),
                HydroHandler(self.config) as handler,
            ):
                handler.begin_session()
                with self.assertRaises(PeeperError) as caught:
                    fetch_rankings(handler)
                self.assertEqual(caught.exception.code, ErrorCode.SOURCE)

    def test_submission_page_overlap_and_no_progress(self):
        rows = [dict(row, _id=i) for i, row in enumerate(self.records[:3])]
        original = self.respond
        pages = iter([rows[:2], rows[1:], [], rows, rows])

        def page(session, request):
            response = original(session, request)
            if "/record?" in request.url:
                response["rdocs"] = next(pages)
            return response

        with patch.object(self, "respond", page), HydroHandler(self.config) as handler:
            handler.begin_session()
            self.assertEqual(len(fetch_submissions(handler, False)), 3)
            with self.assertRaises(PeeperError) as caught:
                fetch_submissions(handler, False)
            self.assertEqual(caught.exception.code, ErrorCode.SOURCE)
