"""离线出图。只有最后一行会写入文件。"""

from datetime import date, datetime

from peeper import DailyJson, Peeper, RankingData, SubmissionData, UserData


def example():
    client = Peeper({"board_name": "示例 OJ", "remote_images": False})
    user = UserData(name="Alice", uid="1", register_at=0)
    day = date.today()
    daily = DailyJson(
        submissions=[
            SubmissionData(
                user=user,
                score=100,
                verdict="Accepted",
                problem_id="A",
                problem_name="A + B",
                at=datetime.now().timestamp(),
            )
        ],
        rankings=[RankingData(user=user, accepted="42", rank="1", unrated=False)],
    )
    return client.render_daily(daily, target=day)


if __name__ == "__main__":
    example().write_file("demo.png")
