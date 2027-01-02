# 使用指南

[快速开始](../README.md#快速开始) · [主题预览](showcase/theme-gallery.md) · [机器人接入](#机器人接入) · [开发与测试](#开发与测试)

## 配置与输出

在仓库根目录复制 [配置示例](../examples/config.json) 为 `config.json`。已有配置时不必覆盖。每个榜单对应数组中的一项。

| 字段 | 用途 |
| --- | --- |
| `url` | Hydro 站点或域的地址 |
| `credentials.uname`、`credentials.password` | Hydro 登录账号和密码。生成榜单时可能执行 `problemStat` 和 `rp` 刷新脚本 |
| `board_name` | 图片上显示的站名 |
| `id` | 榜单标识，必须唯一且不能包含路径分隔符 |
| `theme` | 默认 `misc`，也可选 `press`、`horizon` 或 `garden`。`--theme` 只覆盖本次出图 |
| `exclude_reg_date` | 将早于该日期注册的用户标星 |
| `logo` | 可选，自定义 Logo 图片路径（相对路径以工作目录为基准）。省略时使用默认图形标志，路径无效时报参数错误 |
| `tips` | 可选，提示语 JSON 文件路径，格式与内置提示语一致。省略时使用随包分发的提示语，路径或格式无效时报参数错误 |

默认配置生成的榜单保存在 `data/<id>-output.png`，名片保存在 `data/<id>-user.png`。省略 `--id` 会按顺序生成全部榜单。要指定文件名，请同时传入 `--id` 和 `--output`，文件名须以 `.png` 结尾。

```bash
uv run peeper --now --id demo --output today.png
uv run peeper --query_uid 1001 --id demo --output card.png
```

`uv run python -m peeper` 与控制台命令 `peeper` 等价，两者显示相同的帮助并使用相同的退出码。帮助、版本和参数错误不会创建日志、锁或数据目录。

用 `--config configs/group.json` 指定其他配置文件。非默认配置按文件路径、平台和站点 URL 隔离到 `data/.boards/<摘要>/`。迁移历史缓存前请查看 [请求与缓存隔离](development/architecture.md#请求与缓存隔离)。

## 机器人接入

常驻机器人建议使用 [`peeper.aio`](development/architecture.md#选择调用方式)。同一进程内的请求共用一个渲染线程。同步脚本见 [Python API 示例](development/architecture.md#从-python-调用)。

通过命令行并发出图时，每次请求用 `--request-dir` 指定一个尚不存在的目录，不能同时使用 `--output`：

```bash
uv run peeper --config configs/group.json --id demo --now --request-dir jobs/message-123
```

**仅在本次进程退出码为 0 时取图。** 上例成功后读取 `jobs/message-123/demo-output.png`，发送完成后清理该目录。共用默认输出目录的 CLI 进程发生冲突时会直接失败。批量失败时可能已有部分图片写出，指定的输出路径也可能保留旧文件。

## 开发与测试

| 任务 | 在仓库根目录执行 |
| --- | --- |
| [在 Studio 中预览或编辑主题](development/themes.md#主题编辑器)，无需 Hydro 账号 | `uv run --frozen python -m studio` |
| [提交前运行离线测试](testing/offline-audit.md) | `uv run --frozen python -m tests.audit` |
| [批量生成样图](testing/offline-audit.md#人工预览)到 `preview/offline/` | `uv run --frozen python -m tests.visual_preview` |

[架构与迁移](development/architecture.md) · [编写主题](development/themes.md) · [用户路径审计](testing/user-paths.md)
