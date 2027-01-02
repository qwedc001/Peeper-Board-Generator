from dataclasses import dataclass, fields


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
        values = {item.name: json_data[item.name] for item in fields(cls) if item.name in json_data}
        values.setdefault("register_at", 0)
        return cls(**values)
