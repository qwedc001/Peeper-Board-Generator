"""Shared facts for the daily summary, independent of theme colours and artwork."""

from dataclasses import dataclass
from datetime import date, datetime, timedelta

from peeper.models import BoardModel
from peeper.models.verdict import ALIAS_MAP
from peeper.views.fonts import DEFAULT, Font


def peak_hour(hourly):
    """Use the last busiest hour, keeping its own acceptance rate on ties."""
    hour = max(hourly, key=lambda h: (hourly[h][1], int(h)), default=None)
    if hour is None:
        return 0, 0, 0.0
    rate, count = hourly[hour]
    return int(hour), count, rate


def verdict_counts(counts):
    return [
        f"{counts[name]}{alias}" for alias, name in ALIAS_MAP.items() if name in counts
    ]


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
        return Spotlight(
            f"{day}卷王", stats.play_of_the_oj, f"过题 {solved} 道", popular, tie
        )
    first = stats.first_ac
    if first.verdict == "Accepted":
        return Spotlight(
            f"{day}最速通过",
            first.user.name,
            f"{datetime.fromtimestamp(first.at):%H:%M:%S}",
            popular,
        )
    return Spotlight(f"{day}最速通过", "暂无通过", "", popular)


@dataclass(frozen=True)
class Highlights:
    rows: list[tuple[str, str]]

    @property
    def height(self):
        return 46 * len(self.rows) + 20 if self.rows else 0

    def draw(self, canvas, x, y, label_color, value_color):
        for label, value in self.rows:
            canvas.text(x, y, label, 26, label_color, "B")
            canvas.text(x + 184, y, value, 26, value_color)
            y += 46


def highlights(model: BoardModel, width: int, fonts: Font = DEFAULT) -> Highlights:
    stats = model.stats
    rows = []
    if not stats or not stats.total_submits:
        return Highlights(rows)
    available = width - 184

    def add(label, parts):
        line = ""
        for part in parts:
            part = " ".join(part.split())
            candidate = f"{line} · {part}" if line else part
            if line and (
                len(candidate) > 256
                or fonts.layout(candidate, "M", 26).width > available
            ):
                rows.append((label, line))
                label, line = "", ""
            line = (
                f"{line} · {part}"
                if line
                else fonts.fit(part, "M", 26, available)[0].text
            )
        if line:
            rows.append((label, line))

    first = stats.first_ac
    day = day_label(model)
    if model.mode == "full" and stats.total_board:
        tie = spotlight(model).tie
        if tie:
            add("卷王判定", [tie])
        add(
            f"{day}最速通过",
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
        # Include ties at the cutoff. Bound the summary for mass ties.
        leaders = stats.top_five
        parts = []
        for row in leaders[:10]:
            name = fonts.fit(
                " ".join(row["user"].split()),
                "M",
                26,
                available - 240,
                middle_ellipsis=True,
            )[0].text
            parts.append(f"{name} {row['Accepted'][1]} 题")
        if len(leaders) > len(parts):
            parts.append(f"另有 {len(leaders) - len(parts)} 人并列")
        add("过题 Top 5", parts)
    return Highlights(rows)
