from peeper.models import RankingData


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


def pack_rank_data(rank: list[RankingData], lim: int, show_unrated: bool) -> list[dict]:
    rank_by_ac = sorted(rank, key=lambda x: int(x.accepted), reverse=True)
    rank_data = []
    rank, last_ac, unrated_cnt = 1, -1, 0

    for i, ranking_data in enumerate(rank_by_ac):
        if i > 0 and int(ranking_data.accepted) != last_ac and not ranking_data.unrated:
            rank = i + 1 - unrated_cnt
        if ranking_data.unrated:
            unrated_cnt += 1
        else:
            last_ac = int(ranking_data.accepted)
        rank_data.append({'user': ranking_data.user_name, 'rank': rank,
                          'Accepted': ranking_data.accepted, 'unrated': ranking_data.unrated})

    return slice_rank_data(rank_data, lim, show_unrated)


def pack_verdict_rank_data(verdict_desc: dict | None, verdict: str, lim: int = -1) -> list[dict]:
    if verdict_desc is None:
        return []

    total_board = []
    rank = 1
    previous = None
    for position, (user, verdict_cnt) in enumerate(verdict_desc.items(), 1):
        if verdict_cnt[1] != previous:
            rank = position
            previous = verdict_cnt[1]
        total_board.append({"user": user, f"{verdict}": verdict_cnt, "rank": rank})

    if lim >= 0:
        total_board = slice_rank_data(total_board, lim)
    return total_board
