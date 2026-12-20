from datetime import datetime

from .ranking import RankingData
from .submission import SubmissionData


class DailyJson:
    snapshot_at: datetime | None = None
    fallback_at: datetime | None = None
    estimated: bool = False

    def __init__(self, submissions: list[SubmissionData], rankings: list[RankingData]):
        self.submissions = submissions
        self.rankings = rankings

    @classmethod
    def from_json(cls, json_data: dict):
        return DailyJson([SubmissionData.from_json(item) for item in json_data['submissions']],
                         [RankingData.from_json(item) for item in json_data['rankings']])
