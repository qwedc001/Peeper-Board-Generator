from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from peeper.models import RankingData, SubmissionData
from peeper.models.ranking import best_rankings_by_uid


@dataclass(frozen=True)
class DisplayName:
    """保留重名标记与原名的边界，调用方无需从用户名中解析 UID。"""

    name: str
    suffix: str = ""

    @property
    def text(self):
        return self.name + self.suffix

    def fields(self, uid: str) -> dict:
        fields = {"uid": uid, "user": self.text}
        if self.suffix:
            fields["user_parts"] = (self.name, self.suffix)
        return fields


def display_names(
    submissions: Iterable[SubmissionData] = (), rankings: Iterable[RankingData] = ()
) -> dict[str, DisplayName]:
    """同一张榜单共用一份 UID 到展示名的映射。优先使用最后一次提交的名称。"""
    names = {row.uid: row.user_name for row in rankings}
    latest = {}
    for row in submissions:
        uid = row.user.uid
        if uid not in latest or row.at > latest[uid]:
            latest[uid] = row.at
            names[uid] = row.user.name

    # 仅按排版后的空白检测重名，唯一名称保持原文。
    labels = {uid: " ".join(name.split()) for uid, name in names.items()}
    counts = Counter(labels.values())
    result = {}
    for uid, name in labels.items():
        if counts[name] == 1:
            result[uid] = DisplayName(names[uid])
            continue
        suffix = f" (UID {uid})" if name else f"(UID {uid})"
        # 真实用户名也可能包含同样的后缀。
        while name + suffix in counts:
            suffix += "*"
        counts[name + suffix] = 1
        result[uid] = DisplayName(name, suffix)
    return result


def slice_rank_data(rank: list[dict], lim: int, show_unrated: bool = True) -> list[dict]:
    """针对有排名并列时的切片"""
    unrated_excluded = [rank_data for rank_data in rank if not rank_data.get('unrated')]
    if len(unrated_excluded) == 0:
        return []

    max_rank = min(lim, unrated_excluded[len(unrated_excluded) - 1]['rank'])
    if not show_unrated:  # 预处理，避免后续无效绘图对象的预绘制
        max_rank = lim
        rank = unrated_excluded

    sliced_data = [rank_data for rank_data in rank if rank_data['rank'] <= max_rank]
    while len(sliced_data) > 0 and sliced_data[-1].get('unrated'):
        sliced_data.pop()  # 保证后面的打星不会计入

    return sliced_data


def pack_rank_data(
    rank: list[RankingData] | Mapping[str, RankingData],
    lim: int,
    show_unrated: bool,
    *,
    names: dict[str, DisplayName] | None = None,
) -> list[dict]:
    by_uid = rank if isinstance(rank, Mapping) else best_rankings_by_uid(rank)
    rank_by_ac = sorted(by_uid.values(), key=lambda x: int(x.accepted), reverse=True)
    if names is None:
        names = display_names(rankings=rank_by_ac)
    rank_data = []
    place, last_ac, unrated_cnt = 1, None, 0

    for position, item in enumerate(rank_by_ac, 1):
        score = int(item.accepted)
        if item.unrated:
            unrated_cnt += 1
        elif score != last_ac:
            place = position - unrated_cnt
            last_ac = score
        rank_data.append({
            **names[item.uid].fields(item.uid),
            "rank": place,
            "Accepted": item.accepted,
            "unrated": item.unrated,
        })

    return slice_rank_data(rank_data, lim, show_unrated)


def pack_verdict_rank_data(
    verdict_desc: dict | None, verdict: str, lim: int = -1, *, names: dict[str, DisplayName] | None = None
) -> list[dict]:
    """传入 names 时以 UID 为键。兼容直接传入以展示名为键的旧统计结果。"""
    if verdict_desc is None:
        return []

    total_board = []
    rank = 1
    previous = None
    for position, (key, verdict_cnt) in enumerate(verdict_desc.items(), 1):
        if verdict_cnt[1] != previous:
            rank = position
            previous = verdict_cnt[1]
        user = {"user": key} if names is None else names[key].fields(key)
        total_board.append({**user, verdict: verdict_cnt, "rank": rank})

    if lim >= 0:
        total_board = slice_rank_data(total_board, lim)
    return total_board
