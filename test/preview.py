"""Render a shared, synthetic data set for side-by-side theme previews."""

import argparse
from datetime import date, datetime, time, timedelta
from pathlib import Path
from random import Random
from unittest.mock import patch

import pixie
from easy_pixie import Painter, hex_to_color

from peeper import render_daily
from peeper.config import Config
from peeper.models import (
    DailyJson,
    RankingData,
    SubmissionData,
    UserCardInfo,
    UserCardSection,
    UserData,
)
from peeper.registry import THEMES, get_view

ROOT = Path(__file__).resolve().parents[1]


def sample(day: date) -> DailyJson:
    rng = Random(84)
    names = [
        "北辰",
        "Moonrise",
        "云雀",
        "Mikan",
        "松间月",
        "Sora_07",
        "小满",
        "Kite",
        "空山",
        "Yun_chen",
        "橘子汽水",
        "iris",
        "Kana",
        "mint",
        "Violet",
        "Nagi",
        "远山",
        "mori",
    ]
    users = [UserData(name, str(i), 0) for i, name in enumerate(names, 1)]
    rankings = [
        RankingData(user, str(score), str(i), i == 3)
        for i, (user, score) in enumerate(
            zip(
                users,
                [386, 325, 301, 278, 255, 237, 211, 211, 183, 156, 134, 122, 112, 98, 85, 77, 68, 50],
                strict=True,
            ),
            1,
        )
    ]
    start = datetime.combine(day, time.min)
    submissions = []
    titles = [
        "星轨",
        "最短路径",
        "风的方向",
        "树上漫步",
        "旋转矩阵",
        "逆序对",
        "环岛旅行",
        "彩色序列",
        "雪线",
        "渡口",
        "岛屿计数",
        "字典树",
    ]
    for user, count in zip(users, [12, 9, 8, 6, 6, 5, 4, 3, 3, 2, 1, 1]):
        for i in range(count):
            hour = rng.choice([7, 8, 9, 11, 13, 14, 15, 16, 18, 19, 19, 20, 20, 20, 21, 21, 22, 23])
            stamp = int((start + timedelta(hours=hour, minutes=rng.randrange(60))).timestamp())
            for retry in range(rng.randrange(3)):
                verdict = rng.choice(["Wrong Answer", "Wrong Answer", "Time Limit Exceeded"])
                submissions.append(
                    SubmissionData(user, 0, verdict, str(i), titles[i], stamp - 120 + retry * 60)
                )
            submissions.append(SubmissionData(user, 100, "Accepted", str(i), titles[i], stamp))
    daily = DailyJson(sorted(submissions, key=lambda row: -row.at), rankings)
    daily.snapshot_at = start + timedelta(days=1, minutes=5)
    return daily


def long_board(count: int) -> DailyJson:
    names = (
        "北辰",
        "Moonrise",
        "云雀",
        "Mikan",
        "松间月",
        "Sora",
        "小满",
        "Kite",
        "空山",
        "Echo",
        "橘子汽水",
        "iris",
    )
    rows = [
        RankingData(
            UserData(f"{names[i % len(names)]}_{i + 1:02}", str(i), 0), str(510 - i * 3), str(i + 1), False
        )
        for i in range(count)
    ]
    return DailyJson([], rows)


def avatar() -> pixie.Image:
    """Original geometric fox made from the same portable vector primitives as the themes."""
    c = Painter(pixie.Image(320,320))
    c.image.fill(pixie.parse_color("#B5DBDB"))
    c.circle(150, 154, 122, "#FFE4A4")
    c.polygon([(47, 51), (125, 108), (195, 108), (273, 51), (264, 198), (160, 275), (56, 198)], "#ED6D3E")
    for side in (-1, 1):
        c.polygon([(160 + side * 97, 82), (160 + side * 51, 117), (160 + side * 94, 143)], "#773830")
        c.polygon(
            [
                (160 + side * 108, 167),
                (160 + side * 57, 184),
                (160, 245),
                (160, 276),
                (160 + side * 106, 202),
            ],
            "#FFF7DB",
        )
        c.circle(160 + side * 41, 170, 10, "#33252C")
        c.circle(157 + side * 41, 166, 3, "#FFFFFF")
    c.rectangle((141, 223, 38, 23), "#33252C", 11)
    return c.image


def profile() -> UserCardInfo:
    return UserCardInfo(
        "Hydro",
        "北辰  /  Polaris",
        data_source="星河 OJ",
        rating="1842",
        rank="No. 7",
        avatar_url="https://preview.invalid/avatar.png",
        social=["邮箱 polaris@example.org"],
        timeline=["UID 1024", "2024-09-01 注册"],
        metrics=[("通过题目", "386"), ("今日提交", "26"), ("平均分数", "69.23"), ("AC 率", "69.23%")],
        sections=[
            UserCardSection(
                "最近提交",
                [
                    "星轨 · Accepted · 100 分 · 20:46",
                    "最短路径 · Wrong Answer · 0 分 · 20:23",
                    "风的方向 · Accepted · 100 分 · 19:08",
                ],
                verdicts=["Accepted", "Wrong Answer", "Accepted"],
            ),
            UserCardSection("用户描述", ["最近在练习图论和动态规划。", "周末一起打场比赛吧！"]),
        ],
    )


def card_previews(theme, cfg, folder):
    renderer = get_view(theme, "user")
    notice = UserCardInfo("Hydro", "用户不存在", missing=True, timeline=["未找到用户 nova"], data_source="星河 OJ")
    for name, info in [("user", profile()), ("notice", notice)]:
        with patch("peeper.views.user_card_layout.download_image", side_effect=lambda url: avatar() if url else None):
            image = renderer(cfg, info, str(ROOT / "data/logo.png")).render()
        image.write_file(str(folder / f"{theme}-{name}.png"))
        if name == "user":
            card = image
    return card


def compare(images: list[pixie.Image], height: int = 1100) -> pixie.Image:
    """Align complete boards at the same height for a compact preview."""
    gutter = 24
    widths = [round(img.width * height / img.height) for img in images]
    result = pixie.Image(sum(widths) + gutter * (len(images) + 1), height + gutter * 2)
    result.fill(hex_to_color("#DDE1E3"))
    x = gutter
    for img, width in zip(images, widths, strict=True):
        result.draw(img.resize(width, height), pixie.translate(x, gutter))
        x += width + gutter
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("themes", nargs="+", choices=THEMES)
    args = parser.parse_args()
    folder = ROOT / "jobs/previews"
    folder.mkdir(exist_ok=True, parents=True)
    cfg = Config(str(ROOT), {"board_name": "星河 OJ", "id": "preview"})
    target = date.today() - timedelta(days=1)
    data = sample(target)
    boards = []
    cards = []
    columns = []
    for theme in args.themes:
        cards.append(card_previews(theme, cfg, folder))
        for count in (15, 36):
            ranking = render_daily(
                long_board(count), cfg, target=target, mode="rank", limit=count, theme=theme
            )
            ranking.write_file(str(folder / f"{theme}-rank-{count}.png"))
            if count == 36:
                columns.append(ranking)
        for mode in ("full", "rank"):
            image = render_daily(data, cfg, target=target, theme=theme, mode=mode)
            image.write_file(str(folder / f"{theme}-{mode}.png"))
            if mode == "full":
                boards.append(image)
    if len(boards) > 1:
        compare(boards).write_file(str(folder / "themes.png"))
        compare(cards, height=790).write_file(str(folder / "cards.png"))
        compare(columns, height=650).write_file(str(folder / "columns.png"))
