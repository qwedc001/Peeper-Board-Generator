import { $, Files, download, jumpTo, paint, post, pressed } from "./editor.js";
import { Canvas } from "./canvas.js";
import { Inspector } from "./inspector.js";
import { sampleEditor } from "./data.js";

const files = new Files();
const themes = { misc: "Misc", press: "赛点晨报", garden: "苔庭", night: "夜航" };
let tab = "css",
    file,
    revision,
    fonts,
    loadSample;
let png = false,
    timer,
    generation = 0,
    lastPage;
const theme = () => $("theme").value;
const data = () => JSON.parse($("json").value);
const isCard = () => {
    try {
        return data().mode === "card";
    } catch {
        return lastPage?.used[0].endsWith("user_card.html");
    }
};
const entry = (ext) => `${theme()}/${isCard() ? "user_card" : "board"}.${ext}`;

function status(text, state = "") {
    $("status").textContent = text;
    $("status").className = state;
}

function fail(error) {
    $("error").textContent = error.message;
    $("error").hidden = false;
    status("预览暂停", "failed");
}

function refreshState() {
    const dirty = files.originals.has(file);
    const conflict = files.conflict(file);
    $("save").disabled = tab === "data" || !dirty || conflict;
    $("reset").disabled = !dirty;
    $("conflict").hidden = tab === "data" || !conflict;
    $("saved").textContent = dirty ? "当前文件未保存" : "与磁盘一致";
    if (files.originals.size > Number(dirty))
        $("saved").textContent += ` · 共 ${files.originals.size} 份草稿`;
    $("saved").classList.toggle("dirty", dirty);
    for (const option of $("file").options) {
        option.textContent = (files.originals.has(option.value) ? "● " : "") + option.value;
    }
}

function openTab(next, name) {
    tab = next;
    const editing = tab !== "data";
    for (const button of document.querySelectorAll("[data-tab]")) {
        pressed(button, button.dataset.tab === tab);
    }
    $("data").hidden = editing;
    for (const id of ["file-tools", "editor", "file-info"]) $(id).hidden = !editing;
    if (editing) {
        const names = [...new Set([...Object.keys(files.disk), ...files.originals.keys()])].filter(
            (n) =>
                (n.startsWith(theme() + "/") || n.startsWith("shared/")) &&
                n.endsWith(".css") === (tab === "css"),
        );
        names.sort((a, b) => Number(a.startsWith("shared/")) - Number(b.startsWith("shared/")));
        const preferred = name || entry(tab);
        const nextFile = names.includes(preferred) ? preferred : names[0];
        $("file").replaceChildren(...names.map((n) => new Option(n, n)));
        $("file").value = nextFile || "";
        const source = files.read(nextFile) ?? "";
        if (nextFile !== file || source !== $("code").value) {
            const caret = file !== nextFile ? 0 : $("code").selectionStart;
            $("code").value = source;
            $("code").setSelectionRange(caret, caret);
            if (file !== nextFile) $("code").scrollTop = $("code").scrollLeft = 0;
        }
        file = nextFile;
        $("code").disabled = !file;
        paint();
    }
    refreshState();
}

const inspector = new Inspector(
    files,
    (rule) => {
        openTab("css", rule.name);
        const eof = $("code").value.length;
        jumpTo(rule.start ?? eof, rule.open ?? eof);
    },
    (name, content, property) => {
        files.edit(name, content);
        openTab("css", name);
        if (property !== undefined) {
            const { start, end } = property;
            jumpTo(start, end, false);
        }
        schedule();
    },
);

const canvas = new Canvas((el, jump) => {
    if (lastPage) inspector.show(el, lastPage.used, entry("css"), (node) => canvas.choose(node), jump);
});

function request() {
    return { theme: theme(), data: data(), drafts: files.drafts };
}

