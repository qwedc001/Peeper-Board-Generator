"""Offline fixtures and the exact HTML handed to the production engine."""

from contextlib import contextmanager
from datetime import date, datetime, time
from random import Random
from unittest.mock import patch

from takumi_py import MeasuredNode

from peeper.models import DailyJson, RankingData, SubmissionData, UserData
from peeper.models.base.model import Model


class RenderSnapshot(Model, arbitrary_types_allowed=True):
    html: str
    layout: MeasuredNode

    def nodes(self):
        def visit(node):
            yield node
            for child in node.children:
                yield from visit(child)

        return visit(self.layout)

    def runs(self):
        return (run for node in self.nodes() for run in node.runs)


@contextmanager
def inspect_render():
    from peeper.rendering.engine import Engine

    results = []
    render = Engine.render

    def capture(engine, html, width, **kwargs):
        results.append(RenderSnapshot(html=html, layout=engine.measure(html, width)))
        return render(engine, html, width, **kwargs)

    with patch.object(Engine, "render", capture):
        yield results


def long_board(count: int) -> DailyJson:
    rows = [
        RankingData(
            user=UserData(name=f"李华_{i:02}", uid=str(i), register_at=0),
            accepted=str(count - i),
            rank=str(i + 1),
            unrated=False,
        )
        for i in range(count)
    ]
    return DailyJson(submissions=[], rankings=rows)


def sample_board(target: date = date(2021, 12, 31)) -> DailyJson:
    """包含跨栏并列、折叠行和打星用户的预览样例。"""
    # 按本地时段加权抽样，固定种子让四套主题共享同一份提交分布。
    rng = Random(2022)
    activity = (8, 4, 1, 0, 0, 1, 3, 6, 13, 21, 27, 16, 23, 12, 17, 24, 31, 20, 11, 28, 42, 36, 24, 15)

    def submitted_at() -> int:
        hour = rng.choices(range(24), weights=activity)[0]
        at = time(hour, rng.randrange(60), rng.randrange(60))
        return int(datetime.combine(target, at).timestamp())

    board = long_board(12)
    board.rankings[0].unrated = board.rankings[10].unrated = True
    counts = [15, 13, 12, 9, 8, 8] + [7] * 3 + [6] * 4 + [5] * 5 + [4] * 10 + [3] * 17 + [2] * 10 + [1] * 16
    for uid, count in enumerate(counts):
        user = UserData(name=f"李华_{uid:02}", uid=str(uid), register_at=0)
        for problem in range(count):
            board.submissions.append(
                SubmissionData(
                    user=user,
                    score=100,
                    verdict="Accepted",
                    problem_id=str(problem),
                    problem_name=f"示例题 {problem}",
                    at=submitted_at(),
                )
            )
    for uid, count in enumerate([8, 7, 7] + [6] * 9):
        board.submissions.extend(
            SubmissionData(
                user=board.rankings[uid].user,
                score=0,
                verdict="Wrong Answer",
                problem_id="0",
                problem_name="示例题 0",
                at=submitted_at(),
            )
            for _ in range(count)
        )
    for verdict in ("Time Limit Exceeded", "Memory Limit Exceeded", "Runtime Error", "Compile Error"):
        board.submissions.extend(
            SubmissionData(
                user=board.rankings[0].user,
                score=0,
                verdict=verdict,
                problem_id="0",
                problem_name="示例题 0",
                at=submitted_at(),
            )
            for _ in range(100)
        )
    return board
