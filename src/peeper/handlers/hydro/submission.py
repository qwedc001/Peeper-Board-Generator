import logging
from math import isfinite

from dateutil.parser import isoparse

from peeper.config import Config
from peeper.errors import ErrorCode, PeeperError, wrap_errors
from peeper.handlers.hydro.verdict import STATUS_VERDICT, VERDICT_MAP
from peeper.models import SubmissionData, UserData
from peeper.utils import (
    fetch_url,
    get_today_timestamp,
    get_yesterday_timestamp,
)

from .client import auth_headers
from .ranking import parse_uid

# Hydro RecordModel 的自测和生成数据使用保留的比赛 ID，普通比赛提交仍计入。
_SPECIAL_CONTESTS = {"0" * 24, "0" * 23 + "1"}


def _check_need_skip(submission: dict) -> bool:
    if submission["lang"] == "-" or submission.get("contest") in _SPECIAL_CONTESTS:
        return True
    if "hackTarget" in submission:
        # hack记录，不计入
        return True
    if "judgeAt" not in submission or submission['judgeAt'] is None:
        # pending or 异常数据，不计入
        return True

    # 与 problemStat.udoc 的过滤条件保持一致。布尔值 True 也会命中字典键 1。
    status = submission["status"]
    if type(status) is not int:
        raise PeeperError(ErrorCode.SOURCE, "提交记录的判题状态无效")
    return status == VERDICT_MAP["Cancelled"] or parse_uid(str(submission["uid"])) < 0


class PartialSubmissions(list[SubmissionData]):
    """达到分页边界时保留已读的记录，不能据此宣称已覆盖整个时间窗口。"""


def submission_limits(config: Config) -> tuple[int, int]:
    cfg = config.get_config()
    lookback = cfg.get("submission_lookback_pages", 3)
    limit = cfg.get("submission_page_limit", 200)
    for name, value in (("submission_lookback_pages", lookback), ("submission_page_limit", limit)):
        if type(value) is not int or value <= 0:
            raise PeeperError(ErrorCode.INVALID_ARGUMENT, f"{name} 应为正整数")
    return lookback, limit


def fetch_submissions(config: Config, is_yesterday: bool) -> list[SubmissionData]:
    time_str = "昨日" if is_yesterday else "今日"
    logging.info(f"开始获取{time_str}提交记录")
    result = []
    if is_yesterday:
        time_start, time_end = get_yesterday_timestamp()
    else:
        time_start, time_end = get_today_timestamp()
    seen = {}
    lookback, limit = submission_limits(config)
    old_pages = 0
    submission_headers = auth_headers(config)
    for page in range(1, limit + 1):
        url = config.get_config()["url"] + f'record?all=1&page={page}'
        response_json = fetch_url(url, method='get', headers=submission_headers).json()
        if response_json.get("page", page) != page:
            raise PeeperError(ErrorCode.SOURCE, f"提交记录第 {page} 页返回了其他页")
        record_json = response_json['rdocs']
        user_json = response_json['udict']
        problem_json = response_json['pdict']
        if not isinstance(record_json, list):
            raise PeeperError(ErrorCode.SOURCE, f"提交记录第 {page} 页格式错误")
        if not record_json:
            return result
        page_ids = {str(row["_id"]) for row in record_json if row.get("_id") is not None}
        if page_ids and page_ids.issubset(seen) and all(row.get("_id") is not None for row in record_json):
            raise PeeperError(ErrorCode.SOURCE, f"提交记录第 {page} 页未返回新记录")
        # Hydro 按记录 ID 分页。迟判或重判可能在更深页，不能按 judgeAt 推断后续页。
        saw_old = saw_newer = False
        for submission in record_json:
            if submission.get("_id") is not None:
                record_id = str(submission["_id"])
                # 记录被重判后 ID 不变。若已读到的判题结果改变，不能把旧 AC 写进快照。
                observation = (submission.get("judgeAt"), submission.get("status"))
                previous = seen.get(record_id)
                if previous is not None and previous[0] is not None:
                    if observation != previous:
                        raise PeeperError(ErrorCode.SOURCE, "翻页期间提交判题结果发生变化")
                    continue
                seen[record_id] = observation
            with wrap_errors(ErrorCode.SOURCE, f"提交记录第 {page} 页格式错误"):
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
            score = submission.get("score")
            if type(score) not in (int, float) or not isfinite(score):
                raise PeeperError(ErrorCode.SOURCE, f"提交记录第 {page} 页的分数无效")
            problem_id = str(submission["pid"])
            problem_name = problem_json[problem_id]["title"]
            if not isinstance(name, str) or not isinstance(problem_name, str):
                raise PeeperError(ErrorCode.SOURCE, f"提交记录第 {page} 页的用户或题目名称无效")
            verdict = STATUS_VERDICT[submission['status']]
            at = submission_timestamp
            result.append(SubmissionData(user, score, verdict, problem_id, problem_name, at))
        old_pages = old_pages + 1 if saw_old and not saw_newer else 0
        if old_pages >= lookback:
            break
    logging.warning("%s提交记录已读 %d 页，未到列表末尾，可能遗漏迟判或重判", time_str, page)
    return PartialSubmissions(result)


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
            isoparse(submission['judgeAt']).timestamp()
        ))
    result.sort(key=lambda item: item.at, reverse=True)
    return result[:limit]
