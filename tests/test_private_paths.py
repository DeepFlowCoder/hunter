"""Intent: a test run must not read or write the person's real search data by construction. Importing every
tooling module must leave no module constant resolving inside the checkout's data/, Opportunities/ or
recordings/ folders (or the main checkout's, from a worktree) and no constant equal to the live app's
default pipeline work file.
"""
import importlib
import os
from pathlib import Path
import sys
import types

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


def test_the_per_test_scan_finds_each_kind_of_private_path_and_answers_the_same_from_its_caches(tmp_path):
    checkout, session = tmp_path / "checkout", tmp_path / "session"
    for folder in (checkout / "data", session / "data"):
        folder.mkdir(parents=True)
    (tmp_path / "alias").symlink_to(checkout / "data")

    class Name(str):
        pass

    probe = types.ModuleType("probe")
    probe.TEXT = str(checkout / "data" / "targets.yaml")
    probe.PATH = checkout / "Opportunities" / "Role" / "JD.md"
    probe.SUBCLASS = Name(checkout / "recordings" / "a.m4a")
    probe.THROUGH_LINK = str(tmp_path / "alias" / "cv" / "maestro.md")
    probe.SESSION_FILE = str(session / "data" / "phone.json")
    probe.SESSION_DATA = session / "data"
    probe.SESSION_OTHER = session / "Opportunities"
    probe.RELATIVE = "data/targets.yaml"
    probe.ELSEWHERE = str(tmp_path / "elsewhere" / "data")
    probe.NUMBER = 7
    probe.LISTED = [str(checkout / "data")]
    probe.__file__ = str(checkout / "data" / "probe.py")
    # A session's data/ is the test's own tmp_path; its other folders keep their name below it.
    expected = {
        "TEXT": Path("data/targets.yaml"),
        "PATH": Path("Opportunities/Role/JD.md"),
        "SUBCLASS": Path("recordings/a.m4a"),
        "THROUGH_LINK": Path("data/cv/maestro.md"),
        "SESSION_FILE": Path("phone.json"),
        "SESSION_DATA": Path("."),
        "SESSION_OTHER": Path("Opportunities"),
    }
    folders = private_env.protected_folders([checkout]), private_env.protected_folders([session])
    for _ in range(2):  # the second scan answers from what the first one kept
        found = private_env.private_constants([probe], *folders)
        assert {module for module, _, _ in found} == {probe}
        assert {attr: relative for _, attr, relative in found} == expected
