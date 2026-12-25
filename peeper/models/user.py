from dataclasses import dataclass, field


class UserData:
    def __init__(self, name: str, uid: str, register_at: int, avatar: str = ""):
        self.name = name
        self.uid = uid
        self.register_at = register_at
        self.avatar = avatar
        self.status = ""
        self.progress = ""
        self.mail = ""
        self.qq = ""
        self.qq_name = ""
        self.description = ""

    @classmethod
    def from_json(cls, json_data: dict):
        # 兼容历史数据：旧 json 中 user 没有 register_at / avatar，按 0 / 空处理
        return UserData(json_data['name'], json_data['uid'],
                        json_data.get('register_at', 0),
                        json_data.get('avatar', ''))


@dataclass
class UserCardSection:
    title: str
    lines: list[str]
    verdicts: list[str] | None = None


@dataclass
class UserCardInfo:
    platform_name: str
    handle: str
    accent_color: str = ""
    avatar_url: str = ""
    logo_url: str = ""
    data_source: str = ""
    rating: str = ""
    rank: str = ""
    social: list[str] = field(default_factory=list)
    timeline: list[str] = field(default_factory=list)
    metrics: list[tuple[str, str]] = field(default_factory=list)
    sections: list[UserCardSection] = field(default_factory=list)
    accepted_metrics: set[str] | None = None
    missing: bool = False
