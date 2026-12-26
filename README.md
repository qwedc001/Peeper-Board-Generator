# Peeper Board Generator

把 Hydro 的提交记录和排名生成 PNG 榜单或用户名片。可以直接使用命令行，也可以在机器人里调用同步或异步 Python API。

[主题](#榜单主题) · [样图](#样图) · [Python API 与架构](docs/architecture.md) · [离线测试](docs/offline-audit.md) · [里程碑](#里程碑) · [用户群](https://qm.qq.com/q/Bt45INhxB0)

## 快速开始

需要 Python 3.11+、Git 和 uv。当前锁定了 [支持 XML 布局并内置 Na1coSans 的 Easy-Pixie 版本](https://github.com/qwedc001/Easy-Pixie/commit/73cf37f6c0c36eb85cf13be26635aa949e454c82)，首次安装需要访问 GitHub。在仓库根目录安装依赖并复制 [Hydro 配置示例](config_example.json)。

```bash
uv sync --frozen
cp -n config_example.json config.json
```

已有 `config.json` 时跳过复制。填写 Hydro 站点或域的 `url`、账号和密码，把 `board_name` 改成图片上要显示的名称。示例中的 `exclude_reg_date` 会将早于该日期注册的用户标星，请按站点情况调整。

**首次生成可能在 Hydro 上执行 `problemStat` 和 `rp` 刷新任务。** 请使用有相应权限的账号。只想在本地试跑时，执行 `uv run --frozen python -m test.audit`，无需配置或真实凭据。

```bash
uv run python main.py --now --id demo --output today.png
```

成功后打开当前目录的 `today.png`。一个配置文件可包含多个榜单，每个榜单的 `id` 必须唯一且不能包含路径分隔符。省略 `--id` 会按顺序生成全部榜单。

## 榜单主题

默认使用 `misc`。四套主题都支持榜单和用户名片，PNG 图片保留透明外边距。赛点晨报使用直角，其余主题使用圆角。单栏和多栏排名都同时显示数值和进度条，同一张表各栏使用相同的比例尺。页脚统一显示生成器版本、版权、时间和数据来源。下图从左到右依次为 Misc、赛点晨报、夜航和苔庭。

![四个主题的多栏昨日榜单对照](docs/images/themes.png)

| 主题 | 视觉设计 | 适用场景 |
| --- | --- | --- |
| Misc `misc` | 渐变底色、横向进度条，分区展示统计与排名 | 查看完整日榜和提交详情 |
| 赛点晨报 `press` | 冲刺剪影、黑红双线、终点旗。两张长度相近的榜单并排显示 | 在一屏内对照当日和累计过题数 |
| 夜航 `night` | 月夜赛道、底边进度条。分时折线图展示每小时的总提交数和通过数 | 快速比较提交量和通过情况 |
| 苔庭 `garden` | 植物版画、花朵名次标记。每小时的提交量以幼苗高度表示 | 观察一天里的训练节奏 |

在单个榜单配置中设置 `"theme": "garden"` 即可使用苔庭。命令行的 `--theme` 和 Python 同步、异步接口的 `theme` 参数可临时覆盖配置。

### 用户名片

按用户名或 UID 查询，例如 `--query_name Alice --theme night`。

![李华的四主题用户名片](docs/images/cards.png)

### 自动分栏

单张排名表从 15 行起分两栏，从 30 行起分三栏。先从上往下读，再向右换栏。传入 `--no-separate_cols` 或在 Python 中设置 `separate_columns=False` 可保持单栏。

## 常用命令

在 `uv run python main.py` 后追加以下参数。完整选项见 `--help`。

| 目标 | 参数 |
| --- | --- |
| 今日榜单 | `--now` |
| 今日 Wrong Answer 榜单 | `--now --verdict WA` |
| 昨日榜单，按需刷新 | `--full` |
| 历史榜单，只读本地缓存 | `--full 2026-09-01` |
| 过题数前 20 名，保留并列 | `--rank 20` |
| 按 UID 或用户名生成名片 | `--query_uid 2` 或 `--query_name Alice` |
| 关闭自动分栏 | `--full --no-separate_cols` |

默认配置的榜单写到 `data/<id>-output.png`，名片写到 `data/<id>-user.png`。指定图片路径时同时传入 `--id` 和 `--output`。

### 机器人与多配置

```bash
uv run python main.py --config configs/group.json --id demo --now --request-dir jobs/message-123
```

- 每次请求传入一个尚不存在的目录，成功后读取 `jobs/message-123/demo-output.png`，发送完成后清理该目录。`--request-dir` 与 `--output` 互斥。
- **仅在本次进程退出码为 0 时取图。** 共用默认输出的 CLI 发生并发冲突会直接失败。批量失败时可能已有部分图片写出，显式指定的输出文件也可能保留旧内容。
- 默认 `config.json` 沿用 `data/`。其他配置按文件路径、平台和站点 URL 隔离到 `data/.boards/<摘要>/`。迁移历史缓存前请核对来源，详见[请求与缓存隔离](docs/architecture.md#请求与缓存隔离)。

## 样图

| 样图 | 命令行参数 |
| --- | --- |
| [Misc · 多栏昨日榜](docs/images/example_full_multi.png) | `--full --theme misc` |
| [赛点晨报 · 单栏昨日榜](docs/images/example_full.png) | `--full --theme press --no-separate_cols` |
| [夜航 · WA 榜](docs/images/example_verdict_wa.png) | `--now --verdict WA --theme night` |
| [苔庭 · 今日榜](docs/images/example_now.png) | `--now --theme garden` |

<details>
<summary>查看四套主题的累计过题排行</summary>

![四主题累计过题排行](docs/images/columns.png)

</details>

[投稿底部提示语](https://github.com/qwedc001/Peeper-Board-Generator/issues/41)

## 里程碑

| 时间 | 进展 |
| --- | --- |
| 2024-07 | [v1.0](https://github.com/qwedc001/Peeper-Board-Generator/releases/tag/v1.0) 发布，支持生成 Hydro 榜单 |
| 2024-10 | [v1.2.1](https://github.com/qwedc001/Peeper-Board-Generator/releases/tag/v1.2.1) 重构榜单布局，支持多栏展示 |
| 2026-09 | [v1.2.5](https://github.com/qwedc001/Peeper-Board-Generator/releases/tag/v1.2.5) 支持查询往期榜单和选择排名快照 |
| 2026-10 至 11 | 增加[用户名片](https://github.com/qwedc001/Peeper-Board-Generator/pull/77)和[过题数排行](https://github.com/qwedc001/Peeper-Board-Generator/pull/81) |
| 2026-12 | [PR #84](https://github.com/qwedc001/Peeper-Board-Generator/pull/84) 引入同步与异步 API、跨进程刷新互斥、请求与缓存隔离、离线审计，尚未单独发版 |

后续计划包括完善 Misc 主题、扩展 Codeforces 和 AtCoder 支持、补充 QQ 机器人接入示例。目前内置平台仅有 Hydro。

## 开发与贡献

提交前运行 `uv run --frozen python -m test.audit`。参阅[用户路径审计](docs/user-paths.md)和[离线测试与真实站点验收](docs/offline-audit.md)。

开发者为 FJNU 的 [Floating-Ocean](https://github.com/Floating-Ocean) 和 QLU 的 [qwedc001](https://github.com/qwedc001)。感谢 QLU 的 [Euphria](https://github.com/Euphria) 参与贡献。

[许可证 MITNC-1.0](LICENSE)
