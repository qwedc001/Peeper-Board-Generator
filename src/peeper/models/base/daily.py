from dataclasses import KW_ONLY, asdict, dataclass
from datetime import date, datetime, time, timedelta
from enum import StrEnum
from math import isfinite

from .ranking import RankingData
from .submission import SubmissionData


@dataclass
class DailyJson:
    """查询或渲染结果。来源和估算标记在取榜时生成。"""

    submissions: list[SubmissionData]
    rankings: list[RankingData]
    snapshot_at: datetime | None = None
    fallback_at: datetime | None = None
    estimated: bool = False
    incomplete: bool = False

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
        )


def _flag(data: dict, key: str) -> bool:
    value = data.get(key, False)
    if type(value) is not bool:
        raise ValueError(f"{key} 应为布尔值")
    return value


def _timestamp(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value) if value is not None else None


def validate_snapshot_ranking(accepted: str, rank: str, unrated: bool) -> None:
    if (not isinstance(accepted, str) or not accepted.isascii() or not accepted.isdecimal()
            or not isinstance(rank, str) or type(unrated) is not bool):
        raise ValueError("快照中的排名无效")
    int(accepted)  # 同时检查解释器允许的整数长度


def _validate_snapshot_data(data: dict) -> None:
    """存储格式仅接受完整记录，避免宽松的旧数据导入把损坏的快照转换成有效值。"""
    for key in ("submissions", "rankings"):
        if not isinstance(data[key], list):
            raise ValueError(f"{key} 应为数组")
        for row in data[key]:
            user = row["user"]
            if (not isinstance(user["uid"], str) or not user["uid"].strip()
                    or not isinstance(user["name"], str) or type(user["register_at"]) is not int):
                raise ValueError("快照中的用户信息无效")

    for row in data["rankings"]:
        validate_snapshot_ranking(row["accepted"], row["rank"], row["unrated"])

    for row in data["submissions"]:
        if (not isinstance(row["verdict"], str) or not isinstance(row["problem_name"], str)
                or type(row["problem_id"]) not in (int, str, type(None))):
            raise ValueError("快照中的提交信息无效")
        for key in ("at", "score"):
            if type(row[key]) not in (int, float) or not isfinite(row[key]):
                raise ValueError(f"{key} 应为有限数值")


def local_day_bounds(day: date) -> tuple[datetime, datetime]:
    # 夏令时切换时，一天可能只有 23 小时或长达 25 小时，两个日界需独立解析。
    return (
        datetime.combine(day, time.min).astimezone(),
        datetime.combine(day + timedelta(days=1), time.min).astimezone(),
    )


class SubmissionCoverage(StrEnum):
    CURRENT = "current"    # 当日已查到本次请求时刻
    COMPLETE = "complete"  # 跨日后已补齐
    PARTIAL = "partial"    # 分页提前终止，或旧数据的覆盖范围未知


@dataclass(frozen=True)
class DailySnapshot:
    """一个业务日的提交和排名。旧 data/ 导入的排名没有可靠采集时间。"""

    day: date
    submissions: list[SubmissionData]
    rankings: list[RankingData]
    captured_at: datetime | None
    coverage: SubmissionCoverage = SubmissionCoverage.CURRENT
    _: KW_ONLY
    day_start: datetime | None = None
    day_end: datetime | None = None
    refresh_batch: str | None = None

    def __post_init__(self):
        if self.day_start is None and self.day_end is None:
            start, end = local_day_bounds(self.day)
            object.__setattr__(self, "day_start", start)
            object.__setattr__(self, "day_end", end)
        if type(self.day) is not date or not isinstance(self.coverage, SubmissionCoverage):
            raise TypeError("快照日期或提交覆盖状态无效")
        if self.captured_at is None and (self.coverage != SubmissionCoverage.PARTIAL or self.refresh_batch is not None):
            raise ValueError("缺少采集时间的旧榜单不能作为完整快照或刷新基线")
        stamps = [self.day_start, self.day_end]
        if self.captured_at is not None:
            stamps.append(self.captured_at)
        for stamp in stamps:
            if not isinstance(stamp, datetime) or stamp.utcoffset() is None:
                raise ValueError("快照时间需要时区")
        if (self.day_start.date() != self.day or self.day_end.date() != self.day + timedelta(days=1)
                or self.day_start >= self.day_end):
            raise ValueError("快照日界与业务日不符")
        if self.refresh_batch is not None and not isinstance(self.refresh_batch, str):
            raise TypeError("刷新批次无效")

    def to_daily(self) -> DailyJson:
        if self.captured_at is None:
            return DailyJson(self.submissions, self.rankings, estimated=bool(self.rankings), incomplete=True)
        fallback = self.captured_at >= self.day_end
        incomplete = self.coverage == SubmissionCoverage.PARTIAL or (
            self.coverage == SubmissionCoverage.CURRENT and self.day < date.today()
        )
        return DailyJson(
            self.submissions, self.rankings, incomplete=incomplete,
            snapshot_at=None if fallback else self.captured_at.astimezone(),
            fallback_at=self.captured_at.astimezone() if fallback else None,
        )

    def to_json(self) -> dict:
        payload = asdict(self)
        _validate_snapshot_data(payload)
        for key in ("day", "day_start", "day_end"):
            payload[key] = payload[key].isoformat()
        payload["captured_at"] = self.captured_at.isoformat() if self.captured_at else None
        return payload

    @classmethod
    def from_json(cls, payload: dict):
        _validate_snapshot_data(payload)
        return cls(
            date.fromisoformat(payload["day"]),
            [SubmissionData.from_json(row) for row in payload["submissions"]],
            [RankingData.from_json(row) for row in payload["rankings"]],
            _timestamp(payload["captured_at"]),
            SubmissionCoverage(payload["coverage"]),
            day_start=datetime.fromisoformat(payload["day_start"]),
            day_end=datetime.fromisoformat(payload["day_end"]),
            refresh_batch=payload["refresh_batch"],
        )
