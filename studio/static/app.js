import { $, Files, download, jumpTo, paint, post, pressed } from "./editor.js";
import { Canvas } from "./canvas.js";
import { Inspector } from "./inspector.js";
import { sampleEditor } from "./data.js";

const files = new Files();
const themes = { misc: "Misc", press: "赛点晨报", garden: "苔庭", horizon: "朝夕" };
let tab = "css",
    file,
    workspaceQuery = {},
    entries = {},
    saving = false,
    loadSample;
let timer,
    generation = 0,
    rendering = false,
    queued = false;
const theme = () => $("theme").value;
const data = () => JSON.parse($("json").value);
const isCard = () => {
    try {
        return data().mode === "card";
    } catch {
        return canvas.used?.[0].endsWith("user_card.html");
    }
};
function activeView() {
    const html = isCard() ? "user_card.html" : "board.html";
    return entries[theme()]?.[html] ?? { path: `${theme()}/${html}`, options: [] };
}
function entry(ext) {
    return activeView().path.replace(/\.html$/, "." + ext);
}

// 只覆盖本次请求，不改样例 JSON 和磁盘文件。
function previewData() {
    const values = data();
    const { options } = activeView();
    if (options.includes("sky_time")) {
        if ($("fix-sky").checked) values.sky_time = $("sky-time").value;
        else $("sky-time").value = values.time || "22:30";
    }
    if (options.includes("gradient")) {
        if ($("gradient").value) values.gradient = Number($("gradient").value);
        values.reverse = $("reverse").checked;
    }
    if (options.includes("accent_color")) {
        if ($("accent").value) values.accent_color = $("accent").value;
        const hex = String(values.accent_color || "0072FF").replace(/^#/, "");
        const rgb = hex.length <= 4 ? hex.slice(0, 3).replace(/./g, "$&$&") : hex.slice(0, 6);
        if (/^[a-f\d]{6}$/i.test(rgb)) $("accent-picker").value = "#" + rgb;
    }
    return values;
}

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
    $("save").disabled = saving || $("editor").hidden || !dirty || conflict;
    $("reset").disabled = !dirty;
    $("conflict").hidden = $("editor").hidden || !conflict;
    $("saved").textContent = dirty ? "当前文件未保存" : "与磁盘一致";
    if (files.originals.size > Number(dirty))
        $("saved").textContent += ` · 共 ${files.originals.size} 份草稿`;
    $("saved").classList.toggle("dirty", dirty);
    for (const option of $("file").options) {
        option.textContent = (files.originals.has(option.value) ? "● " : "") + option.value;
    }
}

function openTab(next, name) {
    const { path, options } = activeView();
    const folder = path.split("/")[0];
    $("params-tab").hidden = options.length === 0;
    $("sky-params").hidden = !options.includes("sky_time");
    $("gradient-params").hidden = !options.includes("gradient");
    $("accent-params").hidden = !options.includes("accent_color");
    tab = next === "params" && $("params-tab").hidden ? "data" : next;
    const editing = tab === "css" || tab === "html";
    for (const button of document.querySelectorAll("[data-tab]")) {
        pressed(button, button.dataset.tab === tab);
    }
    $("data").hidden = tab !== "data";
    $("params").hidden = tab !== "params";
    for (const id of ["file-tools", "editor", "file-info"]) $(id).hidden = !editing;
    $("fallback").hidden = folder === theme();
    if (editing) {
        const names = [...new Set([...Object.keys(files.disk), ...files.originals.keys()])].filter(
            (n) =>
                (n.startsWith(folder + "/") || n.startsWith("shared/")) &&
                n.endsWith(".css") === (tab === "css"),
        );
        names.sort((a, b) => Number(a.startsWith("shared/")) - Number(b.startsWith("shared/")));
        const nextFile = [name, entry(tab)].find((n) => names.includes(n)) ?? names[0];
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
    inspector.show(el, canvas.used, entry("css"), (node) => canvas.choose(node), jump);
});

// 同时只提交一张图。输入比渲染快时合并等待中的草稿，迟到的响应直接丢弃。
function schedule(delay = 190) {
    generation++;
    clearTimeout(timer);
    queued = false;
    $("export").disabled = true;
    status("渲染中", "busy");
    timer = setTimeout(render, delay);
}

async function render() {
    if (rendering) {
        queued = true;
        return;
    }
    rendering = true;
    const version = generation;
    const valid = () => version === generation;
    try {
        const page = await post("/preview", { theme: theme(), data: previewData(), drafts: files.drafts });
        if (!valid()) return;
        await canvas.display(page, valid);
        if (!valid()) return;
        if (tab === "data") openTab(tab);
        $("export").disabled = false;
        $("error").hidden = true;
        status("实时预览");
    } catch (error) {
        if (valid()) fail(error);
    } finally {
        rendering = false;
        if (queued) {
            queued = false;
            render();
        }
    }
}

function changeScene() {
    canvas.path = inspector.target = null;
    canvas.viewport.scrollTo(0, 0);
    openTab(tab);
    schedule(0);
}

async function save() {
    if ($("save").disabled) return;
    const name = file;
    saving = $("save").disabled = true;
    try {
        const saved = await files.save(name);
        // 保存后 IDE 可能立即还原文件。下一次轮询要重新核对完整快照。
        if (saved) workspaceQuery = {};
        if (saved && name === file && !files.originals.has(name)) status("文件已保存");
    } catch (error) {
        fail(error);
    } finally {
        saving = false;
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
$("accent-picker").oninput = () => ($("accent").value = $("accent-picker").value);
$("params").oninput = () => {
    $("sky-time").disabled = !$("fix-sky").checked;
    schedule();
};
$("reset-params").onclick = () => {
    if (!$("sky-params").hidden) $("fix-sky").checked = false;
    if (!$("gradient-params").hidden) {
        $("gradient").value = "";
        $("reverse").checked = false;
    }
    if (!$("accent-params").hidden) $("accent").value = "";
    $("params").oninput();
};
$("sample").onchange = () => {
    loadSample();
    changeScene();
};
$("design").onclick = () => canvas.mode(false);
$("output").onclick = () => canvas.mode(true);
$("save").onclick = save;
$("reset").onclick = $("reload").onclick = reset;
$("export").onclick = () => download(canvas.blob, `${theme()}-${data().mode || "now"}.png`);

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
        const query = workspaceQuery;
        const result = await post("/workspace", query);
        // 这次轮询发出后又完成了保存，旧响应不能覆盖下一次的完整读取。
        if (query !== workspaceQuery) return;
        if (result.files) {
            const first = !loadSample;
            const currentTheme = theme();
            files.disk = result.files;
            for (const [name, content] of Object.entries(files.drafts)) {
                if (content === files.disk[name]) files.edit(name, content);
            }
            entries = result.entries;
            const available = Object.keys(entries);
            $("theme").replaceChildren(...available.map((name) => new Option(themes[name] || name, name)));
            if (available.includes(currentTheme)) $("theme").value = currentTheme;
            else if (available.includes("horizon")) $("theme").value = "horizon";
            if (first) {
                result.gradients.forEach((name, i) => $("gradient").add(new Option(name, i + 1)));
                loadSample = sampleEditor(result.samples, result.verdicts, () => schedule(), fail);
            }
            openTab(tab, file);
            workspaceQuery = { revision: result.revision };
            schedule(0);
        }
    } catch (error) {
        fail(error);
        workspaceQuery = {};
    } finally {
        setTimeout(poll, document.hidden ? 4000 : 900);
    }
}

window.addEventListener("load", poll);
