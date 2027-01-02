# Peeper 架构与迁移记录

目前支持 Hydro，内置 Misc、赛点晨报、朝夕和苔庭四套主题。公开入口由 `peeper` 导出。旧版配置和日缓存可以继续使用。

## 调用与数据流

```mermaid
flowchart TD
    CLI[peeper CLI] --> API[peeper.api]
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
    H <-->|读写快照| Cache[utils.cache]
    H --> Refresh[HydroRefresh]
    Refresh <--> State[按实例保存的刷新记录]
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

API 负责组合调用，CLI 负责参数、日志、退出码和文件输出。Handler 决定如何获取数据、是否刷新、如何选择历史排名。通用缓存函数只处理文件。调用方已有数据时可直接渲染，无需创建 Handler。名片中的头像和站点图标仍可能联网。

CLI 实现在 `src/peeper/cli/`，控制台命令 `peeper` 与 `python -m peeper` 共用返回退出码的 `peeper.cli.main()`。帮助、版本和参数错误不创建日志、锁或数据目录。字体和提示语通过包资源接口读取；用户 Logo 和提示语由配置显式指定，缺省时不使用 Logo 并选用内置提示语，指定路径无效时报参数错误。

## 目录与职责

```text
src/peeper/
├── __init__.py             公开函数
├── __main__.py             python -m peeper
├── aio.py                  异步调用与后台提交
├── errors.py               错误码和异常封装
├── api.py                  获取数据、渲染及组合调用
├── registry.py             平台与主题注册表
├── config.py               配置和显式素材路径
├── constants.py            版本常量
├── cli/
│   ├── parser.py           命令行参数定义
│   └── runner.py           日志、退出码和文件输出
├── assets/
│   ├── tips.json           内置提示语
│   └── fonts/              Na1co Sans 子模块、思源宋体、资源圆体和字体许可
├── handlers/
│   ├── base.py             BasicHandler
│   └── hydro/              handler、client、ranking、submission、user、refresh、errors、verdict
├── models/
│   ├── base/               用户、提交、排名、日快照、原始资料和评测状态
│   └── view/               榜单与名片展示属性、并列折叠和分栏
├── statistics/             纯函数，按 UID 和题目聚合、排名、统计
├── rendering/
│   ├── renderer.py         组织模板上下文，返回 RenderedImage
│   ├── assets.py           校验和缩放位图（含 PPM、QOI），将自包含的静态 SVG 栅格化
│   ├── palette.py          读取本地渐变色库、随机反转和筛选名片主题色
│   ├── worker.py           排队、超时与渲染线程生命周期
│   ├── typography.py       字宽、字号、省略与截断重名处理
│   └── engine.py           注册字体、测量页面、校验画布并输出 PNG
├── views/
│   ├── shared/             基础 HTML、公共样式、标志、用户名、统计明细与页脚
│   ├── misc/               渐变榜单与名片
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
- [新主题](themes.md)在 `src/peeper/views/<主题>/` 下提供 `board.html`、`user_card.html` 中的一个或两个入口，启动时自动发现。已注册主题缺失的视图回退至 Misc，未知主题报错。
- 每次出图用基础数据构造一个展示模型。简单字段通过 `property` 读取，重复使用的统计用 `cached_property` 在本次出图内复用。模型不做网络或文件操作。模板通过 `board` 或 `card` 读取展示数据，负责样式与版式。
- 保留 `--full` 刷新昨日数据和 `--full YYYY-MM-DD` 仅读取历史数据的区别。

## 从 Python 调用

