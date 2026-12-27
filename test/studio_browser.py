"""可选的编辑器端到端冒烟测试。只修改临时主题副本，运行方式见 docs/themes.md。"""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread

from playwright.sync_api import expect, sync_playwright

from studio.__main__ import StudioServer
from studio.workspace import Workspace


def exercise(page, root: Path):
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.set_default_timeout(10000)
    frame = page.frame_locator("#frame")
    header = frame.locator("header")
    style = root / "night/board.css"
    original = style.read_text(encoding="utf-8")
    code = page.locator("#code")

    # 点选画布里的标题，不依赖窗口尺寸或缩放比例。
    expect(page.locator("#status")).to_have_text("实时预览", timeout=15000)
    expect(header).to_have_css("padding-top", "38px")
    rect = header.bounding_box()
    page.mouse.click(rect["x"] + 6, rect["y"] + 6)
    expect(page.locator("#crumbs button").last).to_have_text("header")
    expect(code).to_be_focused()
    expect(page.locator("#rules button").first).to_contain_text("night/board.css")
    page.fill("#padding-top", "48")
    page.fill("#margin-bottom", "-12")
    expect(header).to_have_css("padding-top", "48px")
    expect(header).to_have_css("margin-bottom", "-12px")
    expect(page.locator("#overlay .negative")).to_have_count(1)
    assert "padding-top: 48px;" in code.input_value()
    assert style.read_text(encoding="utf-8") == original
    page.click("#undo")
    expect(header).to_have_css("margin-bottom", "0px")
    page.click("#save")
    expect(page.locator("#saved")).to_have_text("与磁盘一致")
    assert "padding-top: 48px;" in style.read_text(encoding="utf-8")

    # 外部改动先触发热更新，有未保存草稿时只能由用户明确放弃草稿。
    style.write_text(original.replace("padding-top: 38px", "padding-top: 53px"), encoding="utf-8")
    expect(header).to_have_css("padding-top", "53px")
    code.fill(original.replace("padding-top: 38px", "padding-top: 60px"))
    expect(header).to_have_css("padding-top", "60px")
    style.write_text(original, encoding="utf-8")
    expect(page.locator("#conflict")).to_be_visible()
    expect(page.locator("#save")).to_be_disabled()
    expect(header).to_have_css("padding-top", "60px")
    page.once("dialog", lambda dialog: dialog.accept())
    page.click("#reload")
    expect(header).to_have_css("padding-top", "38px")

    # 未完成的 Jinja 语句保留上一帧，修好后恢复热更新。
    page.click('[data-tab="html"]')
    template = code.input_value()
    code.fill("{% if %}")
    expect(page.locator("#error")).to_contain_text("night/board.html")
    expect(header).to_be_visible()
    code.fill(template.replace("{{ board.title }}", "自定义标题"))
    expect(frame.locator("h1")).to_contain_text("自定义标题")
    code.fill(template)

    page.select_option("#sample", label="用户名片")
    page.click('[data-tab="data"]')
    page.get_by_label("用户名", exact=True).fill("方小满")
    expect(frame.locator("h3")).to_have_text("方小满")
    expect(frame.locator(".portrait img")).to_be_visible()
    page.click("#json-tab")
    data = json.loads(page.input_value("#json"))
    page.fill("#json", "{")
    expect(page.locator("#error")).to_be_visible()
    page.fill("#json", json.dumps(dict(data, handle="Sky & Sea")))
    page.select_option("#theme", "misc")
    expect(frame.locator("h1")).to_have_text("Sky & Sea")
    page.click("#output")
    image = page.locator("#png")
    expect(image).to_be_visible()
    before = image.get_attribute("src")
    page.fill("#json", json.dumps(dict(data, handle="海上日出")))
    expect(image).not_to_have_attribute("src", before)
    with page.expect_download() as event:
        page.click("#export")
    assert event.value.path().read_bytes().startswith(b"\x89PNG\r\n\x1a\n")
    # 复现同一份数据，再切回原样例，检查表单输入没有丢失。
    page.click("#design")
    with page.expect_download() as exported:
        page.click("#export-data")
    payload = exported.value.path().read_bytes()
    assert json.loads(payload)["handle"] == "海上日出"
    page.set_input_files("#import", {"name": "case.json", "mimeType": "application/json", "buffer": payload})
    expect(page.locator("#sample")).to_have_value("custom")
    expect(frame.locator("h1")).to_have_text("海上日出")
    page.select_option("#sample", label="今日榜")
    expect(frame.locator("article.board")).to_be_visible()
    page.select_option("#sample", label="用户名片")
    expect(frame.locator("h1")).to_have_text("海上日出")
    assert not errors, errors


def main():
    with TemporaryDirectory() as tmp, sync_playwright() as playwright:
        root = Path(tmp)
        for name, text in Workspace().snapshot()[1].items():
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        with StudioServer(0, Workspace(root)) as server:
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                browser = playwright.chromium.launch()
                page = browser.new_page(viewport={"width": 1440, "height": 900})
                page.goto(f"http://{server.host}/")
                exercise(page, root)
                browser.close()
            finally:
                server.shutdown()
                thread.join()


if __name__ == "__main__":
    main()
