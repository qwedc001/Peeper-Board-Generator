# 离线审计与回归检查

按调用入口和失败后果查看[用户路径审计](user-paths.md)。

## 运行方式

在仓库根目录运行 `uv run --frozen python -m tests.audit`。先按[快速开始](../../README.md#快速开始)准备字体子模块和锁定的 Python 依赖。审计入口在 Python 进程内拦截常用 DNS 查询和 IP 连接，并在套件为空、失败或出现跳过时返回非零退出码。它不提供操作系统级网络隔离。单独定位问题可运行以下命令。

```sh
uv run --frozen python -m unittest -v tests.boundary_tests tests.refresh_tests
uv run --frozen python -m unittest -v tests.api_tests tests.async_tests tests.image_tests
uv run --frozen python -m unittest -v tests.worker_tests tests.typography_tests tests.template_tests
uv run --frozen python -m unittest -v tests.palette_tests tests.asset_tests tests.model_tests
uv run --frozen python -m unittest -v tests.studio_tests tests.discovery_tests
```

默认运行通用用例（`generic`）和本机对应的一组平台用例，要求零跳过。

- 通用行为放在 `tests/` 下的 `*_tests.py` 中，所有系统运行同一份。
- 只有依赖操作系统的行为才分到 `posix_tests.py` 和 `windows_tests.py`。两边用相同的测试类名和方法名配对，分别验证文件权限、打开文件时的替换、链接目录或文件、子进程渲染与事件循环使用的套接字对。
- Windows 的 `socket.socketpair()` 需要通过本机 TCP 建立连接。审计只在创建套接字对期间允许该调用连接回环地址，普通本机连接仍会被拦截。

### 人工预览

在 IDE 中单独运行 [VisualPreviewTests.test_render_theme_previews](../../tests/visual_preview.py)，或执行 `uv run --frozen python -m tests.visual_preview`。四个主题各生成昨日全榜、累计排名、打星与并列、用户名片共 16 张 PNG，写入 `preview/offline/`。默认测试不生成这些文件。

真实站点测试仅通过 `tests.live_hydro` 显式运行，可能触发线上脚本，不能加入默认发现范围。GitHub Actions 在 PR 和 master 推送时使用 Linux、Python 3.11 / UTC 与 Python 3.13 / Asia/Shanghai 两组环境。

## 安装包验证

CI 比较直接构建和通过 sdist 重建的 wheel。随后在解压的临时副本里移除一个字重，确认构建明确报错。仓库外安装完整 wheel 后，将包目录和空工作目录设为只读，用独立解释器运行 `tests/check_wheel.py`，核对版本、命令行入口、字体与许可，并渲染四套榜单和名片。只读检查需要普通用户权限。

## 编辑器回归测试

默认离线套件用今日榜和用户名片检查四套主题能否出图。`tests.studio_tests` 还验证元素映射、缩放、草稿隔离、保存冲突和本地请求。

修改编辑器前端时，可以在 Chromium 和 WebKit 分别运行下面的测试。首次安装 Playwright 和浏览器需要联网，使用编辑器本身无需安装它们。测试在临时目录操作主题副本，根据实际预览定位元素，检查样式修改和导出的 PNG。还会模拟保存后立即由 IDE 还原、延迟保存响应和读取头像期间改名，核对草稿、冲突、热更新和 JSON 导入导出。

```sh
uv run --frozen --with playwright python -m playwright install chromium webkit
uv run --frozen --with playwright python -m tests.studio_browser
uv run --frozen --with playwright python -m tests.studio_browser --browser webkit
```

## 变更前先写出预期

| 变更位置 | 需要验证的不变量 | 反例和断言 |
| --- | --- | --- |
| 公共 API | 无效输入、仅渲染、仅缓存不能触发登录或远端刷新 | 传入空快照引用、布尔排名上限、错误日期或非法脚本，检查错误码以及取数、登录次数 |
| Hydro 状态 | 同一实例可以共享刷新结果，查任务必须使用提交域 | A 提交后超时或进程退出，B 恢复。逐条断言查询 URL、任务 ID、提交次数和鉴权失败后的磁盘状态 |
| 时间 | 任务的完成日、客户端看到结果的日期和快照日期可能不同 | 昨日提交，分别在午夜前后完成，今日接管。逐个脚本判断是否需要重提，检查最后一秒的毫秒级记录 |
| 传输与状态格式 | 不明确的结果不能被当作成功，也不能触发盲目重提 | 布尔状态、非法任务 ID、损坏 JSON、网络异常、部分成功。检查持久状态和下一次调用 |
| 缓存 | 一次读取的内容和时间必须属于同一版文件 | 修改文件时间，检查排名观测和业务日仍取自快照字段。注入 fsync 和 replace 失败，验证旧文件内容、权限及临时文件清理 |
| Hydro 增量 | 提交不全时不估算累计过题数 | 同题重交把首次 AC 挤出分页范围，模拟在线取榜和只读结果都保持原始题数。补齐后只增加新题 |
| v1 迁移 | 错误时区导致提交越过日界时不替换原文件，单项失败不影响其他榜单 | 核对夏令时日界、不可读目录和过深的 JSON，检查退出码、备份和其他日期的迁移结果 |
| 存储和素材 | 非法过题数不能进入快照，非法提示语不能触发平台请求 | 两种存储均拒绝负数过题数。提示语用例提供有效榜单名，并核对报错来源 |
| 统计与绘图 | 最早 AC 由时间决定，筛选榜单不能改变全量统计 | 对不同时间的记录做全排列，核对输入未变、重复 AC 去重、无匹配类型和空数据。校验展示模型后再回读 PNG |
| Misc 版式 | 单栏到三栏、名片、长题名和截断后重名 | 在人工预览中核对 UID、分值与页脚的排版 |
| Misc 配色 | 396 组原始编号、三色渐变、反转、名片选色和提示 | 检查色库、正反顺序、主题提示和显式配色优先级 |
| 晨报、朝夕与苔庭 | 报头和并排短表、分时配色与曲线、幼苗刻度、名片与时间线 | 验证榜单和名片能出图。人工检查长姓名换行、UID 和题数 |
| 跨主题出图 | 不同字体、字偶距和请求数据相互隔离 | 固定时间与配色，比较逐次重建渲染器和并发切换主题的 PNG，检查出图后快照与名片能否释放 |
| 渲染队列 | 同一进程共享实例，超时和异常后仍能运行 | 控制队列满载、运行中超时和关闭顺序，检查任务隔离、资源释放与画布上限 |
| 用例隔离 | 单独运行和整套运行应得到相同结果 | 每例独立目录，构造登录响应与榜单数据。不读取开发者配置，不依赖上一例产生的文件 |

并发测试用事件、屏障、进程退出和受控文件替换建立确定的交错顺序。模拟耗时只用于增加调度变化。断言针对外部行为和磁盘结果，不以运行时长判断互斥是否正确。涉及协议变化时，至少覆盖正常路径、中断点和下一次接管，再把测试放回改动前的代码检查能否发现错误。

## 本轮审计记录

以 `2b86bee` 为基线。原有 70 项通过，但脚本提交次数正确时仍可能请求了错误的域，PNG 能解码也无法证明显示的统计正确。新增 22 个测试方法，并加强进程崩溃接管用例。把更新后的边界和刷新测试放回基线后，34 个方法中 20 个出现失败或错误，含旧版没有新配置选择函数的情况。多个断言覆盖相同问题，不能将方法数当作独立缺陷数。

- 刷新完成日优先取带时区的服务端 `judgeAt`。缺失或不可用时，以本地发起时间保守判断当天是否可复用。跨日且无法确认完成日的任务，在确认成功后可能额外刷新一次。旧记录没有源域时只能沿用当前配置，必要时须由原域接管。
- 同站点跨域恢复需要接管账号能读取原域记录。不同来源即使共享自定义实例标识，也不向另一站点转发 Cookie。原域不可访问时保留 running 状态。
- POSIX 原子替换保留已有普通文件的 rwx 权限位，新文件保持私有。没有复制所有者、组、扩展 ACL。单文件读取一致性不等于多文件事务。
- 真实站点的跨域权限、实际脚本完成时间字段、网络文件系统、跨主机互斥和图片视觉质量仍需各自的集成验收。

## 真实 Hydro 验收

默认离线测试在 HTTP 传输层返回预构造的登录、排名、提交和用户数据。模拟刷新使用固定种子的 2–15 毫秒延迟，仍执行实际解析、加锁、缓存写入、HTML 模板填充和 Takumi 出图，并回读 PNG。

只在专用测试站点显式执行以下命令。**它会向远端提交 problemStat 和 rp 刷新任务。**

```bash
PEEPER_LIVE_CONFIG=/path/to/config.json uv run --frozen python -m unittest tests.live_hydro
```

验收使用配置文件中的第一个 Hydro 榜单，在独立临时目录运行。全榜、今日榜和名片复用同一个登录会话和内存存储，当天只提交一组刷新任务。若设置了环境变量 `PEEPER_LIVE_UID`，还会验证该用户的 QQ 号解析和名片生成。
