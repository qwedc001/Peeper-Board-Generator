from dataclasses import dataclass
from datetime import datetime

from .ranking import RankingData
from .submission import SubmissionData


@dataclass
class DailyJson:
    """单日快照。后三项由数据源解析缓存时补充，不写回旧格式的 JSON。"""

    submissions: list[SubmissionData]
    rankings: list[RankingData]
    snapshot_at: datetime | None = None
    fallback_at: datetime | None = None
    estimated: bool = False

    @classmethod
    def from_json(cls, json_data: dict):
        return cls(
            submissions=[SubmissionData.from_json(item) for item in json_data["submissions"]],
            rankings=[RankingData.from_json(item) for item in json_data["rankings"]],
        )
