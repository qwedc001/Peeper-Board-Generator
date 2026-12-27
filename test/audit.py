"""Run the default suite with no external connections or silent skips."""

import os
import socket
import sys
import unittest
from unittest.mock import patch

blocked_events = set()


def is_loopback(address):
    return isinstance(address, tuple) and address and address[0] in {"127.0.0.1", "::1"}


def forbid_network(event, args):
    if event in {"socket.getaddrinfo", "socket.gethostbyname"} or (
        event in {"socket.connect", "socket.sendto"}
        and args[0].family in (socket.AF_INET, socket.AF_INET6)
        # Windows implements asyncio's self-pipe with a loopback TCP socketpair.
        and not (os.name == "nt" and event == "socket.connect" and is_loopback(args[1]))
    ):
        blocked_events.add(event)
        raise AssertionError(f"Unexpected network operation in offline tests: {event}")


# Spawned multiprocessing workers also import this module as __mp_main__.
if __name__ in {"__main__", "__mp_main__"}:
    sys.addaudithook(forbid_network)

if __name__ == "__main__":
    suite = unittest.defaultTestLoader.discover(".")
    with patch("pycurl.Curl", side_effect=AssertionError("Unexpected image request")):
        result = unittest.TextTestRunner(verbosity=2).run(suite)
    if blocked_events:
        sys.exit(f"Blocked network attempts during offline audit: {sorted(blocked_events)}")
    if not result.testsRun or not result.wasSuccessful() or result.skipped:
        sys.exit("Offline audit requires a non-empty suite with no failures or skips.")
