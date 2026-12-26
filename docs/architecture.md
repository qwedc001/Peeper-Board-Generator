# Peeper 架构与迁移记录

公共 API 统一从 `peeper` 导入。内置平台为 Hydro，默认主题为 Misc，另提供赛点晨报、夜航和苔庭。

## 调用与数据流

```mermaid
flowchart TD
    CLI[main.py] --> API[peeper.api]
    Bot[异步 Bot] --> Async[peeper.aio]
    Script[脚本或 GUI] --> Future[peeper.submit]
    Async --> Worker[后台线程池 · 4]
    Future --> Worker
    Worker --> API
    API -.业务异常.-> Error[PeeperError]
    API --> Registry[registry.py]
    Registry -.选择平台.-> H[HydroHandler]
    Registry -.选择主题.-> V[榜单与名片视图]
    API -->|get_daily| H
    H <-->|读写快照| Cache[utils.cache]
    H --> Refresh[HydroRefresh]
    Refresh <--> State[按实例保存的刷新记录]
    Refresh --> OJ[Hydro]
    H <--> OJ
    H --> D[DailyJson]
    D --> Stats[statistics]
    API -->|render_daily| Stats
    Stats --> M[榜单展示模型]
    M --> V
    H --> U[UserCardInfo]
    U --> V
    V --> Image[pixie.Image]
```

API 负责组合调用，CLI 负责参数、日志、退出码和文件输出。Handler 决定如何获取数据、是否刷新、如何选择历史排名。通用缓存函数只处理文件。调用方已有数据时可直接渲染，无需创建 Handler。名片中的头像和站点图标仍可能联网。

## 目录与职责

```text
main.py                     CLI
peeper/
├── __init__.py             公开函数
├── aio.py                  异步调用与后台提交
├── errors.py               错误码和异常封装
├── api.py                  获取数据、渲染及组合调用
├── registry.py             平台与主题注册表
├── config.py               配置
├── constants.py            版本常量
├── handlers/
│   ├── base.py             BasicHandler
│   └── hydro/              handler、client、ranking、submission、user、refresh、errors、verdict
├── models/                 用户、提交、排名、日快照、榜单和评测状态
├── statistics/             提交统计、排名计算、榜单数据整理
├── views/
│   ├── board_layout.py     BoardLayout 榜单布局
│   ├── user_card_layout.py UserCardLayout 名片布局和远程图片加载
│   ├── logo.py            两个视图共用的站点标志
│   ├── providers/
│   │   ├── board_data_provider.py   将榜单内容绑定到主题入口
│   │   ├── board_content.py         排名表选择、统计摘要和快照说明
│   │   ├── board_tables.py          排名行、并列折叠、分栏和分组
│   │   ├── board_sections.py        均衡分栏的区块和进度行
│   │   ├── user_card_provider.py    名片指标和提交记录
│   │   ├── palette.py               主题请求的渐变色和强调色
│   │   └── footer_provider.py       时间、提示、版权与数据来源
│   ├── components/logo.xml
│   ├── components/footer.xml
│   ├── components/rank_name.xml
│   ├── misc/misc.xml
│   ├── press/press.xml
│   ├── night/night.xml
│   └── garden/garden.xml
└── utils/                  HTTP、日期、缓存、文件锁和原子写入
test/                       离线测试和 Hydro 集成测试
```

## 榜单主题

`peeper.registry.THEMES` 按主题名和视图类型查找渲染器。命令行 `--theme` 和 API 的 `theme` 参数优先于单个榜单配置，未指定则使用配置值或默认的 `misc`。四个内置主题都注册了 `daily`、`rank` 和 `user`。

启动时，注册表在 `peeper/views/<主题名>/<主题名>.xml` 查找主题。只注册模板实际声明的入口。单入口可直接用 `View`，多入口用 `Views`。已注册主题缺少的入口回退到 Misc，未知主题仍报错。日榜和累计榜都使用 `BoardView`，可通过 `model.mode` 区分。Easy-Pixie 缓存模板，解析资源，负责组件测量、排版、绘图和最终的透明边距。四套主题的外边距均为 32 px。晨报保留直角，Misc 的圆角半径为 96 px，夜航与苔庭为 88 px。

新增主题时，将下面的内容保存为 `peeper/views/plain/plain.xml`，重启进程后即可使用 `--theme plain`。完整的名次、图表和页脚写法见[夜航](../peeper/views/night/night.xml)。

