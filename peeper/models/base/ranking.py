from dataclasses import dataclass

from .user import UserData


@dataclass
class RankingData:
    user: UserData
    accepted: str
    rank: str
    unrated: bool

    @property
    def uid(self) -> str:
        return self.user.uid

    @property
    def user_name(self) -> str:
        return self.user.name

    @classmethod
    def from_json(cls, json_data: dict):
        # 旧排名将用户名和 UID 平铺在每一行。
        if "user" in json_data:
            user = UserData.from_json(json_data["user"])
        else:
            user = UserData(json_data["user_name"], json_data["uid"], json_data.get("register_at", 0))
        return cls(user, json_data["accepted"], json_data["rank"], json_data["unrated"])
