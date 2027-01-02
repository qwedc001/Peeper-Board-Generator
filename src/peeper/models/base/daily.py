from dataclasses import asdict, dataclass, field
from datetime import date, datetime

from .ranking import RankingData
from .submission import SubmissionData


@dataclass
class DailyJson:
    """一次出图的数据。展示时附加的来源和估算标记也可随快照保存。"""

    submissions: list[SubmissionData]
    rankings: list[RankingData]
    snapshot_at: datetime | None = None
    fallback_at: datetime | None = None
    estimated: bool = False
    incomplete: bool = False
    stale: bool = False

    @classmethod
    def from_json(cls, json_data: dict):
        return cls(
            submissions=[SubmissionData.from_json(item) for item in json_data["submissions"]],
            rankings=[RankingData.from_json(item) for item in json_data["rankings"]],
            snapshot_at=_timestamp(json_data.get("snapshot_at")),
            fallback_at=_timestamp(json_data.get("fallback_at")),
            estimated=_flag(json_data, "estimated"),
            incomplete=_flag(json_data, "incomplete"),
            stale=_flag(json_data, "stale"),
        )


def _flag(data: dict, key: str) -> bool:
    value = data.get(key, False)
    if type(value) is not bool:
        raise ValueError(f"{key} 应为布尔值")
    return value


def _timestamp(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value) if value is not None else None


@dataclass(frozen=True)
class DailySnapshot:
    """day 是提交所属日。排名读取完成时间与平台实际统计截止点是不同的时间。"""

    day: date
    data: DailyJson
    captured_at: datetime
    ranking_started_at: datetime | None = field(default=None, kw_only=True)
    submissions_through: datetime | None = field(default=None, kw_only=True)
    ranking_cutoff: datetime | None = field(default=None, kw_only=True)
    refresh_batch: str | None = field(default=None, kw_only=True)

    def __post_init__(self):
        if type(self.day) is not date or not isinstance(self.data, DailyJson):
            raise TypeError("快照日期或数据无效")
        if not isinstance(self.captured_at, datetime):
            raise TypeError("快照缺少采集时间")
        for stamp in (self.captured_at, self.ranking_started_at, self.submissions_through, self.ranking_cutoff):
            if stamp is not None and stamp.utcoffset() is None:
                raise ValueError("快照时间需要时区")
        if self.ranking_started_at and self.ranking_started_at > self.captured_at:
            raise ValueError("排名采集时间顺序无效")
        if self.ranking_cutoff and self.ranking_cutoff > self.captured_at:
            raise ValueError("排名截止时间不能晚于采集时间")
        if self.refresh_batch is not None and not isinstance(self.refresh_batch, str):
            raise TypeError("刷新批次无效")

    def to_json(self) -> dict:
        data = asdict(self.data)
        for key in ("snapshot_at", "fallback_at"):
            if data[key] is not None:
                data[key] = data[key].isoformat()
        return {
            "day": self.day.isoformat(),
            "data": data,
            "captured_at": self.captured_at.isoformat(),
            "ranking_started_at": self.ranking_started_at.isoformat() if self.ranking_started_at else None,
            "submissions_through": self.submissions_through.isoformat() if self.submissions_through else None,
            "ranking_cutoff": self.ranking_cutoff.isoformat() if self.ranking_cutoff else None,
            "refresh_batch": self.refresh_batch,
        }

    @classmethod
    def from_json(cls, payload: dict):
        return cls(
            date.fromisoformat(payload["day"]),
            DailyJson.from_json(payload["data"]),
            datetime.fromisoformat(payload["captured_at"]),
            ranking_started_at=_timestamp(payload["ranking_started_at"]),
            submissions_through=_timestamp(payload["submissions_through"]),
            ranking_cutoff=_timestamp(payload["ranking_cutoff"]),
            refresh_batch=payload["refresh_batch"],
        )
