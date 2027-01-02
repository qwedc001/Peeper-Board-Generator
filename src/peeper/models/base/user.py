from dataclasses import dataclass


@dataclass
class UserData:
    name: str
    uid: str
    register_at: int
    avatar: str = ""
    status: str = ""
    progress: str = ""
    mail: str = ""
    qq: str = ""
    qq_name: str = ""
    description: str = ""

    def __post_init__(self):
        # 历史快照也有数字 UID。已有字符串的前导零不能丢。
        self.uid = str(self.uid)

    @classmethod
    def from_json(cls, json_data: dict):
        return cls(
            json_data["name"], json_data["uid"], json_data.get("register_at", 0), json_data.get("avatar", "")
        )
