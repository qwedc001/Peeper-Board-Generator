import { $ } from "./editor.js";

const sides = ["top", "right", "bottom", "left"];
export const round = (n) => Math.round(n * 10) / 10;
export const label = (el) => el.localName + Array.from(el.classList, (c) => "." + c).join("");
export const size = (box) => `${round(box.width)} × ${round(box.height)}`;

export function measure(el) {
    const style = el.ownerDocument.defaultView.getComputedStyle(el);
    const edges = (property) =>
        sides.map(
            (side) =>
                parseFloat(
                    style.getPropertyValue(`${property}-${side}${property === "border" ? "-width" : ""}`),
                ) || 0,
        );
    const { x, y, width, height } = el.getBoundingClientRect();
    return {
        x,
        y,
        width,
        height,
        margin: edges("margin"),
        padding: edges("padding"),
        border: edges("border"),
        style,
    };
}

function place(node, x, y, width, height) {
    Object.assign(node.style, {
        left: px(x),
        top: px(y),
        width: px(width),
        height: px(height),
    });
}
const px = (value) => value + "px";

function paintOverlay(box, name, scale) {
    const overlay = $("overlay");
    overlay.hidden = !box;
    if (!box) return;
    const { x, y, width, height } = box;
    const bounds = $("bounds");
    const tag = $("tag");
    overlay.replaceChildren(bounds, tag);
    bounds.hidden = box.margin && !$("show-bounds").checked;
    place(bounds, x * scale, y * scale, width * scale, height * scale);
    if (box.margin && $("show-margin").checked) {
        const [t, r, b, l] = box.margin;
        const start = x - Math.max(l, 0);
        const span = width + Math.max(l, 0) + Math.max(r, 0);
        strip("margin", start, y - t, span, t);
        strip("margin", x + width, y, r, height);
        strip("margin", start, y + height, span, b);
        strip("margin", x - l, y, l, height);
    }
    if (box.padding && $("show-padding").checked) {
        const [t, r, b, l] = box.padding;
        const [bt, br, bb, bl] = box.border;
        const left = x + bl,
            top = y + bt;
        const w = width - bl - br,
            h = height - bt - bb;
        strip("padding", left, top, w, t);
        strip("padding", left + w - r, top + t, r, h - t - b);
        strip("padding", left, top + h - b, w, b);
        strip("padding", left, top + t, l, h - t - b);
    }
    function strip(type, left, top, w, h) {
        if (!w || !h) return;
        const band = document.createElement("i");
        band.className = type + (w < 0 || h < 0 ? " negative" : "");
        place(
            band,
            Math.min(left, left + w) * scale,
            Math.min(top, top + h) * scale,
            Math.abs(w) * scale,
            Math.abs(h) * scale,
        );
        overlay.prepend(band);
    }
    tag.hidden = bounds.hidden;
    tag.textContent = `${name}  ${size(box)}`;
    tag.style.left = px(Math.max(0, Math.min(x * scale, overlay.clientWidth - tag.offsetWidth)));
    tag.style.top = px(Math.max(-20, y * scale - 25));
}

export class Canvas {
    page = $("page");
    frame = $("frame");
    viewport = $("viewport");
    zoom = null;
    scale = 1;
    png = false;
    path = null;

    constructor(select) {
        this.select = select;
        this.page.onpointermove = (event) => this.point(event, false);
        this.page.onclick = (event) => this.point(event, true);
        this.page.onpointerleave = () => this.outline();
        $("parent").onclick = () => this.up();
        $("fit").onclick = () => this.resize(null);
        $("scale").onclick = () => this.resize(this.zoom === 1 ? null : 1);
        $("plus").onclick = () => this.resize(Math.min(2, this.scale * 1.2));
        $("minus").onclick = () => this.resize(Math.max(0.05, this.scale / 1.2));
        for (const id of ["show-bounds", "show-margin", "show-padding"]) {
            $(id).onchange = () => this.outline();
        }
        new ResizeObserver(() => this.resize()).observe(this.viewport);
    }