```xml
<Views>
    <Resources>
        <Color name="ink" value="#183D32"/>
        <Dimen name="margin" value="60"/>
    </Resources>
    <Frame padding="32" radius="48"/>
    <View name="BoardView">
        <Column padding="@dimen.margin" gap="16" background="#FFFFFF">
            <Text lineHeight="em" maxLines="1" id="title" size="52" color="@color.ink"/>
            <Text lineHeight="em" maxLines="1" for="table in tables" id="table.title"/>
        </Column>
    </View>
    <View name="UserCardView">
        <Column padding="@dimen.margin" gap="16" background="#FFFFFF">
            <Text lineHeight="em" maxLines="1" id="info.handle" size="52" color="@color.ink"/>
            <Text lineHeight="em" maxLines="1" id="source"/>
        </Column>
    </View>
</Views>
```

`model` 和 `info` 是原始榜单与名片模型。直接用 `id` 读取内容，用 `@` 绑定属性。排名、折叠和汇总在共享 Python 函数中处理。模板来自本地项目，按代码管理。渲染前加载名片头像与站点图标，缺失图标时使用本地标志。名片通过 `UserCardSection.verdicts` 读取每条提交的判题结果。没有该字段的区块按普通段落展示，标题和正文不参与判定。

`views/providers` 负责把模型转换成 XML 需要的字段。`BoardDataProvider` 接收 `BoardModel`，`UserCardProvider` 接收 `UserCardInfo`，两者共用 `FooterProvider` 生成页脚。三个 Provider 的 `provide()` 都返回字典，可以单独测试，无需下载图片或绘制画布。

注册表将日榜和累计榜交给 `BoardLayout`，用户名片交给 `UserCardLayout`。API 通过 `render_view` 构造视图，在渲染锁外调用可选的 `preload()` 获取网络资源。创建视图、解码图片和绘制仍由锁保护。两种布局都沿用 Easy-Pixie 的 `Layout.render()`。

1. `DataProvider.provide()` 准备字段。父类为本次渲染单独复制顶层字典。
2. 布局可在 `prepare(data)` 中补充标志、头像等资源。该步骤只修改顶层绑定，嵌套模型与模板资源按只读使用。
3. 两个布局通过 `width_key = "width"` 声明画布宽度字段。父类读取该字段，调用 Easy-Pixie 的 `Views.render()`，统一完成测量、绘图和边框处理。

榜单入口始终可读取 `model`、`tables`、`columns` 和 `summary`，累计榜的 `summary` 为空。`string.flow` 为 `paired` 时额外提供 `groups`，为 `balanced` 时提供 `sections` 和 `board_padding`。修改 XML 资源后重新加载模板，画布宽度与子项采用同一份尺寸配置。

名片入口可读取 `info`、`card`、`metrics`、`columns` 和 `source`。可单独指定 `dimen.cardWidth`，用 `string.cardPalette="gradient"` 启用动态配色。榜单的分栏方式不会影响名片。新平台可用 `UserCardMetric("Solved", "42", role="accepted")` 标明指标含义，旧的标签与数值二元组仍可配合 `accepted_metrics` 使用。

`BoardDataProvider` 将日榜和累计榜转换成排名行。日榜 AC 统计去重题数，其他判题类型显示提交次数前十名及并列，页脚占比使用全部提交。四个主题共用折叠和分栏规则，每张表折叠后最多展示 100 行，超出时优先保留计入排名的用户，并标出省略数量。

统计以 UID 汇总。重复的累计记录保留过题数最高的一条，同分保留首次记录。展示名优先取最后一次提交使用的名称，日榜、累计榜、首过和卷王共用这一名称。排版后重名的用户附加 UID。Hydro 按名称查询时先精确匹配，若最佳匹配仍涉及多个 UID，会提示改用 UID 查询。

每次绑定都从当前模型生成排名表。列数据在首次访问时生成，晨报的分组与表格共用列数据。苔庭根据峰值标记在 XML 中选择颜色。页脚按首行基线对齐不同字号，来源文字使用版权信息以外的剩余宽度。XML 的 `Text` 在实际列宽内按摘要条目折行，并优先保留长用户名后的过题数。名片的 `card` 字段只在 XML 访问时才组织对应的指标和区块。图片尺寸、裁切和圆角由 `Image` 节点指定。

