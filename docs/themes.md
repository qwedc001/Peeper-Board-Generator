# 编写主题

在 `peeper/views/` 下创建一个以主题名命名的目录。重启进程后，`registry.py` 会根据入口文件自动发现主题。

| 入口 | 调用方式 | 主要数据 |
| --- | --- | --- |
| `board.html` | `--now`、`--full`、`--rank` | `board`、`logo`、`tip`、`cutoff` |
| `user_card.html` | `--query_uid`、`--query_name` | `card`、`metrics`、`avatar`、`logo`、`accent` |

只提供一个入口时，其他视图回退到 Misc。未知主题会报错。`shared`、以点或下划线开头的目录不会被注册。每个入口还能访问 `source`、`now`、`version` 和 `copyright`。

## 改哪份样式

以夜航为例，想调整排名行里的姓名间距，先在 [night/board.html](../peeper/views/night/board.html) 找到 `username`，再到 [night/board.css](../peeper/views/night/board.css) 的“榜单分栏与排名行”找 `li .username`。这里的左右外边距会占用姓名宽度，改完也要核对模板传给 `username` 的可用宽度。

| 想改什么 | 从哪里开始 |
| --- | --- |
| 只改一套主题的榜单、分时图或排名 | 主题目录下的 `board.css`，按画面从上到下找分区注释 |
| 只改一套主题的名片、头像或评分 | 同目录的 `user_card.css` |
| 一起改这套主题的底色、版心和标题 | 同目录的 `style.css`，先看 `article` 上的变量 |
| 改晨报、夜航、苔庭共用的统计明细或页脚 | [shared/compact.css](../peeper/views/shared/compact.css) |
| 改所有主题的画布留白、标志或重名后缀 | [shared/base.css](../peeper/views/shared/base.css) |

样式按 `shared/base.css` → 可选的 `shared/compact.css` → 主题的 `style.css` → 当前视图的 CSS 加载。各文件用普通 CSS，依赖数据的值由 HTML 模板传入自定义属性。例如 `--columns` 来自本次榜单的列数。调整画布宽度时，同时核对入口模板的 `canvas_width` 和两边的留白。

## Misc 配色与提示

Misc 沿用 [uiGradients 色库](../peeper/rendering/ui-gradient.json)的原始顺序和名称，包含 352 组双色和 44 组三色。每张榜单只调用一次 `pick_gradient()`，随机抽取一组，再以相同概率选择正序或反序。双色沿对角线做线性渐变，三色用沿对角线旋转的椭圆径向渐变，中间色位于画布中心。标题使用起始色的深色版本。左下角始终显示原编号和名称，例如 `#126 Facebook Messenger`。色库随项目分发，详见[来源和许可](../peeper/rendering/GRADIENTS-LICENSE.txt)。

名片默认用 `pick_accent()` 从同一色库选取亮度低于 0.8、饱和度至少 0.15 的颜色。连续 12 组均无合适颜色时使用 `#2F80ED`。通过 Python 传入 `UserCardInfo("Hydro", "李华", accent_color="#0072FF")` 可以指定主题色，支持带或不带 `#` 的 3、4、6、8 位十六进制色值。RGBA 的透明度用于标题、分数、排名文字和渐变终点。头像边框、评分底板、排名徽章和详情竖条保留各自的固定透明度。

[提示文件](../data/tips.json)中带有 `"theme": "misc"` 的分组仅供 Misc 榜单抽取。提示按实际使用的模板筛选，未指定主题的分组对所有主题可见。

## 最小榜单

把下面的内容保存为 `peeper/views/demo/board.html`。共用基础模板的四边各有 32px 透明留白，画布宽度包含左右留白。高度由内容决定。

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

config = Config(".", {"board_name": "Demo OJ"})
image = render_daily(DailyJson([], []), config, target=date.today(), theme="demo")
image.write_file("demo.png")
```

## 分工与版式

- 原始字段和缓存结构放在 [models/base](../peeper/models/base/)。展示模型用 `property` 或 `cached_property` 组合数据。通用算法放在 [statistics](../peeper/statistics/)。主题只处理展示。
- [BoardViewDataModel](../peeper/models/view/board.py) 提供标题、统计、排名和分栏。`rank` 模式下 `daily_ranking` 为空，非 AC 榜没有 `cumulative_ranking`。可直接遍历 `board.tables` 中的标题与表格对，从 `table.chunks` 读取各栏，先判断 `row.count is defined` 识别折叠行。
- `board.metrics`、`board.feature`、`board.details`、`board.short_note` 分别提供摘要指标、卷王或最速通过、明细与简短注记。[共享明细](../peeper/views/shared/components/details.html)按正文宽度 `span` 分行，保留同名用户的 UID 和题数。
- 使用 `{% include "demo/style.css" %}` 在 `styles` 块引入样式。Takumi 支持的 HTML 和 CSS 有限，建议用 Flex、Grid 和内联 SVG。使用 `var(--diagonal)` 时，引擎按测量后的内容长宽计算对角线渐变角度。模板由进程内引擎直接排版，不执行 JavaScript。
- 图片由后端预处理成 PNG 数据 URI，空值表示没有图片。支持自包含的静态 SVG，文字固定使用随仓库提供的资源圆体。包含脚本、外部资源、嵌入图片、滤镜或没有可见内容的 SVG 视为缺失。保留自动转义，不把用户输入直接拼成 CSS、标记或外部资源地址。

## 文字适配

在入口模板的顶层选用[本地字体](../peeper/fonts/README.md)，榜单与名片可各自指定。默认使用 `Na1coSans`（400、500、700、900）。赛点晨报使用 `SourceHanSerifCN`，苔庭使用 `ResourceHanRoundedCN`，二者均提供 500 和 900。苔庭的设置如下。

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

完整示例见 [Misc 榜单](../peeper/views/misc/board.html)、[排名组件](../peeper/views/misc/ranking.html) 和 [名片](../peeper/views/misc/user_card.html)。修改后请用实际 PNG 检查长文本、空数据、同名用户和分栏，并运行[离线测试](offline-audit.md)。
