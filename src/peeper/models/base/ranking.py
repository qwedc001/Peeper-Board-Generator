from peeper.models.base.model import Model

from .user import UserData


class RankingData(Model):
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
            user = UserData(
                name=json_data["user_name"], uid=json_data["uid"], register_at=json_data.get("register_at", 0)
            )
        rank = json_data["rank"]
        return cls(user=user, accepted=json_data["accepted"], rank=str(rank) if type(rank) is int else rank, unrated=json_data["unrated"])
