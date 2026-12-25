"""将共享榜单内容组织为可均衡分栏的文字、进度表和统计区块。"""

from datetime import datetime

from .board_content import (
    BoardContent,
    day_label,
    hourly_slots,
    peak_hour,
    verdict_counts,
    verdict_share,
)
from .board_tables import Omitted, Row, Table


def _section(*, text=None, table=None, stats=None, chart=None):
    return {"text": text, "table": table, "stats": stats, "chart": chart}


def _text(header, title, hint=""):
    return _section(text={"header": header, "title": " ".join(str(title).split()), "hint": hint})


def _ranking(header: str, table: Table, hint=""):
    if table.omitted:
        hint = " · ".join(filter(None, (hint, f"另有 {table.omitted} 人未显示")))
    return _section(
        table={
            "header": header,
            "title": table.title,
            "hint": hint,
            "rows": progress_rows(table.rows),
            "columns": table.columns,
            "top": f"Top {table.limit}th" if table.limit != -1 else "",
        }
    )


def balanced_sections(board: BoardContent):
    """仅决定区块的展示顺序。榜单选择和截断由 BoardContent 统一处理。"""
    model = board.model
    day = day_label(model)
    full = model.mode == "full"
    if model.verdict != "Accepted":
        yield _section(stats=summary_fields(model.stats, model.verdict, board.alias))
        if board.daily.rows:
            yield _ranking("分类型提交榜单", board.daily)
        else:
            yield _text("暂无排行", "当前排行榜为空")
        return

    if board.daily is not None:
        yield from _daily_sections(board, day, full)

    hint = board.note(detailed=True)
    if board.cumulative.rows:
        yield _ranking("训练榜单", board.cumulative, hint)
    elif full:
        yield _text(f"{day}排行榜为空", "暂无排行", hint)
    else:
        yield _text("暂无排行", "当前排行榜为空", hint)
    if full and board.daily.rows:
        yield _ranking("完整榜单", board.daily)


def _daily_sections(board: BoardContent, day: str, full: bool):
    stats = board.model.stats
    rows = board.daily.rows
    if not rows:
        yield _text(f"{day}无AC提交", "记录为空") if full else _text("记录为空", "今日无AC提交")
    elif full:
        feature = board.summary.feature
        tie = f"于 {feature.tied_at} 率先通过，成为卷王中的卷王" if feature.tied_at else ""
        yield _text(feature.label, feature.name, tie)
        yield _ranking("过题数榜单", board.leaders)
    else:
        yield _ranking("过题数榜单", board.daily)

    if rows or stats.total_submits:
        summary = summary_fields(stats, board.model.verdict, board.alias)
        chart = distribution(stats.hourly_data)
        if rows:
            yield _section(stats=summary, chart=chart)
        else:
            yield _section(stats=summary)
            yield _section(chart=chart)
    if rows:
        first = stats.first_ac
        at = datetime.fromtimestamp(first.at)
        yield _text(
            f"{day}最速通过", stats.first_ac_name, f"在 {at:%H:%M:%S} 提交了 {first.problem_name} 并通过."
        )
        if full:
            title, users = stats.popular_problem
            yield _text(f"{day}最受欢迎的题目", title, f"共有 {users} 个人提交本题")


def progress_rows(folded: list[Row | Omitted]):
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
                "uid": "" if omitted else entry.uid,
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


def summary_fields(stats, verdict, alias):
    counts = stats.verdict_data.get("verdicts")
    total = stats.total_submits
    if verdict != "Accepted":
        matches, rate = verdict_share(stats, verdict)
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


def distribution(hourly):
    if not hourly:
        return {"bars": [], "caption": ""}
    hour, count, rate = peak_hour(hourly)
    bars = []
    for accepted, total in hourly_slots(hourly):
        fraction = total / count if count else 0
        bars.append({"total": fraction, "accepted": fraction * accepted})
    caption = (
        f"提交高峰时段为 {hour:02d}:00 - {hour:02d}:59. 在 {count} 份提交中，通过率为 {rate * 100:.2f}%."
    )
    return {"bars": bars, "caption": caption}
