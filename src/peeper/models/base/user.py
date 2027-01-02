from pydantic import field_validator

from .model import Model


class UserData(Model):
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

    @field_validator("uid", mode="before")
    @classmethod
    def normalize_uid(cls, value):
        # 历史快照也有数字 UID。已有字符串的前导零不能丢。
        return str(value) if type(value) is int else value

    @classmethod
    def from_json(cls, json_data: dict):
        values = {k: json_data[k] for k in cls.model_fields if k in json_data}
        values.setdefault("register_at", 0)
        return cls(**values)
