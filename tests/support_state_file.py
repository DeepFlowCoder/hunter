"""Helpers of test_state_file.py that other test files share; imported from here, never from the test file."""
import contextlib
import os

import pytest


@contextlib.contextmanager
def unreadable(path):
    if hasattr(os, "geteuid") and os.geteuid() == 0:
        pytest.skip("running as root: chmod cannot make a file unreadable")
    path.chmod(0)
    try:
        yield
    finally:
        path.chmod(0o600)
