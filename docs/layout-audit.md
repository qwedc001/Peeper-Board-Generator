# 布局系统审计与验收

本轮用两个独立应用验证 [Easy-Pixie 0aa6268](https://github.com/qwedc001/Easy-Pixie/commit/0aa62684651bbdcf4a5c30a80e60cbef4af93ddb)。Peeper 检验四个主题的完整渲染行为，OBot-ACM 检验现有绘制代码能否逐步接入 XML。两边均使用固定离线输入，不需要机器人凭据。

## 分工

- 应用层负责平台请求、业务模型、排名及展示规则。Provider 每次从模型取数，Layout 选择入口并补充图片资源。
- XML 定义组件、排列、字体、边距和图片样式。Easy-Pixie 根据实际约束完成折行、测量、定位和绘制。
- 已有程序可以直接将原有分块封装成 View，由 XML 编排。需要在现有画布上绘制时使用 `measure()` 返回的 Box，无需引入 Peeper 或额外的 Provider。

## 逐项核实

| 编号 | 原问题 | 处理与验证 |
| --- | --- | --- |
| D1 | Peeper 锁定的旧版没有 Layout，字体与本地不一致 | 两个应用的项目文件及锁文件均指向同一 Git 提交。字体临时使用 [fork 的 3399376](https://github.com/qwedc001/na1co-sans/commit/3399376410f549472fbf5a8fff4683ba8f615471)。安装后核对实际导入版本。 |
| O1 | 其他应用依赖原有绘制接口 | 基线取 [OBot-ACM fba0a3f](https://github.com/Floating-Ocean/OBot-ACM/tree/fba0a3f4834244feab3c31943a1b67f9d5e1ada7) 与 PyPI 0.0.10。覆盖 9 个模块、11 条绘图路径。 |
| O2 | 迁移可能改变卡片尺寸与位置 | 公共卡片改为 XML Column 和 SectionView。关于页单独声明间距。原生色卡保留作为对照。两种图标的四路结果见下表。 |
| P1 | 下载阻塞所有绘图请求 | HTTP 在锁外执行，Pixie 解码和绘制受锁保护。用事件暂停头像请求，证明另一线程可以完成本地榜单。 |
| P2 | 同一 Layout 重用旧排名 | 每次绑定重新计算标题、说明、表格和扩展宽度。四主题均测试从 36 人切换为空榜。 |
| P3 | 只定义榜单的主题也注册了名片 | 注册表读取编译模板的实际入口。缺少的入口回退到 Misc。验证单入口和损坏 XML。 |
| P4 | 排名循环反复构建键列表 | 单次遍历比较上一条数值，回归覆盖并列和截止位。 |
| P5 | Misc 在 Python 内重复缩放图片 | 头像和图标尺寸、填充、裁切与圆角改由 XML 指定。非方形半透明输入与旧流程 PNG 一致。 |
| P6 | Provider 依赖字体与像素测量 | 移除 FontFamily、手工断行和固定名称预留宽度。Label 在实际宽度内整理条目和后缀，XML 通过权重或百分比控制列宽。Provider 保留榜单分栏策略和画布宽度。 |
| P7 | 名片一次生成多种展示数据 | 由 CardContent 在 XML 读取时组织指标和区块，测试证明未选择的区块不执行转换。 |
| E1 | 等宽行丢失尾部余数 | 默认按累计边界分配。三栏进度条使用严格等宽模式，保证同分同宽。晨报的权重边界按原设计向下取整。 |
| E2 | 单独 inflate 忽略根节点条件 | 独立、具名与导入根节点一致拒绝根级 if 和 for，条件可写在子节点。 |
| E3 | 修改模板后仍读到旧版本 | 使用已有的 `template.cache_clear()` 后重新取模板，验证导入文件也更新。已创建的布局持有原模板，新增入口需重新发现主题。 |
| E4 | 空图表提示固定 | Chart 支持 emptyText，空字符串隐藏提示。 |
| E5 | UniformGrid 检查首个子节点并改写字号 | BlockText 显式指定 sizeGroup，在网格测量范围内同步字号。覆盖嵌套和独立分组。 |
| E6 | 文本断行算法重叠 | 新布局的 Text、Label 和 BlockText 共享断行算法。旧 StyledString 绘制保留原语义，并用 OBot 验证。 |
| V1 | Peeper 行为一致性 | 231 项离线测试通过，28 个场景 × 4 个主题的 PNG 与本轮改动前逐字节一致。 |
| V2 | 独立打包与持续集成 | 安装 wheel 后在源码树外运行 54 项测试，并执行文档示例。Pylint 10/10，[Python 3.10 至 3.14 五组 CI](https://github.com/qwedc001/Easy-Pixie/actions/runs/51728703846) 通过。 |

## 对照方法

Peeper 固定相同的李华数据、时间、渐变色、提示及头像，覆盖单栏和多栏、昨日及历史榜、各判题结果、累计排名、空数据、快照回退、估算、完整和缺失用户资料。首轮 19 张有差异，进度条测试还捕获到跨列比例尺不一致。修复布局取整后重新绘制全套图片并比较 PNG 字节。

OBot 使用 102 px 透明底圆点和 256 px 不透明占位图分别运行。输入来自测试夹具，时间、随机种子和外部素材固定。每组结果如下。

| 对照 | 结果 |
| --- | --- |
| 旧应用 + PyPI 版，与迁移后 + 新库指定原字体 | 11/11 PNG 完全一致 |
| 旧应用 + 新库，与迁移后 + 新库，均用 Na1coSans | 11/11 PNG 完全一致 |
| 旧应用 + 原默认字体，与迁移后 + 新默认字体 | 11/11 尺寸一致，11 张都有像素差异 |

原字体只从单独安装的旧版 wheel 读取，未随项目分发。OBot 的并列分栏偏向填满前栏，保留其原有切分规则。此项验证覆盖绘图入口，不覆盖 QQ 消息投递、生产素材服务和机器人启动。

## 复跑

在 Peeper 根目录运行以下命令。

```sh
uv sync --frozen
.venv/bin/python -B -m test.audit
```

在 OBot-ACM 根目录使用安装了锁定版 Easy-Pixie、pixie-python 和 Pillow 的虚拟环境执行以下命令。需要本地 Git 历史包含基线提交。脚本会独立安装旧版 Easy-Pixie，并输出对比目录。

```sh
sh test/pixie_audit.sh
sh test/pixie_audit.sh --opaque
```

## 后续

[字体上游 PR #1](https://github.com/Floating-Ocean/na1co-sans/pull/1) 合并后，将 Easy-Pixie 的子模块地址和提交切回上游，重跑字体、应用及打包验证，再更新两个应用的锁文件。若上游采用 squash 合并，需要核对字体文件内容。

## 第二轮审计 · 边界输入与兼容范围

本轮检查 Easy-Pixie `0aa6268` 及两个应用的本地改动。以下为修复前的复现记录，处理结果见第三轮。第一轮的 231 项测试和 112 张图片是既有基线，第二轮使用新增的离线探针，未重复执行整套基线。

### P1 · 数据正确性和绘制边界

1. **缺少题号的历史快照少算过题数。** [解析旧数据](../peeper/models/submission.py#L15)时把缺少的题号填为空字符串。[AC 去重](../peeper/statistics/submission.py#L69)使用 UID 和题号，同一用户两次通过不同题目 P1、P2 时只得到 1 题。通过 `DailyJson.from_json` 和 `render_daily` 实测，四主题共享错误数据。建议优先使用真实题号，缺少题号时才使用带类型标记的题名作为近似键。缺少题号且题名相同的历史记录不能完全还原。[Hydro 增量排名](../peeper/handlers/hydro/handler.py#L165)也需共用同一规则。
2. **用户、题目使用了不一致的身份键。** [提交统计](../peeper/statistics/submission.py#L35)按展示名、题名聚合，AC 去重又使用 UID 和题号。不同 UID 同名、各通过一道题，会显示为一人通过两题。同 UID 改名并重复通过同一题，会额外出现一名 0 题用户。两道同名不同 ID 的题各有一位不同提交者，热门题统计会显示两人。建议按 UID、题号聚合，展示名单独解析，覆盖改名、重名和同题多次提交。
3. **零宽 BlockText 会覆盖相邻列。** [BlockText.content](https://github.com/qwedc001/Easy-Pixie/blob/0aa62684651bbdcf4a5c30a80e60cbef4af93ddb/easy_pixie/blocks.py#L41) 用真值判断可用宽度，0 回退到 1024，显式 maxWidth 也会覆盖更小的父约束。以下输入中间项分配到 0 px，右侧占位区仍有 683 个非透明像素。换成 Label 为 0。建议区分 None 和 0，取父约束与最大宽度的较小值，对零空间停止绘制。

```xml
<Row width="120">
    <Spacer width="60"/>
    <BlockText weight="1" size="30">ABCDEFG</BlockText>
    <Spacer width="60" height="48"/>
</Row>
```

### P2 · 可复用性与性能

- **统计前段仍有平方级开销。** 上轮 P4 修复的是排名打包。[去重和热门题统计](../peeper/statistics/submission.py#L35)仍在循环内检查列表成员。不同用户通过同一道题，1,000、2,000、4,000、8,000 条的 `generate_board_data` 单次耗时约 52、151、434、1,633 ms。数值只反映本机本轮运行。建议改成集合，并保留原有稳定排序。
- **主题发现把组件也当成入口。** [注册表](../peeper/registry.py#L17)读取模板的 entries，该集合同时包含 View、Component、Import。仅声明 BoardView，再定义一个需要局部参数的 `<Component name="UserCardView">`，仍注册了 user，绕过 Misc 回退。建议由 Easy-Pixie 暴露声明为 View 的名称集合，Peeper 根据该集合注册。
- **具名视图外壳的条件会被忽略。** `<View name="X" if="@show"><Spacer width="7" height="8"/></View>` 在 show 为 false 时仍输出 7 × 8。当前检查只覆盖实际组件根节点。建议对声明节点上的 if、for 明确报错，避免静默丢弃。
- **UniformGrid 仍丢失尾部像素。** 两列、宽 11 px、无间距时，两个背景各宽 5 px，最后一列像素透明。上轮 E1 修复范围是 Row。建议统一非严格等宽网格的余数分配，并在各列实际宽度下测量字号。

### OBot-ACM 增量对照

额外选择 0、5、6、12、13 场比赛验证空态和分栏边界，0、1、5、9 个指标验证长用户名及社交资料，另测多模块关于页和临界用户名。核对每个进程实际加载的应用源码和库路径。两组固定字体下各 11 张 PNG 与对应的原布局逐字节一致。

**不同默认字体不能保证画布尺寸相同。** 使用平台 CF、用户名 `ACACACACACACACAC`、Rating 1800、Expert 和空指标。原布局与 XML 布局在 OPPOSans 下都是 1472 × 1313，在 Na1coSans 下都是 1472 × 1434。字体改变了折行位置，额外一行增加 121 px。此前的尺寸一致只适用于第一轮固定样本。建议应用明确选择允许换行或限制行数，绘图库无需按字体名补偿。

## 第三轮 · 修复和复测

基线为上轮 Easy-Pixie 0aa6268 和修复前两个应用的本地源码。两份本地锁文件现指向 [efeb6f1](https://github.com/qwedc001/Easy-Pixie/commit/efeb6f1e798236ed608f0feeaca137792fdbbf87)。以下七项已处理。

| 问题 | 修复与回归 |
| --- | --- |
| 历史快照缺题号 | 日榜和 Hydro 增量排名共用 problem_key，区分题名和 ID。缺 ID 且同名的题仍无法区分。 |
| 改名与重名 | 按 UID、题号聚合，以最近的名称展示。重名追加 UID，测试包含与追加后文案重名的用户。 |
| BlockText 零宽越界 | 取父级与自身限制的较小值。零宽不绘制，不占高度。覆盖显式 maxWidth 和自然折行。 |
| 统计耗时 | 用集合去重，保留并列排序。用键比较次数验证没有重新引入逐条列表查找。 |
| 主题误注册 | 仅按 view_names 发现 View，测试同名 Component 不阻止默认名片回退。 |
| XML 忽略条件 | 在解析时拒绝声明上的 if、for，保留子节点的条件和迭代。 |
| UniformGrid 余数 | 逐列分配剩余像素，两次字号测量均使用扣除内边距后的实际列宽。覆盖间隔、背景和不整除的宽度。 |

[Easy-Pixie CI](https://github.com/qwedc001/Easy-Pixie/actions/runs/51731062074) 的 Python 3.10 至 3.14 全部通过。独立 wheel 61 项测试通过，Pylint 10/10。Peeper 236 项测试通过。安装远端提交后重绘，Peeper 112 张、OBot 22 张 PNG 与本轮修复前和本地 wheel 版分别逐字节一致。

OBot 另跑两种图标各 22 个场景，每组分别用旧字体和新字体比较原布局与迁移布局，共 88 对同字体 PNG 完全一致。跨字体保留自然换行，临界用户名的画布高从 1313 增至 1434 px。覆盖离线渲染，未连接线上服务。

### 性能

不同 UID 通过同一题，构造输入后单独计时 generate_board_data，取 5 次进程 CPU 时间的中位数。1,000、2,000、4,000、8,000 条的修复前耗时分别为 7.80、24.85、109.20、493.93 ms，修复后为 1.50、3.14、6.97、14.34 ms。第二轮为单次计时，不能跨轮直接比较。

应用各跑四轮，交替先后顺序。每个场景每轮预热一次，再计三次进程 CPU 时间，不计 PNG 写盘。先取每张图 12 次测量的中位数，再求各组均值。OBot 使用透明图标。两轮有并行验证任务，另两轮单独复测。以下差异小于轮间波动，无法据此断言有稳定的提速或退化。

| 范围 | 图片数 | 修复前 ms/张 | 修复后 ms/张 | 变化 |
| --- | ---: | ---: | ---: | ---: |
| Misc | 28 | 92.611 | 92.887 | +0.30% |
| 晨报 | 28 | 14.512 | 14.411 | −0.69% |
| 苔庭 | 28 | 20.180 | 20.478 | +1.47% |
| 夜航 | 28 | 18.707 | 18.844 | +0.73% |
| Peeper 总体 | 112 | 36.502 | 36.655 | +0.42% |
| OBot | 22 | 59.024 | 60.744 | +2.91% |

## 第四轮 · 通用性和代码审计

范围为 efeb6f1 和 Peeper 本地工作树。以下是本轮新发现，未包含在上面的七项修复中。检查了默认字体加载、度量、断行、组件树、主题注册、模型转换、图片准备和四套 XML。没有发现以字体家族名或应用名切换布局的分支。固定绘图尺寸、业务统计规则和设计留白本身不构成补偿。优先处理会覆盖显式参数、破坏父约束或随文案改变行为的规则。

### P1 · 约束不完整

在第二轮的 Row 复现中将中间文本换成 ABC，左右各占 60 px，右侧高 48 px。Label 与 AnchoredLabel 设 fit="wrap"，BlockText 使用默认换行。下表为右侧占位区的非透明像素数。

| 中间可用宽度 | Label | AnchoredLabel | BlockText |
| --- | ---: | ---: | ---: |
| 0 px | 749 | 749 | 0 |
| 1 px | 749 | 749 | 757 |

[断行函数](https://github.com/qwedc001/Easy-Pixie/blob/efeb6f1/easy_pixie/lines.py#L85)强制至少推进一个字符，绘制没有限制在列内。另测 20 × 20 的 Image.measure(0) 仍返回宽 20，[Image](https://github.com/qwedc001/Easy-Pixie/blob/efeb6f1/easy_pixie/view.py#L201) 混用了未指定和零上限。应共享零空间处理，单字也放不下时限制绘制范围。测试应检查邻列像素、空行高度和正常宽度下的自然换行。

### P2 · 隐式补偿和职责交叉

1. [BlockText](https://github.com/qwedc001/Easy-Pixie/blob/efeb6f1/easy_pixie/blocks.py#L55) 在列表只排出一行时覆盖 lineMultiplier。字号 30、宽 150、倍数 1.5，同样的 ABC，字符串高 60，单元素列表高 40。建议将行间距和行高区分，统一字符串与列表的行盒规则。
2. [BalancedColumns 和 ProgressGrid](https://github.com/qwedc001/Easy-Pixie/blob/efeb6f1/easy_pixie/blocks.py#L106) 都按列数乘步长计算宽度。两列各 40、间隔 10 测得 100，末尾多出 10。ProgressGrid 又从中间文本扣一次列间隔。Peeper 的 [画布宽度](../peeper/views/providers/board_data_provider.py#L293) 同样包含末列间隔。应让分栏共享宽度公式，Misc 所需尾部留白在 XML 明示，联合验证单栏和多栏。
3. [公共页脚](../peeper/views/components/footer.xml#L5) 固定 Tips 宽 1056、版权预留 380，并用成对正负 margin 对齐文字。建议用实际可用宽度和版权测量宽度分配空间，由 Row 提供基线对齐。另查 [Misc 标题](../peeper/views/misc/misc.xml#L45) 的 inkTop 和 [夜航标题](../peeper/views/night/night.xml#L81) 的负边距，区分有意的视觉锚点和行盒补位。
4. [Logo](../peeper/views/logo.py#L22) 从“一”的墨迹估笔画，再乘 Misc 的 96/140。这个比例在其他主题和名片中仍然生效。建议把笔画比例作为 Logo 自身的设计参数，覆盖不含汉字的自定义字体。
5. [名片数据](../peeper/views/providers/user_card_provider.py#L83) 根据“用户不存在”文案替换头像首字。真实同名用户也会触发。由查询结果传递缺失状态，将文案留给展示层。
6. [榜单数据](../peeper/views/providers/board_data_provider.py#L104) 在晨报使用 groups 时仍构造 tables，[小时数据](../peeper/views/providers/board_data_provider.py#L448) 读取苔庭的 rust 和 moss。建议只生成所用字段，返回峰值标记，由 XML 选择颜色。名片的渐变色和透明度也适合留在主题资源中。
7. [两种榜单组织方式](../peeper/views/providers/board_data_provider.py#L383) 对 101 个无并列用户分别显示 101 行和 100 行加省略 1 人。现有测试仅要求三个新主题限行。应将行预算写成明确的策略，复用同一段筛选和折叠逻辑，避免精简时静默截断 Misc。

### 精简顺序

保留 DataProvider 提供数据、Layout.prepare 准备图片、Layout.render 统一调用 XML 的分工。先收敛文本的宽度约束和行盒测量，再让两类榜单共享数据筛选、折叠和分栏计算。组件保留各自的锚点和样式，避免把所有展示差异搬进新的基类。最后复测引用旧几何尺寸的主题和 OBot，逐项解释有意改变的像素。

## 第五轮 · 通用约束与主题清理

基线为 efeb6f1 和修复前两个应用的本地源码。Easy-Pixie 已更新到 [65c87e3](https://github.com/qwedc001/Easy-Pixie/commit/65c87e3c5f1f3489366f19de43166aa6e84f1052)。两个应用仅在本地更新依赖。

| 第四轮发现 | 修复与验证 |
| --- | --- |
| 极窄布局 | View 在测量时统一计算剩余空间。0 和 1 px 的三类文本均未在邻列留下像素。无空间的图片宽度为 0。纯断行保留超宽字符，实际布局在字符放不下时保留行高，正常宽度按字体自然换行。 |
| 列表行距 | 不再改写显式倍率。上轮的字符串和单元素列表均高 60 px。 |
| 分栏 | 两种容器共享列宽和间距计算。两列各 40、间距 10 时总宽 90。Misc 单独声明末端留白，名称区域不再扣除第二次间距。 |
| 页脚与标题 | Row 可按首行基线对齐。Tips 采用实际可用宽度，版权按实测宽度占位。Misc 和夜航通过 Row 对齐标题与标志，去掉 inkTop。 |
| 标志 | 直接使用当前字号的横画，缺少“一”时使用“I”。测试覆盖不同画布、字重和本地图片。 |
| 缺失用户 | 由查询端显式标记，真实同名用户保留首字。 |
| 主题数据 | 苔庭在 XML 内选择叶片颜色。晨报分组和模板表格引用同一份列数据，不生成未使用的表格样式。保留自定义模板同时使用 tables 和 groups 的能力。 |
| 排名上限 | 四主题复用同一折叠和行数策略，折叠后每表最多 100 行。110 人含 10 位未计排名用户的案例均展示 100 人并提示省略 10 人。 |

### 独立复核

首次复查发现内边距挤占邻列、空面板和空图层申请无效图像、文字下降部与拉伸背景超出基线行、原生颜色不能用作进度条缓存键，以及纯断行丢字。已修复并加入测试。新一轮独立复核重跑 46 项定向测试，没有复现上述问题。

- Easy-Pixie 独立 wheel 74 项测试和文档示例通过，Pylint 10/10，[五组 CI](https://github.com/qwedc001/Easy-Pixie/actions/runs/51732531857) 通过。
- Peeper 241 项离线测试通过。本轮变动的 Python 文件通过 Ruff。全仓扫描仍有 27 条既有提示，主要涉及日志、上下文管理器和导出列表排序。
- 四主题共 112 张图宽度不变，12 张名片高度不变。榜单高度随基线和 Tips 换行变化，晨报和苔庭增加 5 px，夜航增加 4 px，Misc 减少 7 或 55 px。抽查四套昨日榜和 Misc 名片，核对标题、栏距、图表与页脚。
- OBot 22 张固定样张与改动前逐字节一致。透明及不透明图标各做两组同字体迁移对照，共 88 对 PNG 逐字节一致。未连接生产服务。

## 第六轮 · 统一文字组件

Easy-Pixie 从 `65c87e3` 更新至 [2408cd8](https://github.com/qwedc001/Easy-Pixie/commit/2408cd872c62ed988454bddac12d4c5ef0f64ec7)。库源码净减少 135 行。Peeper 四主题及共享布局共 151 个文字节点，全部使用 `Text`。

| 已删除的组件 | 迁移方式 |
| --- | --- |
| Label、BlockText、AnchoredLabel | Text 负责断行、缩放和省略，定位由 View 负责 |
| Panel | Column 配合通用背景、渐变和圆角 |
| FlexibleRow | Row 设置 minGap |
| VerticalBar | Shape 中的 Rect 设置 vertical 和 fraction |

旧标签不保留别名。StyledString 仍可单独使用，也可以作为 Text 的输入。TextBlock 只保存排版结果，不注册为视图。BalancedColumns 需要按测量高度分栏，UniformGrid 需要跨单元格统一字号，ProgressGrid 和 ProgressRow 需要为整组数据计算进度比例和尾部空间。它们各有跨子项的布局规则，保留独立实现。

独立 wheel 的 78 项测试、示例、Pylint 和 [五组 CI](https://github.com/qwedc001/Easy-Pixie/actions/runs/51734420379) 通过。两应用安装远端提交后，Peeper 241 项测试通过，112 张 Peeper 和 22 张 OBot 离线样张分别与改动前逐字节一致。OBot 两种图标、两种字体共 88 对同字体迁移对照一致。复跑需使用独立的空输出目录，避免旧 PNG 被当作同名图标读取。未连接生产服务。

## 提交前复查 · 分时统计与依赖

Misc 曾按字典插入顺序绘制柱形，缺小时或顺序变化时会错位。四主题现共用按 0–23 时取数的逻辑，缺项补零，空数据仍保留原空态。增加乱序与缺项测试后，242 项离线测试通过，112 张常规样张与第六轮基线逐字节一致。

使用 Peeper 的 `origin/master` 锁文件和当前项目声明重新执行 `uv lock --offline`，结果与提交的锁文件一致。Easy-Pixie 的上游 `main` 在 `ea25453` 尚无 XML 布局入口，暂时固定布局分支的提交。待字体和布局依次合入上游后，再更新依赖来源与锁文件并复测。
