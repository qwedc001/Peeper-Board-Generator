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

根据 OJ 的提交记录和排名生成榜单和用户图片。支持命令行出图，也可以通过 Python API 接入机器人。

[快速开始](#快速开始) · [使用指南](docs/README.md) · [用户群](https://qm.qq.com/q/Bt45INhxB0) · [主题预览](docs/showcase/theme-gallery.md)

> [!IMPORTANT]
> **从 2.0.0 升级到 2.1.0 的用户请先看[迁移指南](docs/migration-2.1.md)。** CLI 和 Python 默认只用内存，不再自动读取 `data/`。定时任务要指定固定的 `--filestore`，否则每次启动都可能重新执行 Hydro 管理脚本。图片默认写到当前目录。
>
> Python 模型改用关键字参数，配置在构造时校验。读取配置请使用 `config.render` 和 `config.options`。
>
> 旧榜单可以先用 `peeper-migrate ./history --from-data ./data --config ./config.json --dry-run` 检查。确认无误后去掉 `--dry-run` 导入，之后用 `peeper --filestore ./history --now` 出榜。

## 快速开始

**1. 安装**（需要 Python 3.11+、uv 和 Git）

```bash
git clone --recursive https://github.com/qwedc001/Peeper-Board-Generator.git
cd Peeper-Board-Generator
uv sync --frozen
cp -n examples/config.json config.json
```

**2. 配置 Hydro**

打开配置文件 `config.json`，填写站点或域的 `url`、`credentials` 下的 `uname` 和 `password`、并把 `board_name` 改成站名。

出图前可能需要在 Hydro 上执行 `problemStat` 和 `rp` 刷新脚本，请使用超级管理员账号。

**3. 生成今日榜单**

```bash
uv run peeper --now --id demo --output today.png
```

配置文件可包含多个榜单，并使用 `id` 进行唯一标识。上述命令指定生成 `id` 为 `demo` 的榜单，省略 `--id` 会按顺序生成全部榜单。

命令执行成功后，图片将保存至 `today.png`。

`uv run python -m peeper` 与 `uv run peeper` 等价。帮助、版本和参数错误不会在目录中写入文件。

## 常用命令

在 `uv run peeper` 后追加以下参数。完整选项见 `--help`。

| 目标               | 参数                                     | 默认样图                                   |
|------------------|----------------------------------------|----------------------------------------|
| 今日榜              | `--now`                                | [今日榜](docs/images/misc/now.png)        |
| 今日 WA 榜          | `--now --verdict WA`                   | [WA 榜](docs/images/misc/wa.png)        |
| 昨日全榜             | `--full`                               | [自动分栏](docs/images/misc/full.png)      |
| 昨日全榜，关闭分栏        | `--full --no-separate_cols`            | [单栏](docs/images/misc/full-single.png) |
| 历史榜，只读本地缓存       | `--filestore ./history --full 2026-09-01`                    | -                                      |
| 累计过题数前 36 名，保留并列 | `--rank 36`                            | [三栏排名](docs/images/misc/rank.png)      |
| 用户名片             | `--query_uid 1001` 或 `--query_name 李华` | [名片](docs/images/misc/card.png)        |

CLI 默认在当前目录生成 `<id>-output.png` 或 `<id>-user.png`，成功后覆盖同名图片。Python 调用直接返回 PNG 字节和尺寸，见[离线示例](examples/render.py)。

默认只在内存里保存快照。要查历史榜或让定时任务复用 Hydro 刷新记录，从首次取榜起就加上 `--filestore ./history`。新进程没有刷新记录时，首次获取累计排名会执行 `problemStat` 和 `rp`。旧的 `data/` 不再读取或创建，已有文件不会被删除。详见 [配置与输出](docs/README.md#配置与输出)。

可选配置项 `logo` 和 `tips` 可分别指定自定义 Logo 图片与提示语 JSON 文件；省略时使用默认图形标志和内置提示语。相对路径以工作目录为基准，指定路径无效时会报错。

## 榜单主题

在 `config.json` 中修改 `theme`，或用 `--theme` 临时切换。点击主题名查看完整样图。

[Misc](docs/showcase/theme-gallery.md#misc) `misc`（默认） · [赛点晨报](docs/showcase/theme-gallery.md#赛点晨报) `press` · [朝夕](docs/showcase/theme-gallery.md#朝夕) `horizon` · [苔庭](docs/showcase/theme-gallery.md#苔庭) `garden`

![同一份今日榜，从左到右为 Misc、赛点晨报、朝夕和苔庭](docs/images/overview/themes.png)

## 里程碑

| 时间      | 进展                                                                                                      |
|---------|---------------------------------------------------------------------------------------------------------|
| 2024-07 | [v1.0.0](https://github.com/qwedc001/Peeper-Board-Generator/releases/tag/v1.0) 发布，支持生成 Hydro 榜单         |
| 2024-10 | [v1.2.1](https://github.com/qwedc001/Peeper-Board-Generator/releases/tag/v1.2.1) 重构榜单布局，支持多栏展示          |
| 2026-09 | [v1.2.5](https://github.com/qwedc001/Peeper-Board-Generator/releases/tag/v1.2.5) 支持查询往期榜单和选择排名快照        |
| 2026-11 | [v1.2.6](https://github.com/qwedc001/Peeper-Board-Generator/releases/tag/v1.2.6) 增加用户名片和过题数排行           |
| 2027-01 | [v2.0.0](https://github.com/qwedc001/Peeper-Board-Generator/releases/tag/v2.0.0) 重构项目结构、优化调用方式、引入全新视觉效果 |

后续计划包括扩展 Codeforces 和 AtCoder 支持、补充 QQ 机器人接入示例。目前内置平台仅有 Hydro。

## 开发与贡献

[机器人与 Python API](docs/README.md#机器人接入) · [主题开发](docs/development/themes.md) · [离线测试](docs/testing/offline-audit.md) · [投稿底部提示语](https://github.com/qwedc001/Peeper-Board-Generator/issues/41)

开发者为 FJNU 的 [Floating-Ocean](https://github.com/Floating-Ocean) 和 QLU 的 [qwedc001](https://github.com/qwedc001)。感谢 QLU 的 [Euphria](https://github.com/Euphria) 参与贡献。

## 许可

Copyright © 2023–2027 Floating-Ocean & qwedc001.

Peeper Board Generator 采用 [GNU Affero General Public License v3.0 only](LICENSE)（`AGPL-3.0-only`）许可，请遵守相关条款。

[Na1co Sans、思源宋体和资源圆体](src/peeper/assets/fonts/README.md) 分别按其各自的 SIL Open Font License 1.1 许可使用。