四个主题先通过 `fold_rows` 折叠连续并列或连续打星的行。超过 5 人时保留前后各两人。恰好位于 Top N 截止名次的并列组保留前四人。省略行显示隐藏人数，统计模型不变。

`rank_columns` 按每张表实际展示的行数决定栏数，少于 15 行用单栏，15 至 29 行用两栏，30 行起用三栏。`rank_depth` 统一计算每栏行数。Misc 的正文栏宽为 1024 px，每栏含 32 px 尾部间距，外侧各 128 px（含透明边距），单栏、双栏和三栏图片宽度分别为 1312、2368 和 3424 px。赛点晨报、夜航和苔庭按整张表的可见最大值计算条长，零值不绘制填充。夜航与苔庭的进度条列指定 `roundMode="floor"`，确保各栏同分同宽。三个主题在分栏时会加宽画布，各栏从上往下排列，最后一栏可留空位。赛点晨报还会将两张长度相近的短表并排展示。`--no-separate_cols` 或 `separate_columns=False` 同时关闭这两种并排方式。

Easy-Pixie 使用主题指定的字体族和 Pixie 路径绘图。长文本按像素宽度截断，成绩优先缩小字号。夜航使用共用纵轴的平滑双曲线及渐变填充，各小时之间采用单调三次插值，并限制通过数曲线不超过总提交数。其余三套主题沿用柱状图。Misc 与夜航共用标题图标，排名表头只展示标题，正文保留计数单位。图片不展示主题名称。

Misc 和夜航使用 Easy-Pixie 内置的 Na1coSans。赛点晨报使用思源宋体，苔庭使用资源圆体。详见[字体来源及许可](../peeper/fonts/README.md)。

在主题的 `Resources` 内用 `<Font weights="B H" src="../../fonts/SourceHanSerifCN/SourceHanSerifCN-Heavy.otf"/>` 指定字重与字体文件。路径相对于主题 XML，导入的组件继承所在主题的字体，未指定的字重使用内置字体。Easy-Pixie 按整行测量和绘制，处理限宽、换行、数字缩放和长用户名的首尾保留。四个主题共用同一套基线坐标。

[三柱标志](../peeper/views/components/logo.xml) 用百分比指定位置和高度，柱宽取自当前字号下“一”的横画粗细，字体不含该字时使用“I”的宽度。可在工作目录放置 `data/logo.png` 覆盖默认标志。名片优先使用站点图标。

四个主题均用 `Import` 引入 [footer.xml](../peeper/views/components/footer.xml)。页脚作为布局树的一部分参与测量。榜单有快照时间时显示数据截止时间，其他情况显示生成时间。`data/tips.json` 缺失或提示列表为空时跳过提示。名片不读取提示，缺少来源时使用平台名称。Misc 榜单将版本号单独排版，配色名排在来源下方。

在安装了支持 XML 的 Easy-Pixie 的环境中运行 `python -m test.preview misc press night garden` 可用固定种子的合成数据比较布局。

## 迁移原则

- 新平台实现 `BasicHandler`，在注册表中绑定平台名称。平台特有的登录、增量排名和回退规则留在对应平台包中。
- 主题按视图注册。主题已注册但缺少某个视图时回退至 Misc，未知主题报错。
- 模型不依赖 Pixie、HTTP 或具体平台。视图接收整理好的数据，不能读取榜单缓存或退出进程。
- 保留 `--full` 刷新昨日数据和 `--full YYYY-MM-DD` 仅读取历史数据的区别。

## 从 Python 调用

在仓库根目录运行 `uv sync --frozen`。以下示例使用本地配置的第一个平台，实际获取今日数据时可能登录 Hydro 并刷新统计。

```python
from datetime import date

from peeper import generate_now, get_daily, render_daily
from peeper.config import Configs

config = Configs("config.json").get_configs()[0]
generate_now(config, verdict="WA").write_file("wa.png")

# 已有缓存时，可重复渲染同一份数据
day = date.today()
daily = get_daily(config, day, cache_only=True)
render_daily(daily, config, target=day, mode="rank", limit=20).write_file("rank.png")
```

`generate_full(config)` 会按 Hydro 规则准备昨日和今日数据。传入 `target=date(...)` 则只读缓存。历史排名快照若位于该日结束前后四小时内，只需当日文件。其他情况下，Hydro 读取次日文件中的排名，保留原日提交并在图中注明排名来源。缺少必要文件时 Python API 抛出带有 `ErrorCode.CACHE_MISS` 的 `PeeperError`。

