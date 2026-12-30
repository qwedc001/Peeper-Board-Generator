"""样例和表单共用同一种 JSON。把它转回项目的展示模型，不复制排名算法。"""

from base64 import b64decode
from datetime import date, datetime, time, timedelta
from functools import cache
from io import BytesIO

from peeper.models import (
    DailyJson,
    RankingData,
    SubmissionData,
    UserCardInfo,
    UserCardSection,
    UserData,
)
from peeper.models.base.verdict import ALIAS_MAP
from peeper.models.view import BoardViewDataModel
from peeper.rendering.assets import _thumbnail
from peeper.rendering.palette import gradients, normalize_accent
from peeper.rendering.renderer import card_fields

DAY = "2026-12-12"


def presets() -> dict[str, dict]:
    names = ["林星野", "Mochi", "李华", "水杉", "Noah", "方小满", "Aster", "祁远"]
    problems = ["海上日出", "雨天的旅行", "最短回文串", "切蛋糕", "星图", "数列求和"]
    users = [
        {"uid": str(i + 1), "name": name, "accepted": score, "unrated": False}
        for i, (name, score) in enumerate(zip(names, (328, 279, 253, 202, 187, 130, 114, 76), strict=True))
    ]
    submissions = []
    for i, count in enumerate((6, 5, 4, 4, 3, 2, 2, 1)):
        for j in range(count):
            hour = 7 + (i * 2 + j * 3) % 15
            submissions.append(
                {
                    "uid": users[i]["uid"],
                    "problem": problems[j],
                    "time": f"{hour:02d}:{i * 7 + j:02d}",
                    "verdict": "WA" if (i + j) % 4 == 1 else "AC",
                }
            )
    board = {
        "mode": "now",
        "source": "Peeper Online Judge",
        "date": DAY,
        "tip": "遇到边界条件，先试试最小的输入。",
        "gradient": 126,
        "users": users,
        "submissions": submissions,
    }
    ranking = dict(board, mode="rank", submissions=[], limit=36)
    long_list = [
        dict(users[i % len(users)], uid=str(i + 1), name=f"选手 {i + 1:02}", accepted=360 - i * 8)
        for i in range(36)
    ]
    stars = [dict(user, unrated=i < 8, accepted=max(350 - i, 342)) for i, user in enumerate(long_list[:18])]
    card = {
        "mode": "card",
        "source": "Peeper Online Judge",
        "platform_name": "Hydro",
        "handle": "林星野 / Nova",
        "avatar": "sample",
        "rating": "1842",
        "rank": "No. 1",
        "accent_color": "#0072FF",
        "timeline": ["UID 17", "2024 年加入"],
        "social": ["nova@example.org"],
        "metrics": [
            {"label": k, "value": v}
            for k, v in [("通过题目", "328"), ("昨日提交", "17"), ("平均分", "72.5"), ("AC 率", "64.7")]
        ],
        "sections": [
            {
                "title": "最近提交",
                "lines": ["海上日出", "最短回文串", "星图"],
                "verdicts": ["Accepted", "Wrong Answer", "Accepted"],
            },
            {"title": "个人简介", "lines": ["在图论和动态规划之间反复横跳。"]},
        ],
    }
    long_name = "这是一位名字很长的选手 / the_quick_brown_fox_jumps_over_the_lazy_dog"
    return {
        "今日榜": board,
        "昨日全榜": dict(board, mode="full"),
        "WA 榜": dict(board, verdict="WA"),
        "三栏排名": dict(ranking, users=long_list),
        "打星与并列": dict(ranking, users=stars),
        "长名与重名": dict(board, users=[dict(u, name=long_name) for u in users[:2]] + users[2:]),
        "空榜": dict(board, users=[], submissions=[], tip=""),
        "用户名片": card,
        "精简名片": {"mode": "card", "platform_name": "Hydro", "handle": "李华"},
    }


