"""一次绑定共用的榜单内容。排名和统计口径与 XML 资源、配色和画布无关。"""

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from functools import cached_property

from peeper.models import BoardModel, BoardStats
from peeper.models.verdict import ALIAS_MAP, VERDICT_ALIASES
from peeper.statistics.ranking import slice_rank_data

from .board_tables import Table, make_table


@dataclass
class BoardContent:
    """缓存仅在当前绑定中生效，重复渲染时从最新模型创建。"""

    model: BoardModel
    separate_columns: bool

    @property
    def alias(self):
        return VERDICT_ALIASES[self.model.verdict]

    @property
    def title(self):
        return board_title(self.model, self.alias)

    def note(self, *, detailed=False):
        """共用数据来源和优先级。详细说明可放在累计表标题下。"""
        model = self.model
        if model.verdict != "Accepted":
            matches, rate = verdict_share(model.stats, model.verdict)
            note = f"{self.alias} · 共 {matches} 次提交"
            return note + (f" · 占全部提交的 {rate:.2%}" if model.stats.total_submits else "")
        if model.fallback_at:
            stamp = f"{model.fallback_at:%Y-%m-%d %H:%M}"
            if detailed and model.mode == "full":
                return f"{day_label(model)}榜单数据过时，当前榜单取自次日本地缓存（{stamp}）"
            return f"累计排名取自次日快照 · {stamp}"
        if model.estimated and model.rankings:
            if detailed and model.mode != "full":
                return '为存在"重复提交往日已AC的题目"条件下的过题数理论值'
            return "累计过题数为估算值"
        return ""

    @cached_property
    def daily(self) -> Table | None:
        model = self.model
        if model.stats is None:
            return None
        rows = model.stats.total_board
        if model.verdict != "Accepted":
            return make_table(
                f"{self.alias} 排行榜", slice_rank_data(rows, 10), self.separate_columns, model.verdict, 10
            )
        title = f"{day_label(model)} OJ 总榜" if model.mode == "full" else "今日过题数"
        return make_table(title, rows, self.separate_columns)

    @cached_property
    def cumulative(self) -> Table | None:
        if self.model.verdict != "Accepted":
            return None
        return make_table("题数排名", self.model.rankings, self.separate_columns, limit=self.model.limit)

    @property
    def tables(self) -> list[Table]:
        return [table for table in (self.daily, self.cumulative) if table is not None]

    @cached_property
    def leaders(self) -> Table:
        return make_table(
            f"{day_label(self.model)}过题数", self.model.stats.top_five, self.separate_columns, limit=5
        )

    @cached_property
    def summary(self):
        return Summary(self.model) if self.model.stats is not None else None


def verdict_share(stats: BoardStats, verdict: str) -> tuple[int, float]:
    """按全部提交计算判题类型占比，不受上榜人数限制。"""
    matches = stats.verdict_data.get("verdicts", {}).get(verdict, 0)
    return matches, matches / stats.total_submits if stats.total_submits else 0


@dataclass
class Summary:
    """不同呈现方式按需读取同一组摘要、时段和首过信息。"""

    model: BoardModel

    @property
    def stats(self):
        return self.model.stats

    @cached_property
    def feature(self):
        return spotlight(self.model)

    @cached_property
    def details(self):
        return highlights(self.model, self.feature.tie)

    @cached_property
    def hourly(self):
        return hourly_slots(self.stats.hourly_data)

    @cached_property
    def maximum(self):
        return peak_hour(self.stats.hourly_data)[1]

    @property
    def peak(self):
        return f"峰值 {self.maximum} 次" if self.maximum else ""

    @property
    def features(self):
        title, users = self.stats.popular_problem
        return [
            self.feature,
            {
                "label": self.feature.popular,
                "detail": f"{users} 人提交" if users else "",
                "name": title or "暂无题目",
            },
        ]

    @property
    def lead(self):
        return {"label": f"{self.feature.label} {self.feature.detail}", "name": self.feature.name}

    @property
    def popular(self):
        title, users = self.stats.popular_problem
        return {"label": f"{self.feature.popular} {users} 人提交", "name": title if users else "暂无提交"}

    @cached_property
    def series(self):
        return hourly_series(self.hourly)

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


def hourly_slots(hourly):
    """按小时补齐全天数据，保证四个主题的时间轴一致。"""
    return [hourly.get(str(hour), (0, 0)) for hour in range(24)]


def hourly_series(hourly):
    totals = [count for _, count in hourly]
    passed = [round(rate * count) for rate, count in hourly]
    return {"总提交": totals, "通过": passed} if any(totals) else {}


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
    tied_at: str = ""

    @property
    def tie(self):
        return f"并列第一 · {self.tied_at} 率先通过" if self.tied_at else ""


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
        tied_at = f"{datetime.fromtimestamp(stamp):%H:%M:%S}" if tied_first(stats.total_board) else ""
        return Spotlight(f"{day}卷王", stats.play_of_the_oj, f"过题 {solved} 道", popular, tied_at)
    first = stats.first_ac
    if first.verdict == "Accepted":
        return Spotlight(
            f"{day}最速通过",
            stats.first_ac_name,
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
                stats.first_ac_name,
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
