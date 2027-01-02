"""Offline checks at the boundary between Hydro HTTP responses and persistent observations."""

from datetime import date, datetime, timedelta
from unittest.mock import patch

from peeper import ErrorCode, PeeperError, get_daily
from peeper.models import DailySnapshot, RankingData, UserData
from peeper.storage import FileStorage, MemoryStorage
from tests.offline_hydro import OfflineHydro, configured


class TestRankingPublication(OfflineHydro):
    def test_invalid_instance_id_never_logs_in_or_creates_locks(self):
        path = self.root / "store"
        for store in (MemoryStorage(), FileStorage(path)):
            for value in (["x"], {}, 1, False, None, "", "   "):
                cfg = self.config.copy(storage=store)
                with self.subTest(store=type(store).__name__, value=value), self.assertRaises(PeeperError) as caught:
                    cfg = configured(cfg, instance_id=value)
                    get_daily(cfg, date.today())
                self.assertEqual(caught.exception.code, ErrorCode.INVALID_ARGUMENT)
                self.assertEqual(self.paths, [])
                self.assertFalse(path.exists())

    def test_bad_page_does_not_publish_or_require_another_script_run(self):
        today = date.today()
        yesterday = today - timedelta(days=1)
        old = DailySnapshot(
            day=today,
            submissions=[],
            rankings=[
                RankingData(user=UserData(name="A", uid="2", register_at=0), accepted="8", rank="1", unrated=False)
            ],
            captured_at=datetime.now().astimezone(),
            refresh_batch="old",
        )
        valid = self.respond
        for failure in ("missing", "negative", "empty", "truncated", "empty_json", "bad_uid", "partial_json"):
            for store in (MemoryStorage(), FileStorage(self.root / failure)):
                with self.subTest(failure=failure, store=type(store).__name__):
                    self.paths.clear()
                    self.scripts.clear()
                    cfg = self.config.copy(storage=store)
                    store.write_snapshot(cfg.board_key, old)

                    def broken(session, request):
                        page = valid(session, request)
                        if not request.url.endswith("/ranking?page=1"):
                            return page
                        if isinstance(page, dict):
                            if failure == "empty_json":
                                return {"udocs": []}
                            if failure == "partial_json":
                                page["udocs"].pop(0)
                            if failure == "bad_uid":
                                page["udocs"][0]["_id"] = 99
                            return page
                        if failure == "missing":
                            return page.replace(">11<", ">—<")
                        if failure == "negative":
                            return page.replace(">11<", ">-1<")
                        if failure == "empty":
                            return '<div class="nothing-icon"></div>'
                        if failure == "truncated":
                            return page.split("</tr>")[0] + "</tr></tbody></table>"
                        return page

                    with patch.object(self, "respond", broken), self.assertRaises(PeeperError) as caught:
                        get_daily(cfg, today)
                    self.assertEqual(caught.exception.code, ErrorCode.SOURCE)
                    self.assertEqual(store.read_snapshot(cfg.board_key, today), old)
                    self.assertIsNone(store.read_snapshot(cfg.board_key, yesterday))
                    self.paths.clear()
                    self.assertEqual(get_daily(cfg, today).rankings[0].accepted, "11")
                    self.assertIn("/ranking", self.paths)
                    self.assertEqual(self.scripts, ["problemStat", "rp"])

    def test_invalid_scores_are_source_errors_on_both_backends(self):
        today = date.today()
        for store in (MemoryStorage(), FileStorage(self.root / "scores")):
            cfg = self.config.copy(storage=store)
            for score in (None, False, float("inf"), "100"):
                with patch.dict(self.records[-1], score=score), self.assertRaises(PeeperError) as caught:
                    get_daily(cfg, today)
                self.assertEqual(caught.exception.code, ErrorCode.SOURCE)
                for day in (today, today - timedelta(days=1)):
                    self.assertIsNone(store.read_snapshot(cfg.board_key, day))
            self.assertEqual(len(get_daily(cfg, today).submissions), 3)

    def test_matching_but_invalid_uid_cannot_poison_the_next_read(self):
        today = date.today()
        original = self.respond
        for uid in ("+2", "2_0"):
            def invalid(session, request):
                page = original(session, request)
                if request.url.endswith("/ranking?page=1"):
                    if isinstance(page, str):
                        return page.replace('/user/2"', f'/user/{uid}"')
                    page["udocs"][0]["_id"] = uid
                return page

            for store in (MemoryStorage(), FileStorage(self.root / uid)):
                self.scripts.clear()
                cfg = self.config.copy(storage=store)
                with patch.object(self, "respond", invalid), self.assertRaises(PeeperError) as caught:
                    get_daily(cfg, today)
                self.assertEqual(caught.exception.code, ErrorCode.SOURCE)
                for day in (today, today - timedelta(days=1)):
                    self.assertIsNone(store.read_snapshot(cfg.board_key, day))
                self.assertEqual(get_daily(cfg, today).rankings[0].uid, "2")
                self.assertEqual(self.scripts, ["problemStat", "rp"])

    def test_matching_empty_page_is_valid(self):
        valid = self.respond

        def empty(session, request):
            if "/ranking?" in request.url:
                request.url = request.url.split("?")[0] + "?page=2"
            return valid(session, request)

        with patch.object(self, "respond", empty):
            self.assertEqual(get_daily(self.config, date.today()).rankings, [])

    def test_pinned_user_is_not_counted_twice(self):
        valid = self.respond

        def pinned(session, request):
            page = valid(session, request)
            if request.url.endswith("/ranking?page=1") and isinstance(page, str):
                first = page.split("<tbody>")[1].split("</tr>")[0] + "</tr>"
                return page.replace("<tbody>", "<tbody>" + first.replace(">11<", ">19<"))
            return page

        with patch.object(self, "respond", pinned):
            data = get_daily(self.config, date.today())
        self.assertEqual([row.accepted for row in data.rankings], ["11", "10"])
