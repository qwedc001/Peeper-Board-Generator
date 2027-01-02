"""用 UID 合并身份，独立处理排名和展示名。"""

from collections import Counter
from collections.abc import Iterable

from peeper.models.base import RankingData, SubmissionData
from peeper.models.base.model import Model
from peeper.utils.text import visible_name


def best_rankings_by_uid(rows: Iterable[RankingData]) -> dict[str, RankingData]:
    """分页重叠时保留题数最高的一条，同分优先取首次记录。"""
    best = {}
    for row in rows:
        if row.uid not in best or int(row.accepted) > int(best[row.uid].accepted):
            best[row.uid] = row
    return best


class DisplayName(Model, frozen=True):
    uid: str
    name: str
    uid_suffix: str
    ambiguous: bool

    @property
    def visible(self) -> str:
        return visible_name(self.name)

    @property
    def qualified(self) -> str:
        return self.visible + self.uid_suffix

    @property
    def text(self) -> str:
        return self.qualified if self.ambiguous else self.name


def display_names(
    submissions: Iterable[SubmissionData], rankings: Iterable[RankingData]
) -> dict[str, DisplayName]:
    """用最后一次提交的名字覆盖旧排名。额外保留排版截断后重名时可用的后缀。"""
    names = {row.uid: row.user_name for row in rankings}
    latest = {}
    for row in submissions:
        uid = row.user.uid
        if uid not in latest or row.at > latest[uid]:
            names[uid] = row.user.name
            latest[uid] = row.at

    labels = {uid: visible_name(name, for_lookup=True) for uid, name in names.items()}
    counts = Counter(labels.values())
    result = {}
    for uid, name in labels.items():
        suffix = f" (UID {uid})" if name else f"(UID {uid})"
        # 真实用户名可能恰好含有相同的 UID 标记。
        while name + suffix in counts or name + suffix.lstrip() in counts:
            suffix += "*"
        counts[name + suffix] = 1
        result[uid] = DisplayName(uid=uid, name=names[uid], uid_suffix=suffix, ambiguous=counts[name] > 1 or not name)
    return result


class RankingRow(Model, frozen=True):
    user: DisplayName
    rank: int
    value: int
    unrated: bool = False
    first_at: int | float | None = None
    tied: bool = False


def rank_submissions(
    rows: Iterable[SubmissionData], verdict: str, names: dict[str, DisplayName]
) -> list[RankingRow]:
    """AC 按用户和题目去重，其他结果统计次数。同分按首次提交时间排序。"""
    scores = Counter()
    first = {}
    solved = set()
    for index, row in enumerate(rows):
        if row.verdict != verdict:
            continue
        uid = row.user.uid
        # Hydro 按新到旧返回记录。时间精度只有秒，同秒的顺序与 get_first_ac 一致。
        order = (row.at, -index)
        first[uid] = min(first.get(uid, order), order)
        if verdict == "Accepted":
            key = uid, row.problem_key
            if key in solved:
                continue
            solved.add(key)
        scores[uid] += 1

    result = []
    for uid in sorted(scores, key=lambda u: (-scores[u], first[u])):
        tied = bool(result) and scores[uid] == result[-1].value
        rank = result[-1].rank if tied else len(result) + 1
        result.append(RankingRow(user=names[uid], rank=rank, value=scores[uid], first_at=first[uid][0], tied=tied))
    return result


def rank_cumulative(
    rows: Iterable[RankingData], names: dict[str, DisplayName], limit: int, show_unrated: bool
) -> list[RankingRow]:
    """打星用户不占名次，保留截止位并列，不展示最后一个有效名次之后的星标。"""
    result = []
    rated = last_rated = 0
    rank = 1
    previous = None
    for item in sorted(rows, key=lambda r: int(r.accepted), reverse=True):
        score = int(item.accepted)
        if item.unrated:
            if not show_unrated:
                continue
        else:
            rated += 1
            if score != previous:
                rank, previous = rated, score
            if rank > limit:
                break
            last_rated = len(result) + 1
        result.append(
            RankingRow(
                user=names[item.uid],
                rank=rank,
                value=score,
                unrated=item.unrated,
                tied=not item.unrated and rank < rated,
            )
        )
    return result[:last_rated]
