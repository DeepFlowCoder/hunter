"""The CI gate: a pull request's pytest run fits its time budget, and no CI run skips more tests than its runner's
baseline. tests/conftest.py registers this module as its first plugin, so the time counts from the start of the run.
In a parallel run (pytest-xdist) only the controller judges: it alone sees the whole run's time and every worker's
skips.
"""
import os
import platform
import sys
import time

import pytest

# The pull-request gate's budget for the pytest step, in seconds; AGENTS.md states the same number. In four worker
# processes the run took 72 to 119 s on the hosted machines measured, the slowest an AMD EPYC 7763: the budget is
# half again that slowest run, so a run that grows by half fails rather than passing unnoticed.
PR_BUDGET_SECONDS = 180
# Tests skipped on the Linux CI runner. Shrink-only: a run that skips more fails; lower it when fewer are skipped.
# 116 before the five native send cases of tests/test_formulario_ventana.py, which need macOS and swiftc and run in `pruebas-mac`;
# 121 before the eight native Workday advance cases (dos-avances and seven abstentions) and the ten native Mis portales cases of the same file;
# all run in `pruebas-mac`; 139 before the native case of working ahead to Review (formulario-adelanta), which runs there too; 140 before
# the native case of working ahead on a single-page form (formulario-adelanta-pagina), which runs there as well.
LINUX_SKIP_BASELINE = 141
MACOS_SKIP_BASELINE = 1
STARTED = time.monotonic()


def problems(event, system, elapsed, skipped):
    """What fails the run: `event` is GitHub's event name, `system` a sys.platform value, `elapsed` in seconds."""
    found = []
    if event == "pull_request" and elapsed > PR_BUDGET_SECONDS:
        found.append(f"the pull-request run took {elapsed:.0f} s, over its {PR_BUDGET_SECONDS} s budget")
    if system.startswith("linux") and skipped > LINUX_SKIP_BASELINE:
        found.append(f"{skipped} tests skipped on Linux, over the baseline of {LINUX_SKIP_BASELINE}")
    if system == "darwin" and skipped > MACOS_SKIP_BASELINE:
        found.append(f"{skipped} tests skipped on macOS, over the baseline of {MACOS_SKIP_BASELINE}")
    return found


def processor(cpuinfo="/proc/cpuinfo"):
    """The processor's model name, or the machine's architecture where the system does not name it."""
    try:
        with open(cpuinfo, encoding="utf-8") as lines:
            for line in lines:
                key, _, value = line.partition(":")
                if key.strip() == "model name" and value.strip():
                    return value.strip()
    except OSError:
        pass
    return platform.machine() or "an unnamed processor"


def processors():
    """How many processors this process may run on, which a container or runner can set below the machine's count."""
    try:
        return len(os.sched_getaffinity(0))
    except AttributeError:  # macOS has no affinity call
        return os.cpu_count() or 1


def measured(event, elapsed, workers, model, count):
    """The line every CI run prints, so a slow run can be told apart from a slow machine: GitHub's hosted runners
    of one image come from machine pools whose processors differ, and the same tests took up to 1.5 times longer on
    the slower ones."""
    budget = f" of the {PR_BUDGET_SECONDS} s pull-request budget" if event == "pull_request" else ""
    split = f"{workers} worker processes" if workers else "one process"
    return f"CI gate: {elapsed:.0f} s{budget}, in {split} on {count} processors ({model})"


# What the run's summary prints: (line, red). Judged when the session ends, printed in the summary that follows,
# which starts on a line of its own where a parallel run's progress dots leave none.
_REPORT = []


def pytest_sessionfinish(session):
    if os.environ.get("GITHUB_ACTIONS") != "true" or hasattr(session.config, "workerinput"):
        return
    reporter = session.config.pluginmanager.getplugin("terminalreporter")
    event = os.environ.get("GITHUB_EVENT_NAME")
    elapsed = time.monotonic() - STARTED
    workers = getattr(session.config.option, "numprocesses", None)
    _REPORT[:] = [(measured(event, elapsed, workers, processor(), processors()), False)]
    found = problems(event, sys.platform, elapsed, len(reporter.stats.get("skipped", [])))
    if found and session.exitstatus == 0:
        session.exitstatus = pytest.ExitCode.TESTS_FAILED
        _REPORT.extend((f"CI gate: {problem}", True) for problem in found)


def pytest_terminal_summary(terminalreporter):
    for line, red in _REPORT:
        terminalreporter.write_line(line, red=red)
