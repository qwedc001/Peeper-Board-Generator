import { $, pressed } from "./editor.js";
import { hitTest, indexLayout, measure, parentOf } from "./layout.js";

export const round = (n) => Math.round(n * 10) / 10;
export const label = (el) => el.localName + Array.from(el.classList, (c) => "." + c).join("");
export const size = (box) => `${round(box.width)} × ${round(box.height)}`;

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
    overlay.hidden = false;
    const { a, b, c, d, x, y, width, height } = box;
    const bands = $("bands");
    const bounds = $("bounds");
    const tag = $("tag");
    bands.replaceChildren(bounds);
    bounds.hidden = !$("show-bounds").checked;
    place(bands, x * scale, y * scale, width * scale, height * scale);
    bands.style.transform = `matrix(${a},${b},${c},${d},0,0)`;
    if ($("show-margin").checked) {
        const [t, r, b, l] = box.margin;
        const start = -Math.max(l, 0);
        const span = width + Math.max(l, 0) + Math.max(r, 0);
        strip("margin", start, -t, span, t);
        strip("margin", width, 0, r, height);
        strip("margin", start, height, span, b);
        strip("margin", -l, 0, l, height);
    }
    if ($("show-padding").checked) {
        const [t, r, b, l] = box.padding;
        const [bt, br, bb, bl] = box.border;
        const w = width - bl - br,
            h = height - bt - bb;
        strip("padding", bl, bt, w, t);
        strip("padding", bl + w - r, bt + t, r, h - t - b);
        strip("padding", bl, bt + h - b, w, b);
        strip("padding", bl, bt + t, l, h - t - b);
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
        bands.prepend(band);
    }
    tag.hidden = bounds.hidden;
    tag.textContent = `${name}  ${size(box)}`;
    tag.style.left = px(Math.max(0, Math.min(x * scale, overlay.clientWidth - tag.offsetWidth)));
    tag.style.top = px(Math.max(-20, y * scale - 25));
}

export class Canvas {
    page = $("page");
    viewport = $("viewport");
    zoom = null;
    scale = 1;
    clean = false;
    elements = [];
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
        // 图片高度变化可能让滚动条出现或消失。下一帧再按新宽度缩放，避免在观察回调里触发布局循环。
        let width;
        new ResizeObserver(([entry]) => {
            if (width === entry.contentRect.width) return;
            width = entry.contentRect.width;
            requestAnimationFrame(() => this.resize());
        }).observe(this.viewport);
    }

    resize(zoom = this.zoom) {
        if (!this.width) return;
        const ratio = this.viewport.scrollTop / this.scale;
        this.zoom = zoom;
        this.scale = zoom ?? Math.min(1, Math.max(0.05, (this.viewport.clientWidth - 48) / this.width));
        this.page.style.width = px(this.width * this.scale);
        this.page.style.height = px(this.height * this.scale);
        this.viewport.scrollTop = ratio * this.scale;
        $("scale").textContent = Math.round(this.scale * 100) + "%";
        $("size").textContent = size(this) + " px";
        this.outline();
    }

    mode(clean) {
        this.clean = clean;
        pressed($("design"), !clean);
        pressed($("output"), clean);
        this.page.style.cursor = clean ? "default" : "crosshair";
        $("hint").textContent = clean
            ? "Takumi PNG · 导出不含标注"
            : "Takumi PNG · 点选定位样式 · Esc 选父级";
        this.outline();
    }

    point(event, click) {
        if (!this.width || this.clean) return;
        const rect = this.page.getBoundingClientRect();
        const x = (((event.clientX - rect.left) / rect.width) * this.width) / this.ratio;
        const y = (((event.clientY - rect.top) / rect.height) * this.height) / this.ratio;
        const el = hitTest(this.elements, x, y);
        if (!el) return this.outline();
        if (click) this.choose(el);
        else if (this.highlight !== el) this.outline(el);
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
        const parent = this.current && parentOf(this.current);
        if (parent) this.choose(parent);
    }

    outline(el = this.current) {
        this.highlight = el;
        if (this.clean || !el?.isConnected) {
            $("overlay").hidden = true;
            return;
        }
        paintOverlay(measure(el), label(el), this.scale * this.ratio);
    }

    async display(page, valid) {
        const image = $("png").cloneNode();
        const url = URL.createObjectURL(page.png);
        try {
            image.src = url;
            await image.decode();
            if (!valid()) return;
            // 图片解码成功以后才整体替换。失败或过期的草稿不会让图与选框错位。
            this.elements = indexLayout(page);
            this.used = page.used;
            this.ratio = page.ratio;
            this.width = image.naturalWidth;
            this.height = image.naturalHeight;
            this.blob = page.png;
            const previous = $("png");
            image.hidden = false;
            previous.replaceWith(image);
            if (previous.src) URL.revokeObjectURL(previous.src);

            const body = $("styles").contentDocument.body;
            const node = this.path?.reduce((parent, i) => parent?.children[i], body);
            const target = this.elements.includes(node)
                ? node
                : (this.elements.find((el) => el.matches("header, article > section")) ?? this.elements[0]);
            this.current = null;
            this.resize();
            if (target) this.choose(target, false);
            else this.select(null, false);
        } finally {
            if (!image.isConnected) URL.revokeObjectURL(url);
        }
    }
}
