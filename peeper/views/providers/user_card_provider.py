"""将 UserCardInfo 转换为 UserCardView 使用的个人资料、指标和提交记录。"""

from collections.abc import Mapping
from dataclasses import dataclass
from math import ceil

from easy_pixie import DataProvider

from peeper.models import UserCardInfo

from . import canvas_width
from .footer_provider import FooterProvider
from .palette import card_palette


class UserCardProvider(DataProvider):
    """将 UserCardInfo 转换为 UserCardView 的绑定数据，保留原始 info 供 XML 读取。"""

    def __init__(self, info: UserCardInfo, resources: Mapping[str, str]):
        self.info = info
        self.resources = resources

    def provide(self) -> dict:
        info = self.info
        props = self.resources
        data = prepare_card(info)
        data["info"] = info
        data["footer"] = FooterProvider(data["source"]).provide()
        data["width"] = int(props["dimen.cardWidth"]) if "dimen.cardWidth" in props else canvas_width(props)
        if props.get("string.cardPalette") == "gradient":
            data.update(card_palette(info.accent_color))
        return data


def _metric(label, value, *, featured=False, accepted=False):
    return {
        "label": label,
        "value": value,
        "featured": featured,
        "accepted": accepted,
        "normal": not (featured or accepted),
    }


def section_data(section):
    verdicts = section.verdicts
    paragraphs, events = [], []
    for i, line in enumerate(section.lines):
        if not line.strip():
            continue
        if verdicts is None:
            paragraphs.append(line)
        else:
            events.append({"text": line, "accepted": i < len(verdicts) and verdicts[i] == "Accepted"})
    return {"title": section.title, "events": events, "paragraphs": paragraphs}


def prepare_card(info):
    source = info.data_source or info.platform_name
    scores = [
        _metric(label, value, featured=True)
        for label, value in (("Rating", info.rating), ("排名", info.rank))
        if value
    ]
    metrics = [_metric(m.label, m.value, accepted=m.role == "accepted") for m in info.iter_metrics()]
    grid = metrics
    if info.rank and not info.rating:
        grid = [_metric("排名", info.rank, featured=True), *metrics]
    n = len(grid)
    return {
        "metrics": grid,
        "columns": n if n <= 4 else 3 if n % 3 == 0 else 4,
        "platform_id": f"{info.platform_name} ID",
        "social": " · ".join(info.social),
        "timeline": " · ".join(info.timeline),
        "source": source,
        "platform": info.platform_name if source != info.platform_name else "",
        "platform_title": info.platform_name or "选手名片",
        "initial": "?" if info.missing else info.handle.strip()[:1] or "?",
        "badges": " · ".join(f"{s['label']} {s['value']}" for s in scores),
        "notes": [" · ".join(group) for group in (info.timeline, info.social) if group],
        "card": CardContent(info, metrics, scores),
    }


@dataclass
class CardContent:
    """按 XML 实际读取的字段组织名片内容。"""

    info: UserCardInfo
    metrics: list
    scores: list

    @property
    def metric_rows(self):
        return [self.metrics[i : i + 4] for i in range(0, len(self.metrics), 4)]

    @property
    def balanced_rows(self):
        start = 0
        for remaining in range(ceil(len(self.metrics) / 4), 0, -1):
            count = ceil((len(self.metrics) - start) / remaining)
            yield self.metrics[start : start + count]
            start += count

    @property
    def panels(self):
        for group in [self.scores, *self.metric_rows]:
            if group:
                single = len(group) == 1
                yield {"gauge": group[0] if single else None, "items": [] if single else group}

    @property
    def sections(self):
        return [section_data(s) for s in self.info.sections]

    @property
    def nonempty_sections(self):
        for section in self.info.sections:
            if lines := [line for line in section.lines if line]:
                yield {"title": section.title, "lines": lines}

    @property
    def blocks(self):
        blocks = [(s.title, s.lines) for s in self.info.sections]
        if self.info.social:
            blocks.append(("联系方式", self.info.social))
        return [{"number": i, "title": k, "lines": v} for i, (k, v) in enumerate(blocks, 1)]
