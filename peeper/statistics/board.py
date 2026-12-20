from datetime import date

from peeper.models import BoardModel, BoardStats, DailyJson, SubmissionData
from peeper.statistics.submission import (
    classify_by_verdict,
    count_users_submitted,
    get_first_ac,
    get_hourly_submissions,
    get_most_popular_problem,
    rank_by_verdict,
)

from .ranking import pack_rank_data, pack_verdict_rank_data, slice_rank_data


def generate_board_data(submissions: list[SubmissionData], verdict: str) -> BoardStats:
    result = {}

    verdict_desc = rank_by_verdict(submissions).get(verdict)
    if verdict_desc is None:
        return BoardStats("", [], pack_verdict_rank_data(None, verdict),
                         0, get_first_ac(submissions), {}, 0, 0, {},
                         ("", 0), 0)

    result['play_of_the_oj'] = next(iter(verdict_desc))  # 昨日
    total_board = pack_verdict_rank_data(verdict_desc, verdict)
    result['top_five'] = slice_rank_data(total_board, 5)  # 昨日
    result['total_board'] = total_board  # 昨日 / 今日
    result['total_submits'] = len(submissions)  # 昨日 / 今日
    result['first_ac'] = get_first_ac(submissions)  # 昨日 / 今日
    result['verdict_data'] = classify_by_verdict(submissions)  # 昨日 / 今日
    result['avg_score'] = result['verdict_data']['avg_score']  # 昨日 / 今日
    result['ac_rate'] = result['verdict_data']['ac_rate']  # 昨日 / 今日
    result['hourly_data'] = get_hourly_submissions(submissions)  # 昨日 / 今日
    result['popular_problem'] = get_most_popular_problem(submissions)  # 昨日 / 今日
    result['users_submitted'] = count_users_submitted(submissions)  # 昨日 / 今日

    board = BoardStats(play_of_the_oj=result['play_of_the_oj'], top_five=result['top_five'],
                      total_board=result['total_board'], total_submits=result['total_submits'],
                      first_ac=result['first_ac'], verdict_data=result['verdict_data'],
                      avg_score=result['avg_score'], ac_rate=result['ac_rate'],
                      hourly_data=result['hourly_data'], popular_problem=result['popular_problem'],
                      users_submitted=result['users_submitted'])
    return board


def build_board(daily: DailyJson, target: date, mode: str, verdict: str,
                limit: int, show_unrated: bool) -> BoardModel:
    if mode not in ("now", "full", "rank"):
        raise ValueError(f"未知榜单类型 {mode}")
    count = {"now": 5, "full": 10, "rank": limit}[mode]
    stats = None if mode == "rank" else generate_board_data(daily.submissions, verdict)
    rankings = pack_rank_data(daily.rankings, count, show_unrated)
    return BoardModel(mode, target, stats, rankings, verdict, count,
                      daily.snapshot_at, daily.fallback_at, daily.estimated)
