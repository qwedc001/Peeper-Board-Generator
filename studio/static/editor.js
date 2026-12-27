// 模板源码和磁盘版本分开保存。热更新不能覆盖还没保存的浏览器草稿。
export const $ = (id) => document.getElementById(id);
export function pressed(button, value) {
    button.setAttribute("aria-pressed", String(value));
}

export function download(blob, filename) {
    const link = document.createElement("a");
    link.href = URL.createObjectURL(blob);
    link.download = filename;
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 30000);
}

export async function post(path, payload) {
    const response = await fetch(path, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
    });
    if (!response.ok) throw new Error((await response.json()).error);
    if (path !== "/preview") return response.json();
    // 布局和 PNG 始终成对到达。按 UTF-8 字节长度分割，保留原始 PNG 供导出。
    const length = Number(response.headers.get("X-Layout-Bytes"));
    const body = await response.blob();
    if (!(length > 0 && length < body.size)) throw new Error("请重启主题编辑器并刷新页面");
    const layout = JSON.parse(await body.slice(0, length).text());
    return { ...layout, png: body.slice(length, body.size, "image/png") };
}

export class Files {
    disk = {};
    drafts = {};
    originals = new Map();

    read(name) {
        return this.drafts[name] ?? this.disk[name];
    }

    edit(name, text) {
        if (text === this.disk[name]) {
            delete this.drafts[name];
            this.originals.delete(name);
        } else {
            if (!this.originals.has(name)) this.originals.set(name, this.disk[name]);
            this.drafts[name] = text;
        }
    }

    conflict(name) {
        return this.originals.has(name) && this.originals.get(name) !== this.disk[name];
    }

    async save(name) {
        const content = this.drafts[name];
        if (content === undefined) return false;
        const snapshot = this.disk;
        await post("/save", { name, original: this.originals.get(name), content });
        // 轮询已经拿到更新的快照时，旧保存响应不能回写缓存或清掉冲突提示。
        if (snapshot !== this.disk && this.disk[name] !== content) return false;
        // 请求发出后可能又输入了几个字符。
        const pending = this.read(name);
        this.disk[name] = content;
        this.originals.delete(name);
        this.edit(name, pending);
        return true;
    }
}

// 保留源码位置，只在普通 CSS 规则中做可视化调整。不把整个 CSSOM 序列化回文件。
function mask(text) {
    return text.replace(/\/\*[\s\S]*?\*\/|"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'/g, (value) =>
        " ".repeat(value.length),
    );
}

export function matches(element, files, sheets) {
    const rules = [];
    for (const name of sheets) {
        const source = files.read(name);
        if (!source) continue;
        const flat = mask(source);
        const counts = new Map();
        for (const match of flat.matchAll(/([^{}]+)\{([^{}]*)\}/g)) {
            const start = match.index + match[1].search(/\S|$/);
            const open = match.index + match[1].length;
            const end = open + match[2].length + 1;
            const selector = source.slice(start, open).trim();
            if (!selector || selector === "*" || selector.startsWith("@")) continue;
            try {
                if (element.matches(selector)) {
                    const line = source.slice(0, start).split("\n").length;
                    const occurrence = counts.get(selector) ?? 0;
                    counts.set(selector, occurrence + 1);
                    rules.push({ name, selector, occurrence, line, start, open, end });
                }
            } catch {
                // 选择器可能尚未输入完整。
            }
        }
    }
    return rules.reverse();
}

export function changeProperty(source, rule, property, value) {
    if (rule.newRule) {
        return source.trimEnd() + `\n\n${rule.selector} {\n    ${property}: ${value};\n}\n`;
    }
    const body = source.slice(rule.open + 1, rule.end);
    const masked = mask(body);
    const occurrence = new RegExp(`(?:^|;)\\s*${property}\\s*:\\s*([^;]+)`, "gi");
    const hit = [...masked.matchAll(occurrence)].at(-1);
    if (hit) {
        const start = rule.open + 1 + hit.index + hit[0].length - hit[1].length;
        const length = hit[1].replace(/\s*!\s*important\s*$/i, "").trimEnd().length;
        return source.slice(0, start) + value + source.slice(start + length);
    }
    const separator = masked.trim() && !masked.trim().endsWith(";") ? ";" : "";
    return (
        source.slice(0, rule.end).trimEnd() +
        separator +
        `\n    ${property}: ${value};\n` +
        source.slice(rule.end)
    );
}

// 高亮层只构造文本节点。textarea 保留浏览器原生的选区、撤销和输入法。
const tokens = {
    css: /\/\*[\s\S]*?\*\/|^[^{}\n]+(?=\s*\{)|--[\w-]+|[\w-]+(?=\s*:)|#[\da-fA-F]{3,8}\b|-?(?:\d*\.)?\d+(?:px|em|%|rem)?/gm,
    html: /\{#[\s\S]*?#\}|\{[%{].*?[}%]\}|<\/?[\w-]+|[\w-]+(?==)|"[^"\n]*"/g,
};

export function paint() {
    const text = $("code").value;
    const out = document.createDocumentFragment();
    const css = $("file").value.endsWith(".css");
    let cursor = 0;
    for (const { 0: token, index } of text.matchAll(css ? tokens.css : tokens.html)) {
        const span = document.createElement("span");
        if (/^(\/\*|\{#)/.test(token)) span.className = "comment";
        else if (/^(--|\{)/.test(token)) span.className = "variable";
        else if (css ? text[index + token.length] === "{" : token.startsWith("<"))
            span.className = "selector";
        else if (/^[\w-]+$/.test(token) && !/\d/.test(token)) span.className = "property";
        else span.className = "value";
        span.textContent = token;
        out.append(text.slice(cursor, index), span);
        cursor = index + token.length;
    }
    out.append(text.slice(cursor) + "\n");
    $("highlight").replaceChildren(out);
    $("lines").textContent =
        text
            .split("\n")
            .map((_, i) => i + 1)
            .join("\n") + "\n";
    const sections = $("sections");
    sections.replaceChildren(new Option("跳转到分区…", ""));
    for (const item of text.matchAll(/^\/\* ([^。*]+?) \*\/$/gm)) {
        sections.add(new Option(item[1], String(item.index)));
    }
    sections.hidden = !css || sections.options.length === 1;
    syncScroll();
    updateLocation();
}

export function jumpTo(start, end = start, focus = true) {
    const code = $("code");
    const line = code.value.slice(0, start).split("\n").length;
    if (focus) code.focus({ preventScroll: true });
    code.setSelectionRange(start, end);
    code.scrollTop = Math.max(0, line - 4) * parseFloat(getComputedStyle(code).lineHeight);
    code.scrollLeft = 0;
    syncScroll();
    updateLocation();
}

function updateLocation() {
    const code = $("code");
    const before = code.value.slice(0, code.selectionStart).split("\n");
    $("highlight").style.setProperty(
        "--line",
        (before.length - 1) * parseFloat(getComputedStyle(code).lineHeight) + "px",
    );
    $("location").textContent = `Ln ${before.length}  Col ${before.at(-1).length + 1}`;
}

function syncScroll() {
    const code = $("code");
    $("highlight").scrollTop = $("lines").scrollTop = code.scrollTop;
    $("highlight").scrollLeft = code.scrollLeft;
}

$("code").addEventListener("scroll", syncScroll);
$("code").addEventListener("selectionchange", updateLocation);
$("sections").onchange = (event) => {
    if (event.target.value) jumpTo(Number(event.target.value));
    event.target.value = "";
};
