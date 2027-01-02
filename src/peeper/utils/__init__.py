import json
import random
from importlib.resources import files
from typing import TYPE_CHECKING

from peeper.errors import ErrorCode, PeeperError

from .date import (
    format_date_string,
    get_date_string,
    get_today_timestamp,
    get_yesterday_timestamp,
)
from .http import default_headers, fetch_url, json_headers

if TYPE_CHECKING:
    from peeper.config import Config



def load_tips(config: "Config") -> list:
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


def rand_tips(config: "Config", *, theme: str | None = None):
    if theme is None:
        theme = config.render.theme
    tips = [
        tip
        for section in load_tips(config)
        if section.get("theme", theme) == theme
        for tip in section["tips"]
    ]
    return random.choice(tips) if tips else ""


__all__ = [
    "default_headers",
    "fetch_url",
    "format_date_string",
    "get_date_string",
    "get_today_timestamp",
    "get_yesterday_timestamp",
    "json_headers",
    "load_tips",
    "rand_tips",
]
