from datetime import date, datetime, time, timedelta
from enum import StrEnum

from peeper.models.base.model import Model

from .ranking import RankingData
from .submission import SubmissionData


class DailyJson(Model):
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
            estimated=json_data.get("estimated", False),
            incomplete=json_data.get("incomplete", False),
        )


def _timestamp(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value) if value is not None else None


def _validate_snapshot_data(data: dict) -> None:
    """持久化比外部导入更严格，不允许数字 UID 或缺少必填字段。"""
    for key in ("submissions", "rankings"):
        for row in data[key]:
            uid = row["user"]["uid"]
            if not isinstance(uid, str) or not uid.strip():
                raise ValueError("快照中的用户信息无效")
    for row in data["rankings"]:
        accepted = row["accepted"]
        if not isinstance(accepted, str) or not accepted.isascii() or not accepted.isdecimal():
            raise ValueError("快照中的排名无效")
        int(accepted)  # 同时检查解释器允许的整数长度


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


class DailySnapshot(Model, frozen=True):
    """一个业务日的提交和排名。旧 data/ 导入的排名没有可靠采集时间。"""

    day: date
    submissions: list[SubmissionData]
    rankings: list[RankingData]
    captured_at: datetime | None
    coverage: SubmissionCoverage = SubmissionCoverage.CURRENT
    day_start: datetime | None = None
    day_end: datetime | None = None
    refresh_batch: str | None = None

    def model_post_init(self, context):
        if self.day_start is None and self.day_end is None:
            start, end = local_day_bounds(self.day)
            object.__setattr__(self, "day_start", start)
            object.__setattr__(self, "day_end", end)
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

    def to_daily(self) -> DailyJson:
        if self.captured_at is None:
            return DailyJson(
                submissions=self.submissions, rankings=self.rankings, estimated=bool(self.rankings), incomplete=True
            )
        fallback = self.captured_at >= self.day_end
        incomplete = self.coverage == SubmissionCoverage.PARTIAL or (
            self.coverage == SubmissionCoverage.CURRENT and self.day < date.today()
        )
        return DailyJson(
            submissions=self.submissions, rankings=self.rankings, incomplete=incomplete,
            snapshot_at=None if fallback else self.captured_at.astimezone(),
            fallback_at=self.captured_at.astimezone() if fallback else None,
        )

    def validated_copy(self) -> "DailySnapshot":
        """排名与提交可修改，写入两个后端前都从当前值重新校验并隔离副本。"""
        payload = self.model_dump(warnings="error")
        _validate_snapshot_data(payload)
        return type(self).model_validate(payload)

    def to_json(self) -> dict:
        payload = self.validated_copy().model_dump()
        for key in ("day", "day_start", "day_end"):
            payload[key] = payload[key].isoformat()
        payload["captured_at"] = self.captured_at.isoformat() if self.captured_at else None
        return payload

    @classmethod
    def from_json(cls, payload: dict):
        _validate_snapshot_data(payload)
        # v2 允许平台附加字段。只在读取已有快照时忽略它们。
        return cls.model_validate(dict(
            day=date.fromisoformat(payload["day"]),
            submissions=payload["submissions"],
            rankings=payload["rankings"],
            captured_at=_timestamp(payload["captured_at"]),
            coverage=SubmissionCoverage(payload["coverage"]),
            day_start=datetime.fromisoformat(payload["day_start"]),
            day_end=datetime.fromisoformat(payload["day_end"]),
            refresh_batch=payload["refresh_batch"],
        ), extra="ignore")
