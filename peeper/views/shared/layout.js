async () => {
    const sheet = document.querySelector(".sheet");
    await Promise.all(Array.from(document.images, image => image.decode()));
    await document.fonts.ready;
    const fonts = [...document.fonts];
    if (!fonts.some(font => font.status === "loaded") || fonts.some(font => font.status === "error")) {
        throw new Error("字体加载失败，请检查 git submodule update --init");
    }

    // 使用实际字宽保留名字首尾，避免截断组合字符和 emoji。
    const segmenter = new Intl.Segmenter("zh", { granularity: "grapheme" });
    function fit(handle, name) {
        if (handle.scrollWidth <= handle.clientWidth) return;
        const parts = Array.from(segmenter.segment(name), part => part.segment);
        const shorten = n => parts.slice(0, Math.ceil(n / 2)).join("") + "…" +
            parts.slice(parts.length - Math.floor(n / 2)).join("");
        let left = 0, right = parts.length;
        while (right - left > 1) {
            const mid = Math.floor((left + right) / 2);
            handle.textContent = shorten(mid);
            if (handle.scrollWidth <= handle.clientWidth) left = mid;
            else right = mid;
        }
        handle.textContent = shorten(left);
    }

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

    const { width, height } = sheet.getBoundingClientRect();
    return { x: 0, y: 0, width: Math.ceil(width), height: Math.ceil(height) };
}