## 第一阶段记录

| 旧入口 | 当前实现 | 状态 |
| --- | --- | --- |
| main.py 直接创建 Hydro 和 Misc | peeper.api、peeper.registry | CLI 复用公开函数，生成失败返回非零退出码 |
| module/Hydro | peeper/handlers/hydro | 登录和请求头集中在 client，排名计算及回退由 Handler 负责 |
| module/structures.py | peeper/models | 继续读取平铺式旧排名和缺少注册时间的用户记录 |
| module/submission.py、board/misc.py 的统计函数 | peeper/statistics | 抽出提交统计、排名和展示数据整理 |
| module/board | peeper/views | 拆分榜单、组件和名片，保留共享布局 |
| module/utils.py | peeper/utils | 分离 HTTP、日期和 JSON 存取 |

第一阶段曾保留兼容层，第二阶段已移除。修复了 Hydro 缓存过题数按字符串排序的问题。命令行 `--version` 不再依赖配置或输出路径，`--performance_statistics` 将每张图片的生成及写入耗时追加到 performance.log。

### 验证与后续工作

- `uv run --frozen python -m unittest test.api_tests` 单独验证公开 API、模拟平台、主题回退、资源释放和 Hydro 缓存，不访问真实站点。
- 默认运行 `uv run --frozen python -m test.audit`，即使存在本地配置也只使用合成数据。见[离线审计与回归检查](offline-audit.md)。
- 另在临时目录用单日快照生成历史 PNG，检查版本输出、未知榜单 ID 和缺少历史文件时的退出码。
- 后续用真实 Hydro 环境复核登录、分页和用户名片。当前 Hydro 仍负责组装 UserCardInfo，Config 副本向旧爬取函数传递会话。待第二个数据源接入时再验证通用用户资料接口。
- 当前支持从源码目录调用，字体以外的项目资源仍从工作目录下的 data 读取。独立安装包的资源分发尚未验证。

## 第二阶段 · 异步入口、回调和错误码

已移除 `module/`，旧版导入路径不再有效。旧的 `MiscBoardGenerator(...).render()` 调用可迁移到 `generate_full`、`generate_now` 或 `generate_rank`。已有数据可直接调用 `render_daily`。

### 选择调用方式

| 调用环境 | 示例 | 完成通知 |
|---|---|---|
| CLI 或同步脚本 | `generate_now(config)` | 返回图片或抛出异常 |
| asyncio 应用 | `await aio.generate_now(config)` | 当前协程等待，事件循环可继续运行其他任务 |
| 需要立即返回的异步应用 | `asyncio.create_task(aio.generate_now(config))` | Task 的 `add_done_callback` 在事件循环线程执行 |
| 无事件循环的应用 | `submit(generate_now, config)` | concurrent.futures.Future 的 `add_done_callback`，线程归属不固定 |

`peeper.aio` 为六个同步入口提供同名协程。普通调用仍直接使用 `peeper`。两种后台入口共用 4 个工作线程。各 OJ 的数据获取可以并发，公开 API 在进程内串行构造视图和渲染。同步入口直接在调用线程执行，同样遵守文件锁和渲染锁。等待文件锁也占用线程，线程池满时新任务会排队。提交后不要修改任务使用的配置或数据。

```python
import asyncio
from peeper import aio, generate_now, submit, PeeperError

def on_done(future):
    if future.cancelled():
        return
    try:
        image = future.result()
    except PeeperError as exc:
        print(exc.to_dict())
    else:
        print(image.width, image.height)

# 在已有事件循环中创建任务，调用者保留 Task 引用
async def start(config):
    task = asyncio.create_task(aio.generate_now(config))
    task.add_done_callback(on_done)
    return task

# 同步脚本可直接提交，传入同步函数
job = submit(generate_now, config)
job.add_done_callback(on_done)
```

完成回调应短小。不要在工作线程的回调中等待同一队列里的新任务，否则线程池耗尽时可能死锁。GUI 更新请投递到 UI 线程。回调自己的异常由 Python 运行时处理，不会覆盖任务结果。调用 `cancel()` 或等待超时无法强制停止已运行的网络请求或绘图，后台仍可能更新缓存。若要限制排队量，调用方应限制同时提交的任务数。

