"""Intent: a test run must not read or write the person's real search data by construction. Importing every
tooling module must leave no module constant resolving inside the checkout's data/, Opportunities/ or
recordings/ folders (or the main checkout's, from a worktree) and no constant equal to the live app's
default pipeline work file.
"""
import importlib
import os
from pathlib import Path
import sys

from tests import private_env

ROOT = Path(__file__).resolve().parents[1]
TOOLING = ROOT / "tooling"


def _import_every_tooling_module():
    for path in sorted(TOOLING.glob("*.py")):
        if path.stem != "__init__":
            importlib.import_module(f"tooling.{path.stem}")


# Collection runs after conftest points the environment at SESSION_TMP; the autouse fixture
# then redirects any constant still resolving under a protected folder.
_import_every_tooling_module()


def _offenders():
    folders = private_env.protected_folders()
    default_work = os.path.realpath(private_env.DEFAULT_WORK_FILE)
    findings = set()
    for name, module in sorted(sys.modules.items()):
        if not (name == "tooling" or name.startswith("tooling.")):
            continue
        for attr, value in vars(module).items():
            if attr.startswith("__") or not isinstance(value, (str, os.PathLike)):
                continue
            text = os.fspath(value)
            if not os.path.isabs(text):
                continue
            real = os.path.realpath(text)
            if real == default_work:
                findings.add(f"{name}.{attr} (default work file)")
            for _, base in folders:
                if real == base or real.startswith(base + os.sep):
                    findings.add(f"{name}.{attr}")
                    break
    return sorted(findings)


def test_no_tooling_module_constant_points_at_real_data():
    bad = _offenders()
    assert len(bad) == 0, f"{len(bad)} private-path constant(s) point at real data: {bad}"


def test_private_env_covers_daily_schedule_settings_under_its_root(tmp_path):
    from tooling import daily_schedule

    assert set(daily_schedule.DATA_ENV) <= set(private_env.PRIVATE_ENV)
    paths = private_env.env_paths(tmp_path)
    assert set(paths) == set(private_env.PRIVATE_ENV)
    root = os.path.realpath(tmp_path)
    for name, value in paths.items():
        real = os.path.realpath(value)
        assert real == root or real.startswith(root + os.sep), name
