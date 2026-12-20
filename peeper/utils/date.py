from datetime import datetime, timedelta


def get_yesterday_timestamp() -> tuple[float, float]:
    midnight = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
    return (midnight - timedelta(days=1)).timestamp(), (midnight - timedelta(microseconds=1)).timestamp()


def get_today_timestamp() -> tuple[float, float]:
    now = datetime.now()
    return now.replace(hour=0, minute=0, second=0, microsecond=0).timestamp(), now.timestamp()


def get_date_string(is_yesterday: bool, split: str = '-') -> str:
    day = datetime.now().date() - timedelta(days=int(is_yesterday))
    return day.strftime(f"%Y{split}%m{split}%d")


def format_date_string(date_string: str, day_offset: int = 0) -> str:
    """按 YYYY-MM-DD 规范化日期字符串，并按 day_offset 平移天数"""
    return (datetime.strptime(date_string, "%Y-%m-%d") +
            timedelta(days=day_offset)).strftime("%Y-%m-%d")
