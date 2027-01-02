# Peeper 架构与迁移记录

目前支持 Hydro，内置 Misc、赛点晨报、朝夕和苔庭四套主题。公开入口由 `peeper` 导出。

## 调用与数据流

```mermaid
flowchart TD
    CLI[peeper CLI] --> API[peeper.api]
    Client[Peeper] --> API
    Bot[异步 Bot] --> Async[peeper.aio]
    Script[脚本或 GUI] --> Future[peeper.submit]
    Async --> Worker[后台线程池 · 4]
    Future --> Worker
    Worker --> API
    API -.业务异常.-> Error[PeeperError]
    API --> Registry[registry.py]
    Registry -.选择平台.-> H[HydroHandler]
    Registry -.选择主题.-> V[榜单或名片模板]
    API -->|get_daily| H
    H <-->|读写快照| Cache[BaseStorage]
    H --> Refresh[HydroRefresh]
    Refresh <-->|按实例读写状态| Cache
    Refresh --> OJ[Hydro]
    H <--> OJ
    H --> D[DailyJson]
    H --> U[UserProfileData]
    D --> M[BoardViewDataModel]
    U --> C[UserCardViewDataModel]
    API -->|render_daily| M
    API -->|render_user_card| C
    M & C -.按需统计.-> Stats[statistics]
    M & C --> V
    V --> Assets[准备图片与模板参数]
    Assets --> Queue[有界渲染队列]
    Queue --> HTML[Jinja2 · HTML/CSS]
    HTML <-->|测量文字| Engine[Takumi · 单渲染线程]
    HTML -->|完整页面| Engine
    Engine --> Image[RenderedImage · PNG]
```

API 负责组合调用，CLI 负责参数、日志、退出码和文件输出。Handler 决定如何获取数据、是否刷新、如何选择历史排名。存储层负责快照、刷新状态和锁。调用方已有数据时可直接渲染，无需创建 Handler。名片中的头像和站点图标仍可能联网。

CLI 实现在 `src/peeper/cli/`，控制台命令 `peeper` 与 `python -m peeper` 共用返回退出码的 `peeper.cli.main()`。帮助、版本和参数错误不创建日志、锁或数据目录。字体和提示语通过包资源接口读取；用户 Logo 和提示语由配置显式指定，缺省时使用主题默认标志和内置提示语，指定路径无效时报参数错误。

## 目录与职责

```text
src/peeper/
├── __init__.py             公开函数
├── __main__.py             python -m peeper
├── aio.py                  异步调用与后台提交
├── errors.py               错误码和异常封装
├── api.py                  获取数据、渲染及组合调用
├── registry.py             平台与主题注册表
├── config.py               加载扁平配置、绑定存储和素材路径
├── constants.py            版本常量
├── client.py               Peeper 客户端
├── migration/              upgrade.py 升级 v1 榜单，legacy.py 导入旧 data/
├── storage/                BaseStorage、MemoryStorage、FileStorage
├── cli/
│   ├── migrate.py          peeper-migrate 参数、终端输出和退出码
│   ├── parser.py           命令行参数定义
│   └── runner.py           日志、退出码和文件输出
├── assets/
│   ├── tips.json           内置提示语
│   └── fonts/              Na1co Sans 子模块、思源宋体、资源圆体和字体许可
├── handlers/
│   ├── base.py             BasicHandler
│   └── hydro/              config、handler、client、ranking、submission、user、refresh、errors、verdict
├── models/
│   ├── base/               通用配置、用户、提交、排名、日快照、原始资料和评测状态
│   └── view/               榜单与名片展示属性、并列折叠和分栏
├── statistics/             纯函数，按 UID 和题目聚合、排名、统计
├── rendering/
│   ├── renderer.py         组织模板上下文，返回 RenderedImage
│   ├── assets.py           校验和缩放位图（含 PPM、QOI），将自包含的静态 SVG 栅格化
│   ├── worker.py           排队、超时与渲染线程生命周期
│   ├── typography.py       字宽、字号、省略与截断重名处理
│   └── engine.py           注册字体、测量页面、校验画布并输出 PNG
├── themes/
│   ├── shared/             基础 HTML、公共样式、标志、用户名、统计明细与页脚
│   ├── misc/               渐变榜单、名片、配色逻辑和渐变色库
│   ├── press/              赛点晨报、报头、分栏与人物专刊
│   ├── horizon/            朝夕、分时配色与提交曲线
│   └── garden/             苔庭、植物插图与提交时段
└── utils/                  HTTP、日期、缓存、文件锁和原子写入
tests/                      离线测试和 Hydro 集成测试
examples/config.json        配置示例
studio/                     仅源码仓库提供的主题编辑器
```

