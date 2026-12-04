import fcntl
import os
from pathlib import Path
import plistlib
import subprocess
import sys
from types import SimpleNamespace

import pytest

from tooling.daily_schedule import Schedule
from tooling.process_lock import ProcessLock
from tooling import scheduled_daily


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


def test_only_the_switch_installs_or_removes_the_job(tmp_path):
    launchd = FakeLaunchd()
    schedule = Schedule(tmp_path / "repo with spaces", tmp_path / "LaunchAgents", launchd)
    assert schedule.status() == "off" and launchd.calls == []
    assert not schedule.directory.exists()
    schedule.set_enabled(True)
    data = plistlib.loads(schedule.path.read_bytes())
    assert data["StartCalendarInterval"] == {"Hour": 6, "Minute": 30}
    assert data["ProgramArguments"] == [sys.executable, str(schedule.root / "tooling" / "scheduled_daily.py")]
    assert data["EnvironmentVariables"]["PYTHON"] == sys.executable
    assert "RunAtLoad" not in data
    assert schedule.status() == "on"
    schedule.set_enabled(True)
    assert sum(c[0] == "bootstrap" for c in launchd.calls) == 1
    schedule.set_enabled(False)
    assert not schedule.path.exists() and not launchd.loaded
    assert schedule.status() == "off"


def test_failures_keep_a_truthful_recoverable_state(tmp_path):
    launchd = FakeLaunchd()
    schedule = Schedule(tmp_path, tmp_path / "LaunchAgents", launchd)
    launchd.fail = "bootstrap"
    with pytest.raises(ValueError, match="activar"):
        schedule.set_enabled(True)
    assert not schedule.path.exists() and schedule.status() == "off"
    launchd.fail = ""
    schedule.set_enabled(True)
    launchd.fail = "bootout"
    with pytest.raises(ValueError, match="desactivar"):
        schedule.set_enabled(False)
    assert schedule.path.exists() and schedule.status() == "on"
    launchd.loaded = False
    assert schedule.status() == "unloaded"


def test_a_foreign_schedule_is_never_overwritten(tmp_path):
    launchd = FakeLaunchd()
    schedule = Schedule(tmp_path / "ours", tmp_path / "LaunchAgents", launchd)
    schedule.directory.mkdir()
    foreign = plistlib.dumps({"WorkingDirectory": "/fictional/other", "Label": "other"})
    schedule.path.write_bytes(foreign)
    for enabled in (True, False):
        with pytest.raises(ValueError, match="otra instalación"):
            schedule.set_enabled(enabled)
        assert schedule.path.read_bytes() == foreign
    assert launchd.calls == []


def test_process_lock_is_reentrant_and_excludes_a_second_process(tmp_path):
    path = str(tmp_path / "app.lock")
    # The child attempts a real nonblocking flock, never credentials or network.
    code = "import fcntl,sys; f=open(sys.argv[1],'a'); fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)"
    lock = ProcessLock(path)
    with lock:
        with lock:
            assert lock.depth == 2
        assert subprocess.run([sys.executable, "-c", code, path], capture_output=True).returncode != 0
    assert subprocess.run([sys.executable, "-c", code, path], capture_output=True).returncode == 0
    with pytest.raises(RuntimeError), lock:
        raise RuntimeError("synthetic failure")
    with lock:
        assert lock.depth == 1


def test_scheduled_run_uses_the_app_lock_and_a_private_temp(pipeline):
    captured = {}
    phases = []
    def runner(args, **kwargs):
        captured.update(kwargs)
        assert Path(kwargs["env"]["TMPDIR"]).is_dir()
        assert kwargs["env"]["TMPDIR"] != os.environ.get("TMPDIR")
        phases.append(Path(args[1]).name)
        with open(pipeline.db + ".app.lock") as f:
            if phases[-1] == "triage.py":
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                assert args[2:] == ["daily", "--report"]
            else:
                with pytest.raises(BlockingIOError):
                    fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        assert kwargs["env"]["DAILY_DEFER_TRIAGE"] == "1"
        return SimpleNamespace(returncode=7)
    assert scheduled_daily.run(str(pipeline.tmp_path), runner) == 7
    assert phases == ["daily.sh", "triage.py", "daily_notice.py"]
    assert not Path(captured["env"]["TMPDIR"]).exists()


def test_daily_shell_defers_triage_and_notice_only_for_scheduler(tmp_path):
    calls = tmp_path / "calls"
    python = tmp_path / "fake-python"
    python.write_text('#!/bin/sh\nprintf "%s\\n" "$*" >> "$DAILY_TEST_CALLS"\n')
    python.chmod(0o700)
    script = Path(__file__).resolve().parents[1] / "tooling" / "daily.sh"
    result = subprocess.run(["/bin/bash", str(script)], env={**os.environ, "PYTHON": str(python),
                            "DAILY_TEST_CALLS": str(calls), "DAILY_DEFER_TRIAGE": "1"}, capture_output=True)
    assert result.returncode == 0
    commands = calls.read_text().splitlines()
    assert commands == ["tooling/discover.py run", "tooling/gmail_alerts.py sync --if-connected --replies",
                        "tooling/capture_mail.py", "tooling/linkedin_alerts.py run --inbox",
                        "tooling/linkedin_alerts.py resolve"]
