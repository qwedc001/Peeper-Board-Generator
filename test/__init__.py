import unittest
from os import name as OS_NAME
from pathlib import Path


def load_tests(loader: unittest.TestLoader, tests: unittest.TestSuite, pattern: str) -> unittest.TestSuite:
    """Collect new offline suites automatically. Live Hydro is explicitly opt-in."""
    for path in sorted(Path(__file__).parent.glob("*_tests.py")):
        if path.name == "posix_tests.py" and OS_NAME != "posix":
            continue
        tests.addTests(loader.loadTestsFromName(f"{__name__}.{path.stem}"))
    return tests