## 迁移原则

- 新平台实现 `BasicHandler`，在注册表中绑定平台名称。平台特有的登录、增量排名和回退规则留在对应平台包中。
- [新主题](themes.md)在 `src/peeper/themes/<主题>/` 下提供 `board.html`、`user_card.html` 中的一个或两个入口，启动时自动发现。已注册主题缺失的视图回退至 Misc，未知主题报错。
- 每次出图用基础数据构造一个展示模型。简单字段通过 `property` 读取，重复使用的统计用 `cached_property` 在本次出图内复用。模型不做网络或文件操作。模板通过 `board` 或 `card` 读取展示数据，负责样式与版式。
- 保留 `--full` 刷新昨日数据和 `--full YYYY-MM-DD` 仅读取历史数据的区别。

## 配置模型

基础数据和展示模型统一使用 Pydantic v2。常用模型可直接从 `peeper` 导入。构造模型时使用关键字参数，模型复制使用 `model_copy()`，序列化使用 `model_dump()` 或 `model_dump_json()`。持久化快照请交给 Storage，继续沿用榜单 v2 的封装和日界规则。

配置只在构造时解析一次。`Config` 把渲染参数放在 `config.render`，平台参数放在 `config.options`，不保留输入字典。也可以直接组合两个模型。

```python
from peeper import Config, Peeper, RenderConfig
from peeper.handlers.hydro import HydroConfig

site = HydroConfig(handler="Hydro", id="demo", url="https://hydro.example.org/")
style = RenderConfig(board_name="Demo", remote_images=False)
client = Peeper(Config(site, render=style))
```

纯渲染直接用 `Peeper(style)`，无需注册平台或创建存储。画榜单需要 `board_name`，画名片可以直接使用资料中的站名。带平台的客户端在构造时绑定存储，首次并发取榜也共享同一份缓存和刷新锁。读取历史快照无需登录。Hydro 在登录前检查注册日期能否转换为本地时间戳，自己创建的会话随 Handler 关闭。

新增平台时，在平台目录定义继承 `HandlerConfig` 的模型，用 `Literal` 固定平台名。将模型赋给 Handler 的 `config_model` 并注册到 `HANDLERS`。扁平输入按 `RenderConfig` 的字段名拆分，其余字段全部交给平台模型。平台的字段名应避开渲染字段。Handler 从 `self.options` 读取已校验的字段。

## 从 Python 调用

已有数据时可以直接出图。下面的调用不需要登录、存储目录或网络。完整例子见 [render.py](../../examples/render.py)。

```python
from datetime import date
from peeper import DailyJson, Peeper

client = Peeper({"board_name": "Demo", "remote_images": False})
image = client.render_daily(DailyJson(submissions=[], rankings=[]), target=date.today())
png = image.data
```

需要在线取榜时，可以让同一个客户端服务多次请求。要在重启后保留历史，显式指定目录。

```python
from peeper import Configs, FileStorage, Peeper

config = Configs("config.json").get_configs()[0]
client = Peeper(config, storage=FileStorage("./history"))
image = client.generate_now()
```

- 每个 `Peeper` 默认独享一份 `MemoryStorage`。客户端的存储通过构造参数指定。每次请求单独创建和关闭 Handler。
- 函数式调用如 `get_daily(config, day, storage=store)` 优先使用传入的存储。裸 `Config` 默认只在单次调用内保留数据。`Config(..., storage=store)` 可显式共享。`Configs(path)` 加载的同批配置共享一份存储。
- `Config(..., asset_root=...)` 可指定相对素材路径的起点，默认使用构造配置时的工作目录。包内 `assets/` 只放字体、许可和提示语。主题在 `themes/` 下绑定展示模型，Studio 直接使用源码里的主题，不进入 wheel。
- 从旧源码切换时使用 `peeper` 或 `python -m peeper`。旧缓存不做自动迁移，按[迁移指南](../migration-2.1.md)导入。