// 改动一发生就使旧请求失效，不让迟到的 PNG 或字体加载覆盖更新的输入。
function schedule(delay = 190) {
    const version = ++generation;
    const valid = () => generation === version;
    clearTimeout(timer);
    status("排版中", "busy");
    timer = setTimeout(async () => {
        try {
            const payload = request();
            const page = await post("/preview", payload);
            if (!valid()) return;
            lastPage = page;
            if (png) {
                const blob = await post("/png", payload);
                if (valid()) await canvas.image(page, blob, valid);
            } else {
                await canvas.layout(page, fonts, valid);
            }
            if (!valid()) return;
            $("error").hidden = true;
            status("实时预览");
        } catch (error) {
            if (valid()) fail(error);
        }
    }, delay);
}

function mode(output) {
    png = output;
    pressed($("design"), !png);
    pressed($("output"), png);
    $("actual").hidden = !png;
    for (const id of ["controls", "parent", "crumbs"]) $(id).hidden = png;
    schedule(0);
}

function changeScene() {
    canvas.path = inspector.target = null;
    canvas.viewport.scrollTo(0, 0);
    openTab(tab);
    schedule(0);
}

async function save() {
    if ($("save").disabled) return;
    $("save").disabled = true;
    try {
        await files.save(file);
        status("文件已保存");
    } catch (error) {
        fail(error);
    } finally {
        refreshState();
    }
}

function reset() {
    if (!confirm(`放弃 ${file} 的草稿并加载磁盘版本？`)) return;
    files.edit(file, files.disk[file]);
    openTab(tab, file);
    schedule(0);
}

$("file").onchange = (event) => openTab(tab, event.target.value);
$("tabs").onclick = (event) => {
    const next = event.target.closest("[data-tab]")?.dataset.tab;
    if (next) openTab(next);
};
$("code").oninput = (event) => {
    files.edit(file, event.target.value);
    paint();
    refreshState();
    schedule();
};
$("theme").onchange = changeScene;
$("sample").onchange = () => {
    loadSample();
    changeScene();
};
$("design").onclick = () => mode(false);
$("output").onclick = () => mode(true);
$("save").onclick = save;
$("reset").onclick = $("reload").onclick = reset;
$("export").onclick = async () => {
    $("export").disabled = true;
    try {
        const payload = request();
        const image = await post("/png", payload);
        download(image, `${payload.theme}-${payload.data.mode || "now"}.png`);
    } catch (error) {
        fail(error);
    } finally {
        $("export").disabled = false;
    }
};

window.addEventListener("keydown", (event) => {
    if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "s") {
        event.preventDefault();
        save();
    } else if (event.key === "Escape") canvas.up();
});
window.addEventListener("beforeunload", (event) => {
    if (files.originals.size) {
        event.preventDefault();
        event.returnValue = true;
    }
});

async function poll() {
    try {
        const result = await post("/workspace", { revision });
        if (result.files) {
            const first = !loadSample;
            const currentTheme = theme();
            files.disk = result.files;
            for (const [name, content] of Object.entries(files.drafts)) {
                if (content === files.disk[name]) files.edit(name, content);
            }
            fonts = result.fonts;
            const available = Object.keys(files.disk)
                .filter((path) => /^[^/]+\/(board|user_card)\.html$/.test(path))
                .map((path) => path.split("/")[0])
                .filter((name) => name !== "shared");
            $("theme").replaceChildren(
                ...[...new Set(available)].map((name) => new Option(themes[name] || name, name)),
            );
            if (available.includes(currentTheme)) $("theme").value = currentTheme;
            else if (available.includes("night")) $("theme").value = "night";
            if (first) {
                loadSample = sampleEditor(result.samples, result.verdicts, () => schedule(), fail);
                mode(false);
            }
            openTab(tab, file);
            revision = result.revision;
            schedule(0);
        }
    } catch (error) {
        fail(error);
        revision = null;
    } finally {
        setTimeout(poll, document.hidden ? 4000 : 900);
    }
}

window.addEventListener("load", poll);
