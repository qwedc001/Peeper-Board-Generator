from dataclasses import dataclass

from .user import UserData


@dataclass
class SubmissionData:
    user: UserData
    score: int
    verdict: str
    problem_id: str | int | None
    problem_name: str
    at: float

    @property
    def problem_key(self) -> tuple[str, str]:
        """旧快照缺少题号时用题名近似识别，题名与正式题号分开计数。"""
        if self.problem_id in (None, ""):
            return "title", self.problem_name
        return "id", str(self.problem_id)

    @classmethod
    def from_json(cls, json_data: dict):
        return cls(
            UserData.from_json(json_data["user"]),
            json_data["score"],
            json_data["verdict"],
            json_data.get("problem_id", ""),
            json_data["problem_name"],
            json_data["at"],
        )