## 异步入口、回调和错误码

### 选择调用方式

| 调用环境 | 示例 | 完成通知 |
|---|---|---|
| CLI 或同步脚本 | `generate_now(config)` | 返回图片或抛出异常 |
| asyncio 应用 | `await aio.generate_now(config)` | 当前协程等待，事件循环可继续运行其他任务 |
| 需要立即返回的异步应用 | `asyncio.create_task(aio.generate_now(config))` | Task 的 `add_done_callback` 在事件循环线程执行 |
| 无事件循环的应用 | `submit(generate_now, config)` | concurrent.futures.Future 的 `add_done_callback`，线程归属不固定 |

`peeper.aio` 为七个同步入口提供同名协程，与 `submit` 共用 4 个 API 工作线程。获取数据和下载头像可以并发。等待文件锁或渲染结果时也会占用 API 线程。提交后请勿修改任务使用的配置或数据。

同步、异步与后台入口共享进程内的渲染队列。首个请求在专用线程上创建一个 Takumi 实例，资源缓存上限为 16 MiB。渲染器只注册当前字体族。Misc 和朝夕之间切换可以直接复用字体，切换到其他字体族时先清除原字体再加载新字重。模板填充、字宽测量、页面排版和编码依次执行，每张图独立维护文字测量结果和重名状态。

画布上限为 6400 万像素。榜单超限时，渲染器会保留完整排版，按比例降低输出分辨率并重新测量。仍超限的榜单和超限名片会在分配位图前被拒绝。

- 最多同时渲染 1 张图，另有 4 个任务可以排队。进入渲染入口后，等候队列空位、排队与等待出图共用 15 秒预算。超时返回 `ErrorCode.TIMEOUT`，尚未开始的任务会被移除，已开始的原生调用在原线程完成。
- 上述预算不包含 API 线程池排队、取数、图片下载和文件锁等待。上游请限制同时提交的任务量。每个进程会创建自己的渲染器，低内存部署优先复用单个常驻进程。
- 多进程服务建议用 `spawn` 或先创建进程再出图。若父进程已出图后再通过 Python 的 `fork()` 派生进程，子进程会重建 API 线程池、下载并发控制、模板缓存和渲染队列。为避开父进程的原生 PNG 编码线程池，子进程使用 Takumi 绘制 RGBA 像素，再由 Pillow 编码为 PNG。压缩后的文件大小可能不同。请避免在其他线程工作时调用 `fork()`。
- 进程退出时自动清理。原先手动关闭浏览器的调用方改用 `peeper.rendering.close_renderer()`。它会等待已入队任务完成，最多等待 15 秒。关闭后下个请求会重新加载字体。

在使用 glibc 的 Linux 服务器上，若多次渲染长榜后常驻内存偏高，可在启动机器人前设置 `MALLOC_MMAP_THRESHOLD_=262144` 做对照。该设置会影响整个进程的内存分配，可能增加耗时。请用相同的请求批次比较进程峰值 RSS、容器的 `memory.peak` 和耗时。容器计数还包括文件缓存，不能仅凭 RSS 设定内存上限。Peeper 不修改宿主进程的环境变量。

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
| auth、timeout、network | 认证、网络请求或渲染等待超时、网络异常 |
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

离线验证使用 `uv run --frozen python -m unittest tests.api_tests tests.async_tests`，覆盖后台出图、事件循环响应、两类回调、异常链、取消与资源释放。

## 同一 Hydro 实例的并发刷新

### 锁与数据边界

首次获取累计排名时，先恢复未完成任务，再按顺序执行当日尚未完成的 `problemStat` 和 `rp`。读回原始排名后才发布基线。非 AC 今日榜只读取当日提交。`cache_only=True` 和指定日期的 `generate_full` 只读快照，不登录或提交脚本。

同一榜单更新昨日和今日快照期间持有榜单锁。需要刷新时再获取实例锁，直到新排名已写入至少一个快照。不同域可共享脚本状态，各自读取排名。内存锁只协调同一存储对象的调用。多进程请使用同一台机器上的同一个文件存储目录。

### 排名时间和业务日

