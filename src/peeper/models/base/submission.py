from peeper.models.base.model import Model

from .user import UserData


class SubmissionData(Model, allow_inf_nan=False):
    user: UserData
    score: int | float
    verdict: str
    problem_id: str | int | None
    problem_name: str
    at: int | float

    @property
    def problem_key(self) -> tuple[str, str]:
        """旧快照缺少题号时用题名近似识别，题名与正式题号分开计数。"""
        if self.problem_id in (None, ""):
            return "title", self.problem_name
        return "id", str(self.problem_id)

    @classmethod
    def from_json(cls, json_data: dict):
        return cls(
            user=UserData.from_json(json_data["user"]),
            score=json_data["score"],
            verdict=json_data["verdict"],
            problem_id=json_data.get("problem_id", ""),
            problem_name=json_data["problem_name"],
            at=json_data["at"],
        )
