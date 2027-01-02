from dataclasses import asdict, dataclass, field
from datetime import date, datetime, time, timedelta
from math import isfinite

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
        for key in ("submissions", "rankings"):
            if not isinstance(json_data[key], list):
                raise ValueError(f"{key} 应为数组")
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


def _validate_snapshot_data(data: dict) -> None:
    """存储格式仅接受完整记录，避免宽松的旧数据导入把损坏的快照转换成有效值。"""
    for key in ("estimated", "incomplete", "stale"):
        if type(data[key]) is not bool:
            raise ValueError(f"{key} 应为布尔值")
    for key in ("submissions", "rankings"):
        if not isinstance(data[key], list):
            raise ValueError(f"{key} 应为数组")
        for row in data[key]:
            user = row["user"]
            if (not isinstance(user["uid"], str) or not user["uid"].strip()
                    or not isinstance(user["name"], str) or type(user["register_at"]) is not int):
                raise ValueError("快照中的用户信息无效")
            if key == "rankings":
                count = row["accepted"]
                if (not isinstance(count, str) or not count.isascii() or not count.isdecimal()
                        or not isinstance(row["rank"], str) or type(row["unrated"]) is not bool):
                    raise ValueError("快照中的排名无效")
                int(count)  # 同时检查解释器允许的整数长度
            else:
                if (not isinstance(row["verdict"], str) or not isinstance(row["problem_name"], str)
                        or type(row["problem_id"]) not in (int, str, type(None))):
                    raise ValueError("快照中的提交信息无效")
                for field_name in ("at", "score"):
                    value = row[field_name]
                    if type(value) not in (int, float) or not isfinite(value):
                        raise ValueError(f"{field_name} 应为有限数值")


def local_day_bounds(day: date) -> tuple[datetime, datetime]:
    # 夏令时切换时，一天可能只有 23 小时或长达 25 小时，两个日界需独立解析。
    return (
        datetime.combine(day, time.min).astimezone(),
        datetime.combine(day + timedelta(days=1), time.min).astimezone(),
    )


@dataclass(frozen=True)
class DailySnapshot:
    """day 是提交所属日。排名读取完成时间与平台实际统计截止点是不同的时间。"""

    day: date
    data: DailyJson
    captured_at: datetime
    day_start: datetime | None = field(default=None, kw_only=True)
    day_end: datetime | None = field(default=None, kw_only=True)
    ranking_started_at: datetime | None = field(default=None, kw_only=True)
    submissions_through: datetime | None = field(default=None, kw_only=True)
    ranking_cutoff: datetime | None = field(default=None, kw_only=True)
    refresh_batch: str | None = field(default=None, kw_only=True)

    def __post_init__(self):
        if type(self.day) is not date or not isinstance(self.data, DailyJson):
            raise TypeError("快照日期或数据无效")
        if not isinstance(self.captured_at, datetime):
            raise TypeError("快照缺少采集时间")
        if self.day_start is None and self.day_end is None:
            start, end = local_day_bounds(self.day)
            object.__setattr__(self, "day_start", start)
            object.__setattr__(self, "day_end", end)
        if self.day_start is None or self.day_end is None:
            raise ValueError("快照需同时记录业务日起止")
        for stamp in (
            self.day_start, self.day_end, self.captured_at, self.ranking_started_at,
            self.submissions_through, self.ranking_cutoff,
        ):
            if stamp is not None and stamp.utcoffset() is None:
                raise ValueError("快照时间需要时区")
        if (self.day_start.date() != self.day or self.day_end.date() != self.day + timedelta(days=1)
                or self.day_start >= self.day_end):
            raise ValueError("快照日界与业务日不符")
        if self.ranking_started_at and self.ranking_started_at > self.captured_at:
            raise ValueError("排名采集时间顺序无效")
        if self.ranking_cutoff and self.ranking_cutoff > self.captured_at:
            raise ValueError("排名截止时间不能晚于采集时间")
        if self.refresh_batch is not None and not isinstance(self.refresh_batch, str):
            raise TypeError("刷新批次无效")

    def to_json(self) -> dict:
        data = asdict(self.data)
        _validate_snapshot_data(data)
        for key in ("snapshot_at", "fallback_at"):
            if data[key] is not None:
                data[key] = data[key].isoformat()
        return {
            "day": self.day.isoformat(),
            "day_start": self.day_start.isoformat(),
            "day_end": self.day_end.isoformat(),
            "data": data,
            "captured_at": self.captured_at.isoformat(),
            "ranking_started_at": self.ranking_started_at.isoformat() if self.ranking_started_at else None,
            "submissions_through": self.submissions_through.isoformat() if self.submissions_through else None,
            "ranking_cutoff": self.ranking_cutoff.isoformat() if self.ranking_cutoff else None,
            "refresh_batch": self.refresh_batch,
        }

    @classmethod
    def from_json(cls, payload: dict):
        _validate_snapshot_data(payload["data"])
        return cls(
            date.fromisoformat(payload["day"]),
            DailyJson.from_json(payload["data"]),
            datetime.fromisoformat(payload["captured_at"]),
            day_start=datetime.fromisoformat(payload["day_start"]),
            day_end=datetime.fromisoformat(payload["day_end"]),
            ranking_started_at=_timestamp(payload["ranking_started_at"]),
            submissions_through=_timestamp(payload["submissions_through"]),
            ranking_cutoff=_timestamp(payload["ranking_cutoff"]),
            refresh_batch=payload["refresh_batch"],
        )