### 业务异常

`PeeperError.code` 是字符串枚举。调用方按码分支，按需使用 `exc.to_dict()` 获取 code 和 message。原始异常保留在 `__cause__` 供本地排查。不要将完整异常链直接暴露给外部用户。已有的 PeeperError 直接透传。取消、Python 调用签名错误和调用方自己的文件写入异常保留原生语义。

| code | 含义 |
|---|---|
| invalid_argument | 参数或组合无效 |
| unknown_handler、unknown_theme、unknown_view | 找不到注册项 |
| unsupported | 平台缺少对应能力 |
| auth、timeout、network | 认证、请求超时或网络异常 |
| lock_timeout、lock_io | 等待锁超时或获取文件锁失败 |
| cache_miss、cache_io | 缺少日缓存或日缓存读写解析失败 |
| source | 平台处理时发生其他异常 |
| render | 视图构造或绘制失败 |
| internal | 榜单数据整理失败 |

```python
from peeper import ErrorCode, PeeperError, aio

async def read_cached(config, day):
    try:
        return await aio.get_daily(config, day, cache_only=True)
    except PeeperError as exc:
        if exc.code == ErrorCode.CACHE_MISS:
            return None
        raise
```

离线验证使用 `uv run --frozen python -m unittest test.api_tests test.async_tests`，覆盖后台出图、事件循环响应、两类回调、异常链、取消与资源释放。

## 第三阶段 · 同一 Hydro 实例的并发刷新

同一台机器上的 CLI、Bot 和 Python 调用共享 `data/` 时，使用 `filelock` 提供的操作系统文件锁。部署前运行 `uv sync --frozen`。所有写入方须使用新版本和同一个支持原生锁的本地目录。独立容器文件系统、不同机器和旧版客户端无法借此协调。

### 锁与数据边界

| 资源 | 标识与作用范围 | 保护的操作 |
|---|---|---|
| 榜单文件锁 | 各自 `board_dir` 内按配置 `id`，跨进程 | 同一榜单会连续更新昨日和今日文件，因此两日共用一把锁，避免旧计算覆盖新结果 |
| 实例文件锁 | Handler 名称和 `instance_id`，跨进程 | 复查刷新记录、接续远端任务、必要时刷新、抓取昨日快照并原子发布 |
| 渲染锁 | 进程内，公开 API 共用 | 视图初始化、图片解码和 Pixie 绘制。头像与站点图标在锁外流式下载，每进程最多并发 2 张，单张上限 8 MiB，超限时使用原有回退逻辑 |

每次实时生成先取榜单锁，需要准备昨日快照时再取实例锁，按相反顺序释放。直接刷新只取实例锁。持有实例锁时不再请求榜单锁。锁在异常路径上同样释放，进程退出后由操作系统回收。锁文件是否存在不能表示占用状态。

```mermaid
sequenceDiagram
    participant A as 榜单 A
    participant B as 榜单 B
    participant L as 共用实例锁
    participant S as 刷新状态
    participant H as Hydro
    A->>L: 获取锁
    B->>L: 等待
    A->>S: 检查已有任务和今日完成记录
    loop problemStat 和 rp 各自判断
        opt 今日未完成且没有在途任务
            A->>S: 保存 unknown
            A->>H: 提交脚本
            H-->>A: rid
            A->>S: 立即保存 running 和 rid
        end
        opt 有在途任务
            A->>H: 轮询原 rid
            A->>S: 确认成功后记录 completed
        end
    end
    A->>H: 抓取 A 的排名和昨日提交
    A->>A: 原子保存 A 快照
    A->>L: 释放
    L-->>B: 获得锁
    B->>S: 重读完成记录，跳过已完成脚本
    B->>H: 抓取 B 自己的排名和昨日提交
    B->>B: 原子保存 B 快照
    B->>L: 释放
```

上图以两个不同榜单共享一个实例为例。若请求指向同一榜单，第二个请求先等榜单锁，再复用已发布的昨日快照。`--now` 有昨日快照时直接计算增量。指定历史日期或 `cache_only=True` 不发起刷新，读者可读到替换前的完整版本。JSON 在同目录写临时文件并同步后用 `os.replace` 替换，原子性以单文件为单位。

### 请求与缓存隔离

