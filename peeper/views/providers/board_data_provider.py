"""将 BoardModel 转换为 BoardView 使用的排名、摘要和分栏数据。"""

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from functools import cached_property
from itertools import groupby
from types import SimpleNamespace

import easy_pixie
from easy_pixie import (
    DataProvider,
    change_alpha,
    darken_color,
    hex_to_color,
)

from peeper.config import Config
from peeper.models import BoardModel
from peeper.models.verdict import ALIAS_MAP, VERDICT_ALIASES
from peeper.statistics.ranking import slice_rank_data

from . import canvas_width
from .footer_provider import FooterProvider


class BoardDataProvider(DataProvider):
    """将 BoardModel 转换为 BoardView 的绑定数据，保留原始 model 供 XML 读取。"""

    def __init__(
        self,
        config: Config,
        model: BoardModel,
        resources: dict,
        separate_columns: bool = True,
    ):
        self.resources = resources
        self.config = config
        self.model = model
        self.separate_columns = separate_columns

    @property
    def name(self):
        return self.config.get_config()["board_name"]

    @property
    def alias(self):
        return VERDICT_ALIASES[self.model.verdict]

    @property
    def title(self):
        return board_title(self.model, self.alias)

    @property
    def note(self):
        model = self.model
        if self.alias != "AC":
            matches = model.stats.verdict_data.get("verdicts", {}).get(model.verdict, 0)
            total = model.stats.total_submits
            note = f"{self.alias} · 共 {matches} 次提交"
            return note + (f" · 占全部提交的 {matches / total:.2%}" if total else "")
        if model.fallback_at:
            return f"累计排名取自次日快照 · {model.fallback_at:%Y-%m-%d %H:%M}"
        return "累计过题数为估算值" if model.estimated else ""

    def provide(self) -> dict:
        """生成榜单数据，不执行视图布局。"""
        props = self.resources
        footer = FooterProvider(self.name, self.model.snapshot_at, self.config)
        data = {
            "name": self.name,
            "model": self.model,
            "title": self.title,
        }
        if props.get("string.flow") == "balanced":
            data.update(self._balanced(footer))
        else:
            tables = self.tables
            extra = max(table.columns for table in tables) - 1
            expansion = extra * int(props.get("dimen.columnExpansion", 264))
            width = canvas_width(props, expansion)
            data.update(width=width, expansion=expansion, footer=footer.provide(note=self.note))
            data.update(self._tabular(tables))
        return data

    @property
    def tables(self):
        model, separate = self.model, self.separate_columns
        if self.alias != "AC":
            return [
                _table(
                    f"{self.alias} 排行榜",
                    slice_rank_data(model.stats.total_board, 10),
                    separate,
                    model.verdict,
                    limit=10,
                )
            ]
        cumulative = _table("题数排名", model.rankings, separate, limit=model.limit)
        if model.mode == "rank":
            return [cumulative]
        title = f"{day_label(model)} OJ 总榜" if model.mode == "full" else "今日过题数"
        return [_table(title, model.stats.total_board, separate, model.verdict), cumulative]

    def _tabular(self, tables):
        """同一份榜单既能按表格顺序展示，也能按报纸的阅读顺序分组。"""
        resources = self.resources
        model = self.model
        stats = model.stats
        date = f"{model.target:%Y.%m.%d}"
        result = {
            "date": date,
            "date_label": f"{date} · {self.name}",
            "weekday": "星期" + "一二三四五六日"[model.target.weekday()],
            "summary": None,
        }
        result["tables"] = [
            {"title": table.title, "data": table, "columns": table.chunks} for table in tables
        ]
        if resources.get("string.flow") == "paired":
            result["groups"] = list(self._groups(tables))
        else:
            for i, item in enumerate(result["tables"]):
                table = item["data"]
                size = "dimen.multi" if table.columns > 1 else "dimen.single"
                accent = "color.alternate" if self.alias != "AC" and i == 0 else "color.accent"
                item.update(
                    size=int(resources.get(size, 36)),
                    accent=resources.get(accent),
                    omitted=f"另有 {table.omitted} " + resources.get("string.omitted", "条未显示")
                    if table.omitted
                    else "",
                )
        if not stats:
            return result
        title, users = stats.popular_problem
        feature = spotlight(model)
        details = highlights(model, feature.tie)
        popular = title if users else "暂无提交"
        submitted = f"{users} 人提交" if users else ""
        hourly = _hourly_slots(stats.hourly_data)
        hours = [(count, rate) for rate, count in hourly]
        _, peak, _ = peak_hour(stats.hourly_data)
        result.update(
            metrics=[
                {"label": "提交总数", "value": stats.total_submits},
                {"label": "提交人数", "value": stats.users_submitted},
                {"label": "通过率", "value": f"{stats.ac_rate:.2%}" if stats.total_submits else "—"},
                {"label": "平均分", "value": f"{stats.avg_score:.2f}" if stats.total_submits else "—"},
            ],
            feature=feature,
            champion=model.mode == "full" and bool(stats.total_board),
            hours=hours,
            popular=popular,
            users=submitted,
            details=details,
            summary=Summary(
                hourly=hourly,
                maximum=peak,
                stats=stats,
                details=details,
                peak=f"峰值 {peak} 次" if peak else "",
                features=[
                    feature,
                    {
                        "label": feature.popular,
                        "detail": submitted,
                        "name": title or "暂无题目",
                    },
                ],
                lead={"label": f"{feature.label} {feature.detail}", "name": feature.name},
                popular={"label": f"{feature.popular} {users} 人提交", "name": popular},
            ),
        )
        return result

    def _groups(self, tables):
        paired = False
        if self.separate_columns and len(tables) == 2 and all(t.columns == 1 for t in tables):
            sizes = [len(t.rows) for t in tables]
            paired = max(sizes) <= min(sizes) * 1.5 + 2
        for group in [tables] if paired else [[t] for t in tables]:
            count = sum(t.columns for t in group)
            depth = max(t.depth for t in group)
            columns = []
            for table in group:
                # 报纸空榜也保留标题栏。
                for i, entries in enumerate(table.chunks or [[]]):
                    columns.append(
                        {
                            "title": table.title + ("（续）" if i else ""),
                            "multi": count > 1,
                            "rows": entries,
                            "blanks": range(depth - max(1, len(entries))) if table.omitted else (),
                            "note": (
                                f"另有 {table.omitted} 条记录未列出"
                                if table.omitted and i == table.columns - 1
                                else ""
                            ),
                        }
                    )
            yield columns

    def _balanced(self, footer):
        """按榜单类型准备各区块，保留 Misc 的 Top N 与并列展示规则。"""
        resources = self.resources
        model = self.model
        stats = model.stats
        full = model.mode == "full"
        verdict = model.verdict if model.mode == "now" else "Accepted"
        day = day_label(model)
        config = self.config.get_config()
        sections = []

        def add(**kwargs):
            sections.append(dict({"text": None, "table": None, "stats": None, "chart": None}, **kwargs))

        def text(header, title, hint=""):
            add(text={"header": header, "title": " ".join(str(title).split()), "hint": hint})

        def table(header, title, rows, limit=-1, hint=""):
            data = _table(title, rows, self.separate_columns, verdict, limit)
            if data.omitted:
                hint = " · ".join(filter(None, (hint, f"另有 {data.omitted} 人未显示")))
            add(
                table={
                    "header": header,
                    "title": title,
                    "hint": hint,
                    "rows": _entries(data.rows),
                    "columns": data.columns,
                    "top": f"Top {limit}th" if limit != -1 else "",
                }
            )

        if verdict != "Accepted":
            add(stats=_summary(stats, verdict, self.alias))
            matches = slice_rank_data(stats.total_board, 10)
            if matches:
                table("分类型提交榜单", f"{self.alias} 排行榜", matches, 10)
            else:
                text("暂无排行", "当前排行榜为空")
        else:
            if stats:
                rows = stats.total_board
                if not rows:
                    if full:
                        text(f"{day}无AC提交", "记录为空")
                    else:
                        text("记录为空", "今日无AC提交")
                elif full:
                    at = datetime.fromtimestamp(rows[0]["Accepted"][0])
                    tie = f"于 {at:%H:%M:%S} 率先通过，成为卷王中的卷王" if tied_first(rows) else ""
                    text(f"{day}卷王", stats.play_of_the_oj, tie)
                    table("过题数榜单", f"{day}过题数", stats.top_five, 5)
                else:
                    table("过题数榜单", "今日过题数", rows)
                if rows or stats.total_submits:
                    summary = _summary(stats, verdict, self.alias)
                    chart = _distribution(stats.hourly_data)
                    if rows:
                        add(stats=summary, chart=chart)
                    else:
                        add(stats=summary)
                        add(chart=chart)
                if rows:
                    first = stats.first_ac
                    at = datetime.fromtimestamp(first.at)
                    text(
                        f"{day}最速通过",
                        first.user.name,
                        f"在 {at:%H:%M:%S} 提交了 {first.problem_name} 并通过.",
                    )
                    if full:
                        title, users = stats.popular_problem
                        text(f"{day}最受欢迎的题目", title, f"共有 {users} 个人提交本题")
            if model.rankings:
                hint = ""
                if model.estimated:
                    hint = (
                        "累计过题数为估算值" if full else '为存在"重复提交往日已AC的题目"条件下的过题数理论值'
                    )
                if full and model.fallback_at:
                    hint = (
                        f"{day}榜单数据过时，当前榜单取自次日本地缓存（{model.fallback_at:%Y-%m-%d %H:%M}）"
                    )
                table("训练榜单", "题数排名", model.rankings, model.limit, hint)
            elif full:
                text(f"{day}排行榜为空", "暂无排行")
            else:
                text("暂无排行", "当前排行榜为空")
            if full and stats.total_board:
                table("完整榜单", f"{day} OJ 总榜", stats.total_board)

        columns = max((s["table"]["columns"] for s in sections if s["table"]), default=1)
        span = columns * int(resources.get("dimen.columnWidth", 1024))
        span += (columns - 1) * int(resources.get("dimen.columnGap", 32))
        span += int(resources.get("dimen.columnEnd", 0))
        gradient = easy_pixie.pick_gradient_color()
        color = darken_color(hex_to_color(gradient.color_list[0]), 0.3)
        return {
            "width": span + 2 * int(resources.get("dimen.margin", 128)),
            "gradient": gradient,
            "columns": columns,
            "sections": sections,
            "accent": color,
            "muted": change_alpha(color, 136),
            "subtitle": f"{model.target:%Y.%m.%d}  {config['board_name']} Rank List",
            "footer": footer.provide(caption=gradient.name, detailed=True),
        }


