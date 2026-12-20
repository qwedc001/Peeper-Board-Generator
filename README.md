<h1 align="center">Peeper-Board-Generator</h1>
<div align="center">
  <strong>免费，开源的 OJ 榜单生成器</strong><br>
</div><br>

<div align="center">
  <a href="https://github.com/qwedc001/Peeper-Board-Generator/blob/master/pyproject.toml"><img alt="Supported Python Version" src="https://img.shields.io/badge/Python-3.11+-teal?style=flat-square"></a>
  <a href="https://github.com/qwedc001/Peeper-Board-Generator/commits"><img alt="GitHub Last Commit" src="https://img.shields.io/github/last-commit/qwedc001/Peeper-Board-Generator?style=flat-square"></a>
  <a href="https://github.com/qwedc001/Peeper-Board-Generator/releases/latest"><img alt="GitHub Release" src="https://img.shields.io/github/v/release/qwedc001/Peeper-Board-Generator?style=flat-square&label=Peeper-Board-Generator"></a>
  <a href="https://github.com/qwedc001/Peeper-Board-Generator/graphs/contributors"><img alt="GitHub contributors" src="https://img.shields.io/github/contributors/qwedc001/Peeper-Board-Generator?style=flat-square"></a>
  <a href="https://github.com/qwedc001/Peeper-Board-Generator/commits"><img alt="GitHub commit activity" src="https://img.shields.io/github/commit-activity/y/qwedc001/Peeper-Board-Generator?style=flat-square"></a>
</div>


特点：

- **高度模块化**: 允许用户自定义模块（分为 OJ 爬取模块和榜单生成模块），方便用户开发更多的榜单主题和接入更多 OJ。
- **灵活**: 支持命令行调用程序直接生图 / QQ Bot 调用(coming soon)
- **内置大量单元测试**: 方便用户二次开发时对开发模块进行快速测试

