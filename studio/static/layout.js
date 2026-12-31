import { $ } from "./editor.js";

const sides = ["top", "right", "bottom", "left"];
const boxes = new WeakMap();
const styleOf = (el) => el.ownerDocument.defaultView.getComputedStyle(el);

export function parentOf(el) {
    for (let node = el.parentElement; node; node = node.parentElement) {
        if (boxes.has(node)) return node;
    }
    return null;
}

export function indexLayout(page) {
    // 隐藏的文档只负责 CSS 级联和选择器匹配。不从这里读位置、换行、宽高或命中结果。
    const doc = $("styles").contentDocument;
    const template = document.createElement("template");
    template.innerHTML = page.html;
    const root = template.content;
    const styles = Array.from(root.querySelectorAll("style"), (node) => node.textContent);
    for (const node of root.querySelectorAll("style,script,meta,link,base,iframe,object,embed"))
        node.remove();
    for (const node of root.querySelectorAll("[src],[srcset]")) {
        node.removeAttribute("src");
        node.removeAttribute("srcset");
    }
    doc.head.querySelector("style").textContent = styles.join("\n");
    doc.body.replaceChildren(root);
    const elements = [];
    for (const el of doc.querySelectorAll("[data-studio]")) {
        const values = page.boxes[el.dataset.studio];
        if (!values) continue;
        const [a, b, c, d, tx, ty, w, h] = values;
        // PNG 像素换回样式表的 px。线性变换无量纲，只换算平移与尺寸。
        const { ratio } = page;
        const box = {
            a,
            b,
            c,
            d,
            x: tx / ratio,
            y: ty / ratio,
            width: w / ratio,
            height: h / ratio,
        };
        boxes.set(el, box);
        elements.push(el);
    }
    return elements;
}

export function hitTest(elements, x, y) {
    // 按绘制顺序从里向外找，将指针反变换回元素的局部坐标。
    return elements.findLast((el) => {
        const box = boxes.get(el);
        const { a, b, c, d, width, height } = box;
        const det = a * d - b * c;
        if (!det) return false;
        const dx = x - box.x,
            dy = y - box.y;
        const u = (d * dx - c * dy) / det;
        const v = (a * dy - b * dx) / det;
        return u >= 0 && u < width && v >= 0 && v < height;
    });
}

function length(value, basis) {
    const n = parseFloat(value) || 0;
    return value.endsWith("%") ? (n * basis) / 100 : n;
}

// flex 行首/列首的 auto 外边距取实际空隙，扣除父容器的内边距或上一项和 gap。
function autoMargin(el, box, parent, side) {
    if (!parent) return 0;
    const vertical = side % 2 === 0;
    const start = side === 0 || side === 3;
    const pos = vertical ? "y" : "x";
    const size = vertical ? "height" : "width";
    const edge = box[pos] + (start ? 0 : box[size]);
    const padding = parent.padding[side] + parent.border[side];
    let limit = parent[pos] + (start ? padding : parent[size] - padding);
    const sibling = start ? el.previousElementSibling : el.nextElementSibling;
    const other = boxes.get(sibling);
    if (other && parent.style.flexDirection.startsWith("column") === vertical) {
        const gap = vertical ? parent.style.rowGap : parent.style.columnGap;
        const margin = styleOf(sibling).getPropertyValue("margin-" + sides[(side + 2) % 4]);
        const space = length(gap, parent[size]) + length(margin, parent.width);
        const next = other[pos] + (start ? other[size] + space : -space);
        // 换行后的首项与父边缘相邻。
        if (start ? next <= edge : next >= edge) limit = next;
    }
    return Math.max(0, start ? edge - limit : limit - edge);
}

export function measure(el) {
    const box = boxes.get(el);
    if (box.style) return box;
    const style = styleOf(el);
    const ancestor = parentOf(el);
    const parent = ancestor && measure(ancestor);
    const basis = parent
        ? parent.width - parent.padding[1] - parent.padding[3] - parent.border[1] - parent.border[3]
        : box.width;
    const edges = (property) =>
        sides.map((side, i) => {
            const value = style.getPropertyValue(
                `${property}-${side}${property === "border" ? "-width" : ""}`,
            );
            if (value === "auto") return autoMargin(el, box, parent, i);
            return length(value, basis);
        });
    return Object.assign(box, {
        style,
        margin: edges("margin"),
        padding: edges("padding"),
        border: edges("border"),
    });
}
