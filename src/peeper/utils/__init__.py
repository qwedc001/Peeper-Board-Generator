import json
import logging
import random
from datetime import datetime
from importlib.resources import files

from peeper.config import Config
from peeper.errors import ErrorCode, PeeperError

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

logger = logging.getLogger(__name__)


def load_tips(config: Config) -> list:
    """读取内置提示语，或用户显式指定的提示语文件。"""
    path = config.input_path("tips")
    try:
        if path is None:
            text = (files("peeper") / "assets" / "tips.json").read_text(encoding="utf-8")
        else:
            text = path.read_text(encoding="utf-8")
        sections = json.loads(text)
        if not isinstance(sections, list):
            raise ValueError("提示语应为分组数组")
        for group in sections:
            if (not isinstance(group, dict) or not isinstance(group.get("tips"), list)
                    or not all(isinstance(tip, str) for tip in group["tips"])
                    or not isinstance(group.get("theme", ""), str)):
                raise ValueError("提示语分组无效")
        return sections
    except OSError as exc:
        raise PeeperError(ErrorCode.INVALID_ARGUMENT, f"无法读取提示语文件 {path or 'assets/tips.json'}") from exc
    except (TypeError, ValueError) as exc:
        raise PeeperError(ErrorCode.INVALID_ARGUMENT, f"提示语文件格式无效 {path or 'assets/tips.json'}") from exc


def rand_tips(config: Config, *, theme: str | None = None):
    if theme is None:
        theme = config.get_config().get("theme", "misc")
    tips = [
        tip
        for section in load_tips(config)
        if section.get("theme", theme) == theme
        for tip in section["tips"]
    ]
    return random.choice(tips) if tips else ""


def performance_test(func):
    def wrapper(*args, **kwargs):
        start = datetime.now()
        result = func(*args, **kwargs)
        flag = False
        for item in args:
            if isinstance(item, Config):
                statistic_file = item.get_config()["statistic_file"]
                logger.debug(statistic_file)
                if not statistic_file.closed:
                    statistic_file.write(
                        f"[{item.get_config()['id']}][{func.__name__}] 执行用时 {datetime.now() - start}\n"
                    )
                    logger.debug("已写入性能信息")
                    flag = True
                else:
                    logger.debug("性能测试文件已关闭")
        if not flag:
            print(f"[{func.__name__}] 执行用时 {datetime.now() - start}")
        return result

    return wrapper


__all__ = [
    "default_headers",
    "fetch_url",
    "format_date_string",
    "get_cache_fresh_time",
    "get_cache_modified_time",
    "get_daily_json_path",
    "get_date_string",
    "get_site_icon_url",
    "get_today_timestamp",
    "get_yesterday_timestamp",
    "json_headers",
    "load_json",
    "load_tips",
    "performance_test",
    "rand_tips",
    "save_json",
]