先按[快速开始](../../README.md#快速开始)准备字体和 Python 依赖。以下示例使用本地配置的第一个平台，实际获取今日数据时可能登录 Hydro 并刷新统计。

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

`Configs(path)` 默认把当前工作目录作为数据目录；需要固定位置时可传 `work_dir=...`。配置项 `logo` 和 `tips` 可显式指定本地 Logo 和提示语文件，相对路径以工作目录为基准。省略时使用默认图形标志和内置提示语；指定路径不存在、无法读取或图片无效时抛出 `ErrorCode.INVALID_ARGUMENT`。

`generate_full(config)` 会按 Hydro 规则准备昨日和今日数据。传入 `target=date(...)` 则只读缓存。历史排名快照若位于该日结束前后四小时内，只需当日文件。其他情况下，Hydro 读取次日文件中的排名，保留原日提交并在图中注明排名来源。缺少必要文件时 Python API 抛出带有 `ErrorCode.CACHE_MISS` 的 `PeeperError`。

`render_user_card(profile, config)` 接收 `UserProfileData`，也兼容已经组装好字段的 `UserCardInfo`。所有图片入口返回 `RenderedImage`，其中 `data` 是可直接发送的 PNG 字节，另有 `width`、`height` 和 `write_file(path)`。写入文件时请使用 `.png` 扩展名（不区分大小写）。其他扩展名或缺少扩展名时，`write_file` 会在打开文件前抛出 `ErrorCode.INVALID_ARGUMENT`，CLI 会在取数前报参数错误。`--version` 的文本输出不限扩展名。

## 第一阶段记录

| 旧入口 | 当前实现 | 状态 |
| --- | --- | --- |
| 旧 main.py 直接创建 Hydro 和 Misc | src/peeper/cli、peeper.api、peeper.registry | 控制台命令与 python -m peeper 共用返回退出码的函数，生成失败返回非零退出码 |
| module/Hydro | src/peeper/handlers/hydro | 登录和请求头集中在 client，排名计算及回退由 Handler 负责 |
| module/structures.py | src/peeper/models | 继续读取平铺式旧排名和缺少注册时间的用户记录 |
| module/submission.py、board/misc.py 的统计函数 | src/peeper/statistics | 抽出提交统计、排名和展示数据整理 |
| module/board | src/peeper/views | 拆分榜单、组件和名片，保留共享布局 |
| module/utils.py | src/peeper/utils | 分离 HTTP、日期和 JSON 存取 |

第一阶段曾保留兼容层，第二阶段已移除。修复了 Hydro 缓存过题数按字符串排序的问题。命令行 `--version` 不再依赖配置或输出路径，`--performance_statistics` 将每张图片的生成及写入耗时追加到 performance.log。

### 验证与后续工作

- `uv run --frozen python -m unittest tests.api_tests` 单独验证公开 API、模拟平台、主题回退、资源释放和 Hydro 缓存，不访问真实站点。
- 默认运行 `uv run --frozen python -m tests.audit`，即使存在本地配置也只使用合成数据。见[离线审计与回归检查](../testing/offline-audit.md)。
- 另在临时目录用单日快照生成历史 PNG，检查版本输出、未知榜单 ID 和缺少历史文件时的退出码。
- 后续用真实 Hydro 环境复核登录、分页和用户名片。Hydro 返回结构化的 `UserProfileData`，今日统计和最近提交分别使用当日记录和跨日记录。
- 包采用 `src` 布局，可构建并安装 wheel；四套主题、字体、提示语和许可随包分发。用户 Logo 和提示语通过配置显式传入。旧版文件存储和默认输出位置仍按本阶段工作，后续阶段再切换到存储接口与显式输出。

## 第二阶段 · 异步入口、回调和错误码

已移除 `module/`，旧版导入路径不再有效。旧的 `MiscBoardGenerator(...).render()` 调用可迁移到 `generate_full`、`generate_now` 或 `generate_rank`。已有数据可直接调用 `render_daily`。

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

## 第三阶段 · 同一 Hydro 实例的并发刷新

同一台机器上的 CLI、Bot 和 Python 调用共享 `data/` 时，使用 `filelock` 提供的操作系统文件锁。部署前运行 `uv sync --frozen`。所有写入方须使用新版本和同一个支持原生锁的本地目录。独立容器文件系统、不同机器和旧版客户端无法借此协调。

### 锁与数据边界

| 资源 | 标识与作用范围 | 保护的操作 |
|---|---|---|
| 榜单文件锁 | 各自 `board_dir` 内按配置 `id`，跨进程 | 同一榜单会连续更新昨日和今日文件，因此两日共用一把锁，避免旧计算覆盖新结果 |
| 实例文件锁 | Handler 名称和 `instance_id`，跨进程 | 复查刷新记录、接续远端任务、必要时刷新、抓取昨日快照并原子发布 |
| 渲染队列 | 进程内，公开 API 共用 | 串行测量、排版和编码，名片图片下载在入队前完成 |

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

`uv run --frozen python -m unittest -v tests.refresh_tests` 使用临时目录和模拟的 Hydro HTTP 响应。10 个线程覆盖同实例双域。跨进程用 spawn 启动独立解释器，先确认第二个进程立即取锁会超时，再验证等待后跳过已完成脚本。另一个测试让持锁者在保存 rid 后直接退出，验证接管进程不重复提交。不同实例使用屏障验证可以同时进入提交阶段。
