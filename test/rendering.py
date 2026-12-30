"""Offline fixtures and the exact HTML handed to the production engine."""

from contextlib import contextmanager
from dataclasses import dataclass
from unittest.mock import patch

from takumi_py import MeasuredNode

from peeper.models import DailyJson, RankingData, SubmissionData, UserData


@dataclass
class RenderSnapshot:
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
        results.append(RenderSnapshot(html, engine.measure(html, width)))
        return render(engine, html, width, **kwargs)

    with patch.object(Engine, "render", capture):
        yield results


def long_board(count: int) -> DailyJson:
    rows = [
        RankingData(UserData(f"选手_{i:02}", str(i), 0), str(count - i), str(i + 1), False)
        for i in range(count)
    ]
    return DailyJson([], rows)


def sample_board() -> DailyJson:
    """包含跨栏并列、折叠行和打星用户的预览样例。"""
    board = long_board(12)
    board.rankings[0].unrated = board.rankings[10].unrated = True
    counts = [15, 13, 12, 9, 8, 8] + [7] * 3 + [6] * 4 + [5] * 5 + [4] * 10 + [3] * 17 + [2] * 10 + [1] * 16
    for uid, count in enumerate(counts):
        user = UserData(f"选手_{uid:02}", str(uid), 0)
        for problem in range(count):
            board.submissions.append(SubmissionData(user, 100, "Accepted", str(problem), "练习", uid))
    for uid, count in enumerate([8, 7, 7] + [6] * 9):
        board.submissions.extend(
            [SubmissionData(board.rankings[uid].user, 0, "Wrong Answer", "0", "练习", uid)] * count
        )
    for verdict in ("Time Limit Exceeded", "Memory Limit Exceeded", "Runtime Error", "Compile Error"):
        board.submissions.extend([SubmissionData(board.rankings[0].user, 0, verdict, "0", "练习", 0)] * 100)
    return board