@dataclass(frozen=True)
class Row:
    rank: int
    name: str
    value: int
    unrated: bool


@dataclass(frozen=True)
class Omitted:
    count: int


def rank_rows(data, verdict: str = "Accepted") -> list[Row]:
    rows = []
    for item in data:
        # 每日排名含首次提交时间，累计排名只有题数。
        value = item[verdict]
        score = value[1] if isinstance(value, tuple) else value
        rows.append(Row(item["rank"], item["user"], int(score), item.get("unrated", False)))
    return rows


def fold_rows(rows: list[Row], limit: int = -1) -> list[Row | Omitted]:
    """并列超过五人时保留首尾各两人，Top N 截止位只保留前四人。"""
    result = []
    for rank, group in groupby(rows, key=lambda row: None if row.unrated else row.rank):
        block = list(group)
        cutoff = limit > 0 and rank == limit
        if len(block) <= (4 if cutoff else 5):
            result.extend(block)
            continue
        result.extend(block[:4] if cutoff else block[:2])
        result.append(Omitted(len(block) - 4))
        if not cutoff:
            result.extend(block[-2:])
    return result


def rank_columns(row_count: int, separate_columns: bool) -> int:
    """按折叠后可见行数分栏。"""
    return min(3, 1 + row_count // 15) if separate_columns else 1


def rank_depth(row_count: int, columns: int) -> int:
    """空榜保留一行。"""
    return max(1, (row_count + columns - 1) // columns)


@dataclass(frozen=True)
class Table:
    title: str
    rows: list[Row | Omitted]
    omitted: int
    columns: int

    @cached_property
    def maximum(self) -> int:
        return max((row.value for row in self.rows if isinstance(row, Row)), default=0)

    @cached_property
    def depth(self) -> int:
        return rank_depth(len(self.rows), self.columns)

    @cached_property
    def chunks(self):
        scale = max(1, self.maximum)
        depth = self.depth
        rows = [_rank_row(row, scale) for row in self.rows]
        return [rows[i : i + depth] for i in range(0, len(rows), depth)]


MAX_TABLE_ROWS = 100


def _table(
    title: str,
    data: list[dict],
    separate: bool,
    verdict: str = "Accepted",
    limit: int = -1,
) -> Table:
    rows = rank_rows(data, verdict)
    folded = fold_rows(rows, limit)
    if len(folded) <= MAX_TABLE_ROWS:
        return Table(title, folded, 0, rank_columns(len(folded), separate))
    # 限制图片高度，优先保留计入排名的用户。
    rated = sum(isinstance(row, Row) and not row.unrated for row in folded)
    slots = max(0, MAX_TABLE_ROWS - rated)
    visible = []
    omitted = len(rows)
    for row in folded:
        if isinstance(row, Omitted) or row.unrated:
            if not slots:
                continue
            slots -= 1
        visible.append(row)
        omitted -= row.count if isinstance(row, Omitted) else 1
        if len(visible) == MAX_TABLE_ROWS:
            break
    return Table(title, visible, omitted, rank_columns(len(visible), separate))


def _hourly_slots(hourly):
    """按小时补齐全天数据，保证四个主题的时间轴一致。"""
    return [hourly.get(str(hour), (0, 0)) for hour in range(24)]


def _hourly_series(hourly):
    totals = [count for _, count in hourly]
    passed = [round(rate * count) for rate, count in hourly]
    return {"总提交": totals, "通过": passed} if any(totals) else {}


def _rank_row(row, scale):
    if isinstance(row, Omitted):
        return {"message": f"… 省略 {row.count} 人 …"}
    leader = row.rank == 1 and not row.unrated
    return {
        "message": "",
        "rank": "*" if row.unrated else f"{row.rank:02d}",
        "data": row,
        "leader": leader,
        "normal": not (leader or row.unrated),
        "progress": max(0, row.value) / scale,
    }


class Summary(SimpleNamespace):
    """按 XML 实际读取的字段生成折线或柱形数据。"""

    @cached_property
    def series(self):
        return _hourly_series(self.hourly)

    @cached_property
    def hours(self):
        peak = self.maximum
        return [
            {
                "position": (i + 0.5) / 24,
                "label": f"{i:02}:00" if i % 3 == 0 else "",
                "count": count,
                "rate": rate,
                "rise": -count / peak if peak else 0,
                "peak": count > 0 and count == peak,
            }
            for i, (rate, count) in enumerate(self.hourly)
        ]


def peak_hour(hourly):
    """并列时取最后一个高峰时段和对应的通过率。"""
    hour = max(hourly, key=lambda h: (hourly[h][1], int(h)), default=None)
    if hour is None:
        return 0, 0, 0.0
    rate, count = hourly[hour]
    return int(hour), count, rate


def verdict_counts(counts):
    return [f"{counts[name]}{alias}" for alias, name in ALIAS_MAP.items() if name in counts]


def tied_first(rows):
    return len(rows) > 1 and rows[0]["Accepted"][1] == rows[1]["Accepted"][1]


@dataclass(frozen=True)
class Spotlight:
    label: str
    name: str
    detail: str
    popular: str
    tie: str = ""


def day_label(model):
    if model.mode == "now":
        return "今日"
    return "昨日" if model.target == date.today() - timedelta(days=1) else "当日"


def board_title(model, alias):
    if model.mode == "rank":
        return "当前题数排名"
    if model.mode == "full":
        return ("昨日" if day_label(model) == "昨日" else "往期") + "卷王天梯榜"
    return f"今日当前{'提交' if alias == 'AC' else alias}榜单"


def spotlight(model: BoardModel):
    stats = model.stats
    if not stats:
        return None
    day = day_label(model)
    popular = f"{day}最受欢迎的题目"
    if model.mode == "full" and stats.total_board:
        stamp, solved = stats.total_board[0]["Accepted"]
        tie = ""
        if tied_first(stats.total_board):
            tie = f"并列第一 · {datetime.fromtimestamp(stamp):%H:%M:%S} 率先通过"
        return Spotlight(f"{day}卷王", stats.play_of_the_oj, f"过题 {solved} 道", popular, tie)
    first = stats.first_ac
    if first.verdict == "Accepted":
        return Spotlight(
            f"{day}最速通过",
            first.user.name,
            f"{datetime.fromtimestamp(first.at):%H:%M:%S}",
            popular,
        )
    return Spotlight(f"{day}最速通过", "暂无通过", "", popular)


def highlights(model: BoardModel, tie: str = "") -> list[dict]:
    stats = model.stats
    rows = []
    if not stats or not stats.total_submits:
        return rows

    def add(label, parts):
        if parts:
            items = [part if isinstance(part, tuple) else " ".join(part.split()) for part in parts]
            rows.append({"label": label, "items": items})

    first = stats.first_ac
    if model.mode == "full" and stats.total_board:
        if tie:
            add("卷王判定", [tie])
        add(
            f"{day_label(model)}最速通过",
            [
                f"{datetime.fromtimestamp(first.at):%H:%M:%S}",
                first.user.name,
                first.problem_name,
            ],
        )
    elif first.verdict == "Accepted":
        add("首过题目", [first.problem_name])
    hour, count, rate = peak_hour(stats.hourly_data)
    if count:
        add(
            "提交高峰",
            [f"{hour:02d}:00 – {hour:02d}:59", f"{count} 次提交", f"通过率 {rate:.2%}"],
        )
    add("判题明细", verdict_counts(stats.verdict_data.get("verdicts", {})))
    if model.mode == "full" and stats.top_five:
        # 保留截止位并列，人数过多时限制摘要长度。
        leaders = stats.top_five
        parts = []
        for row in leaders[:10]:
            parts.append((" ".join(row["user"].split()), f" {row['Accepted'][1]} 题"))
        if len(leaders) > len(parts):
            parts.append(f"另有 {len(leaders) - len(parts)} 人并列")
        add("过题 Top 5", parts)
    return rows


def _entries(folded: list[Row | Omitted]):
    """把共用榜单行转换为按可见分值范围缩放的进度条。"""
    scores = [row.value for row in folded if isinstance(row, Row)]
    if not scores:
        return []
    low, high = min(scores), max(scores)

    def fraction(entry):
        return (entry.value - low + 1) / (high - low + 1)

    previous = None
    result = []
    for i, item in enumerate(folded):
        omitted = isinstance(item, Omitted)
        entry = folded[i - 1] if omitted else item
        progress = fraction(entry)
        if omitted and entry.unrated and i + 1 < len(folded):
            progress = (progress + fraction(folded[i + 1])) / 2
        tied = not entry.unrated and previous == entry.rank
        if not entry.unrated:
            previous = entry.rank
        result.append(
            {
                "rank": "…" if omitted else "*" if entry.unrated else str(entry.rank),
                "name": f"省略 {item.count} 人" if omitted else " ".join(str(entry.name).split()),
                "value": "" if omitted else str(entry.value),
                "unrated": entry.unrated,
                "tied": tied,
                "normal": not (entry.unrated or tied),
                "hide_rank": tied and not omitted,
                "dashed": omitted,
                "fraction": progress,
            }
        )
    return result


def _summary(stats, verdict, alias):
    counts = stats.verdict_data.get("verdicts")
    total = stats.total_submits
    if verdict != "Accepted":
        matches = (counts or {}).get(verdict, 0)
        rate = matches / total if total else 0
        label = f"{alias} 占比（{matches} 次）"
    else:
        label, rate = "提交通过率", stats.ac_rate

    def metric(name, number):
        integer, fraction = f"{number:.2f}".split(".")
        return {"label": name, "integer": integer, "suffix": "." + fraction}

    numbers = []
    detail = []
    if verdict == "Accepted":
        if stats.avg_score != -1:
            numbers.append(metric("提交平均分", stats.avg_score))
        if counts is not None and stats.users_submitted != -1:
            parts = verdict_counts(counts)
            intro = f"收到 {stats.users_submitted} 个人的提交"
            detail = [intro + ("，其中包含" if parts else ""), *(p + "," for p in parts[:-1]), *parts[-1:]]
    numbers.append(metric(label, rate * 100))
    return {"total": total, "numbers": numbers, "detail": detail}


def _distribution(hourly):
    if not hourly:
        return {"bars": [], "caption": ""}
    hour, count, rate = peak_hour(hourly)
    bars = []
    for accepted, total in _hourly_slots(hourly):
        fraction = total / count if count else 0
        bars.append({"total": fraction, "accepted": fraction * accepted})
    caption = (
        f"提交高峰时段为 {hour:02d}:00 - {hour:02d}:59. 在 {count} 份提交中，通过率为 {rate * 100:.2f}%."
    )
    return {"bars": bars, "caption": caption}
