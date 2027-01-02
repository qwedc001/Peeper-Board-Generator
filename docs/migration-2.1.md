# 从 Peeper 2.0.0 升级到 2.1.0

**定时任务先别直接换个命令就跑。** 以前 Peeper 会把榜单和 Hydro 刷新记录写进 `data/`。现在 CLI 和 Python 默认只用内存。每次启动新进程都可能重新执行 `problemStat` 和 `rp`，之前的历史榜也不会自动出现。

只临时出图的话，换成 `peeper --now` 即可。需要保留历史的用户，先停掉旧任务，备份原来的 `config.json` 和整个 `data/`，包括隐藏目录。下面的命令使用已安装的 2.1.0。在源码仓库中请先更新子模块和依赖，再给命令加上 `uv run`。

```sh
git submodule update --init --recursive
uv sync --frozen
uv run peeper --version
```

## 先看旧文件放在哪里

| 现有文件 | 该怎么做 |
| --- | --- |
| `data/demo-2027-01-02.json` | 按下文从 2.0.0 导入 |
| `data/.boards/<摘要>/demo-2027-01-02.json` | 按下文指定对应的子目录和配置 |
| `history/boards/<摘要>/2027-01-02.json`，顶层 `version` 是 1 | 用过开发版的 `FileStorage`，按[升级 v1 榜单](README.md#升级-v1-榜单)原地升级 |
| 已经是 `version: 2`，或没有要保留的历史 | 跳过导入，直接[改定时任务](#改定时任务) |

## 从 data 导入

假设原来在中国时区跑榜，新目录用 `./history`。请把时区、配置和路径换成自己的。第一条命令只检查，确认匹配的文件无误后再执行第二条。

```sh
peeper-migrate ./history --from-data ./data --config ./config.json --timezone Asia/Shanghai --dry-run
peeper-migrate ./history --from-data ./data --config ./config.json --timezone Asia/Shanghai
```

- 第一个参数是今后传给 `--filestore` 的**目标目录**，请放在旧 `data/` 外。迁移只读旧目录，不登录 Hydro。已有相同内容会跳过，内容冲突会报错并保留目标文件。
- 旧文件名只有榜单 `id` 和日期，无法判断站点。请使用原站点的配置。原来使用自定义配置时，把两条命令里的 `./data` 换成实际的 `./data/.boards/<摘要>`，同时换成对应的 `--config`。每个子目录单独跑一次，工具不会把同名榜单自动混在一起。
- 不传 `--timezone` 时按本地时区解释文件名中的日期。迁移后运行 Peeper 的进程也要使用原业务时区。提交越过日界会报错，但所有提交都在日界内也不能证明时区选对了。
- 工具会按实例导入 `data/.refresh/` 中的刷新记录。默认实例没有对应文件时，也会检查 `data/reload_cache.json`。如果提示任务仍在运行或提交结果未知，请先[核实原站任务](development/architecture.md#恢复与错误处理)，不要删除记录后直接重跑。
- 图片、日志、锁和自定义素材留在原处。原来修改过 `data/tips.json` 的话，在榜单配置里加上 `"tips": "./data/tips.json"`。

旧版今日榜可能已经加过估算题数，文件里也没有可靠的排名采集时间。导入后能按日期出图，页面会提示提交可能不完整、有排名时按估算值展示。Peeper 不再往这些数字上加题。下一次在线取累计榜时会重新读取 Hydro 排名并更新今、昨两天的快照。

### 检查导入结果

换成旧目录中实际存在的榜单和日期。带日期的 `--full` 只读本地文件，可以在恢复定时任务前验证。

```sh
peeper --config ./config.json --filestore ./history --id demo --full 2027-01-02 --output check.png
```

迁移返回 1 时，检查输出中未导入的路径。其他日期可能已经成功，修正后可重跑。找不到匹配文件时请核对目录和配置里的 `id`。要退回 2.0.0，请停掉新任务，使用原版程序、原配置和保留的 `data/`。新版运行后新增的数据不会同步回旧目录。

## 改定时任务

以前在仓库里跑 `uv run python main.py --now --id demo`，机器人再去取 `data/demo-output.png`。要让机器人继续从原路径读图，可以这样改，前提是图片目录已经存在。

```sh
uv run peeper --config ./config.json --filestore ./history --now --id demo --output ./data/demo-output.png
```

- `--filestore` 管榜单和刷新记录，`--output` 管图片。默认图片改到当前目录。定时任务建议给配置、存储和输出都用绝对路径。
- 同名图片仅在出图成功后覆盖。**先检查退出码，再发图**，否则可能发出上一次的图片。默认日志写到 stderr，需要独立日志时用 [`--request-dir`](README.md#机器人接入)。
- 多个配置文件指向相同站点、域和榜单 `id` 时，改配置文件名不再隔离缓存。若需分开保存，请在各自配置里设置不同的 `namespace`。图片路径也要分开指定。
- 建议在零点附近在线取一次累计榜。昨日榜保留次日首次保存的排名，之后重读今日排名不会改掉昨日归档。详见[保存和复用榜单](README.md#保存和复用榜单)。

## Python 接入

原来的 `Config(work_dir, options)` 改为 `Config(options, asset_root=work_dir)`。`asset_root` 用来解析 Logo 和提示语路径。需要跨进程复用榜单时，单独传入存储目录。

```python
from peeper import Configs, Peeper
from peeper.storage import FileStorage

config = Configs("config.json").get_configs()[0]
client = Peeper(config, storage=FileStorage("./history"))
image = client.generate_now()
image.write_file("today.png")
```

只需在机器人运行期间复用数据时，省略 `storage`，在启动时创建一次 `Peeper` 并复用它。使用函数式 API 时也可以直接给 `Configs` 或 `generate_now` 传入 `storage`。详见 [Python API](development/architecture.md#从-python-调用)。
