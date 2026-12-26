"""Offline reconstruction of the original README sample (2024-10-04, commit 5fa58f9).

The screenshot gives the standings and aggregate counts. Individual attempts,
partial scores and times other than the first AC are synthetic.
"""

import json
from datetime import date, datetime, time, timedelta
from random import Random, sample
from unittest.mock import patch

from easy_pixie import GradientColor

from peeper import render_daily
from peeper.config import Config
from peeper.models import DailyJson, RankingData, SubmissionData, UserData
from peeper.models.verdict import ALIAS_MAP
from peeper.registry import get_view
from peeper.statistics.submission import classify_by_verdict
from test.preview import ROOT, avatar, compare, profile

# Group tied users in the order shown in the original three-column screenshot.
SOLVED = {
    15: ("Li Hua",),
    13: ("笠划",),
    12: ("黎哗",),
    9: ("例铧",),
    8: ("厉骅", "力滑"),
    7: ("鲤划", "丽画", "里桦"),
    6: ("力哗", "离豁", "利滑", "理话"),
    5: ("粒桦", "力桦", "例划", "李华", "鲤豁"),
    4: ["离华", "礼桦", "莉哗", "例华", "李骅", "里滑", "笠骅", "莉骅", "里化", "立话"],
    3: [
        "历华",
        "哩化",
        "离骅",
        "笠华",
        "黎豁",
        "黎骅",
        "莉划",
        "哩话",
        "理化",
        "历画",
        "黎画",
        "礼花",
        "理铧",
        "粒华",
        "梨花",
        "离划",
        "礼哗",
    ],
    2: ["笠铧", "鲤话", "离铧", "鲤化", "里骅", "李哗", "历化", "笠画", "莉化", "粒画"],
    1: [
        "例化",
        "黎化",
        "厉滑",
        "历哗",
        "粒铧",
        "离滑",
        "离哗",
        "莉画",
        "力划",
        "哩华",
        "力铧",
        "笠桦",
        "厉华",
        "梨化",
        "立滑",
        "李豁",
    ],
}

TRAINING = [
    ("Yours,", 179, True),
    ("李华", 170, False),
    ("莉哗", 170, False),
    ("例骅", 169, False),
    ("例华", 105, False),
    ("里滑", 104, False),
    ("立滑", 100, False),
    ("鲤化", 94, False),
    ("鲤话", 83, False),
    ("离滑", 81, False),
    ("李化", 76, True),
    ("里话", 75, False),
]


def lihua_sample(day: date) -> DailyJson:
    rng = Random(20241004)
    start = datetime.combine(day, time.min)
    solved = {name: count for count, names in SOLVED.items() for name in names}
    names = list(solved) + ["例骅", "李化", "里话", "梨华"]
    users = {
        name: UserData(name, str(i), 0) for i, name in enumerate([*names, "Yours,"], 1)
    }
    rankings = [
        RankingData(users[name], str(score), str(i), star)
        for i, (name, score, star) in enumerate(TRAINING, 1)
    ]

    # Give the first ten users a common problem. Others share small practice sets.
    accepted = []
    for i, (name, count) in enumerate(solved.items()):
        problems = [f"练习 {i // 6 + 1}-{j + 1}" for j in range(count)]
        if i < 10:
            problems[0] = "简单计算器"
        if name == "历华":
            problems[0] = "默契的游戏"
        accepted.extend((name, problem) for problem in problems)
    # Repeated ACs affect submission totals but not the number of distinct solves.
    accepted += rng.sample(accepted, 294 - len(accepted))
    errors = [
        code
        for code, count in (
            ("WA", 322),
            ("TLE", 31),
            ("MLE", 3),
            ("RE", 44),
            ("CE", 139),
        )
        for _ in range(count)
    ]
    rng.shuffle(errors)

    def times(count, peak):
        # Reproduce the screenshot's 17:00 peak with 24 ACs out of 104 attempts.
        hours = [17] * peak + rng.choices(
            [0, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 18, 19, 20, 21, 22, 23],
            weights=[3, 1, 2, 7, 3, 5, 4, 8, 5, 5, 7, 5, 7, 6, 7, 6, 5],
            k=count - peak,
        )
        rng.shuffle(hours)
        return [
            int(
                (start + timedelta(hours=h, seconds=rng.randrange(5, 3600))).timestamp()
            )
            for h in hours
        ]

    stamps = times(len(accepted) - 1, 24) + [int(start.timestamp()) + 4]
    # Earliest AC breaks ties. Preserve the order while varying the time of day.
    first = {name: (name, title) for name, title in reversed(accepted)}
    for pair in first.values():
        accepted.remove(pair)
    rng.shuffle(accepted)
    accepted = [first.pop("历华"), *first.values(), *accepted]
    rows = [
        SubmissionData(users[name], 100, "Accepted", title, title, stamp)
        for (name, title), stamp in zip(accepted, sorted(stamps), strict=True)
    ]
    # Partial credit on WA attempts gives the displayed average of 51.09.
    partial = [50] * 27 + [48] + [40] * 294
    rng.shuffle(partial)
    for i, (code, stamp) in enumerate(zip(errors, times(len(errors), 80), strict=True)):
        title = f"专项训练 {i % 75 + 1}"
        score = partial.pop() if code == "WA" else 0
        rows.append(
            SubmissionData(
                users[names[i % len(names)]],
                score,
                ALIAS_MAP[code],
                title,
                title,
                stamp,
            )
        )
    daily = DailyJson(sorted(rows, key=lambda row: -row.at), rankings)
    daily.snapshot_at = start + timedelta(days=1, minutes=5)
    return daily


