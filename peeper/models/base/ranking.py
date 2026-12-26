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
    def from_json(cls, row: dict):
        # 旧排名将用户名和 UID 平铺在每一行。
        if "user" in row:
            user = UserData.from_json(row["user"])
        else:
            user = UserData(row["user_name"], row["uid"], row.get("register_at", 0))
        return cls(user, row["accepted"], row["rank"], row["unrated"])
