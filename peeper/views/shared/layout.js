async () => {
    const sheet = document.querySelector(".sheet");
    await Promise.all(Array.from(document.images, image => image.decode()));
    await document.fonts.ready;
    const fonts = [...document.fonts];
    if (!fonts.some(font => font.status === "loaded") || fonts.some(font => font.status === "error")) {
        throw new Error("字体加载失败，请检查 git submodule update --init");
    }

    // 按实际可用宽度缩小数值，同组指标共用最小字号。达到下限后允许换行。
    const sizes = new Map();
    for (const label of sheet.querySelectorAll("[data-fit]")) {
        const key = label.dataset.group || label;
        let size = sizes.get(key) ?? parseFloat(getComputedStyle(label).fontSize);
        label.style.whiteSpace = "nowrap";
        label.style.fontSize = size + "px";
        while (size > Number(label.dataset.fit) && label.scrollWidth > label.clientWidth) {
            label.style.fontSize = --size + "px";
        }
        if (label.scrollWidth > label.clientWidth) label.style.whiteSpace = "";
        sizes.set(key, size);
    }
    for (const label of sheet.querySelectorAll("[data-group]")) {
        label.style.fontSize = sizes.get(label.dataset.group) + "px";
    }

    // 同一组进度条按最宽数值预留空间，保证跨栏的比例尺一致。
    for (const group of sheet.querySelectorAll("[data-measure]")) {
        const widths = Array.from(group.querySelectorAll(group.dataset.measure), item => item.offsetWidth);
        group.style.setProperty("--widest", Math.max(0, ...widths) + "px");
    }

    // 使用实际字宽保留名字首尾，避免截断组合字符和 emoji。
    const segmenter = new Intl.Segmenter("zh", { granularity: "grapheme" });
    function fit(handle, name) {
        const fits = () => handle.scrollWidth <= handle.clientWidth && handle.scrollHeight <= handle.clientHeight;
        if (fits()) return;
        const parts = Array.from(segmenter.segment(name), part => part.segment);
        // 多行标题保留首行，只在末行中间省略。
        let keep = 0;
        if (handle.scrollHeight > handle.clientHeight) {
            const range = document.createRange();
            range.setStart(handle.firstChild, 0);
            range.collapse(true);
            for (const part of parts) {
                range.setEnd(handle.firstChild, range.endOffset + part.length);
                if (range.getClientRects().length > 1) break;
                keep++;
            }
        }
        const shorten = n => parts.slice(0, keep + Math.floor(n / 2)).join("") + "…" +
            parts.slice(parts.length - Math.ceil(n / 2)).join("");
        let left = 0, right = parts.length - keep;
        while (right - left > 1) {
            const mid = Math.floor((left + right) / 2);
            handle.textContent = shorten(mid);
            if (fits()) left = mid;
            else right = mid;
        }
        handle.textContent = shorten(left);
    }

    for (const title of sheet.querySelectorAll("[data-ellipsis]")) fit(title, title.textContent);

    // 不同姓名截断后也可能相同，此时给同一用户在整张图上的所有位置加 UID。
    const seen = new Map();
    const ambiguous = new Set();
    const labels = Array.from(sheet.querySelectorAll(".username"), label => {
        const uid = label.dataset.uid;
        const handle = label.querySelector(".handle");
        const name = handle.textContent;
        fit(handle, name);
        const text = handle.textContent;
        if (seen.has(text) && seen.get(text) !== uid) {
            ambiguous.add(uid);
            ambiguous.add(seen.get(text));
        }
        seen.set(text, uid);
        return { uid, name, handle, suffix: label.querySelector(".suffix") };
    });
    for (const { uid, name, handle, suffix } of labels) {
        if (!suffix.hidden || !ambiguous.has(uid)) continue;
        suffix.hidden = false;
        handle.textContent = name;
        fit(handle, name);
    }

    // 让渐变轴连接左上角和右下角，随长宽比变化。
    const paper = sheet.querySelector("article");
    paper?.style.setProperty("--diagonal", Math.atan2(paper.offsetWidth, -paper.offsetHeight) + "rad");
    const { width, height } = sheet.getBoundingClientRect();
    return { x: 0, y: 0, width: Math.ceil(width), height: Math.ceil(height) };
}
