"""榜单和名片的展示字段。UserCardInfo 兼容已经组装好显示内容的调用方。"""

from collections.abc import Iterator, Sequence
from typing import Literal

from pydantic import Field

from peeper.models.base.model import Model
from peeper.statistics.submission import SubmissionSummary


def verdict_percentage(summary: SubmissionSummary, verdict: str) -> str:
    """先将次数乘以 100，再做除法，避免中间结果在舍入边界丢失精度。"""
    if not summary.total:
        return "—"
    return f"{100 * summary.verdicts.get(verdict, 0) / summary.total:.2f}"


class UserCardSection(Model):
    title: str
    lines: list[str]
    verdicts: list[str] | None = None


class UserCardMetric(Model, Sequence[str], frozen=True):
    """角色独立于展示名称，仍可按 (label, value) 解包、索引或转成字典。"""

    label: str
    value: str
    role: Literal["normal", "accepted"] = "normal"

    def __iter__(self):
        return iter((self.label, self.value))

    def __len__(self):
        return 2

    def __getitem__(self, index):
        return (self.label, self.value)[index]


class UserCardInfo(Model):
    platform_name: str
    handle: str
    accent_color: str = ""
    avatar_url: str = ""
    logo_url: str = ""
    data_source: str = ""
    rating: str = ""
    rank: str = ""
    social: list[str] = Field(default_factory=list)
    timeline: list[str] = Field(default_factory=list)
    metrics: list[UserCardMetric | tuple[str, str]] = Field(default_factory=list)
    sections: list[UserCardSection] = Field(default_factory=list)
    accepted_metrics: set[str] | None = None
    missing: bool = False

    def iter_metrics(self) -> Iterator[UserCardMetric]:
        """仅旧二元组使用标签匹配，显式声明的指标始终按自身角色处理。"""
        labels = self.accepted_metrics if self.accepted_metrics is not None else {"通过题目", "AC 率"}
        for item in self.metrics:
            if isinstance(item, UserCardMetric):
                yield item
            else:
                label, value = item
                yield UserCardMetric(label=label, value=value, role="accepted" if label in labels else "normal")
