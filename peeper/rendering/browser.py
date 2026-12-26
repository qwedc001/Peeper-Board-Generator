"""所有 Playwright 对象只在一个工作线程内使用。每次截图独占一个离线上下文。"""

import atexit
from concurrent.futures import Future
from contextlib import ExitStack, closing
from pathlib import Path
from queue import SimpleQueue
from threading import Lock, Thread

from playwright.sync_api import Browser, Error, Route, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
_FONTS = (ROOT / "fonts").as_uri() + "/"
_LAYOUT = ROOT / "views/shared/layout.js"


def _capture(browser: Browser, url: str, html: str) -> bytes:
    def local_only(route: Route):
        request = route.request
        if request.url == url and request.resource_type == "document":
            route.fulfill(body=html, content_type="text/html;charset=utf-8")
        elif request.resource_type == "font" and request.url.startswith(_FONTS):
            route.continue_()
        else:
            route.abort()

    with closing(
        browser.new_context(offline=True, service_workers="block", device_scale_factor=1)
    ) as context:
        context.route("**/*", local_only)
        page = context.new_page()
        page.set_default_timeout(15000)
        # 只借用模板的本地 URL 解析相对字体路径，含用户数据的 HTML 不落盘。
        page.goto(url)
        bounds = page.evaluate(_LAYOUT.read_text(encoding="utf-8"))
        if bounds["width"] * bounds["height"] > 64_000_000:
            raise ValueError("图片尺寸过大")
        return page.screenshot(type="png", full_page=True, clip=bounds, omit_background=True)


def _run(queue: SimpleQueue) -> None:
    with ExitStack() as resources:
        browser = None
        while (job := queue.get()) is not None:
            url, html, result = job
            try:
                if browser is None or not browser.is_connected():
                    resources.close()
                    engine = resources.enter_context(sync_playwright())
                    browser = resources.enter_context(closing(engine.chromium.launch()))
                result.set_result(_capture(browser, url, html))
            except Exception as exc:  # noqa: BLE001  将工作线程异常原样交给调用方，避免请求一直等待。
                if isinstance(exc, Error):
                    browser = None  # 下一个请求重建已断开或超时的浏览器
                result.set_exception(exc)
            finally:
                del job, html, result


_jobs = SimpleQueue()
_lock = Lock()
_worker: Thread | None = None


def screenshot(template: Path, html: str) -> bytes:
    global _worker
    result = Future()
    with _lock:
        if _worker is None or not _worker.is_alive():
            _worker = Thread(target=_run, args=(_jobs,), daemon=True, name="peeper-chromium")
            _worker.start()
        _jobs.put((template.as_uri(), html, result))
    return result.result()


@atexit.register
def close_browser():
    """进程退出时释放浏览器，常驻调用方也可以在空闲时主动释放。"""
    global _worker
    with _lock:
        if _worker and _worker.is_alive():
            _jobs.put(None)
            _worker.join()
        _worker = None
