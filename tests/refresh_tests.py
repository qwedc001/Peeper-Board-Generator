"""No OJ credentials or HTTP server required. Processes share only the data directory and test signals."""

import json
import multiprocessing
import os
import tempfile
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from pathlib import Path
from unittest.mock import Mock, patch

import requests

from peeper import ErrorCode, PeeperError, get_daily, submit
from peeper.config import Config
from peeper.handlers.hydro import HydroHandler
from peeper.handlers.hydro.errors import HydroErrorCode
from peeper.handlers.hydro.refresh import HydroRefresh
from peeper.utils.storage import atomic_json
from peeper.storage import FileStorage, MemoryStorage

HTTP = "peeper.handlers.hydro.refresh.fetch_url"
HANDLER = "peeper.handlers.hydro.handler."


def config(root, board="one", **options):
    session = requests.Session()
    session.cookies.update({"sid": "mock", "sid.sig": "mock"})
    return Config(
        dict(
            handler="Hydro",
            id=board,
            url=f"https://example.org/d/{board}/",
            exclude_uid=[],
            exclude_reg_date="2000-01-01",
            **options,
        ),
        session=session,
        storage=FileStorage(root / "storage"),
    )


def reply(**data):
    return Mock(json=lambda: data)


def process_refresh(root, board, ready, release, crash=False):
    # Mock only the transport. Each spawned Python interpreter uses the real file lock and state.
    def request(url, **kwargs):
        if url.endswith("manage/script"):
            script = kwargs["json"]["id"]
            with (root / "submitted").open("a") as f:
                print(script, file=f)
            return reply(rid=script)
        with (root / "polled").open("a") as f:
            print(url, file=f)
        if crash:
            os._exit(15)  # after rid was persisted, while holding the OS lock
        if board == "owner":
            ready.set()
            if not release.wait(15):
                raise RuntimeError("test did not release owner")
        return reply(rdoc={"status": 1})

    with patch(HTTP, request):
        if board == "waiter":
            # Prove contention while the other process is polling, independent of startup timing.
            try:
                HydroHandler(config(root, board, lock_timeout=0)).reload_all()
            except PeeperError as exc:
                if exc.code != ErrorCode.LOCK_TIMEOUT:
                    raise
            else:
                raise AssertionError("second process acquired an occupied lock")
            ready.set()
        HydroHandler(config(root, board, lock_timeout=10)).reload_all()


