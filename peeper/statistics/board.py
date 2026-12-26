from datetime import date

from peeper.models import BoardModel, BoardStats, DailyJson, SubmissionData
from peeper.models.ranking import best_rankings_by_uid
from peeper.statistics.submission import (
    classify_by_verdict,
    count_users_submitted,
    get_first_ac,
    get_hourly_submissions,
    get_most_popular_problem,
    rank_by_uid,
)

from .ranking import (
    DisplayName,
    display_names,
    pack_rank_data,
    pack_verdict_rank_data,
    slice_rank_data,
)


def generate_board_data(
    submissions: list[SubmissionData], verdict: str, *, names: dict[str, DisplayName] | None = None
) -> BoardStats:
    if not submissions:
        return BoardStats("", [], [], 0, get_first_ac([]), {}, 0, 0, {}, ("", 0), 0)

    # Only the leaderboard is verdict-specific. Totals describe all submissions.
    if names is None:
        names = display_names(submissions)
    matching = rank_by_uid(submissions).get(verdict, {})
    total_board = pack_verdict_rank_data(matching, verdict, names=names)
    summary = classify_by_verdict(submissions)
    first = get_first_ac(submissions)
    return BoardStats(
        play_of_the_oj=total_board[0]["user"] if total_board else "",
        top_five=slice_rank_data(total_board, 5),
        total_board=total_board,
        total_submits=len(submissions),
        first_ac=first,
        first_ac_name=names[first.user.uid].text if first.verdict == "Accepted" else first.user.name,
        verdict_data=summary,
        avg_score=summary["avg_score"],
        ac_rate=summary["ac_rate"],
        hourly_data=get_hourly_submissions(submissions),
        popular_problem=get_most_popular_problem(submissions),
        users_submitted=count_users_submitted(submissions),
    )


def build_board(daily: DailyJson, target: date, mode: str, verdict: str,
                limit: int, show_unrated: bool) -> BoardModel:
    if mode not in ("now", "full", "rank"):
        raise ValueError(f"未知榜单类型 {mode}")
    count = {"now": 5, "full": 10, "rank": limit}[mode]
    by_uid = best_rankings_by_uid(daily.rankings)
    names = display_names(daily.submissions, by_uid.values())
    stats = None if mode == "rank" else generate_board_data(daily.submissions, verdict, names=names)
    rankings = pack_rank_data(by_uid, count, show_unrated, names=names)
    return BoardModel(mode, target, stats, rankings, verdict, count,
                      daily.snapshot_at, daily.fallback_at, daily.estimated)
