"""Offline fixtures and the exact HTML handed to the production engine."""

from contextlib import contextmanager
from dataclasses import dataclass
from unittest.mock import patch

from takumi_py import MeasuredNode

from peeper.models import DailyJson, RankingData, UserData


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
