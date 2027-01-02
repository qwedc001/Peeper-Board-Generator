# 使用指南

[快速开始](../README.md#快速开始) · [主题预览](showcase/theme-gallery.md) · [机器人接入](#机器人接入) · [开发与测试](#开发与测试)

## 配置与输出

将[配置示例](../examples/config.json)复制到工作目录并命名为 `config.json`。已有配置时不必覆盖。每个榜单对应数组中的一项。

| 字段 | 用途 |
| --- | --- |
| `url` | Hydro 站点或域的地址 |
| `credentials.uname`、`credentials.password` | Hydro 登录账号和密码。生成榜单时可能执行 `problemStat` 和 `rp` 刷新脚本 |
| `board_name` | 图片上显示的站名 |
| `id` | 榜单标识，必须唯一且不能包含路径分隔符 |
| `theme` | 默认 `misc`，也可选 `press`、`horizon` 或 `garden`。`--theme` 只覆盖本次出图 |
| `exclude_reg_date` | 可选，将早于该日期注册的用户标星，默认 `1970-01-01` |
| `exclude_uid` | 可选，需标星的 UID 整数数组，默认空数组 |
| `submission_lookback_pages` | 连续多少页有效判题时间均早于查询窗口后停止回扫，默认 3，取正整数 |
| `submission_page_limit` | 每次查询单日提交最多读取的页数，默认 200，取正整数 |
| `remote_images` | 设为 `false` 禁止下载名片头像和远程站点图标。仍可使用本地 Logo |
| `logo` | 可选，自定义 Logo 图片路径（相对路径以工作目录为基准）。省略时使用默认图形标志，路径无效时报参数错误 |
| `tips` | 可选，提示语 JSON 文件路径，格式与内置提示语一致。省略时使用随包分发的提示语，路径或格式无效时报参数错误 |

默认在当前目录生成 `<id>-output.png` 或 `<id>-user.png`。省略 `--id` 会按顺序处理全部榜单。只生成一张图片时，可以用 `--output` 指定以 `.png` 结尾的路径。配置中有多个榜单时，使用 `--output` 需要同时用 `--id` 选择一个。

```bash
uv run peeper --now --id demo --output today.png
uv run peeper --query_uid 1001 --id demo --output card.png
```

`uv run python -m peeper` 与控制台命令 `peeper` 等价，两者显示相同的帮助并使用相同的退出码。帮助、版本和参数错误不会创建日志、锁或数据目录。

## 保存和复用榜单

一次命令中的所有榜单共用内存存储，进程结束后丢弃。每次启动新进程都可能重新提交 Hydro 的管理脚本。定时任务建议在站点零点附近取榜，并在后续命令里指定同一份 `--filestore`，这样可以复用排名快照和脚本执行记录。

```bash
peeper --config configs/group.json --filestore ./history --now
peeper --config configs/group.json --filestore ./history --now --verdict WA
peeper --config configs/group.json --filestore ./history --full 2027-01-02
```

`--filestore` 只决定快照、刷新记录和锁的位置，图片仍输出到当前目录或显式指定的位置。配置文件改名不会改变榜单身份。相同平台、站点和域、榜单 id 及 `namespace` 复用同一份快照。要把两个群的同名榜单分开，可以分别设置不同的 `namespace`。同一个 Hydro 实例仍共享脚本刷新记录。

如果 Hydro 已在当天另行更新排名，执行 `peeper --filestore ./history --rank --refetch-ranking` 可重新读取排名页。今日 AC 榜也支持这个选项。Python 可在 Hydro 配置中设置 `refetch_ranking=True`，让每次在线取累计排名时重读。已完成的当日管理脚本不会因此再次提交。平台还没更新时，重读也不能保证拿到最新过题数。

带日期的 `--full` 只读历史数据。优先保留昨日最后四小时内的原始排名。缺少这份观测时，可回退到次日原始排名，图片会标明来源和采集时间。没有可靠依据时命令失败，不会联网补抓。

Hydro 按记录 ID 翻页，迟判和重判可能出现在更深的页面。达到回扫或总页数限制且尚未读到空页时，榜单会提示提交记录可能不完整。需要补查昨日时，可按站点规模上调上述两个参数，再用不带日期的 `--full` 联网补抓。较大的限制会增加请求次数。

## 机器人接入

常驻机器人建议使用 [`peeper.aio`](development/architecture.md#选择调用方式)。同一进程内的请求共用一个渲染线程。同步脚本见 [Python API 示例](development/architecture.md#从-python-调用)。

通过命令行并发出图时，每次请求用 `--request-dir` 指定一个尚不存在的目录，不能同时使用 `--output`：

```bash
uv run peeper --config configs/group.json --id demo --now --request-dir jobs/message-123
```

普通命令把日志写到 stderr。指定 `--request-dir` 后会独占创建请求目录，并在其中保存图片、`info.log` 和 `last_traceback.log`。加上 `--performance_statistics` 可在请求目录保存 `performance.log`，未指定请求目录时耗时只输出到 stderr。

**只在进程退出码为 0 时使用本次生成的整批图片。** 上例成功后读取 `jobs/message-123/demo-output.png`。默认文件名和 `--output` 都在出图成功后原子覆盖同名文件。两个进程同时写入时，最后一次成功替换生效。批量任务中某个榜单失败，其他榜单继续生成，命令返回非零。失败的榜单可能保留上次的图片，按日志中的榜单 id 区分各项结果。

## 开发与测试

| 任务 | 在仓库根目录执行 |
| --- | --- |
| [在 Studio 中预览或编辑主题](development/themes.md#主题编辑器)，无需 Hydro 账号 | `uv run --frozen python -m studio` |
| [提交前运行离线测试](testing/offline-audit.md) | `uv run --frozen python -m tests.audit` |
| [批量生成样图](testing/offline-audit.md#人工预览)到 `preview/offline/` | `uv run --frozen python -m tests.visual_preview` |

[架构与迁移](development/architecture.md) · [编写主题](development/themes.md) · [用户路径审计](testing/user-paths.md)
