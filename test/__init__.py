import unittest
from os import name as OS_NAME
from pathlib import Path

PLATFORM = {"posix": "posix_tests", "nt": "windows_tests"}


def load_tests(loader: unittest.TestLoader, tests: unittest.TestSuite, pattern: str) -> unittest.TestSuite:
    """默认运行 generic 加当前系统。人工预览和在线操作单独运行。"""
    for path in sorted(Path(__file__).parent.glob("*_tests.py")):
        if path.stem in PLATFORM.values() and path.stem != PLATFORM.get(OS_NAME):
            continue
        tests.addTests(loader.loadTestsFromName(f"{__name__}.{path.stem}"))
    return tests
