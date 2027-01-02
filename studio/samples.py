"""样例和表单共用同一种 JSON。把它转回项目的展示模型，不复制排名算法。"""

from base64 import b64decode
from collections import Counter
from dataclasses import asdict
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from functools import cache
from io import BytesIO

from peeper.models import (
    DailyJson,
    RankingData,
    SubmissionData,
    UserCardInfo,
    UserCardSection,
    UserData,
    UserProfileData,
)
from peeper.models.base.verdict import ALIAS_MAP
from peeper.models.view import BoardViewDataModel, UserCardViewDataModel
from peeper.rendering.assets import _thumbnail
from peeper.themes.misc.palette import gradients, normalize_accent
from peeper.rendering.renderer import card_fields

DAY = "2022-01-01"
SITE = "YOUR Online Judge"

# 演示账号从 UID 1001 起编号。前九个账号参与今日练习，其余账号用于分栏和并列。
_NAMES = ("李华", "梨花", "黎桦", "李花", "李画", "黎华", "丽华", "里花", "李桦")
_SOLVED = (
    456, 765, 678, 580, 502, 490, 410, 398, 256,
    888, 544, 480, 350, 350, 330, 325, 305, 290,
    270, 260, 250, 240, 225, 220, 215, 200, 190,
    180, 162, 150, 150, 135, 125, 120, 110, 100,
)


def _users() -> list[dict]:
    users = []
    for number, solved in enumerate(_SOLVED, start=1):
        name = _NAMES[(number - 1) % len(_NAMES)]
        if number == 7:
            name = "LiHua"
        elif number > len(_NAMES):
            name = f"{name}_{number}"
        users.append({"uid": str(1000 + number), "name": name, "accepted": solved, "unrated": False})
    return users


def _submission(uid: int, at: str, problem: str, verdict: str = "AC", score: int | None = None) -> dict:
    row = {"uid": str(uid), "time": at, "problem": f"示例题 {problem}", "verdict": verdict}
    if score is not None:
        row["score"] = score
    return row


def _practice() -> list[dict]:
    return [
        _submission(1007, "00:17", "D", "TLE", 60),
        _submission(1002, "00:42", "B"),
        _submission(1002, "01:09", "C"),
        _submission(1004, "06:53", "B", "WA"),
        _submission(1004, "07:12", "B"),
        _submission(1001, "08:26", "A"),
        _submission(1008, "08:58", "A", "CE"),
        _submission(1008, "09:01", "A"),
        _submission(1003, "09:23", "B"),
        _submission(1007, "09:37", "D"),
        _submission(1002, "09:51", "E", "TLE"),
        _submission(1003, "10:03", "C", "RE"),
        _submission(1003, "10:19", "C"),
        _submission(1002, "10:48", "E"),
        _submission(1006, "11:32", "A"),
        _submission(1006, "12:07", "B", "WA"),
        _submission(1001, "12:34", "B", "WA", 40),
        _submission(1001, "12:46", "B"),
        _submission(1006, "13:03", "B"),
        _submission(1005, "14:39", "B", "WA"),
        _submission(1005, "15:04", "B"),
        _submission(1004, "15:22", "D"),
        _submission(1006, "15:56", "C"),
        _submission(1005, "16:08", "C", "WA"),
        _submission(1002, "16:41", "F"),
        _submission(1007, "17:52", "F", "WA"),
        _submission(1007, "18:11", "F"),
        _submission(1003, "18:47", "E"),
        _submission(1001, "19:05", "C"),
        _submission(1004, "19:26", "F"),
        _submission(1002, "19:53", "G", "WA", 30),
        _submission(1001, "20:00", "D", "TLE", 60),
        _submission(1009, "20:13", "B", "RE"),
        _submission(1001, "20:20", "D"),
        _submission(1009, "20:24", "B"),
        _submission(1005, "20:38", "C", "WA"),
        _submission(1002, "20:57", "G"),
        _submission(1001, "21:15", "G", "WA", 30),
        _submission(1001, "21:50", "G"),
        _submission(1007, "22:08", "E", "WA"),
    ]


def _training() -> list[dict]:
    # 周五开放全天训练，每行是同一名选手依次通过 H 到 M 的时间。
    finishes = {
        1002: ["07:36", "08:13", "12:21", "15:46", "20:29", "22:17"],
        1010: ["00:12", "00:39", "10:14", "11:53", "19:42"],
        1004: ["09:46", "10:05", "10:52", "14:37", "16:25"],
        1003: ["07:51", "12:08", "13:17", "21:18"],
        1001: ["11:31", "12:10", "16:09", "20:08"],
        1006: ["14:23", "15:01", "17:12", "21:43"],
        1007: ["00:48", "01:24", "17:28"],
        1011: ["18:56", "19:11", "19:57"],
        1012: ["09:29", "10:36", "12:54"],
        1005: ["16:18", "16:47", "20:52"],
        1013: ["15:42", "16:31"],
        1008: ["08:55", "09:16"],
        1014: ["19:28", "20:25"],
        1015: ["21:07", "22:39"],
        1016: ["05:52"],
        1009: ["23:11"],
    }
    rows = [
        _submission(1010, "01:08", "J", "WA"),
        _submission(1002, "08:04", "I", "WA"),
        _submission(1012, "10:17", "I", "RE"),
        _submission(1004, "10:38", "J", "WA"),
        _submission(1003, "11:49", "I", "WA"),
        _submission(1003, "12:46", "J", "TLE"),
        _submission(1001, "13:02", "J", "RE"),
        _submission(1006, "14:19", "H", "CE"),
        _submission(1002, "15:32", "K", "WA"),
        _submission(1013, "15:59", "I", "WA"),
        _submission(1003, "16:13", "K", "WA"),
        _submission(1006, "16:23", "J", "WA"),
        _submission(1007, "16:49", "J", "TLE"),
        _submission(1006, "16:56", "J", "WA"),
        _submission(1005, "17:32", "J", "TLE"),
        _submission(1010, "18:47", "L", "RE"),
        _submission(1002, "20:06", "L", "TLE"),
        _submission(1014, "20:12", "I", "WA"),
        _submission(1010, "20:35", "M", "WA"),
        _submission(1010, "21:01", "M", "WA"),
        _submission(1005, "21:23", "K", "WA"),
        _submission(1002, "21:49", "M", "TLE"),
        _submission(1009, "22:53", "H", "WA"),
    ]
    for uid, times in finishes.items():
        for problem, at in zip("HIJKLM", times):
            rows.append(_submission(uid, at, problem))
    return sorted(rows, key=lambda row: row["time"])


