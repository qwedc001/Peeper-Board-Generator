import { $, download, pressed } from "./editor.js";

const format = (value) => JSON.stringify(value, null, 2);

// 所有控件都写入当前样例的同一份 JSON。JSON 不完整时允许继续输入。
export function sampleEditor(samples, verdicts, onChange, fail) {
    const drafts = new Map();
    const sample = $("sample");
    let editingJson = false;
    let version = 0;
    let imageVersion = 0;
    for (const name of Object.keys(samples)) sample.add(new Option(name, name));

    function change() {
        version++;
        drafts.set(sample.value, $("json").value);
        onChange();
    }

    function form() {
        const root = $("form");
        const data = JSON.parse($("json").value);
        if (!data || typeof data !== "object" || Array.isArray(data)) throw new Error("请填写 JSON 对象");
        const card = data.mode === "card";
        const custom = "rankings" in data;
        root.replaceChildren();
        function commit() {
            $("json").value = format(data);
            change();
        }

        function field(container, obj, key, label, type = "text", fallback = "") {
            const wrap = document.createElement("label");
            wrap.textContent = label;
            const value = obj[key] ?? fallback;
            const choice = Array.isArray(type);
            const input = document.createElement(choice ? "select" : type === "lines" ? "textarea" : "input");
            if (choice) {
                for (const option of type) {
                    const [id, name] = Array.isArray(option) ? option : [option, option];
                    input.add(new Option(name, id));
                }
            } else if (type === "lines") {
                wrap.className = "wide";
                input.rows = Math.max(2, value.length);
            } else {
                input.type = type;
            }
            input.value = type === "lines" ? value.join("\n") : value;
            input.oninput = () => {
                const text = input.value;
                if (type === "number") obj[key] = text === "" ? "" : Number(text);
                else if (type === "lines") obj[key] = text ? text.split("\n") : [];
                else if (typeof fallback === "boolean") obj[key] = text === "true";
                else obj[key] = text;
                commit();
            };
            wrap.append(input);
            container.append(wrap);
        }

        function imageField(key, title) {
            const row = document.createElement("div");
            row.className = "image-field";
            const picker = document.createElement("input");
            picker.type = "file";
            picker.accept = "image/png,image/jpeg,image/webp";
            picker.hidden = true;
            const browse = document.createElement("button");
            browse.textContent = title + (data[key] ? " · 更换" : " · 选择本机图片");
            browse.onclick = () => picker.click();
            const remove = document.createElement("button");
            remove.textContent = "清除";
            remove.disabled = !data[key];
            remove.onclick = () => {
                delete data[key];
                commit();
                form();
            };
            picker.onchange = () => {
                const file = picker.files[0];
                if (!file) return;
                if (file.size > 700 * 1024) return fail(new Error("请选择不超过 700 KiB 的图片"));
                // 同一表单的文字输入可以和读图合并。切到 JSON 或导入时丢弃旧回调。
                const started = imageVersion;
                const reader = new FileReader();
                reader.onload = () => {
                    if (!picker.isConnected || imageVersion !== started || picker.files[0] !== file) return;
                    data[key] = reader.result;
                    commit();
                    browse.textContent = title + " · 更换";
                    remove.disabled = false;
                };
                reader.readAsDataURL(file);
            };
            row.append(picker, browse, remove);
            root.append(row);
        }

        function group(key, title, empty, build) {
            const rows = data[key] ?? [];
            const details = document.createElement("details");
            const summary = document.createElement("summary");
            const add = document.createElement("button");
            add.textContent = "+ 添加一行";
            function draw() {
                summary.textContent = `${title} · ${rows.length}`;
                details.replaceChildren(summary);
                rows.forEach((row, index) => {
                    const entry = document.createElement("div");
                    entry.className = "entry";
                    build(entry, row);
                    const remove = document.createElement("button");
                    remove.textContent = "移除此行";
                    remove.onclick = () => {
                        rows.splice(index, 1);
                        commit();
                        draw();
                    };
                    entry.append(remove);
                    details.append(entry);
                });
                details.append(add);
            }
            add.onclick = () => {
                rows.push(empty());
                data[key] = rows;
                commit();
                draw();
                add.previousElementSibling.querySelector("input, textarea")?.focus();
            };
            draw();
            root.append(details);
        }

        field(root, data, "source", "站点名称", "text", "YOUR Online Judge");
        field(root, data, "time", "出图时间", "time", "22:30");
        imageField("logo", "站点标志");
        if (card) {
            field(root, data, "platform_name", "平台");
            field(root, data, "handle", "用户名");
            imageField("avatar", "头像");
            field(root, data, "rating", "分数");
            field(root, data, "rank", "排名");
            field(root, data, "accent_color", "Misc 主题色", "text", "#0072FF");
            field(root, data, "timeline", "时间信息 · 每行一项", "lines", []);
            field(root, data, "social", "联系方式 · 每行一项", "lines", []);
            group(
                "metrics",
                "统计指标",
                () => ({ label: "通过题目", value: "0" }),
                (el, row) => {
                    field(el, row, "label", "指标名称");
                    field(el, row, "value", "数值");
                },
            );
            group(
                "sections",
                "详情区块",
                () => ({ title: "简介", lines: [""] }),
                (el, row) => {
                    field(el, row, "title", "标题");
                    field(el, row, "lines", "内容 · 每行一项", "lines", []);
                },
            );
        } else {
            field(root, data, "date", "榜单日期", "date");
            field(root, data, "tip", "页脚提示");
            field(root, data, "gradient", "Misc 渐变编号", "number", 126);
            if (data.mode === "rank") field(root, data, "limit", "显示名次上限", "number", 10);
            if (!data.mode || data.mode === "now") field(root, data, "verdict", "统计结果", verdicts, "AC");
            field(
                root,
                data,
                "columns",
                "分栏",
                [
                    [true, "自动分栏"],
                    [false, "单栏"],
                ],
                true,
            );
            if (custom) {
                root.append("已使用 DailyJson 快照。请在 JSON 面板编辑提交和排名。");
                return;
            }
            group(
                "users",
                "选手与累计排名",
                () => {
                    const ids = new Set((data.users || []).map((u) => String(u.uid)));
                    let uid = 1;
                    while (ids.has(String(uid))) uid++;
                    return { uid: String(uid), name: `李华_${uid}`, accepted: 0, unrated: false };
                },
                (el, row) => {
                    field(el, row, "uid", "UID");
                    field(el, row, "name", "用户名");
                    field(el, row, "accepted", "累计过题", "number");
                    field(
                        el,
                        row,
                        "unrated",
                        "参赛状态",
                        [
                            [false, "正常"],
                            [true, "打星"],
                        ],
                        false,
                    );
                },
            );
            if (data.mode !== "rank") {
                group(
                    "submissions",
                    "提交记录",
                    () => ({
                        uid: data.users?.[0]?.uid || "1",
                        problem: "示例题",
                        time: "08:00",
                        verdict: "AC",
                    }),
                    (el, row) => {
                        field(el, row, "uid", "UID");
                        field(el, row, "problem", "题目");
                        field(el, row, "time", "提交时间", "time");
                        field(el, row, "verdict", "结果", verdicts);
                    },
                );
            }
        }
    }

    function show(json) {
        if (!json) {
            try {
                form();
            } catch {
                // 无法由表单展示的自定义数据仍可直接编辑。
                json = true;
            }
        }
        if (json) imageVersion++;
        editingJson = json;
        pressed($("json-tab"), json);
        pressed($("form-tab"), !json);
        $("json").hidden = !json;
        $("form").hidden = json;
    }

    function load() {
        version++;
        $("json").value = drafts.get(sample.value) ?? format(samples[sample.value]);
        show(editingJson);
    }
    $("import-data").onclick = () => $("import").click();
    $("import").onchange = async () => {
        const file = $("import").files[0];
        $("import").value = "";
        if (!file) return;
        imageVersion++;
        const started = ++version;
        try {
            if (file.size > 2 * 1024 * 1024) throw new Error("请选择小于 2 MiB 的 JSON 文件");
            const text = await file.text();
            if (started !== version) return;
            const parsed = JSON.parse(text);
            if (!parsed || Array.isArray(parsed) || typeof parsed !== "object") {
                throw new Error("请导入 JSON 对象");
            }
            if (!sample.querySelector("[data-custom]")) {
                const item = new Option("自定义", "custom");
                item.dataset.custom = "";
                sample.add(item);
            }
            sample.value = "custom";
            samples.custom = parsed;
            drafts.delete("custom");
            sample.dispatchEvent(new Event("change"));
        } catch (error) {
            fail(error);
        }
    };
    $("export-data").onclick = () => {
        try {
            const value = JSON.parse($("json").value);
            const blob = new Blob([format(value) + "\n"], { type: "application/json" });
            download(blob, `peeper-${value.mode || "now"}.json`);
        } catch (error) {
            fail(error);
        }
    };
    $("json").oninput = change;
    $("json-tab").onclick = () => show(true);
    $("form-tab").onclick = () => show(false);
    $("reset-data").onclick = () => {
        drafts.delete(sample.value);
        load();
        onChange();
    };
    load();
    return load;
}
