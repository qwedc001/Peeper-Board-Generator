import json
import logging
import os
import random
from datetime import datetime

from peeper.config import Config

from .cache import (
    get_cache_fresh_time,
    get_cache_modified_time,
    get_daily_json_path,
    load_json,
    save_json,
)
from .date import (
    format_date_string,
    get_date_string,
    get_today_timestamp,
    get_yesterday_timestamp,
)
from .http import default_headers, fetch_url, get_site_icon_url, json_headers


def rand_tips(config: Config):
    path = os.path.join(config.work_dir, "data", "tips.json")
    with open(path, encoding="utf-8") as file:
        tips = [tip for section in json.load(file) for tip in section["tips"]]
    return random.choice(tips) if tips else ""


def performance_test(func):
    def wrapper(*args, **kwargs):
        start = datetime.now()
        result = func(*args, **kwargs)
        flag = False
        for item in args:
            if isinstance(item, Config):
                statistic_file = item.get_config()["statistic_file"]
                logging.debug(statistic_file)
                if not statistic_file.closed:
                    statistic_file.write(
                        f"[{item.get_config()['id']}][{func.__name__}] 执行用时 {datetime.now() - start}\n"
                    )
                    logging.debug("已写入性能信息")
                    flag = True
                else:
                    logging.debug("性能测试文件已关闭")
        if not flag:
            print(f"[{func.__name__}] 执行用时 {datetime.now() - start}")
        return result

    return wrapper


__all__ = [
    "get_cache_fresh_time",
    "get_cache_modified_time",
    "get_daily_json_path",
    "load_json",
    "save_json",
    "format_date_string",
    "get_date_string",
    "get_today_timestamp",
    "get_yesterday_timestamp",
    "default_headers",
    "fetch_url",
    "get_site_icon_url",
    "json_headers",
    "rand_tips",
    "performance_test",
]
