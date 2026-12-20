import logging

from dateutil.parser import isoparse

from peeper.config import Config
from peeper.errors import ErrorCode, PeeperError
from peeper.handlers.hydro.verdict import STATUS_VERDICT
from peeper.models import SubmissionData, UserData
from peeper.utils import (
    fetch_url,
    get_today_timestamp,
    get_yesterday_timestamp,
)

from .client import auth_headers


def _check_need_skip(submission: dict) -> bool:
    if submission['lang'] == '-' or (
            'contest' in submission and submission['contest'] == '0' * 24):
        # 自测提交记录，不计入
        return True
    if "hackTarget" in submission:
        # hack记录，不计入
        return True
    if "judgeAt" not in submission or submission['judgeAt'] is None:
        # pending or 异常数据，不计入
        return True

    return False


def fetch_submissions(config: Config, is_yesterday: bool) -> list[SubmissionData]:
    time_str = "昨日" if is_yesterday else "今日"
    logging.info(f"开始获取{time_str}提交记录")
    result = []
    if is_yesterday:
        time_start, time_end = get_yesterday_timestamp()
    else:
        time_start, time_end = get_today_timestamp()
    seen_ids = set()
    page = 1
    submission_headers = auth_headers(config)
    while True:
        url = config.get_config()["url"] + f'record?all=1&page={page}'
        response_json = fetch_url(url, method='get', headers=submission_headers).json()
        record_json = response_json['rdocs']
        user_json = response_json['udict']
        problem_json = response_json['pdict']
        if not record_json:  # fix: 修复没有前一天数据时导致的死循环
            break
        page_ids = {str(row["_id"]) for row in record_json if row.get("_id") is not None}
        if page_ids and page_ids <= seen_ids and all(row.get("_id") is not None for row in record_json):
            raise PeeperError(ErrorCode.SOURCE, f"提交记录第 {page} 页未返回新记录")
        # 同页重判可能打乱判题时间，只有整页可用时间都早于窗口才停止。
        saw_old = saw_newer = False
        for submission in record_json:
            if submission.get("_id") is not None:
                record_id = str(submission["_id"])
                if record_id in seen_ids:
                    continue
                seen_ids.add(record_id)
            if _check_need_skip(submission):
                continue
            submission_timestamp = isoparse(submission['judgeAt']).timestamp()
            if submission_timestamp < time_start:
                saw_old = True
                continue
            saw_newer = True
            if submission_timestamp > time_end:
                continue
            uid = str(submission['uid'])
            name = user_json[uid]['uname']
            # 保持与排行榜用户名显示一样的逻辑
            if 'displayName' in user_json[uid] and user_json[uid]['displayName']:
                name = f"{user_json[uid]['displayName']} ({name})"
            register_at = 0
            if 'regat' in user_json[uid]:
                register_at = int(isoparse(user_json[uid]['regat']).timestamp())
            user = UserData(name, uid, register_at)
            score = submission['score']
            verdict = STATUS_VERDICT[submission['status']]
            problem_id = str(submission['pid'])
            problem_name = problem_json[problem_id]['title']
            at = int(submission_timestamp)
            result.append(SubmissionData(user, score, verdict, problem_id, problem_name, at))
        if saw_old and not saw_newer:
            break
        page += 1
    return result


def fetch_recent_submissions(config: Config, uid: str, limit: int = 5) -> list[SubmissionData]:
    """获取指定用户最近的提交记录，用于用户名片展示"""
    logging.info(f"开始获取用户 {uid} 的最近提交记录")
    submission_headers = auth_headers(config)
    url = config.get_config()["url"] + f'record?all=1&uidOrName={uid}&page=1'
    response_json = fetch_url(url, method='get', headers=submission_headers).json()
    problem_json = response_json['pdict']
    result = []
    for submission in response_json['rdocs']:
        if str(submission.get('uid')) != uid or _check_need_skip(submission):
            continue
        pid = str(submission['pid'])
        result.append(SubmissionData(
            UserData("", uid, 0), submission['score'],
            STATUS_VERDICT.get(submission['status'], "Unknown Error"),
            pid, problem_json.get(pid, {}).get('title', f'P{pid}'),
            int(isoparse(submission['judgeAt']).timestamp())
        ))
    result.sort(key=lambda item: item.at, reverse=True)
    return result[:limit]
