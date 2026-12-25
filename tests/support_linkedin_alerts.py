"""Helpers and fixtures of test_linkedin_alerts.py that other test files share; imported from here, never from the test file."""
import os
from tests.support_discover import FIXTURES


def _eml():
    with open(os.path.join(FIXTURES, "linkedin_alert.eml"), "rb") as f:
        return f.read()
