"""离线出图。只有最后一行会写入文件。"""

from datetime import date, datetime

from peeper import Peeper
from peeper.models import DailyJson, RankingData, SubmissionData, UserData


def example():
    client = Peeper({"board_name": "示例 OJ", "remote_images": False})
    user = UserData("Alice", "1", 0)
    day = date.today()
    daily = DailyJson(
        [SubmissionData(user, 100, "Accepted", "A", "A + B", datetime.now().timestamp())],
        [RankingData(user, "42", "1", False)],
    )
    return client.render_daily(daily, target=day)


if __name__ == "__main__":
    example().write_file("demo.png")
