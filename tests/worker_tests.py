"""渲染线程在压力、超时和重启下的行为。"""

from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from math import atan2
from threading import Event, current_thread
from unittest import TestCase
from unittest.mock import Mock, patch
from weakref import finalize, ref

from PIL import Image, ImageChops

from peeper import ErrorCode, PeeperError
from peeper.rendering import worker


class TestWorker(TestCase):
    def setUp(self):
        worker.close_renderer()
        self.engine = self.enterContext(patch.object(worker, "Engine", side_effect=object))
        self.enterContext(patch.object(worker, "_QUEUE_LIMIT", 1))
        self.addCleanup(worker.close_renderer)

    def test_concurrent_calls_share_one_thread_and_engine(self):
        self.engine.assert_not_called()
        with ThreadPoolExecutor(8) as pool:
            results = list(pool.map(lambda i: worker.run(lambda e: (e, current_thread(), i)), range(16)))
        self.assertEqual([i for _, _, i in results], list(range(16)))
        self.assertEqual(len({(e, thread) for e, thread, _ in results}), 1)
        self.assertIsNot(results[0][1], current_thread())
        self.engine.assert_called_once_with()

    def test_close_finishes_work_then_restarts(self):
        started, release = Event(), Event()

        def block(engine):
            started.set()
            self.assertTrue(release.wait(5))
            return engine

        with ThreadPoolExecutor(2) as pool:
            first = pool.submit(worker.run, block)
            try:
                self.assertTrue(started.wait(2))
                closing = pool.submit(worker.close_renderer)
                self.assertFalse(closing.done())
            finally:
                release.set()
            closing.result(timeout=2)
        worker.close_renderer()
        self.assertIsNot(first.result(), worker.run(lambda e: e))

    def test_timeout_skips_pending_job_and_keeps_queue_bounded(self):
        started, release = Event(), Event()
        expired = Mock()

        def block(_):
            started.set()
            return release.wait(5)

        with ThreadPoolExecutor(2) as pool:
            active = pool.submit(worker.run, block)
            try:
                self.assertTrue(started.wait(2))
                with patch.object(worker, "_TIMEOUT", 0.05):
                    with self.assertRaises(PeeperError) as caught:
                        worker.run(expired)
                    self.assertEqual(caught.exception.code, ErrorCode.TIMEOUT)
                    self.assertFalse(worker._pending)
                waiting = pool.submit(worker.run, lambda _: 42)
                with worker._ready:
                    self.assertTrue(worker._ready.wait_for(lambda: worker._pending, timeout=2))
                with patch.object(worker, "_TIMEOUT", 0.05), self.assertRaises(PeeperError) as full:
                    worker.run(expired)
                self.assertEqual(full.exception.code, ErrorCode.TIMEOUT)
            finally:
                release.set()
            self.assertTrue(active.result(timeout=2))
            self.assertEqual(waiting.result(timeout=2), 42)
        expired.assert_not_called()

    def test_timed_out_render_stays_in_one_worker_until_it_finishes(self):
        started, release = Event(), Event()

        def block(_):
            started.set()
            release.wait(5)

        try:
            with patch.object(worker, "_TIMEOUT", 0.1):
                with self.assertRaises(PeeperError) as timed_out:
                    worker.run(block)
                self.assertTrue(started.is_set())
                self.assertEqual(timed_out.exception.code, ErrorCode.TIMEOUT)
                with self.assertRaises(PeeperError) as closing:
                    worker.close_renderer()
                self.assertEqual(closing.exception.code, ErrorCode.TIMEOUT)
                with self.assertRaises(PeeperError):
                    worker.run(lambda _: 42)
                self.engine.assert_called_once_with()
        finally:
            release.set()
        self.assertEqual(worker.run(lambda _: 42), 42)
        self.assertEqual(self.engine.call_count, 2)

    def test_failure_preserves_original_exception_and_recovers(self):
        failure = TimeoutError("callback failed")
        with self.assertRaises(TimeoutError) as caught:
            worker.run(Mock(side_effect=failure))
        self.assertIs(caught.exception, failure)
        self.assertEqual(worker.run(lambda _: 42), 42)
        self.assertEqual(self.engine.call_count, 2)

    def test_idle_worker_releases_last_request_and_result(self):
        released = Event()
        payload = Mock()
        finalize(payload, released.set)
        self.assertIs(worker.run(lambda _, request=payload: request), payload)
        del payload
        self.assertTrue(released.wait(2))


class TestEngine(TestCase):
    def test_failure_releases_native_renderer_before_traceback_is_discarded(self):
        worker.close_renderer()
        native = worker.run(lambda e: ref(e._renderer))
        try:
            worker.run(lambda e: e.measure("<p>test</p>", -1))
        except (OverflowError, ValueError) as exc:
            self.assertIsNotNone(exc.__traceback__)
            self.assertIsNone(native())
        else:
            self.fail("A negative viewport width must fail")

    def test_oversized_canvas_fails_before_rasterization(self):
        def check(engine):
            with patch.object(engine._renderer, "render_compiled") as draw:
                with self.assertRaises(ValueError):
                    engine.render('<div style="height:16001px"></div>', 4000)
                draw.assert_not_called()

        worker.run(check)

    def test_diagonal_uses_content_aspect_ratio(self):
        html = """<style>
            main { padding: 12px }
            section { height: 160px; background: linear-gradient(var(--diagonal), red, blue) }
            </style><main><section></section></main>"""
        actual = worker.run(lambda e: e.render(html, 120, inset=12))
        reference = html.replace("var(--diagonal)", f"{atan2(96, -160)}rad")
        expected = worker.run(lambda e: e.render(reference, 120))
        with Image.open(BytesIO(actual)) as a, Image.open(BytesIO(expected)) as b:
            self.assertEqual(a.size, (120, 184))
            self.assertNotEqual(a.getpixel((16, 16)), a.getpixel((100, 160)))
            for _, high in ImageChops.difference(a.convert("RGBA"), b.convert("RGBA")).getextrema():
                self.assertLessEqual(high, 1)
