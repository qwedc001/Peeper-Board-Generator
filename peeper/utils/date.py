from datetime import datetime, timedelta
from typing import Tuple


def get_yesterday_timestamp() -> Tuple[int, int]:
    yesterday_start = (datetime.now() - timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    yesterday_end = (datetime.now() - timedelta(days=1)).replace(hour=23, minute=59, second=59, microsecond=999)
    return int(yesterday_start.timestamp()), int(yesterday_end.timestamp())


def get_today_timestamp() -> Tuple[int, int]:
    today_start = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
    today_end = datetime.now()
    return int(today_start.timestamp()), int(today_end.timestamp())


def get_date_string(is_yesterday: bool, split: str = '-') -> str:
    day = datetime.now().date() - timedelta(days=int(is_yesterday))
    return day.strftime(f"%Y{split}%m{split}%d")


def format_date_string(date_string: str, day_offset: int = 0) -> str:
    """按 YYYY-MM-DD 规范化日期字符串，并按 day_offset 平移天数"""
    return (datetime.strptime(date_string, "%Y-%m-%d") +
            timedelta(days=day_offset)).strftime("%Y-%m-%d")