class TestRefresh(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def spawn(self, board, ready, release, crash=False):
        process = multiprocessing.get_context("spawn").Process(
            target=process_refresh, args=(self.root, board, ready, release, crash)
        )
        process.start()

        def cleanup():
            release.set()
            process.join(3)
            if process.is_alive():
                process.kill()
                process.join()
            process.close()

        self.addCleanup(cleanup)
        return process

    def test_cross_process_wait_and_recheck(self):
        ctx = multiprocessing.get_context("spawn")
        entered, waiting, release = ctx.Event(), ctx.Event(), ctx.Event()
        owner = self.spawn("owner", entered, release)
        self.assertTrue(entered.wait(10))
        waiter = self.spawn("waiter", waiting, release)
        self.assertTrue(waiting.wait(10))
        self.assertEqual((self.root / "submitted").read_text().splitlines(), ["problemStat"])
        release.set()
        for process in (owner, waiter):
            process.join(10)
            self.assertEqual(process.exitcode, 0)
        self.assertEqual((self.root / "submitted").read_text().splitlines(), ["problemStat", "rp"])

    def test_crashed_owner_releases_lock_and_successor_resumes(self):
        ctx = multiprocessing.get_context("spawn")
        ready, release = ctx.Event(), ctx.Event()
        owner = self.spawn("crash", ready, release, crash=True)
        owner.join(10)
        self.assertEqual(owner.exitcode, 15)
        successor = self.spawn("recovery", ready, release)
        successor.join(10)
        self.assertEqual(successor.exitcode, 0)
        self.assertEqual((self.root / "submitted").read_text().splitlines(), ["problemStat", "rp"])

        self.assertEqual((self.root / "polled").read_text().splitlines(), [
            "https://example.org/d/crash/record/problemStat",
            "https://example.org/d/crash/record/problemStat",
            "https://example.org/d/recovery/record/rp",
        ])

    def test_ten_concurrent_requests_two_domains_one_instance(self):
        submitted = []
        start = threading.Barrier(10)

        def request(url, **kwargs):
            if url.endswith("manage/script"):
                submitted.append(kwargs["json"]["id"])
                return reply(rid="123")
            return reply(rdoc={"status": 1})

        def run(index):
            start.wait(5)
            return get_daily(config(self.root, str(index % 2)), date.today())

        with (
            patch(HTTP, request),
            patch(HANDLER + "fetch_submissions", return_value=[]),
            patch(HANDLER + "fetch_rankings", return_value=[]) as ranking,
            ThreadPoolExecutor(10) as pool,
        ):
            results = list(pool.map(run, range(10)))
            self.assertFalse(any(item.estimated for item in results))
            self.assertEqual(ranking.call_count, 2)
        self.assertEqual(submitted, ["problemStat", "rp"])
        self.assertEqual(len(list((self.root / "storage/boards").glob("*/*.json"))), 4)

    def test_background_distinct_instances_overlap(self):
        barrier = threading.Barrier(2)

        def request(url, **kwargs):
            if url.endswith("manage/script"):
                barrier.wait(5)
                return reply(rid="abc")
            return reply(rdoc={"status": 1})

        with patch(HTTP, request):
            futures = [
                submit(HydroHandler(config(self.root, key, instance_id=key)).reload_all) for key in ("a", "b")
            ]
            for future in futures:
                future.result(10)
        self.assertEqual(len(list((self.root / "storage/instances").glob("*.json"))), 2)

    def test_timeout_resumes_original_record(self):
        cfg = config(self.root, refresh_timeout=0)
        with patch(HTTP, side_effect=[reply(rid="old"), reply(rdoc={"status": 20})]):
            with self.assertRaises(PeeperError) as caught:
                HydroHandler(cfg).reload_all()
        self.assertEqual(caught.exception.detail_code, HydroErrorCode.REFRESH_TIMEOUT)
        with patch(
            HTTP, side_effect=[reply(rdoc={"status": 1}), reply(rid="rp"), reply(rdoc={"status": 1})]
        ) as http:
            HydroHandler(cfg).reload_all()
            self.assertTrue(http.call_args_list[0].args[0].endswith("record/old"))
            self.assertEqual(http.call_args_list[1].kwargs["json"]["id"], "rp")

    def test_ambiguous_post_is_not_retried(self):
        cfg = config(self.root)
        with patch(HTTP, side_effect=ConnectionError) as http:
            for _ in range(2):
                with self.assertRaises(PeeperError) as caught:
                    HydroHandler(cfg).reload_all()
                self.assertEqual(caught.exception.detail_code, HydroErrorCode.REFRESH_UNKNOWN)
            http.assert_called_once()

    def test_unknown_keeps_source_for_manual_recovery(self):
        for store in (MemoryStorage(), FileStorage(self.root)):
            cfg = config(self.root, instance_id="shared").copy(storage=store)
            owner = HydroHandler(cfg)
            alias = HydroHandler(cfg)
            alias.url = "https://alias.invalid/"
            with patch(HTTP, side_effect=ConnectionError), self.assertRaises(PeeperError):
                owner.reload_all(("rp",))
            state = store.read_state(owner.instance_key)
            self.assertEqual(state["rp"]["status"], "unknown")
            self.assertEqual(state["rp"]["source_url"], owner.url)
            state["rp"].update(status="running", record_id="recovered")
            store.write_state(owner.instance_key, state)
            with patch(HTTP) as http, self.assertRaises(PeeperError) as caught:
                alias.reload_all(("rp",))
            http.assert_not_called()
            self.assertEqual(caught.exception.detail_code, HydroErrorCode.REFRESH_UNKNOWN)
            with patch(HTTP, return_value=reply(rdoc={"status": 1})) as http:
                owner.reload_all(("rp",))
            http.assert_called_once()
            self.assertEqual(http.call_args.args[0], owner.url + "record/recovered")

    def test_running_without_source_never_guesses_poll_location(self):
        for store in (MemoryStorage(), FileStorage(self.root)):
            owner = HydroHandler(config(self.root).copy(storage=store))
            state = {"rp": {"status": "running", "record_id": "old", "started_at": time.time()}}
            store.write_state(owner.instance_key, state)
            with patch(HTTP) as http, self.assertRaises(PeeperError) as caught:
                owner.reload_all(("rp",))
            self.assertEqual(caught.exception.detail_code, HydroErrorCode.REFRESH_UNKNOWN)
            http.assert_not_called()
            self.assertEqual(store.read_state(owner.instance_key), state)

    def test_impossible_completion_day_cannot_trigger_repeated_posts(self):
        for store in (MemoryStorage(), FileStorage(self.root)):
            for delta in (-1, 1):
                owner = HydroHandler(config(self.root, instance_id=str(delta)).copy(storage=store))
                stamp = (datetime.now().astimezone() + timedelta(days=delta)).isoformat()
                responses = [reply(rid="accepted"), reply(rdoc={"status": 1, "judgeAt": stamp})]
                with patch(HTTP, side_effect=responses) as http:
                    for _ in range(2):
                        with self.assertRaises(PeeperError) as caught:
                            owner.reload_all()
                        self.assertEqual(caught.exception.detail_code, HydroErrorCode.REFRESH_UNKNOWN)
                self.assertEqual(http.call_count, 2)
                self.assertEqual(store.read_state(owner.instance_key)["problemStat"]["status"], "undated")

    def test_recovered_success_with_uncertain_date_never_reposts_that_day(self):
        yesterday = (datetime.now() - timedelta(days=1)).timestamp()
        for store in (MemoryStorage(), FileStorage(self.root)):
            owner = HydroHandler(config(self.root).copy(storage=store))
            for started in (None, yesterday):
                for judge_at in (None, "malformed", "2026-01-01T00:00:00"):
                    entry = {"status": "running", "record_id": "old", "source_url": owner.url}
                    if started is not None:
                        entry["started_at"] = started
                    store.write_state(owner.instance_key, {"rp": entry})
                    with patch(HTTP, return_value=reply(rdoc={"status": 1, "judgeAt": judge_at})) as http:
                        for _ in range(2):
                            with self.assertRaises(PeeperError) as caught:
                                owner.reload_all()
                            self.assertEqual(caught.exception.detail_code, HydroErrorCode.REFRESH_UNKNOWN)
                    http.assert_called_once()
                    self.assertEqual(http.call_args.kwargs["method"], "get")
                    saved = store.read_state(owner.instance_key)["rp"]
                    self.assertEqual(saved["status"], "undated")
                    self.assertEqual(saved["record_id"], "old")

            # 人工核对后可以在当天恢复，次日也可安全自动发起新任务。
            store.write_state(owner.instance_key, {"rp": dict(saved, status="completed", completed_at=time.time())})
            with patch(HTTP) as http:
                owner.reload_all(("rp",))
            http.assert_not_called()
            store.write_state(owner.instance_key, {"rp": dict(saved, observed_at=yesterday)})
            with patch(HTTP, side_effect=[reply(rid="new"), reply(rdoc={"status": 1})]) as http:
                owner.reload_all(("rp",))
                owner.reload_all(("rp",))
            self.assertEqual(http.call_count, 2)
            self.assertEqual(http.call_args_list[0].kwargs["json"]["id"], "rp")

    def test_failed_rp_only_retries_rp(self):
        cfg = config(self.root)
        with patch(
            HTTP,
            side_effect=[
                reply(rid="a"),
                reply(rdoc={"status": 1}),
                reply(rid="b"),
                reply(rdoc={"status": 8}),
            ],
        ):
            with self.assertRaises(PeeperError) as caught:
                HydroHandler(cfg).reload_all()
        self.assertEqual(caught.exception.to_dict()["detail_code"], "hydro.refresh_failed")
        with patch(HTTP, side_effect=[reply(rid="c"), reply(rdoc={"status": 1})]) as http:
            HydroHandler(cfg).reload_all()
            self.assertEqual(http.call_args_list[0].kwargs["json"]["id"], "rp")

    def test_completed_refresh_without_a_board_snapshot(self):
        cfg = config(self.root)
        cfg.storage.write_state(HydroHandler(cfg).instance_key, {
            script: {"status": "completed", "completed_at": time.time()} for script in ("problemStat", "rp")
        })
        with (
            patch(HTTP) as http,
            patch(HANDLER + "fetch_rankings", return_value=[]) as ranking,
            patch(HANDLER + "fetch_submissions", return_value=[]),
        ):
            get_daily(cfg, date.today())
            get_daily(cfg, date.today())
            http.assert_not_called()
            ranking.assert_called_once()

    def test_failed_write_keeps_old_snapshot(self):
        path = self.root / "cache.json"
        atomic_json(path, {"old": True})
        with self.assertRaises(PeeperError):
            atomic_json(path, {"bad": object()})
        self.assertEqual(json.loads(path.read_text()), {"old": True})
        self.assertEqual(list(self.root.iterdir()), [path])

    def test_instance_lock_held_through_ranking_and_snapshot_write(self):
        other = HydroHandler(config(self.root, "two", lock_timeout=0))
        observed = []

        def verify_locked():
            with self.assertRaises(PeeperError) as caught:
                with other.instance_lock():
                    self.fail("instance was released before publication")
            self.assertEqual(caught.exception.code, ErrorCode.LOCK_TIMEOUT)
            observed.append(True)

        def rankings(cfg):
            verify_locked()
            return []

        save_snapshot = FileStorage.write_snapshot

        def publish(storage, board, data):
            if not observed or len(observed) == 1:
                verify_locked()
            save_snapshot(storage, board, data)

        with (
            patch.object(HydroRefresh, "ensure_locked", return_value="test"),
            patch(HANDLER + "fetch_rankings", rankings),
            patch(HANDLER + "fetch_submissions", return_value=[]),
            patch.object(FileStorage, "write_snapshot", publish),
        ):
            get_daily(config(self.root), date.today())
        self.assertEqual(len(observed), 2)
        with other.instance_lock():
            pass

    def test_previous_day_and_sudo_challenge(self):
        cfg = config(self.root, credentials={"uname": "demo", "password": "fixture"})
        cfg.storage.write_state(HydroHandler(cfg).instance_key, {"rp": {"status": "completed", "completed_at": 1}})
        with patch(
            HTTP, side_effect=[reply(url="user/sudo"), reply(), reply(rid="abc"), reply(rdoc={"status": 1})]
        ) as http:
            HydroHandler(cfg).reload_all(("rp",))
            self.assertTrue(http.call_args_list[1].args[0].endswith("user/sudo"))
        with patch(HTTP) as http:
            HydroHandler(cfg).reload_all(("rp",))
            http.assert_not_called()

    def test_sudo_retry_after_midnight_dates_the_actual_post(self):
        yesterday = (datetime.now() - timedelta(days=1)).timestamp()
        today = time.time()
        for store in (MemoryStorage(), FileStorage(self.root)):
            cfg = config(self.root, credentials={"uname": "demo", "password": "fixture"}).copy(storage=store)
            owner = HydroHandler(cfg)
            posts = []

            def request(url, **kwargs):
                if url.endswith("manage/script"):
                    posts.append(store.read_state(owner.instance_key)["rp"])
                    return reply(url="user/sudo") if len(posts) == 1 else reply(rid="abc")
                if url.endswith("user/sudo"):
                    return reply()
                return reply(rdoc={"status": 1})

            with patch("peeper.handlers.hydro.refresh.time") as clock, patch(HTTP, request):
                clock.time.side_effect = [yesterday, today, today]
                owner.reload_all(("rp",))
                owner.reload_all(("rp",))
            self.assertEqual([(p["status"], p["started_at"]) for p in posts],
                             [("unknown", yesterday), ("unknown", today)])
            saved = store.read_state(owner.instance_key)["rp"]
            self.assertEqual(saved["status"], "completed")
            self.assertEqual(saved["completed_at"], today)

    def test_lock_io_error(self):
        (self.root / "storage").write_text("not a directory")
        with self.assertRaises(PeeperError) as caught:
            HydroHandler(config(self.root)).reload_all()
        self.assertEqual(caught.exception.code, ErrorCode.LOCK_IO)
