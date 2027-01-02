"""可选的编辑器端到端冒烟测试。只修改临时主题副本，运行方式见 docs/testing/offline-audit.md。"""

import argparse
import base64
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread

from lxml import html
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

    def select(xpath, label):
        # 从实际出图结果定位，避免把主题的固定坐标和整图尺寸写进编辑器测试。
        layout, _ = frame()
        target = html.fromstring(layout["html"]).xpath(xpath)[0]
        x, y, width, height = layout["boxes"][target.get("data-studio")][4:]
        page.locator("#viewport").evaluate(
            "(v, y) => v.scrollTop = y * v.querySelector('img').width / v.querySelector('img').naturalWidth - 250",
            y,
        )
        rect = image.bounding_box()
        scale = rect["width"] / image.evaluate("img => img.naturalWidth")
        page.mouse.click(rect["x"] + (x + width / 2) * scale, rect["y"] + (y + height / 2) * scale)
        crumb = page.locator("#crumbs").get_by_text(label, exact=True)
        crumb.click()
        expect(page.locator("#crumbs button").last).to_have_text(label)
        expect(page.locator("#bounds")).to_be_visible()

    style = root / "horizon/board.css"
    original = style.read_text(encoding="utf-8")
    code = page.locator("#code")

    ready()
    expect(page.locator("#styles")).to_be_hidden()
    page.click("#params-tab")
    page.check("#fix-sky")
    page.fill("#sky-time", "17:30")
    ready()
    markup = frame()[0]["html"]
    assert 'data-scene="dusk"' in markup and "22:30:00" in markup
    page.click("#reset-params")
    ready()
    assert 'data-scene="night"' in frame()[0]["html"]
    page.click('[data-tab="css"]')
    select('//div[@class="features"]', "div.features")
    margin = page.input_value("#margin-top")
    # 拖住一次渲染，交错输入时旧响应不能覆盖较新的草稿。
    pending = []
    page.route("**/preview", lambda route: pending.append(route), times=1)
    with page.expect_request("**/preview"):
        page.fill("#margin-top", "80")
    page.fill("#margin-top", "40")
    expect(page.locator("#export")).to_be_disabled()
    pending[0].continue_()
    ready()
    expect(page.locator("#margin-top")).to_have_value("40")
    expect(page.locator("#bands .margin").first).to_be_visible()
    page.click("#show-margin")
    expect(page.locator("#bands .margin")).to_have_count(0)
    page.click("#show-margin")
    # 两次编辑都能撤销，即便中间那一帧没有显示。
    for previous in ("80", margin):
        page.click("#undo")
        ready()
        expect(page.locator("#margin-top")).to_have_value(previous)
    # 同名规则选中哪一条就修改哪一条，下一次渲染后也不能跳回最后一条。
    duplicate = original.replace(f"margin-top: {margin}px;", f"margin-top: {margin}px !important;")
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
    code.fill(original)
    ready()

    page.click("#plus")
    select("//header", "header")
    padding = page.input_value("#padding-top")
    bottom = page.input_value("#margin-bottom")
    expect(page.locator("#rules button").first).to_contain_text("horizon/board.css")
    page.fill("#padding-top", "48")
    page.fill("#margin-bottom", "-12")
    ready()
    expect(page.locator("#margin-bottom")).to_have_value("-12")
    expect(page.locator("#bands .negative").first).to_be_visible()
    assert "padding-top: 48px;" in code.input_value()
    assert style.read_text(encoding="utf-8") == original
    page.click("#undo")
    ready()
    expect(page.locator("#margin-bottom")).to_have_value(bottom)

    # IDE 在两次轮询之间把刚保存的文件还原成上一版。
    def restore_after_save(route):
        response = route.fetch()
        assert response.ok and "padding-top: 48px;" in style.read_text(encoding="utf-8")
        style.write_text(original, encoding="utf-8")
        route.fulfill(response=response)

    page.route("**/save", restore_after_save, times=1)
    page.click("#save")
    expect(page.locator("#saved")).to_have_text("与磁盘一致")
    expect(code).to_have_value(original)
    ready()

    # 外部改动先触发热更新，有未保存草稿时只能由用户明确放弃草稿。
    style.write_text(original.replace(f"padding-top: {padding}px", "padding-top: 53px"), encoding="utf-8")
    expect(page.locator("#padding-top")).to_have_value("53")
    ready()
    code.fill(original.replace(f"padding-top: {padding}px", "padding-top: 60px"))
    expect(page.locator("#padding-top")).to_have_value("60")
    ready()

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
    page.once("dialog", lambda dialog: dialog.accept())
    page.click("#reload")
    expect(page.locator("#padding-top")).to_have_value(padding)
    ready()

    # 未完成的 Jinja 语句保留上一帧，修好后恢复热更新。
    page.click('[data-tab="html"]')
    template = code.input_value()
    before = image.get_attribute("src")
    code.fill("{% if %}")
    expect(page.locator("#error")).to_contain_text("horizon/board.html")
    expect(image).to_have_attribute("src", before)
    expect(page.locator("#export")).to_be_disabled()
    code.fill(template.replace("{{ board.title }}", "自定义标题"))
    ready()
    expect(image).not_to_have_attribute("src", before)
    assert "自定义标题" in frame()[0]["html"]
    code.fill(template)
    ready()

    page.click("#fit")
    page.select_option("#sample", label="用户名片")
    page.click('[data-tab="data"]')
    page.get_by_label("用户名", exact=True).fill("梨花")
    ready()
    assert "梨花" in frame()[0]["html"]
    delay_read = """() => {
        const read = FileReader.prototype.readAsDataURL;
        FileReader.prototype.readAsDataURL = function(file) {
            FileReader.prototype.readAsDataURL = read;
            window.finishRead = () => new Promise(resolve => {
                this.addEventListener("loadend", () => resolve(true));
                read.call(this, file);
            });
        };
    }"""
    png = base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
    )
    avatar = page.locator(".image-field input").last
    upload = {"name": "a.png", "mimeType": "image/png", "buffer": png}
    # 读头像期间改名，同一表单的两项输入都要保留。
    page.evaluate(delay_read)
    avatar.set_input_files(upload)
    page.get_by_label("用户名", exact=True).fill("改名后")
    page.evaluate("() => window.finishRead()")
    ready()
    page.click("#json-tab")
    data = json.loads(page.input_value("#json"))
    assert data["handle"] == "改名后"
    assert data["avatar"] == "data:image/png;base64," + base64.b64encode(png).decode()
    # 切到 JSON 后，旧表单的读取不能再覆盖新输入。
    page.click("#form-tab")
    page.evaluate(delay_read)
    avatar.set_input_files(upload)
    page.click("#json-tab")
    updated = dict(data, handle="保留这一次输入", avatar="")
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
    page.fill("#json", json.dumps(dict(data, handle="LiHua_01")))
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
    assert json.loads(payload)["handle"] == "LiHua_01"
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
    (root / "minimal/board.html").write_text('{% extends "horizon/board.html" %}', encoding="utf-8")
    page.select_option("#theme", "minimal")
    ready()
    expect(page.locator("#fallback")).to_be_visible()
    page.click("#params-tab")
    expect(page.locator("#accent-params")).to_be_visible()
    expect(page.locator("#sky-params")).to_be_hidden()
    expect(page.locator("#gradient-params")).to_be_hidden()
    page.click('[data-tab="html"]')
    expect(page.locator("#file")).to_have_value("misc/user_card.html")
    page.click('[data-tab="css"]')
    expect(page.locator("#file")).to_have_value("misc/user_card.css")
    assert frame()[1] == png
    page.select_option("#sample", label="今日榜")
    ready()
    expect(page.locator("#params-tab")).to_be_hidden()
    expect(page.locator("#fallback")).to_be_hidden()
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
        # 由操作系统分配并独占空闲端口，随测试一起释放。
        with StudioServer(0, Workspace(root)) as server:
            print(f"Studio {Path.cwd()} {server.host} pid={os.getpid()}", flush=True)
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
