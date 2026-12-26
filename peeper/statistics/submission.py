import time
from collections import defaultdict

from peeper.models import SubmissionData, UserData

from .ranking import display_names


def get_first_ac(submission_list: list[SubmissionData]) -> SubmissionData:
    accepted = (row for row in reversed(submission_list) if row.verdict == 'Accepted')
    first = min(accepted, key=lambda row: row.at, default=None)
    if first is not None:
        return first
    return SubmissionData(UserData("好像今天没有人AC", "-1", 0), 0, "Wait WHAT",
                          "114514", "Never gonna give you up", 1919810)


def get_hourly_submissions(submission_list: list[SubmissionData]) -> dict:
    result = {}
    for i in range(24):
        result[str(i)] = [0, 0]
    for submission in submission_list:
        hour = time.localtime(submission.at).tm_hour
        if submission.verdict == 'Accepted':
            result[str(hour)][0] += 1
        result[str(hour)][1] += 1
    # 0: AC, 1: 总数
    for i in range(24):
        if result[str(i)][1] == 0:
            result[str(i)][0] = 0
        else:
            result[str(i)][0] /= result[str(i)][1]
    # 0: AC 率, 1: 总数
    return result


def get_most_popular_problem(submission_list: list[SubmissionData]) -> tuple[str, int]:
    users = defaultdict(set)
    latest = {}
    for row in submission_list:
        key = row.problem_key
        users[key].add(row.user.uid)
        if key not in latest or row.at > latest[key].at:
            latest[key] = row
    popular = max(users, key=lambda key: len(users[key]))
    return latest[popular].problem_name, len(users[popular])


def classify_by_verdict(submission_list: list[SubmissionData]) -> dict:
    result = {
        "avg_score": 0,
        "ac_rate": 0.0,
        "verdicts": {}
    }
    for submission in submission_list:
        if submission.verdict not in result['verdicts']:
            result['verdicts'][submission.verdict] = 0
        result['verdicts'][submission.verdict] += 1
        result['avg_score'] += submission.score
        result['ac_rate'] += 1 if submission.verdict == 'Accepted' else 0
    result['avg_score'] /= len(submission_list)
    result['ac_rate'] /= len(submission_list)
    return result


def rank_by_uid(submission_list: list[SubmissionData]) -> dict[str, dict[str, tuple[int, int]]]:
    """按判题结果和 UID 聚合，保留首次提交时间与题数或次数。"""
    groups = defaultdict(dict)
    solved = set()
    for row in submission_list:
        uid = row.user.uid
        users = groups[row.verdict]
        earliest, count = users.get(uid, (row.at, 0))
        if row.verdict == "Accepted":
            key = uid, row.problem_key
            if key not in solved:
                solved.add(key)
                count += 1
        else:
            count += 1
        users[uid] = (min(earliest, row.at), count)

    return {
        verdict: dict(sorted(users.items(), key=lambda item: (-item[1][1], item[1][0])))
        for verdict, users in groups.items()
    }


def rank_by_verdict(submission_list: list[SubmissionData]) -> dict:
    """兼容使用展示名索引各判题结果的调用方。"""
    names = display_names(submission_list)
    return {
        verdict: {names[uid].text: score for uid, score in users.items()}
        for verdict, users in rank_by_uid(submission_list).items()
    }


def count_users_submitted(submission_list: list[SubmissionData]) -> int:
    return len({row.user.uid for row in submission_list})
