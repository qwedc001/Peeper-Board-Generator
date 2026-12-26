"""Offline fixtures for browser layout and image tests."""

from contextlib import contextmanager
from unittest.mock import patch

from playwright.sync_api import Page

from peeper.models import DailyJson, RankingData, UserData


@contextmanager
def inspect_page(expression):
    results = []
    screenshot = Page.screenshot

    def capture(page, **kwargs):
        results.append(page.evaluate(expression))
        return screenshot(page, **kwargs)

    with patch.object(Page, "screenshot", capture):
        yield results


def long_board(count: int) -> DailyJson:
    rows = [
        RankingData(UserData(f"选手_{i:02}", str(i), 0), str(count - i), str(i + 1), False)
        for i in range(count)
    ]
    return DailyJson([], rows)
