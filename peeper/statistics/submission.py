import time
from collections import Counter, defaultdict

from peeper.models import SubmissionData, UserData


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


def _display_names(latest):
    """排名结果以显示名为键，仅在同名时补充 UID。"""
    names = {uid: row.user.name for uid, row in latest.items()}
    counts = Counter(names.values())
    for uid, name in names.items():
        if counts[name] > 1:
            label = f"{name} (UID {uid})"
            while label in counts:
                label += "*"
            names[uid] = label
            counts[label] = 1
    return names


def rank_by_verdict(submission_list: list[SubmissionData]) -> dict:
    groups = defaultdict(dict)
    latest = {}
    solved = set()
    for row in submission_list:
        uid = row.user.uid
        if uid not in latest or row.at > latest[uid].at:
            latest[uid] = row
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

    names = _display_names(latest)
    result = {}
    for verdict, users in groups.items():
        ordered = sorted(users.items(), key=lambda item: (-item[1][1], item[1][0]))
        result[verdict] = {names[uid]: score for uid, score in ordered}
    return result


def count_users_submitted(submission_list: list[SubmissionData]) -> int:
    return len({row.user.uid for row in submission_list})
