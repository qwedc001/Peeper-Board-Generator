# 使用指南

[快速开始](../README.md#快速开始) · [2.1.0 迁移指南](migration-2.1.md) · [主题预览](showcase/theme-gallery.md) · [机器人接入](#机器人接入) · [开发与测试](#开发与测试)

## 配置与输出

将[配置示例](../examples/config.json)复制到工作目录并命名为 `config.json`。已有配置时不必覆盖。每个榜单对应数组中的一项。加载时会校验整份配置，包含未通过 `--id` 选中的榜单。

布尔值请写 `true` 或 `false`，不要加引号。分页上限和回扫页数必须是正整数。使用 Hydro 时，拼错的配置项会在请求前报错。只读历史榜时可以省略整个 `credentials`，在线登录时请提供完整的账号和密码。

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

今日累计榜以 Hydro 排名页的过题数为准。比如 15:00 读完排名，若今日提交已查全，之后才判为 AC 的题会按用户和题号去重后补入，今天截至 15:00 已经 AC 的题不会再加。实际补入时图片会标明估算，因为往日已经通过的题仍可能重复计入。采集期间判完的题可能暂时漏计。今日提交榜单独按判题时间统计。

如果 Hydro 已在当天另行更新排名，执行 `peeper --filestore ./history --rank --refetch-ranking` 可重新读取排名页。今日 AC 榜也支持这个选项。Python 可在 Hydro 配置中设置 `refetch_ranking=True`，让每次在线取累计排名时重读。已完成的当日管理脚本不会因此再次提交。平台还没更新时，重读也不能保证拿到最新过题数。

假设昨天 23:50 出过榜，今天第一次在线取榜在 00:05 读完排名。Peeper 会补抓昨天的提交，把 00:05 的原始累计排名和昨天的提交一起存进昨天的文件。下午 15:00 重读排名只更新今天的累计榜。昨天的图片会标出次日采集时间。首次运行越晚，越可能包含今天才通过的题，建议在零点附近运行。

带日期的 `--full` 只读指定日期的文件。如果昨天只留下了 23:50 的快照，图片会提示提交可能不完整。缺少文件时返回 `cache_miss`，不会查相邻日期或联网补抓。

Hydro 按记录 ID 翻页，迟判和重判可能出现在更深的页面。达到回扫或总页数限制且尚未读到空页时，提交榜会展示已抓到的记录并提示可能不完整。若今日提交被截断，累计榜沿用最近一次读到的 Hydro 排名，连新通过的题也暂不加算。这样可以避免因漏掉更早的提交而重复计算同一道题。

如果经常遇到这个提示，可以按需调大 `submission_lookback_pages` 和 `submission_page_limit`，再取一次今日榜。查全后会恢复增量估算。补查昨日请用不带日期的 `--full`。较大的限制会增加请求次数。

### 升级 v1 榜单

这里的 v1 指开发版快照格式。使用 2.0.0 的 `data/` 请看[旧目录导入步骤](migration-2.1.md#从-data-导入)。

2.1.0 使用 v2 榜单文件。如果你用过开发版的 `FileStorage`，普通取榜遇到 v1 文件会返回 `cache_io`。把下面的 `./history` 换成原来传给 `--filestore` 的目录。

```sh
peeper-migrate ./history --dry-run
peeper-migrate ./history
```

第一条只检查。第二条逐个升级 `boards/` 中的日期文件，先把原文备份到同目录的 `YYYY-MM-DD.v1.bak`，再替换 JSON。已升级的文件会跳过。脚本不会联网，也不会修改 `instances/` 下的管理脚本记录。

如果提示缺少日界，在两条命令后加上原业务时区，例如 `--timezone Asia/Shanghai`。已经保存的日界不受影响。如果有提交落在该业务日之外，预检查和正式迁移都会报错并保留原文件。请核对原时区和提交时间后重试。所有提交都落在日界内时，脚本无法判断选用的时区是否正确。迁移需要本机有对应的 IANA 时区数据。

遇到无法读取的榜单目录或损坏的文件，脚本会报告路径，继续处理其余榜单和日期，最后返回 1。遇到榜单占用可稍后重试。备份冲突时先核对两份文件。估算或滞后排名无法可靠还原，脚本会拒绝转换。需要回滚时，停止写入，保留升级后的文件，再把备份复制回同名日期的 `.json`，使用原版程序读取。详见[榜单文件版本](development/architecture.md#榜单文件版本)。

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
