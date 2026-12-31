"""Intent: the CI job's pull-request run spreads its tests over worker processes (pytest-xdist) and still fails as it
did in one process: over its time budget, over its runner's skip baseline, or when a test touched the seeded
private files. Each check runs pytest in a child process on a few made-up test files.
"""
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

from tests import ci_gate

ROOT = Path(__file__).resolve().parents[1]
# The variables this run's own pytest, CI or worker process set, which the child run must not inherit.
_OUTER = ("GITHUB_ACTIONS", "GITHUB_EVENT_NAME", "HUNTER_SEEDED_ROOT", "HUNTER_SEEDED_LOG", "PYTEST_ADDOPTS",
          "PYTEST_CURRENT_TEST", "PYTEST_XDIST_WORKER", "PYTEST_XDIST_WORKER_COUNT", "PYTEST_XDIST_TESTRUNUID")


def _pytest(folder, files, *arguments, **env):
    pytest.importorskip("xdist")
    (folder / "pytest.ini").write_text("[pytest]\n")
    for name, text in files.items():
        (folder / name).write_text(text)
    child = {key: value for key, value in os.environ.items() if key not in _OUTER}
    child.update(env, PYTHONPATH=str(ROOT))
    return subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", *arguments],
                          cwd=folder, env=child, capture_output=True, text=True, timeout=120)


def test_a_pull_request_fails_over_its_budget_and_any_run_over_its_skip_baseline():
    assert ci_gate.problems("pull_request", "linux", ci_gate.PR_BUDGET_SECONDS + 1, ci_gate.LINUX_SKIP_BASELINE) == [
        f"the pull-request run took {ci_gate.PR_BUDGET_SECONDS + 1} s, over its {ci_gate.PR_BUDGET_SECONDS} s budget"]
    assert ci_gate.problems("pull_request", "linux", ci_gate.PR_BUDGET_SECONDS, ci_gate.LINUX_SKIP_BASELINE) == []
    assert ci_gate.problems("push", "linux", 10 * ci_gate.PR_BUDGET_SECONDS, 0) == []
    assert ci_gate.problems("push", "linux", 1, ci_gate.LINUX_SKIP_BASELINE + 1) == [
        f"{ci_gate.LINUX_SKIP_BASELINE + 1} tests skipped on Linux, over the baseline of {ci_gate.LINUX_SKIP_BASELINE}"]
    assert ci_gate.problems("push", "darwin", 1, ci_gate.MACOS_SKIP_BASELINE + 1) == [
        f"{ci_gate.MACOS_SKIP_BASELINE + 1} tests skipped on macOS, over the baseline of {ci_gate.MACOS_SKIP_BASELINE}"]


def test_the_run_names_the_processor_it_ran_on(tmp_path):
    cpuinfo = tmp_path / "cpuinfo"
    cpuinfo.write_text("processor\t: 0\nvendor_id\t: AuthenticAMD\nmodel name\t: AMD EPYC 7763 64-Core Processor\n")
    assert ci_gate.processor(str(cpuinfo)) == "AMD EPYC 7763 64-Core Processor"
    assert ci_gate.processor(str(tmp_path / "missing")) != ""
    assert ci_gate.measured("pull_request", 112.4, 4, "AMD EPYC 7763 64-Core Processor", 4) == (
        f"CI gate: 112 s of the {ci_gate.PR_BUDGET_SECONDS} s pull-request budget, in 4 worker processes on 4"
        " processors (AMD EPYC 7763 64-Core Processor)")
    assert ci_gate.measured("push", 640, 0, "arm64", 3) == "CI gate: 640 s, in one process on 3 processors (arm64)"


def test_in_a_parallel_run_the_controller_judges_the_whole_runs_time_and_every_workers_skips(tmp_path):
    # Each worker skips one test, within a baseline of 1; together they skip two.
    lowered = ("from tests import ci_gate\n\nci_gate.PR_BUDGET_SECONDS = 0\n"
               "ci_gate.LINUX_SKIP_BASELINE = ci_gate.MACOS_SKIP_BASELINE = 1\n")
    skips = "import pytest\n\n\ndef test_skipped():\n    pytest.skip('made up')\n\n\ndef test_passes():\n    pass\n"
    done = _pytest(tmp_path, {"conftest.py": lowered, "test_one.py": skips, "test_two.py": skips},
                   "-p", "tests.ci_gate", "-n", "2", "--dist", "loadfile",
                   GITHUB_ACTIONS="true", GITHUB_EVENT_NAME="pull_request")
    assert done.returncode == pytest.ExitCode.TESTS_FAILED, done.stdout + done.stderr
    lines = done.stdout.splitlines()
    measured = [line for line in lines if line.startswith("CI gate: ") and "budget, in 2 worker processes on" in line]
    assert len(measured) == 1, done.stdout
    assert any(line.startswith("CI gate: the pull-request run took ") for line in lines), done.stdout
    assert any(line.startswith("CI gate: 2 tests skipped on ") for line in lines), done.stdout


def _seeded(tmp_path):
    checkout = tmp_path / "checkout"
    (checkout / "data").mkdir(parents=True)
    secret = checkout / "data" / "targets.yaml"
    secret.write_text("synthetic\n")
    run = tmp_path / "run"
    run.mkdir()
    env = {"HUNTER_SEEDED_ROOT": str(checkout), "HUNTER_SEEDED_LOG": str(tmp_path / "reads.json"),
           "SEEDED_FILE": str(secret)}
    return run, os.path.realpath(secret), env


def test_a_worker_that_reads_a_seeded_private_file_fails_the_parallel_run(tmp_path):
    run, secret, env = _seeded(tmp_path)
    reads = "import os\n\n\ndef test_reads():\n    open(os.environ['SEEDED_FILE']).close()\n"
    clean = "def test_clean():\n    pass\n"
    done = _pytest(run, {"test_reads.py": reads, "test_clean.py": clean},
                   "-p", "tests.seeded_private_folders", "-n", "2", "--dist", "loadfile", **env)
    assert done.returncode != 0, done.stdout + done.stderr
    assert json.loads((tmp_path / "reads.json").read_text()) == [{"event": "open", "path": secret}]


def test_a_worker_that_dies_fails_the_audit_since_its_reads_are_lost(tmp_path):
    run, _, env = _seeded(tmp_path)
    dies = "import os\n\n\ndef test_dies():\n    os._exit(1)\n"
    done = _pytest(run, {"test_dies.py": dies}, "-p", "tests.seeded_private_folders", "-n", "1", **env)
    assert done.returncode != 0, done.stdout + done.stderr
    log = json.loads((tmp_path / "reads.json").read_text())
    assert log == [{"event": "worker ended without its audit", "path": "gw0"}], done.stdout + done.stderr


def test_a_parallel_run_that_reads_no_seeded_file_passes_the_audit(tmp_path):
    run, _, env = _seeded(tmp_path)
    clean = "def test_clean():\n    pass\n"
    done = _pytest(run, {"test_a.py": clean, "test_b.py": clean},
                   "-p", "tests.seeded_private_folders", "-n", "2", "--dist", "loadfile", **env)
    assert done.returncode == 0, done.stdout + done.stderr
    assert json.loads((tmp_path / "reads.json").read_text()) == []