def lihua_profile(data: DailyJson):
    player = next(row for row in data.rankings if row.user_name == "李华")
    rows = [row for row in data.submissions if row.user.uid == player.uid]
    stats = classify_by_verdict(rows)
    info = profile()
    info.handle = "李华 / Li Hua"
    info.accent_color = "#0072FF"
    info.data_source = "YOUR Online Judge"
    info.rank = "No. 1"
    info.social = ["邮箱 lihua@example.org"]
    info.timeline[0] = f"UID {player.uid}"
    info.metrics = [
        ("通过题目", player.accepted),
        ("昨日提交", str(len(rows))),
        ("平均分数", f"{stats['avg_score']:.2f}"),
        ("AC 率", f"{stats['ac_rate']:.2%}"),
    ]
    info.sections[0].verdicts = [row.verdict for row in rows[:3]]
    info.sections[0].lines = [
        f"{row.problem_name} · {row.verdict} · {row.score} 分 · {datetime.fromtimestamp(row.at):%H:%M}"
        for row in rows[:3]
    ]
    return info


def preview_tips(count: int):
    sections = json.loads((ROOT / "data/tips.json").read_text(encoding="utf-8"))
    tips = dict.fromkeys(
        tip.strip() for section in sections for tip in section["tips"] if tip.strip()
    )
    return sample(list(tips), count)


if __name__ == "__main__":
    folder = ROOT / "jobs/previews/lihua"
    folder.mkdir(parents=True, exist_ok=True)
    cfg = Config(str(ROOT), {"board_name": "YOUR Online Judge", "id": "lihua"})
    target = date.today() - timedelta(days=1)
    data = lihua_sample(target)
    images = []
    cards = []
    themes = ("misc", "press", "night", "garden")
    gradient = GradientColor(
        ["#00c6ff", "#0072ff"], [0.0, 1.0], "#126 Facebook Messenger"
    )
    with (
        patch("easy_pixie.pick_gradient_color", return_value=gradient),
        patch("peeper.views.providers.footer_provider.rand_tips", side_effect=preview_tips(len(themes))),
        patch(
            "peeper.views.user_card_layout.download_image",
            side_effect=lambda url: avatar() if url else None,
        ),
    ):
        for theme in themes:
            image = render_daily(
                data,
                cfg,
                target=target,
                theme=theme,
                mode="full",
                separate_columns=True,
            )
            image.write_file(str(folder / f"{theme}.png"))
            images.append(image)
            card = get_view(theme, "user")(
                cfg, lihua_profile(data), str(ROOT / "data/logo.png")
            ).render()
            card.write_file(str(folder / f"{theme}-user.png"))
            cards.append(card)
    compare(cards, 1150).write_file(str(folder / "cards.png"))
    compare(images, 2050).write_file(str(folder / "all.png"))