def _daily(data: dict, target: date) -> DailyJson:
    # 也可以把现有 DailyJson 快照直接粘进 JSON 面板。
    if "rankings" in data:
        return DailyJson.from_json(data)
    users = {}
    rankings = []
    for row in data["users"]:
        user = UserData(row["name"], row["uid"], 0)
        if not user.uid.strip() or user.uid in users:
            raise ValueError(f"选手 UID 不能为空或重复（{user.uid}）")
        users[user.uid] = user
        rankings.append(RankingData(user, str(int(row["accepted"])), "", row.get("unrated", False)))
    submissions = []
    for row in data["submissions"]:
        uid = str(row["uid"])
        if uid not in users:
            raise ValueError(f"提交记录里的 UID {uid} 不在选手表中")
        verdict = ALIAS_MAP.get(row["verdict"], row["verdict"])
        at = datetime.combine(target, time.fromisoformat(row["time"]))
        submissions.append(
            SubmissionData(
                users[uid],
                int(row.get("score", 100 if verdict == "Accepted" else 0)),
                verdict,
                row.get("problem_id"),
                row["problem"],
                int(at.timestamp()),
            )
        )
    return DailyJson(submissions, rankings)


@cache
def _sample_avatar() -> str:
    return _thumbnail(
        BytesIO(b"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256">
        <rect width="256" height="256" fill="#bde6ff"/>
        <circle cx="171" cy="90" r="45" fill="#ffbc56"/>
        <path d="M0 193L85 65L230 256H0Z" fill="#4069ae"/>
        <path d="M0 224L175 119L256 168V256H0Z" fill="#157d77"/>
        <path d="M0 152L256 229V256H0Z" fill="#0e384d"/>
    </svg>""")
    )


def _image(value: str) -> str:
    if not value:
        return ""
    if value == "sample":
        return _sample_avatar()
    head, _, encoded = value.partition(",")
    if head not in {"data:image/png;base64", "data:image/jpeg;base64", "data:image/webp;base64"}:
        raise ValueError("请选择本地 PNG、JPEG 或 WebP 图片")
    return _thumbnail(BytesIO(b64decode(encoded, validate=True)))


def context(data: dict) -> dict:
    """固定时钟、提示和渐变，让相邻两次预览只反映编辑内容。"""
    if not isinstance(data, dict):
        raise TypeError("请填写一个 JSON 对象")
    target = date.fromisoformat(data.get("date", DAY))
    now = datetime.combine(target, time(22, 30))
    source = data.get("source", "Peeper Online Judge")
    if data.get("mode") == "card":
        card = UserCardInfo(
            platform_name=data["platform_name"],
            handle=data["handle"],
            rating=data.get("rating", ""),
            rank=data.get("rank", ""),
            data_source=source,
            social=data.get("social", []),
            timeline=data.get("timeline", []),
            metrics=[(item["label"], item["value"]) for item in data.get("metrics", [])],
            sections=[UserCardSection(**item) for item in data.get("sections", [])],
        )
        accent = normalize_accent(data.get("accent_color", ""))
        if data.get("accent_color") and not accent:
            raise ValueError("主题色请用十六进制，例如 #0072FF")
        return {
            **card_fields(card),
            "accent": accent,
            "source": source,
            "logo": _image(data.get("logo", "")),
            "avatar": _image(data.get("avatar", "")),
            "tip": "",
            "cutoff": None,
            "now": now,
        }
    mode = data.get("mode", "now")
    verdict = data.get("verdict", "AC")
    verdict = ALIAS_MAP.get(verdict, verdict)
    if mode not in {"now", "full", "rank"} or verdict not in ALIAS_MAP.values():
        raise ValueError("未知的榜单类型或评测结果")
    if mode != "now" and verdict != "Accepted":
        raise ValueError("仅今日榜可以按评测结果筛选")
    number = int(data.get("gradient", 126))
    if not 1 <= number <= len(gradients()):
        raise ValueError(f"渐变编号应在 1 到 {len(gradients())} 之间")
    board = BoardViewDataModel(
        _daily(data, target),
        target,
        mode=mode,
        verdict=verdict,
        today=target + timedelta(days=mode == "full"),
        limit=max(5, min(100, int(data.get("limit", 10)))),
        separate_columns=data.get("columns", True),
        show_unrated=data.get("show_unrated", True),
    )
    return {
        "board": board,
        "source": source,
        "tip": data.get("tip", ""),
        "now": now,
        "cutoff": board.data.snapshot_at,
        "logo": _image(data.get("logo", "")),
        "pick_gradient": lambda: gradients()[number - 1],
    }
