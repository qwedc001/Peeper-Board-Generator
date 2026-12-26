from collections.abc import Iterable

from .user import UserData


class RankingData:

    def __init__(self, user: UserData, accepted: str, rank: str, unrated: bool):
        self.user = user
        self.accepted = accepted
        self.rank = rank
        self.unrated = unrated

    # 兼容旧的访问方式，uid / user_name 现在统一存放在 user 中
    @property
    def uid(self) -> str:
        return self.user.uid

    @property
    def user_name(self) -> str:
        return self.user.name

    @classmethod
    def from_json(cls, json_data: dict):
        if 'user' in json_data:
            user = UserData.from_json(json_data['user'])
        else:
            # 兼容历史数据：旧 json 直接平铺 user_name / uid，且没有 register_at
            user = UserData(json_data['user_name'], json_data['uid'],
                            json_data.get('register_at', 0))
        return RankingData(user, json_data['accepted'],
                           json_data['rank'], json_data['unrated'])


def best_rankings_by_uid(rows: Iterable[RankingData]) -> dict[str, RankingData]:
    """分页重叠或旧快照含重复 UID 时，保留题数最多的一条，同分保留首次记录。"""
    best = {}
    for row in rows:
        previous = best.get(row.uid)
        if previous is None or int(row.accepted) > int(previous.accepted):
            best[row.uid] = row
    return best
