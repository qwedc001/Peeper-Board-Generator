"""名片展示属性，统计仅使用当日记录。"""

import re
from datetime import datetime
from functools import cached_property

from peeper.models.base import UserProfileData
from peeper.models.base.model import Model
from peeper.statistics.submission import SubmissionSummary, summarize

from .fields import UserCardMetric, UserCardSection, verdict_percentage


class UserCardViewDataModel(Model, frozen=True):
    data: UserProfileData

    @cached_property
    def summary(self) -> SubmissionSummary:
        return summarize(self.data.submissions)

    @property
    def handle(self) -> str:
        return self.data.user.name

    @property
    def avatar_url(self) -> str:
        return self.data.user.avatar

    @property
    def platform_name(self) -> str:
        return self.data.platform_name

    @property
    def data_source(self) -> str:
        return self.data.data_source or self.platform_name

    @property
    def logo_url(self) -> str:
        return self.data.logo_url

    @property
    def rating(self) -> str:
        return str(self.data.rating) if self.data.rating is not None else ""

    @property
    def rank(self) -> str:
        return f"No. {self.data.rank}" if self.data.rank is not None else ""

    @property
    def social(self) -> list[str]:
        user = self.data.user
        return [
            f"{label} {value.strip()}"
            for label, value in (("邮箱", user.mail), ("QQ", user.qq))
            if value and value.strip()
        ]

    @property
    def timeline(self) -> list[str]:
        user = self.data.user
        status = re.sub(r"^UID:\s*", "UID ", user.status.strip())
        return [re.sub(r"[,，]\s*", " · ", status)] if status else [f"UID {user.uid}"]

    @cached_property
    def metrics(self) -> tuple[UserCardMetric, ...]:
        average = self.summary.average_score
        rate = verdict_percentage(self.summary, "Accepted")
        solved = str(self.data.solved) if self.data.solved is not None else "—"
        return (
            UserCardMetric(label="通过题目", value=solved, role="accepted"),
            UserCardMetric(label="今日提交", value=str(self.summary.total)),
            UserCardMetric(label="平均分数", value=f"{average:.2f}" if average is not None else "—"),
            UserCardMetric(label="AC 率", value=rate, role="accepted"),
        )

    @cached_property
    def sections(self) -> list[UserCardSection]:
        recent = self.data.recent_submissions
        sections = []
        if recent:
            lines = [
                f"{s.problem_name} · {s.verdict} · {s.score} 分 · {datetime.fromtimestamp(s.at):%y/%m/%d %H:%M}"
                for s in recent
            ]
            sections.append(UserCardSection(title="最近提交", lines=lines, verdicts=[s.verdict for s in recent]))
        description = [line.strip() for line in self.data.user.description.splitlines() if line.strip()]
        if description:
            sections.append(UserCardSection(title="用户描述", lines=description))
        return sections
