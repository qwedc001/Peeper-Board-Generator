import logging
from datetime import datetime

from dateutil.parser import isoparse
from lxml import etree

from peeper.config import Config
from peeper.errors import ErrorCode, PeeperError
from peeper.models import RankingData, UserData
from peeper.utils import fetch_url

from .client import auth_headers


def is_unrated_user(uid: str, register_at: int, exclude_uid: list[int],
                    exclude_reg_date_timestamp: float) -> bool:
    """根据 uid 排除规则和注册时间排除规则判断用户是否计入榜单。

    register_at 为 0 时表示注册时间未知（例如历史数据），只应用 uid 规则。
    """
    if int(uid) in exclude_uid:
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
    current_rank = 0
    seen = set()
    while True:
        logging.debug(f'正在爬取第 {page} 页的排行榜记录')
        url = config.get_config()["url"] + f'ranking?page={page}'
        response_html = etree.HTML(fetch_url(url, method='get', headers=ranking_raw_headers).text)
        response_json = fetch_url(url, method='get', headers=ranking_json_headers).json()['udocs']
        user_json = {str(user['_id']): user for user in response_json}
        if len(response_html.xpath('//div[@class="nothing-icon"]')) > 0:
            break
        ranking_people = response_html.xpath('//table[@class="data-table"]/tbody//child::tr')
        # 检查第一个是不是自己：即第二名为本页实际的第一名
        if len(ranking_people) >= 2:
            second_rank = "".join(ranking_people[1].xpath("./td[@class='col--rank']/text()")).strip()
            if int(second_rank) == current_rank + 1:
                ranking_people = ranking_people[1:]  # 排除自己
        previous_size = len(seen)
        for people in ranking_people:
            accepted = "".join(people.xpath("./td[@class='col--ac']/text()")).strip()
            rank = "".join(people.xpath("./td[@class='col--rank']/text()")).strip()
            uid = people.xpath("./td[@class='col--user']/span/a[contains(@class, 'user-profile-name')]/@href")[0].split(
                "/user/")[1]
            seen.add(uid)
            user_name = user_json[uid]['uname']
            if 'displayName' in user_json[uid] and user_json[uid]['displayName']:
                user_name = f"{user_json[uid]['displayName']} ({user_name})"
            reg_time = int(isoparse(user_json[uid]['regat']).timestamp())
            unrated = is_unrated_user(uid, reg_time, exclude_uid, exclude_time)
            if int(uid) in exclude_uid:
                logging.debug(f"用户 {user_name} 已被 uid 规则排除。")
            elif unrated:
                logging.debug(f"用户 {user_name} 注册时间早于 {exclude_date}，已被排除。")
            # 一并保留 register_at，后续 calculate_ranking 才能按当前配置重新判定 unrated
            result.append(RankingData(UserData(user_name, uid, reg_time),
                                      accepted, rank, unrated))
            current_rank = max(current_rank, int(rank))
        if len(seen) == previous_size:
            raise PeeperError(ErrorCode.SOURCE, f"排行榜第 {page} 页未返回新用户或结束标记")
        page += 1
    return result