通过 `Configs(path)` 加载配置时，默认配置保留原有 `data/` 布局。其他文件按解析符号链接后的完整路径、平台和补齐末尾斜杠的 URL 选择 `data/.boards/<摘要>/`。凭据不参与摘要，轮换密码不会丢失缓存。文件移动、域路径变化会使已有快照不可见。不会从共享目录自动导入历史数据，因为文件名无法证明来源。默认配置切换站点时仍应更换 ID。直接构造 `Config(work_dir, cfg)` 的 Python 调用方沿用原有目录，可传 `source=Path(path).resolve()` 指定独立来源。

日快照、次日回退、默认图片与榜单锁使用同一配置目录。Hydro 实例锁和刷新任务记录仍在共享数据目录，防止不同群的同站点任务重复提交。主题资源仍从原目录读取。

CLI 在生成前取得共享目录锁，竞争者立即退出且不修改持锁者状态。并发请求使用 `--request-dir` 独占创建新目录，独立保存图片、日志和执行状态。PNG 与状态文件先写入同目录临时文件再原子替换。批量生成仍会逐张发布。CLI 退出后共享目录的锁会释放，调用方需要跨进程保留结果时必须使用独立目录。无论哪种模式，消费结果前都要验证当前进程退出码。

### 站点识别与配置

以下字段可选，放在 Hydro 的单条配置里。

```json
{
  "instance_id": "school-oj",
  "lock_timeout": 660,
  "refresh_timeout": 300
}
```

- 默认使用规范化站点 URL，统一主机大小写、去掉默认端口、末尾斜线和 `/d/<域名>`。共用管理脚本的多个地址可指定相同的 `instance_id`。若不同域独立刷新，显式指定不同实例。各榜单的 `id` 仍需唯一。
- `lock_timeout` 是每次获取锁允许等待的秒数，零表示立即尝试。`refresh_timeout` 是每个脚本单次轮询的等待预算，零表示只检查一次。HTTP 请求另有连接和读取超时。等待超时不会取消服务器上的任务。
- 文件名取标识的 SHA-256 摘要。锁放在 `data/.locks/`，状态放在 `data/.refresh/<instance_key>.json`。可通过 `HydroHandler(config).instance_key` 定位。仅当实例标识等于规范化站点 URL 且没有实例状态文件时，才导入匹配站点的旧 `data/reload_cache.json` 时间戳，保留旧文件。独立实例无法从旧格式确认任务归属，会跳过旧文件，首次按需提交刷新。已有实例状态优先，升级时不会重写或清除。

### 恢复与错误处理

`PeeperError.code` 保持通用语义。有平台细节时，`to_dict()` 额外返回 `detail_code`。使用 `from peeper.handlers.hydro import HydroErrorCode` 判断枚举。

| 状态或故障 | 处理 |
|---|---|
| completed | 按脚本判断服务端 judgeAt 对应的本地自然日。无可靠完成时间时，只有当天发起的任务可当日复用 |
| running | 同站点接管时使用提交方 source_url 和 record_id，旧记录无源地址时沿用当前配置。不同站点需从原站点恢复。轮询超时返回 timeout / hydro.refresh_timeout，保留任务 |
| failed | 远端明确失败时返回 source / hydro.refresh_failed。下次允许重试，已完成的另一脚本继续复用 |
| unknown | 提交前先写入。若连接断开或进程在记录 rid 前退出，返回 source / hydro.refresh_unknown，停止自动重提 |
| sudo 验证失败 | 返回 auth / hydro.sudo_failed |
| 等锁超时 | 返回 lock_timeout，持锁者继续处理 |

遇到 unknown 时，先暂停该实例的调用并核对 Hydro 管理记录。若已找到任务，把对应脚本的记录改为 `{"status":"running","record_id":"实际任务ID"}` 后再次调用，程序会接续查询。只有确认未提交或已明确失败时才把对应条目标记为 failed。保留其他脚本的记录。切勿删除正在使用中的锁文件。跨进程互斥无法替代服务器端幂等保证。

### 离线验证

`uv run --frozen python -m unittest -v test.refresh_tests` 使用临时目录和模拟的 Hydro HTTP 响应。10 个线程覆盖同实例双域。跨进程用 spawn 启动独立解释器，先确认第二个进程立即取锁会超时，再验证等待后跳过已完成脚本。另一个测试让持锁者在保存 rid 后直接退出，验证接管进程不重复提交。不同实例使用屏障验证可以同时进入提交阶段。