正常完成 `problemStat` 后，默认脚本启动前已判为 AC 的有效记录已纳入重算。启动后到排名最后一页读完期间，判题、统计写回和分页读取可能交错。Hydro 未提供准确统计截止点时，这段时间的 AC 只计入提交榜，不再加到累计过题数。脚本启动前提交、采集后才判为 AC 的记录按判题时间归类。

`DailySnapshot` 保存一个业务日的提交和原始排名。`captured_at` 记录读完排名的时刻。今日提交查全后，累计榜只对判题时间严格晚于该时刻的 AC 估算增量，按用户和题目去重，排除当天此前已通过的组合。只有过题数增加时，返回的 `DailyJson` 才标记 `estimated`。估算结果和展示标记都不写入快照。

`SubmissionCoverage` 描述提交抓取进度。按判题时间筛选，跨页按记录 ID 去重。

- `CURRENT` 表示当日查询正常结束。跨日后直接读取这份快照会提示提交可能不完整。
- `COMPLETE` 表示次日已补齐昨日提交。
- `PARTIAL` 表示分页提前终止，始终提示不完整。在线查询和只读查询都保留已抓到的提交，累计榜仅对原始排名排序和打星，返回 `incomplete=True`、`estimated=False`。同一批次重复取今日榜会跳过已尝试的昨日补抓，在线取昨日榜可重试。

次日首次在线取榜时，用首次成功保存的次日原始排名归档昨日，替换昨日白天的观测。先写昨日，再写今日。今日抓取失败时，重试可以复用昨日文件里的同批次排名。换批次、重读排名或重试昨日提交都保留首次归档的排名和采集时刻。次日观测可能包含零点之后的 AC，无法还原精确的午夜排名。

只读查询只打开目标日的文件。同日观测显示 `snapshot_at`，次日观测显示 `fallback_at`。历史排名不叠加增量。业务日按本地时间划分，分别记录当日和次日零点，以适应夏令时。文件缺失或日界不匹配时只读返回 `cache_miss`。定时任务和机器人应使用同一业务时区。

