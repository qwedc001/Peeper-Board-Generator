from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field
from typing import Literal


class UserData:
    def __init__(self, name: str, uid: str | int, register_at: int, avatar: str = ""):
        self.name = name
        # 兼容 JSON 中的数值 UID，字符串 UID 保留前导零。
        self.uid = str(uid) if isinstance(uid, int) else uid
        self.register_at = register_at
        self.avatar = avatar
        self.status = ""
        self.progress = ""
        self.mail = ""
        self.qq = ""
        self.qq_name = ""
        self.description = ""

    @classmethod
    def from_json(cls, json_data: dict):
        # 兼容历史数据：旧 json 中 user 没有 register_at / avatar，按 0 / 空处理
        return UserData(json_data['name'], json_data['uid'],
                        json_data.get('register_at', 0),
                        json_data.get('avatar', ''))


@dataclass
class UserCardSection:
    title: str
    lines: list[str]
    verdicts: list[str] | None = None


@dataclass(frozen=True)
class UserCardMetric(Sequence[str]):
    """角色独立于展示名称，仍可按 (label, value) 解包、索引或转成字典。"""

    label: str
    value: str
    role: Literal["normal", "accepted"] = "normal"

    def __len__(self):
        return 2

    def __getitem__(self, index):
        return (self.label, self.value)[index]


@dataclass
class UserCardInfo:
    platform_name: str
    handle: str
    accent_color: str = ""
    avatar_url: str = ""
    logo_url: str = ""
    data_source: str = ""
    rating: str = ""
    rank: str = ""
    social: list[str] = field(default_factory=list)
    timeline: list[str] = field(default_factory=list)
    metrics: list[UserCardMetric | tuple[str, str]] = field(default_factory=list)
    sections: list[UserCardSection] = field(default_factory=list)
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
                yield UserCardMetric(label, value, role="accepted" if label in labels else "normal")
