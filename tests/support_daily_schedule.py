"""Helpers and fixtures of test_daily_schedule.py that other test files share; imported from here, never from the test file."""
from types import SimpleNamespace


class FakeLaunchd:
    def __init__(self):
        self.loaded = False
        self.fail = ""
        self.calls = []

    def __call__(self, args, **kwargs):
        assert args[0] == "/bin/launchctl"
        self.calls.append(args[1:])
        verb = args[1]
        rc = 1 if verb == self.fail else 0
        if verb == "print":
            rc = 0 if self.loaded else 113
        elif not rc:
            self.loaded = verb == "bootstrap"
        return SimpleNamespace(returncode=rc)
