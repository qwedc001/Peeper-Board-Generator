# 编写主题

在 `src/peeper/themes/` 下创建一个以主题名命名的目录。重启进程后，Peeper 会根据入口文件自动发现主题。

| 入口 | 调用方式 | 主要数据 |
| --- | --- | --- |
| `board.html` | `--now`、`--full`、`--rank` | `board`、`logo`、`tip`、`snapshot_at` |
| `user_card.html` | `--query_uid`、`--query_name` | `card`、`timeline`、`social`、`metrics`、`avatar`、`logo`、Misc 的 `accent` |

只提供一个入口时，其他视图回退到 Misc。未知主题会报错。`shared`、以点或下划线开头的目录不会被注册。每个入口还能访问 `source`、`now`、`version` 和 `copyright`。

## 主题编辑器

按[快速开始](../../README.md#快速开始)准备好字体子模块和 Python 依赖，在仓库根目录运行下面的命令。编辑器不需要 Hydro 账号、配置文件或 Node.js。

```sh
uv run --frozen python -m studio
```

默认编辑当前源码仓库的 `src/peeper/themes/`。也可以传 `--workspace ./my-themes`，该目录应包含 `demo/board.html` 这样的子路径，以及模板引用的 `shared/` 和其他文件。外部工作区只读取已有 HTML、CSS 和 SVG，不导入其中的 Python 文件。Studio 不随 wheel 分发。

在浏览器打开 [http://127.0.0.1:8765/](http://127.0.0.1:8765/)。如果端口已占用，在命令末尾加 `--port 0`，使用终端打印的地址。按 Ctrl+C 停止服务。

画布显示 Takumi 生成的 PNG。选「检查元素」，移动鼠标看边界，点击定位 CSS。选「查看原图」会暂时隐藏标注，缩放、滚动位置和选中的元素都会保留。两种视图都能实时改样式和数据。

![在朝夕的 PNG 上选中首过和热门题目，左侧定位到 .features，右侧展示四边间距](../images/overview/studio.png)

### 试着调小图表下方的空隙

1. 选「朝夕」和「今日榜」，点图表下的「今日最速通过」，再沿右上角的层级选择 `div.features`。也可以按 Esc 逐级向上。左侧会跳到 `horizon/board.css` 里的 `.features`。
2. 蓝框标出元素的边界，橙色是外边距，斜纹表示负外边距，绿色是内边距。把 **Margin 上方的 74 改成 40**，图表和两条摘要之间的空隙会缩小 34 px。右侧坐标、长度用 CSS 像素显示，画布右下角是 PNG 的实际尺寸。
3. 右侧的数值会写入选中规则的草稿。先看该规则匹配几个元素，再决定是否共用这次改动。也可以在左边修改 CSS 或 Jinja 模板。点「撤销调整」回退面板操作，点文件名右边的还原按钮可丢弃当前文件的草稿。
4. 点「导出 PNG」直接下载当前图片，边界框和间距色块不会出现在文件里。渲染期间或模板报错时保留上一张图，等新图生成后才能导出。
5. 确认效果后点「保存文件」或按 Ctrl+S / ⌘S。一次只保存左侧当前文件，文件列表中带 ● 的其他草稿要分别保存。

边界框、点选和文字位置取自 Takumi 的出图布局。编辑器用隐藏的文档匹配 CSS 规则、读取四边的样式值。`auto` 外边距按相邻元素的实际位置估算，手动修改后会写成 `px`。遇到合并进同一行的文字或没有独立框的伪元素，可以选中父级后改源码。

### 换数据和热更新

- 先试「三栏排名」「打星与并列」「长名与重名」或「空榜」。在「数据」里改站点、选手、提交记录或名片字段。提交记录用 UID 关联选手，同一天同一题的 AC 只计一次。主题切换会保留输入。
- 可直接编辑 JSON，或导入已有的 `DailyJson` 快照（含 `submissions`、`rankings`）。缺少 `mode` 时显示今日榜，也可以填 `full` 或 `rank`。名片用 `card`。导入的内容在「自定义」里，导出数据可留作复现用例。
- 头像和站点标志支持本地 PNG、JPEG、WebP，每张不超过 700 KiB，最多 4,194,304 像素。请求总大小上限为 2 MiB。导出的 JSON 可能含有图片和选手资料，分享前请检查内容。
- 编辑器只监听本机。表单、JSON 和未保存的草稿保存在当前页面。用 IDE 修改 `src/peeper/themes/` 下的 HTML、CSS 或 SVG，保存后页面自动刷新。若同一文件已有草稿，页面会保留草稿并提示冲突。先复制要保留的改动，再加载磁盘版本。
- 新主题先在磁盘上建立目录和入口。如果只写了榜单或名片，预览另一种内容时会提示正在使用 Misc，文件列表也会切到 Misc 及共享文件。可视化调整适用于普通 CSS 规则，行内样式、伪元素和模板表达式请直接改源码。模板出错时保留上一次成功的预览，改好后自动更新。

## 改哪份样式

以朝夕为例，想调整排名行里的姓名间距，先在 [horizon/board.html](../../src/peeper/themes/horizon/board.html) 找到 `username`，再到 [horizon/board.css](../../src/peeper/themes/horizon/board.css) 的“榜单分栏与排名行”找 `li .username`。这里的左右外边距会占用姓名宽度，改完也要核对模板传给 `username` 的可用宽度。

| 想改什么 | 从哪里开始 |
| --- | --- |
| 只改一套主题的榜单、分时图或排名 | 主题目录下的 `board.css`，按画面从上到下找分区注释 |
| 只改一套主题的名片、头像或评分 | 同目录的 `user_card.css` |
| 一起改这套主题的底色、版心和标题 | 同目录的 `style.css`，先看 `article` 上的变量 |
| 改晨报、朝夕、苔庭共用的统计明细或页脚 | [shared/compact.css](../../src/peeper/themes/shared/compact.css) |
| 改所有主题的画布留白、标志或重名后缀 | [shared/base.css](../../src/peeper/themes/shared/base.css) |

样式按 `shared/base.css` → 可选的 `shared/compact.css` → 主题的 `style.css` → 当前视图的 CSS 加载。各文件用普通 CSS，依赖数据的值由 HTML 模板传入自定义属性。例如 `--columns` 来自本次榜单的列数。调整画布宽度时，同时核对入口模板的 `canvas_width` 和两边的留白。

## Misc 配色与提示

Misc 沿用 [uiGradients 色库](../../src/peeper/themes/misc/ui-gradient.json)的原始顺序和名称，包含 352 组双色和 44 组三色。每张榜单只调用一次 `pick_gradient()`，随机抽取一组，再以相同概率选择正序或反序。双色沿对角线做线性渐变，三色用沿对角线旋转的椭圆径向渐变，中间色位于画布中心。标题使用起始色的深色版本。左下角始终显示原编号和名称，例如 `#126 Facebook Messenger`。色库随项目分发，详见[来源和许可](../../src/peeper/themes/misc/GRADIENTS-LICENSE.txt)。

名片默认用 `pick_accent()` 从同一色库选取亮度低于 0.8、饱和度至少 0.15 的颜色。连续 12 组均无合适颜色时使用 `#2F80ED`。通过 Python 传入 `UserCardInfo(platform_name="Hydro", handle="李华", accent_color="#0072FF")` 可以指定主题色，支持带或不带 `#` 的 3、4、6、8 位十六进制色值。RGBA 的透明度用于标题、分数、排名文字和渐变终点。头像边框、评分底板、排名徽章和详情竖条保留各自的固定透明度。

内置[提示文件](../../src/peeper/assets/tips.json)中带有 `"theme": "misc"` 的分组仅供 Misc 榜单抽取。提示按实际使用的模板筛选，未指定主题的分组对所有主题可见。配置项 `tips` 可指向同样格式的本地提示语文件，`logo` 可指定自定义 Logo；两者都缺省时使用内置提示语和默认图形标志，指定无效路径会报错。名片优先使用显式指定的本地 Logo。配置 `"remote_images": false` 时，名片不会请求远程头像或站点图标。

## 最小榜单

把下面的内容保存为 `src/peeper/themes/demo/board.html`。共用基础模板的四边各有 32px 透明留白，画布宽度包含左右留白。高度由内容决定。

```html
{% extends "shared/base.html" %}
{% set canvas_inset = 32 %}
{% set canvas_width = 1024 %}
{% block styles %}
  article { width: 960px; padding: 56px; background: #fff; color: #122544; }
  h1 { font-size: 56px; font-weight: 900; }
  p { margin-top: 24px; }
{% endblock %}
{% block content %}
  <article>
    <h1>{{ board.title }}</h1>
    <p>{{ source }} · {{ board.target.strftime("%Y-%m-%d") }}</p>
    {% if board.mode == "rank" %}
      <p>累计榜单显示 {{ board.cumulative_ranking.rows | length }} 行</p>
    {% else %}
      <p>共有 {{ board.summary.total }} 次提交</p>
    {% endif %}
  </article>
{% endblock %}
```

在仓库根目录运行下面的示例即可用空快照生成图片，整个过程无需登录 Hydro。

```python
from datetime import date

from peeper import render_daily
from peeper.config import Config
from peeper.models import DailyJson

config = Config({"board_name": "YOUR Online Judge"})
image = render_daily(DailyJson(submissions=[], rankings=[]), config, target=date.today(), theme="demo")
image.write_file("demo.png")
```

## 给主题增加展示字段

普通模板直接用 `BaseTheme` 的共享字段。需要额外数据时，在应用启动时为已有模板目录注册一次绑定。例如给上面的 demo 主题增加标题，让 `board.html` 用 `{{ headline }}` 读取它。

```python
from peeper.models.view import BoardViewDataModel
from peeper.themes import BaseTheme, register_theme


class DemoTheme(BaseTheme):
    def fields(self, model, context):
        if isinstance(model, BoardViewDataModel):
            return {"headline": f"{context.source} · {model.title}"}
        return {}


register_theme("demo", DemoTheme())
```

绑定以目录名为键。重复注册会报错。若 demo 缺少名片入口，使用 Misc 的模板、字段和参数。编辑器与正式出图共用同一套绑定。自定义 Python 绑定需在两个进程中分别显式注册。模板文件夹里的 Python 文件不会自动运行。

`RenderContext` 含出图时间、来源、提示和已处理好的图像。主题从展示模型及上下文生成 `TemplateView`，渲染器按其模板路径和变量排版。不要在主题实例上缓存本次请求数据。Misc 在绑定时选色，朝夕允许用独立的场景时间预览光照，Studio 依照实际入口的参数显示对应控件。

## 分工与版式

- 原始字段和缓存结构放在 [models/base](../../src/peeper/models/base/)。展示模型用 `property` 或 `cached_property` 组合数据。通用算法放在 [statistics](../../src/peeper/statistics/)。主题只处理展示。
- [BoardViewDataModel](../../src/peeper/models/view/board.py) 提供标题、统计、排名和分栏。`rank` 模式下 `daily_ranking` 为空，非 AC 榜没有 `cumulative_ranking`。可直接遍历 `board.tables` 中的标题与表格对，从 `table.chunks` 读取各栏，先判断 `row.count is defined` 识别折叠行。
- `board.metrics`、`board.feature`、`board.details`、`board.short_note` 分别提供摘要指标、卷王或最速通过、明细与简短注记。[共享明细](../../src/peeper/themes/shared/components/details.html)按正文宽度 `span` 分行，保留同名用户的 UID 和题数。
- 分类榜直接遍历 `board.verdict_metrics`。没有提交时只显示总数，有提交但没有该类结果时占比显示 `0.00`。
- 名片的 `timeline` 和 `social` 已去掉首尾空白和空项，主题自行决定顺序与换行。原始记录保留在 `card` 中。自动统计的 AC 率以 0 到 100 的数值显示，保留两位小数，不加百分号。`UserCardInfo` 中手填的指标保持原样。
- 使用 `{% include "demo/style.css" %}` 在 `styles` 块引入样式。Takumi 支持的 HTML 和 CSS 有限，建议用 Flex、Grid 和内联 SVG。使用 `var(--diagonal)` 时，引擎按测量后的内容长宽计算对角线渐变角度。模板由进程内引擎直接排版，不执行 JavaScript。
- 图片由后端预处理成 PNG 数据 URI，空值表示没有图片。支持自包含的静态 SVG，文字固定使用随仓库提供的资源圆体。包含脚本、外部资源、嵌入图片、滤镜或没有可见内容的 SVG 视为缺失。保留自动转义，不把用户输入直接拼成 CSS、标记或外部资源地址。

## 文字适配

在入口模板的顶层选用[本地字体](../../src/peeper/assets/fonts/README.md)，榜单与名片可各自指定。默认使用 `Na1coSans`（400、500、700、900）。不继承 `shared/base.html` 的独立入口也遵循这个默认值。可在模板顶层设置 `font_family`，或用 `typography(...)` 显式选择测量和出图用的字体。赛点晨报使用 `SourceHanSerifCN`，苔庭使用 `ResourceHanRoundedCN`，二者均提供 500 和 900。苔庭的设置如下。

```html
{% extends "shared/base.html" %}
{% set font_family = "ResourceHanRoundedCN" %}
{% set font_kerning = "none" %}
```

基础模板会为 `styles` 和 `content` 块创建本次出图专用的 `text`，确保文字测量和 CSS 使用同一字体族与字偶距。宽度与字号单位都是 CSS 像素。用 CSS 完成普通换行，只对有长度限制的字段做额外测量。

| 用法 | 作用 |
| --- | --- |
| `text.width(value, 36, 700)` | 测量单行文字宽度 |
| `text.fit_size(value, 200, 56, 40)` | 在 40 到 56 之间取能放下的字号，达到下限后由 CSS 换行 |
| `text.ellipsize(title, 1024, 72, lines=2)` | 保留标题首尾，在末行中间省略 |
| `text.ellipsize(title, 560, 32, 500, middle=false)` | 单行保留开头，在末尾省略 |

导入组件时直接传入需要的参数，避免宏保留整份请求上下文。用户名组件依次接收本次测量环境、用户、可用宽度、字号和字重。共享模板会处理不同用户截断后同名的情况，给整张图上对应的用户名添加 UID。

```html
{% from "shared/components/common.html" import username %}
{{ username(text, row.user, 640, 36, 700) }}
```

完整示例见 [Misc 榜单](../../src/peeper/themes/misc/board.html)、[排名组件](../../src/peeper/themes/misc/ranking.html) 和 [名片](../../src/peeper/themes/misc/user_card.html)。修改后请用实际 PNG 检查长文本、空数据、同名用户和分栏，并运行[离线测试](../testing/offline-audit.md)。
