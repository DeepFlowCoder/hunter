"""Helpers and fixtures of test_pulido_pantallas.py that other test files share; imported from here, never from the test file."""
from tests.support_grouping import TODAY, _row


def _rows(n, **extra):
    """n roles from n different companies, best score first, so the stream keeps the given order."""
    rows = [_row(f"r{i:03d}", f"Company {i:03d}", 99 - i // 2, jd_path="x", captured=False, location="Remote")
            for i in range(n)]
    for r in rows:
        r.update(date_added=TODAY, contacts=[], li={}, ref_state="", **extra)
    return rows