    resize(zoom = this.zoom) {
        if (!this.width) return;
        const ratio = this.viewport.scrollTop / this.scale;
        this.zoom = zoom;
        this.scale = zoom ?? Math.min(1, Math.max(0.05, (this.viewport.clientWidth - 48) / this.width));
        this.page.style.width = px(this.width * this.scale);
        this.page.style.height = px(this.height * this.scale);
        this.frame.style.transform = `scale(${this.scale})`;
        this.viewport.scrollTop = ratio * this.scale;
        $("scale").textContent = Math.round(this.scale * 100) + "%";
        $("size").textContent = size(this) + " px";
        const delta = this.height - this.measuredHeight;
        const differs = !this.png && delta !== 0;
        $("hint").textContent = this.png
            ? "悬停查看 Takumi 边界框"
            : differs
              ? `浏览器比 Takumi ${delta > 0 ? "高" : "低"} ${Math.abs(delta)} px，请核对 PNG`
              : "点选元素定位样式 · Esc 选父级";
        $("hint").classList.toggle("notice", differs);
        this.outline();
    }

    point(event, click) {
        if (!this.width) return;
        const rect = this.page.getBoundingClientRect();
        const x = (event.clientX - rect.left) / this.scale;
        const y = (event.clientY - rect.top) / this.scale;
        if (this.png) {
            const hit = this.boxes.findLast(
                ([left, top, w, h]) => x >= left && x < left + w && y >= top && y < top + h,
            );
            if (!hit) return this.outline();
            const [left, top, width, height] = hit;
            const box = { x: left, y: top, width, height };
            paintOverlay(box, "Takumi", this.scale);
            $("measurements").textContent = `X ${round(left)}   Y ${round(top)}   ·   ${size(box)}`;
            return;
        }
        const el = this.frame.contentDocument.elementFromPoint(x, y);
        if (!el || !el.closest("body > *")) return this.outline();
        if (click) this.choose(el);
        else this.outline(el);
    }

    choose(el, jump = true) {
        this.current = el;
        this.path = [];
        for (let child = el; child !== el.ownerDocument.body; child = child.parentElement) {
            this.path.unshift(Array.prototype.indexOf.call(child.parentElement.children, child));
        }
        this.outline();
        this.select(el, jump);
    }

    up() {
        if (!this.png && this.current?.parentElement?.closest("body > *"))
            this.choose(this.current.parentElement);
    }

    outline(el = this.current) {
        if (this.png || !el?.isConnected) {
            $("overlay").hidden = true;
            return;
        }
        paintOverlay(measure(el), label(el), this.scale);
    }

    async layout(page, fonts, valid) {
        const doc = this.frame.contentDocument;
        // 在不执行脚本的沙盒内更新原有文档，避免重载字体、丢失滚动位置。
        const inert = document.createElement("template");
        inert.innerHTML = page.html;
        const styles = [...inert.content.querySelectorAll("style")].map((s) => s.textContent);
        for (const node of inert.content.querySelectorAll("style,script,meta,link,base,iframe,object,embed"))
            node.remove();
        this.frame.hidden = false;
        this.frame.style.width = px(page.width);
        const [fontSheet, styleSheet] = doc.head.querySelectorAll("style");
        if (fontSheet.textContent !== fonts) fontSheet.textContent = fonts;
        styleSheet.textContent = styles.join("\n") + "\n" + page.diagonal;
        doc.body.replaceChildren(inert.content);
        // 先触发布局和图片解码，避免用临时字体或未加载的素材测量画布。
        doc.body.getBoundingClientRect();
        await Promise.all([doc.fonts.ready, ...Array.from(doc.images, (img) => img.decode().catch(() => {}))]);
        if (!valid()) return;
        this.png = false;
        $("png").hidden = true;
        this.width = page.width;
        this.measuredHeight = page.height;
        this.height = Math.ceil(Math.max(doc.body.scrollHeight, doc.body.getBoundingClientRect().bottom));
        this.frame.style.height = px(this.height);
        const node = this.path?.reduce((parent, i) => parent?.children[i], doc.body);
        const target = node || doc.querySelector("header, article > section") || doc.body.firstElementChild;
        this.resize();
        if (target) this.choose(target, false);
        else this.outline();
    }

    async image(page, blob, valid) {
        const url = URL.createObjectURL(blob);
        const image = new Image();
        image.src = url;
        await image.decode();
        if (valid()) {
            this.png = true;
            this.width = image.naturalWidth;
            this.height = image.naturalHeight;
            this.boxes = page.boxes.map((box) => box.map((n) => (n * this.width) / page.width));
            this.frame.hidden = true;
            URL.revokeObjectURL($("png").src);
            $("png").src = url;
            $("png").hidden = false;
            this.resize();
            $("measurements").textContent = size(this) + " px";
        } else URL.revokeObjectURL(url);
    }
}
