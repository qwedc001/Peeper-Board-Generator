"""将 UserCardInfo 转换为 UserCardView 使用的个人资料、指标和提交记录。"""

import random
from dataclasses import dataclass
from math import ceil

import easy_pixie
from easy_pixie import (
    DataProvider,
    GradientColor,
    change_alpha,
    darken_color,
    hex_to_color,
    lighten_color,
)

from peeper.models import UserCardInfo

from . import canvas_width
from .footer_provider import FooterProvider


class UserCardProvider(DataProvider):
    """将 UserCardInfo 转换为 UserCardView 的绑定数据，保留原始 info 供 XML 读取。"""

    def __init__(self, info: UserCardInfo, resources: dict):
        self.info = info
        self.resources = resources

    def provide(self) -> dict:
        info = self.info
        props = self.resources
        data = {
            "info": info,
            "footer": FooterProvider(info.data_source or info.platform_name).provide(),
        }
        if props.get("string.flow") == "balanced":
            data.update(_balanced_card(info), width=int(props.get("dimen.cardWidth", 1472)))
        else:
            data["width"] = canvas_width(props)
            data.update(prepare_card(info))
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
    accepted = info.accepted_metrics
    if accepted is None:
        accepted = {"AC 率", "通过题目"}
    metrics = [_metric(k, v, accepted=k in accepted) for k, v in info.metrics]
    return {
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


def _is_vivid(hex_str: str) -> bool:
    color = hex_to_color(hex_str)
    max_channel, min_channel = max(color.r, color.g, color.b), min(color.r, color.g, color.b)
    return (
        0.299 * color.r + 0.587 * color.g + 0.114 * color.b < 0.8
        and max_channel > 0
        and (max_channel - min_channel) / max_channel >= 0.15
    )


def _pick_theme_color() -> tuple[str, str]:
    """随机取一个足够鲜艳的渐变色作为主题色"""
    for _ in range(12):
        picked = easy_pixie.pick_gradient_color()
        vivid_colors = [color for color in picked.color_list if isinstance(color, str) and _is_vivid(color)]
        if vivid_colors:
            return random.choice(vivid_colors), picked.name
    return "#2F80ED", "Fallback"


def _balanced_card(info):
    """名片配色与指标。"""
    base, palette = _pick_theme_color()
    accent = hex_to_color(info.accent_color or base)
    color = darken_color(accent, 0.32)
    metrics = info.metrics
    if info.rank and not info.rating:
        metrics = [("排名", info.rank), *metrics]
    n = len(metrics)
    columns = n if n <= 4 else 3 if n % 3 == 0 else 4
    return {
        "gradient": GradientColor(["#fcfcfc", lighten_color(accent, 0.3)], [0.0, 1.0], palette),
        "accent": color,
        "ring": change_alpha(accent, 88),
        "bar": change_alpha(accent, 108),
        "panel": change_alpha(accent, 36),
        "pill": change_alpha(accent, 48),
        "rank_ink": darken_color(accent, 0.5),
        "platform": f"{info.platform_name} ID",
        "social": " · ".join(info.social),
        "timeline": " · ".join(info.timeline),
        "metrics": [{"label": k, "value": v} for k, v in metrics],
        "columns": columns,
    }