用户群：[995417734](https://qm.qq.com/q/Bt45INhxB0)

欢迎接入更多的 OJ 以及编写更多的榜单样式，欢迎提交 issue 和 pr。

[架构图、Python API 示例与迁移记录](docs/architecture.md)

## 支持的 OJ
- [x] Hydro
- [ ] Codeforces
- [ ] Atcoder

## TODO
- [ ] 进一步完善 theme / misc 的文件结构
- [ ] 完善多 OJ 支持 和多 theme 支持
- [ ] 完善 QQ Bot 调用部分

## 使用方法
1. 安装依赖
```bash
uv sync --frozen
```
2. 编写配置文件

生成器支持多榜单导出，请参照 `config_example.json` 编写配置文件，将其保存为 `config.json`。

> [!WARNING]
> 目前内置平台只有 Hydro。请删除示例中的 Codeforces 占位配置。同一配置文件内每个榜单使用唯一的非空字符串 `id`，不能包含路径分隔符。不同配置文件可以使用相同 ID。

3. 运行程序
```bash
python main.py --help

usage: main.py [-h] (--version | --full [FULL] | --now | --rank [LIMIT] | --query_uid QUERY_UID | --query_name QUERY_NAME) [--output OUTPUT] [--verdict VERDICT] [--id ID] [--separate_cols | --no-separate_cols]
               [--performance_statistics] [--config CONFIG] [--request-dir DIR] [--verbose]

Peeper-Board-Generator OJ榜单图片生成器

options:
  -h, --help            show this help message and exit
  --version             版本号信息
  --full [FULL]         生成昨日榜单，可附加日期 (YYYY-MM-DD) 以生成指定日期的榜单
  --now                 生成从今日0点到当前时间的榜单
  --rank [LIMIT]        生成当前过题数榜单（默认 10，限制在 5 到 100 之间）
  --query_uid QUERY_UID
                        根据 uid 查询指定用户的信息，生成用户名片图片
  --query_name QUERY_NAME
                        根据用户名查询指定用户的信息，生成用户名片图片
  --output OUTPUT       指定生成图片的路径 (包含文件名)
  --verdict VERDICT     指定 --now 对应 verdict (使用简写)
  --id ID               生成指定 id 的榜单(省略则生成全部榜单)
  --separate_cols, --no-separate_cols
                        是否启用分栏特性（默认启用，可用 --no-separate_cols 关闭）
  --performance_statistics
                        性能测试
  --config CONFIG       指定配置文件路径
  --request-dir DIR     独占新建目录，隔离本次图片和日志
  --verbose             显示更详细的日志
```

省略 `--full` 的日期会按需准备昨日和今日数据。显式传日期只读取缓存。空字符串日期和空字符串 ID 会报参数错误。`--output` 用于指定单榜图片路径，出图时需要同时传 `--id`。批量任务按配置顺序写图，失败时保留已经写出的文件。调用方应检查进程退出码。详见[用户路径审计](docs/user-paths.md)。

### 并发调用和缓存迁移

机器人每次调用可传一个全新的目录名。例如下面的命令成功后，从 `jobs/message-123/demo-output.png` 取图。名片使用 `demo-user.png`。目录存在时命令直接失败，调用方应在发送完成后清理本次目录。

```bash
python main.py --config group.json --id demo --now --request-dir jobs/message-123
```

- `--request-dir` 与 `--output` 互斥。只在当前进程退出码为 0 时取图。不要从共享状态文件判断其他请求是否成功。
- 不带 `--request-dir` 的命令共用日志和状态文件，同一安装目录同时只允许一个这样的 CLI 运行，冲突立即失败。开始生成时会清除本批次的默认旧图。显式指定的 `--output` 文件在生成失败时保留原内容。
- 默认 `config.json` 仍使用 `data/`。其他配置的日缓存和默认图片迁至 `data/.boards/<摘要>/`，摘要来自配置文件绝对路径、平台和站点 URL。可通过 `Configs(path).get_configs()[0].board_dir` 查看。移动配置或更换站点会改变目录。旧版共享缓存没有来源信息，升级后需重新生成，或核对来源后手动迁移历史快照。详见[架构说明](docs/architecture.md)。

## 样例图片

> [!TIP]
> - 图片中 "YOUR Online Judge" 字样可在 `configs.json` 中的 `board_name` 字段更改；
> - 底部 Tips 分栏随版本更新，可在 [此 issue](https://github.com/qwedc001/Peeper-Board-Generator/issues/41) 下投稿。

<details open>
<summary><h3>昨日榜单 (<code>--full</code>)</h3></summary>
<img src="example_full.png" alt="昨日榜单" />
</details>

<details>
<summary><h3>从今日0点到当前时间的榜单 (<code>--now</code>)</h3></summary>
<img src="example_now.png" alt="今日榜单" />
</details>

<details>
<summary><h3>从今日0点到当前时间的 Wrong Answer 榜单 (<code>--now --verdict WA</code>)</h3></summary>
<img src="example_verdict_wa.png" alt="今日特定 verdict 榜单" />
</details>

<details>
<summary><h3>数据较多时默认分栏（可用 <code>--no-separate_cols</code> 关闭）</h3></summary>
<img src="example_full_multi.png" alt="开启分栏的昨日榜单" />
</details>


## 致谢

**Dev Team**: FJNU-[Floating-Ocean](https://github.com/Floating-Ocean)，QLU-[qwedc001](https://github.com/qwedc001)

**贡献者**: QLU-[Euphria](https://github.com/Euphria)

### 离线测试与真实 Hydro 验收

运行 `uv run python -m unittest discover` 即可离线测试，无需 `config.json`。
提交前可运行 `uv run --frozen python -m test.audit`，检查意外联网和跳过的用例。详见[离线审计与回归检查](docs/offline-audit.md)。
`test/offline_hydro.py` 在 HTTP 传输层返回预构造的登录、排名、提交和用户数据。
模拟刷新使用固定种子的 2–15 毫秒延迟。测试仍执行真实的解析、加锁、缓存写入和 Pixie 绘图，并回读 PNG。
并发测试检查每个刷新脚本的提交次数，不依赖执行顺序或耗时阈值。

如需真实验收，使用专用测试站点并显式运行
`PEEPER_LIVE_CONFIG=/path/to/config.json uv run python -m unittest test.live_hydro`。
该命令使用第一个 Hydro 配置，在独立临时目录中运行，**会在远端提交 problemStat 和 rp 刷新任务**。
若配置了 `test.user.uid`，还会验证该用户的 QQ 号解析和名片生成。
