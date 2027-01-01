<h1 align="center">Peeper-Board-Generator</h1>
<div align="center">
  <strong>高度模块化的免费开源 OJ 榜单生成器</strong><br>
</div><br>

<div align="center">
  <a href="https://github.com/qwedc001/Peeper-Board-Generator/blob/master/pyproject.toml"><img alt="Supported Python Version" src="https://img.shields.io/badge/Python-3.11+-teal?style=flat-square"></a>
  <a href="https://github.com/qwedc001/Peeper-Board-Generator/commits"><img alt="GitHub Last Commit" src="https://img.shields.io/github/last-commit/qwedc001/Peeper-Board-Generator?style=flat-square"></a>
  <a href="https://github.com/qwedc001/Peeper-Board-Generator/releases/latest"><img alt="GitHub Release" src="https://img.shields.io/github/v/release/qwedc001/Peeper-Board-Generator?style=flat-square&label=Peeper-Board-Generator"></a>
  <a href="https://github.com/qwedc001/Peeper-Board-Generator/graphs/contributors"><img alt="GitHub contributors" src="https://img.shields.io/github/contributors/qwedc001/Peeper-Board-Generator?style=flat-square"></a>
  <a href="https://github.com/qwedc001/Peeper-Board-Generator/commits"><img alt="GitHub commit activity" src="https://img.shields.io/github/commit-activity/y/qwedc001/Peeper-Board-Generator?style=flat-square"></a>
</div>

<br>
为方便鼓励学生与量化学生训练成效而生的榜单生成工具。自定义自由度高，支持直接通过 python 进行类似命令行类调用或者使用 Python API 作为模块化插件给机器人等使用。

