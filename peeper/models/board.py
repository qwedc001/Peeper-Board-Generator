from dataclasses import dataclass
from datetime import date, datetime

from .submission import SubmissionData


@dataclass
class BoardStats:
    play_of_the_oj: str
    top_five: list[dict]
    total_board: list[dict]
    total_submits: int
    first_ac: SubmissionData
    verdict_data: dict
    avg_score: float
    ac_rate: float
    hourly_data: dict
    popular_problem: tuple[str, int]
    users_submitted: int
    first_ac_name: str = ""

    def __post_init__(self):
        if not self.first_ac_name:
            self.first_ac_name = self.first_ac.user.name

    @property
    def play_of_the_oj_uid(self) -> str | None:
        return self.total_board[0].get("uid") if self.total_board else None


@dataclass
class BoardModel:
    mode: str
    target: date
    stats: BoardStats | None
    rankings: list[dict]
    verdict: str
    limit: int
    snapshot_at: datetime | None
    fallback_at: datetime | None
    estimated: bool
