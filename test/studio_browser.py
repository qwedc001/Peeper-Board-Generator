"""可选的编辑器端到端冒烟测试。只修改临时主题副本，运行方式见 docs/offline-audit.md。"""

import argparse
import base64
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
    responses = []
    page.on("response", lambda r: responses.append(r) if r.url.endswith("/preview") else None)
    image = page.locator("#png")
    status = page.locator("#status")

    def ready():
        expect(status).to_have_text("实时预览", timeout=15000)
        expect(image).to_be_visible()
        expect(page.locator("#export")).to_be_enabled()

    def frame():
        response = responses[-1]
        content = response.body()
        offset = int(response.headers["x-layout-bytes"])
        return json.loads(content[:offset]), content[offset:]

    def point(x, y):
        # 按实际 PNG 像素点击，不从 HTML 模板读取元素的位置。
        page.locator("#viewport").evaluate(
            "(v, y) => v.scrollTop = y * v.querySelector('img').width / v.querySelector('img').naturalWidth - 250",
            y,
        )
        rect = image.bounding_box()
        scale = rect["width"] / image.evaluate("img => img.naturalWidth")
        page.mouse.click(rect["x"] + x * scale, rect["y"] + y * scale)

    def check_rect(selector, x, y, width, height):
        rect = image.bounding_box()
        scale = rect["width"] / image.evaluate("img => img.naturalWidth")
        overlay = page.locator(selector).bounding_box()
        for key, expected in zip(("x", "y", "width", "height"), (x, y, width, height), strict=True):
            offset = rect[key] if key in ("x", "y") else 0
            actual = (overlay[key] - offset) / scale
            assert abs(actual - expected) < 0.15, (selector, key, actual, expected)

    style = root / "night/board.css"
    original = style.read_text(encoding="utf-8")
    code = page.locator("#code")

    ready()
    expect(page.locator("#styles")).to_be_hidden()
    expect(page.locator("#size")).to_have_text("1336 × 2940 px")
    point(668, 915)
    expect(page.locator("#crumbs button").last).to_have_text("div.features")
    check_rect("#bounds", 128, 902, 1080, 146)
    check_rect("#bands .margin", 128, 834, 1080, 68)
    # 拖住一次渲染，交错输入时旧响应不能覆盖较新的草稿。
    pending = []
    page.route("**/preview", lambda route: pending.append(route), times=1)
    with page.expect_request("**/preview"):
        page.fill("#margin-top", "80")
    page.fill("#margin-top", "40")
    expect(page.locator("#export")).to_be_disabled()
    pending[0].continue_()
    ready()
    expect(page.locator("#size")).to_have_text("1336 × 2912 px")
    check_rect("#bounds", 128, 874, 1080, 146)
    check_rect("#bands .margin", 128, 834, 1080, 40)
    page.click("#show-margin")
    expect(page.locator("#bands .margin")).to_have_count(0)
    page.click("#show-margin")
    # 两次编辑都能撤销，即便中间那一帧没有显示。
    for margin in (80, 68):
        page.click("#undo")
        ready()
        expect(page.locator("#margin-top")).to_have_value(str(margin))
    # 同名规则选中哪一条就修改哪一条，下一次渲染后也不能跳回最后一条。
    duplicate = original.replace("margin-top: 68px;", "margin-top: 68px !important;")
    code.fill(duplicate + "\n.features { color: #aaa; }")
    ready()
    rules = page.locator("#rules button").filter(has_text=".features")
    expect(rules).to_have_count(2)
    rules.last.click()
    page.fill("#margin-top", "40")
    ready()
    expect(rules.last).to_have_attribute("aria-pressed", "true")
    assert "margin-top: 40px !important;" in code.input_value()
    assert code.input_value().endswith(".features { color: #aaa; }")
    check_rect("#bands .margin", 128, 834, 1080, 40)
    code.fill(original)
    ready()

    page.click("#plus")
    point(135, 130)
    check_rect("#bounds", 128, 124, 1080, 266)
    check_rect("#bands .padding", 128, 124, 1080, 38)
    expect(page.locator("#crumbs button").last).to_have_text("header")
    expect(code).to_be_focused()
    expect(page.locator("#rules button").first).to_contain_text("night/board.css")
    page.fill("#padding-top", "48")
    page.fill("#margin-bottom", "-12")
    ready()
    check_rect("#bands .padding", 128, 124, 1080, 48)
    check_rect("#bands .negative", 128, 378, 1080, 12)
    expect(page.locator("#size")).to_have_text("1336 × 2928 px")
    assert "padding-top: 48px;" in code.input_value()
    assert style.read_text(encoding="utf-8") == original
    page.click("#undo")
    ready()
    expect(page.locator("#margin-bottom")).to_have_value("0")
    page.click("#save")
    expect(page.locator("#saved")).to_have_text("与磁盘一致")
    assert "padding-top: 48px;" in style.read_text(encoding="utf-8")

    # 外部改动先触发热更新，有未保存草稿时只能由用户明确放弃草稿。
    style.write_text(original.replace("padding-top: 38px", "padding-top: 53px"), encoding="utf-8")
    expect(page.locator("#padding-top")).to_have_value("53")
    ready()
    check_rect("#bands .padding", 128, 124, 1080, 53)
    code.fill(original.replace("padding-top: 38px", "padding-top: 60px"))
    expect(page.locator("#padding-top")).to_have_value("60")
    ready()
    check_rect("#bands .padding", 128, 124, 1080, 60)

    # 模拟已保存 60px，但成功响应比外部写入和轮询更晚才到。
    saves = []
    page.route("**/save", lambda route: saves.append(route), times=1)
    with page.expect_request("**/save"):
        page.click("#save")
    delayed = saves[0].fetch()
    assert delayed.ok and "padding-top: 60px;" in style.read_text(encoding="utf-8")
    style.write_text(original, encoding="utf-8")
    expect(page.locator("#conflict")).to_be_visible()
    with page.expect_response("**/save"):
        saves[0].fulfill(response=delayed)
    ready()
    expect(page.locator("#conflict")).to_be_visible()
    expect(page.locator("#save")).to_be_disabled()
    expect(page.locator("#padding-top")).to_have_value("60")
    ready()
    check_rect("#bands .padding", 128, 124, 1080, 60)
    page.once("dialog", lambda dialog: dialog.accept())
    page.click("#reload")
    expect(page.locator("#padding-top")).to_have_value("38")
    ready()
    check_rect("#bands .padding", 128, 124, 1080, 38)

    # 未完成的 Jinja 语句保留上一帧，修好后恢复热更新。
    page.click('[data-tab="html"]')
    template = code.input_value()
    before = image.get_attribute("src")
    code.fill("{% if %}")
    expect(page.locator("#error")).to_contain_text("night/board.html")
    expect(image).to_have_attribute("src", before)
    expect(page.locator("#export")).to_be_disabled()
    check_rect("#bounds", 128, 124, 1080, 266)
    code.fill(template.replace("{{ board.title }}", "自定义标题"))
    ready()
    expect(image).not_to_have_attribute("src", before)
    assert "自定义标题" in frame()[0]["html"]
    code.fill(template)
    ready()

    # WebKit 曾把这里的两条 UID 挤到下一行，使后续元素累计错开 44 px。
    page.click("#fit")
    page.select_option("#theme", "garden")
    page.select_option("#sample", label="长名与重名")
    ready()
    expect(page.locator("#size")).to_have_text("1184 × 2943 px")
    for top in (1425, 1653, 2172, 2248):
        point(922, top + 10)
        expect(page.locator("#crumbs button").last).to_have_text("span.suffix")
        check_rect("#bounds", 891.58, top, 71.42, 31.84)
    page.keyboard.press("Escape")
    expect(page.locator("#crumbs button").last).to_have_text("span.username")
    page.select_option("#theme", "night")

    page.select_option("#sample", label="用户名片")
    page.click('[data-tab="data"]')
    page.get_by_label("用户名", exact=True).fill("方小满")
    ready()
    assert "方小满" in frame()[0]["html"]
    # 故意拖住头像读取，确认切换到 JSON 后的新输入不会被旧表单覆盖。
    page.evaluate("""() => {
        const read = FileReader.prototype.readAsDataURL;
        FileReader.prototype.readAsDataURL = function(file) {
            FileReader.prototype.readAsDataURL = read;
            window.finishRead = () => new Promise(resolve => {
                this.addEventListener("loadend", () => resolve(true));
                read.call(this, file);
            });
        };
    }""")
    png = base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
    )
    avatar = page.locator(".image-field input").last
    upload = {"name": "a.png", "mimeType": "image/png", "buffer": png}
    avatar.set_input_files(upload)
    page.click("#json-tab")
    data = json.loads(page.input_value("#json"))
    updated = dict(data, handle="保留这一次输入")
    page.fill("#json", json.dumps(updated))
    page.evaluate("() => window.finishRead()")
    ready()
    assert json.loads(page.input_value("#json")) == updated
    page.click("#form-tab")
    avatar.set_input_files(upload)
    expect(page.get_by_text("头像 · 更换")).to_be_visible()
    ready()
    page.click("#json-tab")
    assert json.loads(page.input_value("#json"))["avatar"].startswith("data:image/png;base64,")
    page.fill("#json", "{")
    expect(page.locator("#error")).to_be_visible()
    page.fill("#json", json.dumps(dict(data, handle="Sky & Sea")))
    page.select_option("#theme", "misc")
    ready()
    before = image.get_attribute("src")
    count = len(responses)
    page.click("#output")
    expect(page.locator("#overlay")).to_be_hidden()
    expect(image).to_have_attribute("src", before)
    assert len(responses) == count
    page.fill("#json", json.dumps(dict(data, handle="海上日出")))
    ready()
    expect(image).not_to_have_attribute("src", before)
    expect(page.locator("#overlay")).to_be_hidden()
    count = len(responses)
    _, png = frame()
    assert png.startswith(b"\x89PNG\r\n\x1a\n")
    with page.expect_download() as event:
        page.click("#export")
    assert event.value.path().read_bytes() == png
    # 复现同一份数据，再切回原样例，检查表单输入没有丢失。
    page.click("#design")
    expect(page.locator("#overlay")).to_be_visible()
    assert len(responses) == count
    with page.expect_download() as exported:
        page.click("#export-data")
    payload = exported.value.path().read_bytes()
    assert json.loads(payload)["handle"] == "海上日出"
    page.set_input_files("#import", {"name": "case.json", "mimeType": "application/json", "buffer": payload})
    expect(page.locator("#sample")).to_have_value("custom")
    ready()
    assert frame()[1] == png
    page.select_option("#sample", label="今日榜")
    ready()
    expect(page.locator("#crumbs")).to_contain_text("article.board")
    page.select_option("#sample", label="用户名片")
    ready()
    assert frame()[1] == png
    # 新增单入口主题时，文件选择器和真实出图同步使用 Misc 回退。
    (root / "minimal").mkdir()
    (root / "minimal/board.html").write_text('{% extends "night/board.html" %}', encoding="utf-8")
    page.select_option("#theme", "minimal")
    ready()
    expect(page.locator("#fallback")).to_be_visible()
    page.click('[data-tab="html"]')
    expect(page.locator("#file")).to_have_value("misc/user_card.html")
    page.click('[data-tab="css"]')
    expect(page.locator("#file")).to_have_value("misc/user_card.css")
    assert frame()[1] == png
    assert not errors, errors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--browser", choices=("chromium", "webkit"), default="chromium")
    options = parser.parse_args()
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
                browser = getattr(playwright, options.browser).launch()
                page = browser.new_page(viewport={"width": 1440, "height": 900})
                page.goto(f"http://{server.host}/")
                exercise(page, root)
                browser.close()
            finally:
                server.shutdown()
                thread.join()


if __name__ == "__main__":
    main()