`get_daily` 对今日和历史都按累计 AC 数降序返回，`RankingData.rank` 是从 1 开始的顺序编号。每次取榜时按当前排除规则重新判断星标，展示模型据此计算并列名次。平台排名页未返回的用户无法凭空补齐。默认复用同一批次的观测，显式重读见[使用指南](../README.md#保存和复用榜单)。

### 请求与缓存隔离

`FileStorage(root)` 仅在需要写入或加锁时建目录。榜单键包含平台、规范化 URL（保留域）、榜单 id 和可选 `namespace`。配置文件名、主题和图片路径不参与身份计算。需要隔离同站点同名榜单时使用不同的 `namespace`。

- `boards/<摘要>/<日期>.json` 使用 v2，保存提交、提交覆盖状态、原始排名、业务日起止、采集时间和刷新批次。
- `instances/<摘要>.json` 继续使用 v1，保存实例的脚本记录。两类文件都包含版本号和 `value`，写入时原子替换。
- `.locks/` 存放文件锁。CLI 图片独立输出，成功时覆盖同名文件。机器人需要隔离并发请求时可指定独占的 `--request-dir`。

### 榜单文件版本

榜单 JSON 的 `version` 独立于 Python 包版本和管理脚本记录版本。历代 JSON Schema 随 wheel 发布在 `peeper/storage/schemas/`，新增格式时保留旧文件。

| 版本 | 格式和迁移规则 |
| --- | --- |
| [v1](../../src/peeper/storage/schemas/board-v1.schema.json) | `value.data` 内含提交、排名和展示标记。早期文件缺少两个日界，迁移时需指定原业务时区。 |
| [v2](../../src/peeper/storage/schemas/board-v2.schema.json) | 自 2.1.0 起使用。提交和排名直接放在 `value` 下，保留业务日、日界、采集时刻和刷新批次。 |

从 2.0.0 的 `data/` 导入时，文件名提供业务日，原排名可能包含增量。v2 用 `captured_at: null` 表示采集时间未知，此时只允许 `coverage: partial` 且 `refresh_batch: null`。只读查询保留过题数，不用文件修改时间推算采集时间。在线刷新不会把它当作原始排名。

`peeper.cli.migrate` 负责解析参数、输出提示和返回退出码。`migration.upgrade.upgrade_boards` 和 `migration.legacy.import_data` 逐项返回迁移结果，遍历时才执行文件操作。警告写到标准错误，只有发生错误才返回 1。命令行参数错误返回 2。

[迁移命令](../README.md#升级-v1-榜单) 逐份处理文件，不查相邻日期。替换 v1 文件前，逐条检查提交时间是否落在 `[day_start, day_end)`，次日零点的提交归入次日。v1 的 `incomplete` 为真或 `submissions_through` 为空时记为 `partial`，否则覆盖到次日零点时记为 `complete`，其余记为 `current`。迁移不会补算排名。旧的采集起点、统计截止时间和展示标记只留在备份里。

### 站点识别与配置

以下字段可选，放在 Hydro 的单条配置里。

```json
{
  "instance_id": "school-oj",
  "lock_timeout": 660,
  "refresh_timeout": 300
}
```

- 默认使用规范化站点 URL，统一主机大小写、去掉默认端口、末尾斜线和 `/d/<域名>`。共用管理脚本的多个地址可指定相同的 `instance_id`，该值必须是非空字符串。若不同域独立刷新，显式指定不同实例。各榜单的 `id` 仍需唯一。
- `lock_timeout` 是每次获取锁允许等待的秒数，零表示立即尝试。`refresh_timeout` 是每个脚本单次轮询的等待预算，零表示只检查一次。HTTP 请求另有连接和读取超时。等待超时不会取消服务器上的任务。

### 恢复与错误处理

`PeeperError.code` 保持通用语义。有平台细节时，`to_dict()` 额外返回 `detail_code`。使用 `from peeper.handlers.hydro import HydroErrorCode` 判断枚举。

| 状态或故障 | 处理 |
|---|---|
| completed | 按脚本判断服务端 judgeAt 对应的本地自然日。无可靠完成时间时，只有当天发起的任务可当日复用 |
| running | 同站点接管时使用提交方 source_url 和 record_id，缺少源地址时停止查询。不同站点需从原站点恢复。轮询超时返回 timeout / hydro.refresh_timeout，保留任务 |
| undated | 已确认成功，缺少可靠完成日。当日返回 source / hydro.refresh_unknown，不重复提交。观测成功的次日可正常发起新一轮 |
| failed | 远端明确失败时返回 source / hydro.refresh_failed。下次允许重试，已完成的另一脚本继续复用 |
| unknown | 提交前先写入。若连接断开或进程在记录 rid 前退出，返回 source / hydro.refresh_unknown，停止自动重提 |
| sudo 验证 | 平台要求验证时脚本尚未启动。验证通过后，在重新提交前保存新的 `started_at`。跨午夜时按这次提交判断完成日。验证失败返回 auth / hydro.sudo_failed |
| 等锁超时 | 返回 lock_timeout，持锁者继续处理 |

遇到 unknown 时，先暂停该实例的调用并核对 Hydro 管理记录。若已找到任务，在原记录上把 `status` 改为 `running` 并填入 `record_id`，保留 `source_url` 和 `started_at`，再从原站调用。旧记录缺少 `source_url` 时，核实提交站点及域后补全原地址。只有确认未提交或已明确失败时才把对应条目标记为 failed。保留其他脚本的记录。切勿删除正在使用中的锁文件。跨进程互斥无法替代服务器端幂等保证。

遇到 `undated` 时，`observed_at` 仅记录首次确认成功的时间。若当天必须恢复，先暂停共享实例的调用，在原站核实任务号与实际完成时间。将对应脚本的 `status` 改为 `completed`，把真实完成时间以 Unix 秒数填入 `completed_at`，保留其他信息后重新取榜。无法核实就等到下一业务日，切勿把查询时间当作脚本完成时间。

### 离线验证

`uv run --frozen python -m unittest -v tests.refresh_tests` 使用临时目录和模拟的 Hydro HTTP 响应。10 个线程覆盖同实例双域。跨进程用 spawn 启动独立解释器，先确认第二个进程立即取锁会超时，再验证等待后跳过已完成脚本。另一个测试让持锁者在保存 rid 后直接退出，验证接管进程不重复提交。不同实例使用屏障验证可以同时进入提交阶段。
