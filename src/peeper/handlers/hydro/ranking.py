import logging
import re
from datetime import datetime

from dateutil.parser import isoparse
from lxml import etree

from peeper.config import Config
from peeper.errors import ErrorCode, PeeperError, wrap_errors
from peeper.models import RankingData, UserData
from peeper.utils import fetch_url

from .client import auth_headers


def parse_uid(uid: str) -> int:
    """平台响应与快照使用相同格式。int 本身还会接受加号、空白和下划线。"""
    if not re.fullmatch(r"-?[0-9]+", uid):
        raise ValueError("Hydro UID 无效")
    return int(uid)


def is_unrated_user(uid: str, register_at: int, exclude_uid: list[int],
                    exclude_reg_date_timestamp: float) -> bool:
    """根据 uid 排除规则和注册时间排除规则判断用户是否计入榜单。

    register_at 为 0 时表示注册时间未知（例如历史数据），只应用 uid 规则。
    """
    if parse_uid(uid) in exclude_uid:
        return True
    return register_at > 0 and exclude_reg_date_timestamp > register_at


def exclusion_rules(config: Config) -> tuple[list[int], float]:
    cfg = config.get_config()
    ids = cfg.get("exclude_uid", [])
    if not isinstance(ids, list) or any(type(uid) is not int for uid in ids):
        raise PeeperError(ErrorCode.INVALID_ARGUMENT, "exclude_uid 应为整数数组")
    try:
        stamp = datetime.strptime(cfg.get("exclude_reg_date", "1970-01-01"), "%Y-%m-%d").timestamp()
    except (ValueError, TypeError, OSError, OverflowError) as exc:
        raise PeeperError(ErrorCode.INVALID_ARGUMENT, "exclude_reg_date 应为有效日期 YYYY-MM-DD") from exc
    return ids, stamp


def fetch_rankings(config: Config) -> list[RankingData]:
    logging.info("开始获取排行榜记录")
    result = []
    page = 1
    ranking_json_headers = auth_headers(config)
    ranking_raw_headers = {'Cookie': ranking_json_headers['Cookie']}
    exclude_uid, exclude_time = exclusion_rules(config)
    exclude_date = config.get_config().get("exclude_reg_date", "1970-01-01")
    logging.info(f"排除规则：uid 在列表 {exclude_uid} 中，或注册时间早于 {exclude_date}（换算为时间戳为 {exclude_time}）的用户")
    seen = set()
    while True:
        logging.debug(f'正在爬取第 {page} 页的排行榜记录')
        url = config.get_config()["url"] + f'ranking?page={page}'
        with wrap_errors(ErrorCode.SOURCE, f"排行榜第 {page} 页格式错误"):
            html = etree.HTML(fetch_url(url, method="get", headers=ranking_raw_headers).text)
            users = fetch_url(url, method="get", headers=ranking_json_headers).json()["udocs"]
            rows = _parse_page(html, users, len(result) + 1, exclude_uid, exclude_time)
        if not rows:
            break
        previous_size = len(seen)
        seen.update(row.uid for row in rows)
        if len(seen) == previous_size:
            raise PeeperError(ErrorCode.SOURCE, f"排行榜第 {page} 页未返回新用户或结束标记")
        result.extend(rows)
        page += 1
    return result


def _parse_page(html, users, first_rank, exclude_uid, exclude_time) -> list[RankingData]:
    """HTML 和 JSON 是两次请求。页内用户必须一致，才能把这次观测写入快照。"""
    if not isinstance(users, list):
        raise ValueError("排行榜用户列表格式错误")
    people = html.xpath('//table[@class="data-table"]/tbody/tr')
    if html.xpath('//div[@class="nothing-icon"]'):
        if people or users:
            raise ValueError("排行榜空页标记与用户列表不符")
        return []
    if not users:
        raise ValueError("排行榜缺少结束标记或用户列表")

    # Hydro 的 HTML 有时会在实际榜单上方额外显示当前用户，JSON 只含本页用户。
    if len(people) == len(users) + 1:
        second = "".join(people[1].xpath("./td[@class='col--rank']/text()")).strip()
        if int(second) == first_rank:
            people = people[1:]
    if len(people) != len(users):
        raise ValueError("排行榜行数与用户列表不符")
    by_uid = {str(user["_id"]): user for user in users}
    result = []
    for person in people:
        accepted = "".join(person.xpath("./td[@class='col--ac']/text()")).strip()
        rank = "".join(person.xpath("./td[@class='col--rank']/text()")).strip()
        if not accepted.isdecimal() or not rank.isdecimal() or int(rank) < 1:
            raise ValueError("排行榜过题数或排名无效")
        href = person.xpath("./td[@class='col--user']/span/a[contains(@class, 'user-profile-name')]/@href")[0]
        uid = href.split("/user/")[1]
        user = by_uid.pop(uid)
        name = user["uname"]
        if not isinstance(name, str):
            raise ValueError("排行榜用户名无效")
        if user.get("displayName"):
            name = f"{user['displayName']} ({name})"
        registered = int(isoparse(user["regat"]).timestamp())
        unrated = is_unrated_user(uid, registered, exclude_uid, exclude_time)
        result.append(RankingData(UserData(name, uid, registered), str(int(accepted)), rank, unrated))
    return result