def _card(board: dict) -> dict:
    daily = _daily(board, date.fromisoformat(board["date"]))
    player = next(row for row in daily.rankings if row.uid == "1001")
    submissions = tuple(row for row in daily.submissions if row.user.uid == player.uid)
    user = player.user
    user.status = f"UID: {user.uid}, 注册于 2021-01-01"
    user.mail = "lihua@example.invalid"
    user.description = "这是李华的示例简介。"
    recent = sorted(submissions, key=lambda row: row.at, reverse=True)[:5]
    model = UserCardViewDataModel(
        UserProfileData(
            user=user,
            platform_name=SITE,
            data_source=board["source"],
            solved=int(player.accepted),
            rating=Decimal("1234.56"),
            rank=9,
            submissions=submissions,
            recent_submissions=tuple(recent),
        )
    )
    return {
        "mode": "card",
        "source": model.data_source,
        "platform_name": model.platform_name,
        "handle": model.handle,
        "avatar": "sample",
        "rating": model.rating,
        "rank": model.rank,
        "accent_color": "#0072FF",
        "timeline": model.timeline,
        "social": model.social,
        "metrics": [{"label": item.label, "value": item.value} for item in model.metrics],
        "sections": [asdict(section) for section in model.sections],
    }


def presets() -> dict[str, dict]:
    users = _users()
    board = {
        "mode": "now",
        "source": SITE,
        "date": DAY,
        "tip": "本榜单使用虚构的示例数据。",
        "gradient": 126,
        "users": users,
        "submissions": _practice(),
    }
    yesterday = (date.fromisoformat(DAY) - timedelta(days=1)).isoformat()
    # 样例中今天通过的都是新题，昨日快照扣除这些题数。
    solved = Counter(row["uid"] for row in board["submissions"] if row["verdict"] == "AC")
    previous = [dict(user, accepted=user["accepted"] - solved[user["uid"]]) for user in users]
    ranking = dict(board, mode="rank", submissions=[], limit=36)
    stars = [dict(user, unrated=i < 8, accepted=max(350 - i, 342)) for i, user in enumerate(users[:18])]
    long_name = "李华（同名示例） / " + "李华_" * 10 + "李华"
    return {
        "今日榜": board,
        "昨日全榜": dict(board, mode="full", date=yesterday, users=previous, submissions=_training()),
        "WA 榜": dict(board, verdict="WA"),
        "三栏排名": ranking,
        "打星与并列": dict(ranking, users=stars),
        "长名与重名": dict(board, users=[dict(u, name=long_name) for u in users[:2]] + users[2:]),
        "空榜": dict(board, users=[], submissions=[], tip=""),
        "用户名片": _card(board),
        "精简名片": {"mode": "card", "platform_name": SITE, "handle": users[0]["name"], "source": SITE},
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
        <rect width="256" height="256" fill="#d9ecff"/>
        <circle cx="128" cy="94" r="47" fill="#376abe"/>
        <path d="M27 256a101 101 0 0 1 202 0Z" fill="#376abe"/>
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


def context(data: dict, *, misc: bool = True) -> dict:
    """固定时钟、提示和渐变，让相邻两次预览只反映编辑内容。"""
    if not isinstance(data, dict):
        raise TypeError("请填写一个 JSON 对象")
    target = date.fromisoformat(data.get("date", DAY))
    today = target + timedelta(days=data.get("mode") == "full")
    now = datetime.combine(today, time.fromisoformat(data.get("time") or "22:30"))
    source = data.get("source", SITE)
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
        if misc and data.get("accent_color") and not accent:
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
    number = int(data.get("gradient", 126)) if misc else 126
    if not 1 <= number <= len(gradients()):
        raise ValueError(f"渐变编号应在 1 到 {len(gradients())} 之间")
    gradient = gradients()[number - 1]
    if misc and data.get("reverse"):
        gradient = gradient._replace(colors=gradient.colors[::-1])
    board = BoardViewDataModel(
        _daily(data, target),
        target,
        mode=mode,
        verdict=verdict,
        today=today,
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
        "pick_gradient": lambda: gradient,
    }
