import { $, pressed, matches, changeProperty } from "./editor.js";
import { label, round, size } from "./canvas.js";
import { measure, parentOf } from "./layout.js";

const sides = ["top", "right", "bottom", "left"];

// 同一文件里可以多次声明同名选择器。用出现次序定位，不依赖编辑后会移动的行号。
function sameRule(rule, target) {
    return (
        rule.name === target?.name &&
        rule.selector === target.selector &&
        rule.occurrence === target.occurrence
    );
}

function localSelector(el) {
    const parts = [];
    for (let node = el; node && node.localName !== "body"; node = node.parentElement) {
        parts.unshift(
            CSS.escape(node.localName) + Array.from(node.classList, (c) => "." + CSS.escape(c)).join(""),
        );
        if (node.classList.length || node.localName === "article") break;
    }
    return parts.join(" > ");
}

function button(text, action) {
    const node = document.createElement("button");
    node.textContent = text;
    node.onclick = action;
    return node;
}

export class Inspector {
    history = [];
    target = null;

    constructor(files, open, edit) {
        this.files = files;
        this.open = open;
        this.edit = edit;
        for (const property of ["margin", "padding"]) {
            for (const side of sides) {
                const input = document.createElement("input");
                input.type = "number";
                input.step = "any";
                if (property === "padding") input.min = 0;
                input.className = side;
                input.id = property + "-" + side;
                input.setAttribute("aria-label", input.id);
                input.title = input.id + " (px)";
                $(property).append(input);
            }
        }
        for (const input of document.querySelectorAll("#controls input:not([type=checkbox])")) {
            input.oninput = () => {
                if (input.value && input.validity.valid) {
                    this.apply(input.id, input.value + (input.type === "number" ? "px" : ""));
                }
            };
        }
        $("undo").onclick = () => {
            const entry = this.history.at(-1);
            if (!entry || this.files.read(entry.name) !== entry.after) return;
            this.history.pop();
            this.edit(entry.name, entry.before);
        };
    }

    show(el, used, view, choose, jump) {
        if (!el) {
            this.target = this.el = null;
            $("crumbs").replaceChildren();
            $("measurements").textContent = "当前画面没有可选元素";
            $("parent").disabled = $("controls").hidden = true;
            return;
        }
        $("controls").hidden = false;
        const box = measure(el);
        const style = box.style;
        this.el = el;
        const chain = [];
        for (let node = el; node; node = parentOf(node)) {
            const ancestor = node;
            chain.unshift(button(label(node), () => choose(ancestor)));
            if (parentOf(node)) chain.unshift("›");
        }
        $("crumbs").replaceChildren(...chain);
        $("parent").disabled = !parentOf(el);
        $("measurements").textContent = `X ${round(box.x)}   Y ${round(box.y)}   ·   ${size(box)}`;
        const update = (id, value) => {
            const input = $(id);
            if (input !== document.activeElement) input.value = value;
            input.disabled = !!el.style.getPropertyValue(id);
            input.title = input.disabled
                ? "该值由 HTML 行内样式指定，请在模板中调整"
                : style.getPropertyValue(id) === "auto"
                  ? `${id} 为 auto，显示估算值，修改后会写成 px`
                  : id;
        };
        const inner = sides.map((side, index) => {
            update("padding-" + side, round(box.padding[index]));
            update("margin-" + side, round(box.margin[index]));
            return box.padding[index] + box.border[index];
        });
        $("content").textContent = size({
            width: Math.max(0, box.width - inner[1] - inner[3]),
            height: Math.max(0, box.height - inner[0] - inner[2]),
        });
        update("font-size", round(parseFloat(style.fontSize)));
        update("gap", parseFloat(style.gap) || "");
        const color = document.createElement("canvas").getContext("2d");
        color.fillStyle = style.color;
        color.fillRect(0, 0, 1, 1);
        const rgb = color.getImageData(0, 0, 1, 1).data.slice(0, 3);
        update("color", "#" + Array.from(rgb, (v) => v.toString(16).padStart(2, "0")).join(""));

        const sheets = used.filter((name) => name.endsWith(".css"));
        this.rules = matches(el, this.files, sheets);
        // 没有专用规则时先在当前视图新增，避免误改所有主题的基础样式。
        if (sheets.includes(view) && !this.rules.some((rule) => rule.name === view)) {
            this.rules.unshift({ name: view, selector: localSelector(el), occurrence: 0, newRule: true });
        }
        const previous = !jump && this.rules.find((r) => sameRule(r, this.target));
        this.activate(previous || this.rules[0], jump);
        const last = this.history.at(-1);
        $("undo").disabled = !last || this.files.read(last.name) !== last.after;
    }

    activate(rule, jump) {
        this.target = rule;
        $("controls").disabled = !rule;
        $("rules").replaceChildren(
            ...this.rules.map((item) => {
                const link = button(item.selector, () => this.activate(item, true));
                const caption = document.createElement("small");
                caption.textContent = item.name + (item.newRule ? "  ·  新规则" : ":" + item.line);
                link.append(caption);
                pressed(link, rule === item);
                return link;
            }),
        );
        if (!rule) {
            $("scope").textContent = "没有匹配的样式表，请在模板中调整。";
            return;
        }
        const count = this.el.ownerDocument.querySelectorAll(rule.selector).length;
        const tip = rule.name.startsWith("shared/") ? "这是多个主题共用的文件。" : "";
        $("scope").textContent = `调整会写入选中规则的草稿，当前页面匹配 ${count} 个元素。${tip}`;
        if (jump) this.open(rule);
    }

    apply(property, value) {
        if (!this.target) return;
        const { name, newRule } = this.target;
        const before = this.files.read(name);
        // 快速连续按方向键时，上一帧的源码偏移可能已失效。
        const rule = matches(this.el, this.files, [name]).find((r) => sameRule(r, this.target));
        if (!rule && !newRule) return;
        const after = changeProperty(before, rule || this.target, property, value);
        if (before === after) return;
        this.history.push({ name, before, after });
        if (this.history.length > 30) this.history.shift();
        const changed = rule ? rule.open : before.trimEnd().length;
        const start = after.indexOf(property + ":", changed);
        const end = after.indexOf(";", start);
        this.edit(name, after, start >= 0 ? { start, end } : undefined);
    }
}