[主题](#榜单主题) · [样图](#样图) · [Python API 与架构](docs/architecture.md) · [主题开发](docs/themes.md) · [离线测试](docs/offline-audit.md) · [里程碑](#里程碑) · [用户群](https://qm.qq.com/q/Bt45INhxB0)

## 快速开始

需要 Python 3.11+、uv 和 Git。在仓库根目录安装依赖并复制 [配置示例](config_example.json)。

```bash
git clone https://github.com/qwedc001/Peeper-Board-Generator.git --recursive
uv sync --frozen
cp -n config_example.json config.json
```

填写站点或 Hydro 域的 `url`、账号和密码，把 `board_name` 改成图片上要显示的名称。示例中的 `exclude_reg_date` 会将早于该日期注册的用户标星，请按站点情况调整。

**对于 Hydro 榜单，每次生成可能在 Hydro 上执行 `problemStat` 和 `rp` 刷新脚本。** 请使用有超管权限的账号。只想在本地试跑时，执行 `uv run --frozen python -m test.audit`，无需配置或真实凭据。

```bash
uv run python main.py --now --id demo --output today.png
```

成功后打开当前目录的 `today.png`。一个配置文件可包含多个榜单，每个榜单的 `id` 必须唯一且不能包含路径分隔符。省略 `--id` 会按顺序生成全部榜单。

## 榜单主题

四套主题都支持今日榜、昨日与历史榜、累计排名和用户名片。命令行和 Python API 默认使用 `misc`。在单个榜单的配置中设置 `"theme": "garden"` 即可切换为苔庭。命令行的 `--theme` 或 Python 接口的 `theme` 参数仅覆盖本次出图。

下面四张图使用同一份「今日榜」样例，模拟 9 名选手一天内的 40 次提交。打开 [Studio](docs/themes.md#主题编辑器)，切换主题即可复现。选择「WA 榜」可查看同一天的 10 次错误答案。

![同一份今日榜，从左到右为 Misc、赛点晨报、夜航和苔庭](docs/images/themes.png)

| 主题 | 版式 | 今日榜原图 |
| --- | --- | --- |
| Misc `misc` | 每次出图随机选用 [396 组渐变](docs/themes.md#misc-配色与提示) 之一，左下角标注编号和名称。Studio 样例固定使用第 126 组 | [Misc](docs/images/example_now_misc.png) |
| 赛点晨报 `press` | 思源宋体、冲刺剪影与黑红双线，长度相近的两张短榜可以并排显示 | [赛点晨报](docs/images/example_now_press.png) |
| 夜航 `night` | 月夜赛道，双线图对照每小时的提交量和通过量 | [夜航](docs/images/example_now_night.png) |
| 苔庭 `garden` | 植物版画，用幼苗高度表示提交量，深色茎段表示通过量 | [苔庭](docs/images/example_now.png) |

## 常用命令

在 `uv run python main.py` 后追加以下参数。省略 `--theme` 时沿用站点配置。样图使用离线数据，实际结果取决于站点记录。完整选项见 `--help`。

| 目标 | 参数 | 样图 |
| --- | --- | --- |
| 今日榜单 | `--now` 或 `--now --theme garden` | [四套主题](#榜单主题) |
| 今日 Wrong Answer 榜单 | `--now --verdict WA --theme night` | [夜航 WA 榜](docs/images/example_verdict_wa.png) |
| 昨日榜单，按需刷新 | `--full --theme misc` | [Misc 自动分栏](docs/images/example_full_multi.png) |
| 昨日榜单，关闭自动分栏 | `--full --theme press --no-separate_cols` | [晨报单栏](docs/images/example_full.png) |
| 历史榜单，只读本地缓存 | `--full 2026-09-01` | -|
| 累计过题数前 36 名，保留并列 | `--rank 36` | [三栏排名](docs/images/columns.png) |
| 按 UID 或用户名查询名片 | `--query_uid 1001` 或 `--query_name 李华` | [四套名片](docs/images/cards.png) |

默认配置的榜单写到 `data/<id>-output.png`，名片写到 `data/<id>-user.png`。指定图片路径时同时传入 `--id` 和 `--output`，文件名须以 `.png` 结尾（不区分大小写）。

### 机器人与多配置

常驻机器人建议调用 [`peeper.aio`](docs/architecture.md#选择调用方式)。同一进程内的请求共用一个渲染线程，按需切换字体。

```bash
uv run python main.py --config configs/group.json --id demo --now --request-dir jobs/message-123
```

- 每次请求传入一个尚不存在的目录，成功后读取 `jobs/message-123/demo-output.png`，发送完成后清理该目录。`--request-dir` 与 `--output` 互斥。
- **仅在本次进程退出码为 0 时取图。** 共用默认输出的 CLI 发生并发冲突会直接失败。批量失败时可能已有部分图片写出，显式指定的输出文件也可能保留旧内容。
- 默认 `config.json` 沿用 `data/`。其他配置按文件路径、平台和站点 URL 隔离到 `data/.boards/<摘要>/`。迁移历史缓存前请核对来源，详见 [请求与缓存隔离](docs/architecture.md#请求与缓存隔离)。

## 样图

在 Studio 中选择「用户名片」查看李华（UID 1001）的最近 5 次提交。名片统计使用他在今日榜中的全部 8 次提交，其中 5 次通过，AC 率显示为 `62.50`。命令行可用 `--query_uid 1001 --theme night` 临时指定夜航。

![李华在 Misc、赛点晨报、夜航和苔庭中的名片](docs/images/cards.png)

<details>
<summary>展开查看四套主题的累计过题排名</summary>

![四套主题的三栏题数排名](docs/images/columns.png)

</details>

[投稿底部提示语](https://github.com/qwedc001/Peeper-Board-Generator/issues/41)

## 里程碑

| 时间 | 进展 |
| --- | --- |
| 2024-07 | [v1.0](https://github.com/qwedc001/Peeper-Board-Generator/releases/tag/v1.0) 发布，支持生成 Hydro 榜单 |
| 2024-10 | [v1.2.1](https://github.com/qwedc001/Peeper-Board-Generator/releases/tag/v1.2.1) 重构榜单布局，支持多栏展示 |
| 2026-09 | [v1.2.5](https://github.com/qwedc001/Peeper-Board-Generator/releases/tag/v1.2.5) 支持查询往期榜单和选择排名快照 |
| 2026-10 ~ 11 | 增加 [用户名片](https://github.com/qwedc001/Peeper-Board-Generator/pull/77) 和 [过题数排行](https://github.com/qwedc001/Peeper-Board-Generator/pull/81) |
| 2026-12 | [PR #84](https://github.com/qwedc001/Peeper-Board-Generator/pull/84) 引入同步与异步 API、跨进程刷新互斥、请求与缓存隔离 |

后续计划包括扩展 Codeforces 和 AtCoder 支持、补充 QQ 机器人接入示例。目前内置平台仅有 Hydro。

## 开发与贡献

改主题时，运行 `uv run --frozen python -m studio`，用浏览器打开终端里的本机地址。支持直接点选元素、定位 CSS、调整内外边距。改样式或换数据时，图片和标注一起刷新。详见 [主题编辑器](docs/themes.md#主题编辑器)。

提交前运行 `uv run --frozen python -m test.audit`。想并排检查版式时，单独运行 `uv run --frozen python -m test.visual_preview`，样图写入 `preview/offline/`。参阅 [用户路径审计](docs/user-paths.md) 和 [离线测试与真实站点验收](docs/offline-audit.md)。

开发者为 FJNU 的 [Floating-Ocean](https://github.com/Floating-Ocean) 和 QLU 的 [qwedc001](https://github.com/qwedc001)。感谢 QLU 的 [Euphria](https://github.com/Euphria) 参与贡献。

## 许可证

Copyright © 2023–2027 Floating-Ocean & qwedc001.

Peeper Board Generator 采用 [GNU Affero General Public License v3.0 only](LICENSE)（`AGPL-3.0-only`）。[Na1co Sans、思源宋体和资源圆体](peeper/fonts/README.md) 沿用各自的 SIL Open Font License 1.1。