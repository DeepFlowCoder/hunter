import fcntl
import os
from pathlib import Path
import plistlib
import shutil
import subprocess
import sys
from types import SimpleNamespace

import pytest

from tooling.daily_schedule import Schedule
from tooling.process_lock import ProcessLock
from tooling import scheduled_daily
from tests.support_daily_schedule import FakeLaunchd


def test_only_the_switch_installs_or_removes_the_job(tmp_path):
    launchd = FakeLaunchd()
    schedule = Schedule(tmp_path / "repo with spaces", tmp_path / "LaunchAgents", launchd)
    assert schedule.status() == "off" and launchd.calls == []
    assert not schedule.directory.exists()
    schedule.set_enabled(True)
    data = plistlib.loads(schedule.path.read_bytes())
    assert data["StartCalendarInterval"] == {"Hour": 6, "Minute": 30}
    assert data["ProgramArguments"] == [sys.executable, "-m", "tooling.scheduled_daily"]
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


def test_scheduled_run_holds_no_lock_and_uses_a_private_temp(pipeline):
    # Each step of daily.sh takes the app's lock around its own writes: a lock held here would keep every screen
    # waiting through the whole run, network included (the request for short locks).
    captured = {}
    phases = []
    def runner(args, **kwargs):
        captured.update(kwargs)
        assert Path(kwargs["env"]["TMPDIR"]).is_dir()
        assert kwargs["env"]["TMPDIR"] != os.environ.get("TMPDIR")
        assert kwargs["env"]["PYTHON"] == os.environ.get("PYTHON", sys.executable)
        phases.append(Path(args[1]).name)
        with open(pipeline.db + ".app.lock", "a") as f:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return SimpleNamespace(returncode=7)
    assert scheduled_daily.run(str(pipeline.tmp_path), runner) == 7
    assert phases == ["daily.sh"]
    assert not Path(captured["env"]["TMPDIR"]).exists()


def test_an_agent_written_for_the_path_launch_still_runs_the_daily_search(tmp_path):
    """An agent an earlier version wrote names tooling/scheduled_daily.py by path: it must still reach daily.sh."""
    calls = tmp_path / "calls"
    python = tmp_path / "fake-python"
    python.write_text('#!/bin/sh\nprintf "%s\\n" "$*" >> "$DAILY_TEST_CALLS"\n')
    python.chmod(0o700)
    root = Path(__file__).resolve().parents[1]
    result = subprocess.run([sys.executable, str(root / "tooling" / "scheduled_daily.py")], cwd=tmp_path,
                            env={**os.environ, "PYTHON": str(python), "DAILY_TEST_CALLS": str(calls)},
                            capture_output=True, text=True, timeout=120)
    assert result.returncode == 0, result.stderr
    assert calls.read_text().splitlines()[0] == "-m tooling.discover run"


def test_daily_shell_runs_every_step_in_order(tmp_path):
    calls = tmp_path / "calls"
    python = tmp_path / "fake-python"
    python.write_text('#!/bin/sh\nprintf "%s\\n" "$*" >> "$DAILY_TEST_CALLS"\n')
    python.chmod(0o700)
    script = Path(__file__).resolve().parents[1] / "tooling" / "daily.sh"
    result = subprocess.run(["/bin/bash", str(script)], env={**os.environ, "PYTHON": str(python),
                            "DAILY_TEST_CALLS": str(calls)}, capture_output=True)
    assert result.returncode == 0
    commands = calls.read_text().splitlines()
    assert commands == ["-m tooling.discover run", "-m tooling.mail_sync sync --if-connected --replies",
                        "-m tooling.capture_mail", "-m tooling.linkedin_alerts run --inbox",
                        "-m tooling.linkedin_alerts resolve", "-m tooling.expiry check", "-m tooling.triage daily --report",
                        "-m tooling.daily_notice send"]


def _bundle(tmp_path, name="Hunter.app"):
    app = tmp_path / name
    root = app / "Contents" / "Resources" / "app"
    (root / "tooling").mkdir(parents=True)
    (app / "Contents" / "Info.plist").write_bytes(plistlib.dumps({"CFBundleIdentifier": "local.example.hunter"}))
    return root


def test_the_agent_of_a_bundle_carries_its_libraries_and_the_apps_name(tmp_path, monkeypatch):
    # the packaged daily search ended with «No module named 'yaml'» and showed as «python3».
    monkeypatch.setenv("PYTHONPATH", "/Apps/Hunter.app/Contents/Resources/pkgs")
    monkeypatch.setenv("CV_DIR", "/home/Library/Application Support/Mi búsqueda/data/cv")
    schedule = Schedule(_bundle(tmp_path), tmp_path / "LaunchAgents", FakeLaunchd())
    schedule.set_enabled(True)
    data = plistlib.loads(schedule.path.read_bytes())
    assert data["EnvironmentVariables"]["PYTHONPATH"] == "/Apps/Hunter.app/Contents/Resources/pkgs"
    assert data["EnvironmentVariables"]["CV_DIR"].endswith("/data/cv")
    assert data["AssociatedBundleIdentifiers"] == ["local.example.hunter"]
    assert data["Label"] == "com.example.jobsearch.daily"


def test_a_project_install_gets_no_bundle_identifier_nor_a_sessions_libraries(tmp_path, monkeypatch):
    monkeypatch.setenv("PYTHONPATH", "/tmp/transient-session-libs")
    monkeypatch.setenv("PYTHONPYCACHEPREFIX", "/tmp/transient-pycache")
    schedule = Schedule(tmp_path / "repo", tmp_path / "LaunchAgents", FakeLaunchd())
    schedule.set_enabled(True)
    data = plistlib.loads(schedule.path.read_bytes())
    assert "AssociatedBundleIdentifiers" not in data
    assert not {"PYTHONPATH", "PYTHONPYCACHEPREFIX"} & set(data["EnvironmentVariables"])


def test_a_project_install_opens_no_plist_above_it(tmp_path):
    # A bug: every schedule read Info.plist two folders above its root before asking whether that root is a
    # bundle's, so a project's schedule opened whatever plist sat there. A read leaves no trace in the schedule,
    # so a child process counts its own.
    (tmp_path / "Info.plist").write_bytes(plistlib.dumps({"CFBundleIdentifier": "local.example.other"}))
    code = ("import sys; sys.path.insert(0, sys.argv[1]); from tooling.daily_schedule import Schedule\n"
            "opened = []\n"
            "sys.addaudithook(lambda event, args: event == 'open' and opened.append(str(args[0])))\n"
            "Schedule(sys.argv[2], sys.argv[3])\n"
            "print(len([path for path in opened if path.endswith('Info.plist')]))")
    done = subprocess.run([sys.executable, "-c", code, str(Path(__file__).resolve().parents[1]),
                           str(tmp_path / "project" / "repo"), str(tmp_path / "LaunchAgents")],
                          capture_output=True, text=True)
    assert (done.returncode, done.stdout.strip()) == (0, "0"), done.stderr


def test_the_next_start_of_a_moved_bundle_corrects_the_agents_path(tmp_path):
    launchd = FakeLaunchd()
    old_root = _bundle(tmp_path / "a")
    Schedule(old_root, tmp_path / "LaunchAgents", launchd).set_enabled(True)
    shutil.rmtree(tmp_path / "a")  # the app moved away: its old place is gone
    moved = Schedule(_bundle(tmp_path / "b"), tmp_path / "LaunchAgents", launchd)
    with pytest.raises(ValueError):
        moved.status()  # until the repair, the saved job looks like another installation's
    assert moved.repair() is True
    data = plistlib.loads(moved.path.read_bytes())
    assert data["WorkingDirectory"] == str(moved.root)
    assert data["ProgramArguments"] == [sys.executable, "-m", "tooling.scheduled_daily"]
    assert moved.status() == "on"
    assert moved.repair() is False


def test_replacing_a_bundle_in_place_brings_an_old_agent_up_to_date(tmp_path, monkeypatch):
    # An agent written by an older version has no libraries path and no bundle association.
    launchd = FakeLaunchd()
    root = _bundle(tmp_path)
    schedule = Schedule(root, tmp_path / "LaunchAgents", launchd)
    schedule.set_enabled(True)
    old = plistlib.loads(schedule.path.read_bytes())
    old.pop("AssociatedBundleIdentifiers")
    old["EnvironmentVariables"].pop("PYTHONPATH", None)
    schedule.path.write_bytes(plistlib.dumps(old))
    monkeypatch.setenv("PYTHONPATH", "/Apps/Hunter.app/Contents/Resources/pkgs")
    assert schedule.repair() is True
    data = plistlib.loads(schedule.path.read_bytes())
    assert data["EnvironmentVariables"]["PYTHONPATH"] == "/Apps/Hunter.app/Contents/Resources/pkgs"
    assert data["AssociatedBundleIdentifiers"] == ["local.example.hunter"]
    assert launchd.loaded
    assert schedule.repair() is False


@pytest.mark.parametrize("other", ["project", "bundle-still-there", "gone-project"])
def test_repair_leaves_another_installations_agent_alone(tmp_path, other):
    launchd = FakeLaunchd()
    if other == "bundle-still-there":
        elsewhere = _bundle(tmp_path / "other")
    else:
        elsewhere = tmp_path / "repo"
        elsewhere.mkdir()
    Schedule(elsewhere, tmp_path / "LaunchAgents", launchd).set_enabled(True)
    if other == "gone-project":
        shutil.rmtree(elsewhere)
    bundle = Schedule(_bundle(tmp_path / "mine"), tmp_path / "LaunchAgents", launchd)
    before = bundle.path.read_bytes()
    assert bundle.repair() is False
    assert bundle.path.read_bytes() == before


@pytest.mark.parametrize("failing", ["bootout", "bootstrap"])
def test_a_failed_reload_keeps_the_saved_agent_and_says_so(tmp_path, failing):
    launchd = FakeLaunchd()
    Schedule(_bundle(tmp_path / "a"), tmp_path / "LaunchAgents", launchd).set_enabled(True)
    shutil.rmtree(tmp_path / "a")
    moved = Schedule(_bundle(tmp_path / "b"), tmp_path / "LaunchAgents", launchd)
    before = moved.path.read_bytes()
    launchd.fail = failing
    with pytest.raises(ValueError):
        moved.repair()
    assert moved.path.read_bytes() == before


def _moved(tmp_path, launchd):
    """An agent saved by the bundle at `a`, which then moved to `b`; returns (server still running from a, bundle b)."""
    root_a = _bundle(tmp_path / "a")
    server = Schedule(root_a, tmp_path / "LaunchAgents", launchd)
    server.set_enabled(True)
    root_b = _bundle(tmp_path / "b")
    shutil.move(str(tmp_path / "a"), str(tmp_path / "gone"))
    shutil.rmtree(tmp_path / "gone")
    return server, Schedule(root_b, tmp_path / "LaunchAgents", launchd)


def test_a_reused_server_keeps_seeing_and_controlling_the_agent_after_the_app_moved(tmp_path):
    launchd = FakeLaunchd()
    server, bundle = _moved(tmp_path, launchd)
    assert bundle.repair() is True
    assert server.status() == "on"  # the server still runs from the old place
    with pytest.raises(ValueError, match="cambió de lugar"):
        server.set_enabled(True)  # it must not write its stale path back
    server.set_enabled(False)
    assert not server.path.exists() and server.status() == "off"


def test_a_stale_server_never_claims_another_installations_agent(tmp_path):
    launchd = FakeLaunchd()
    server, _ = _moved(tmp_path, launchd)
    project = tmp_path / "repo"
    project.mkdir()
    server.path.unlink()
    launchd.loaded = False
    Schedule(project, tmp_path / "LaunchAgents", launchd).set_enabled(True)  # the project's agent takes the label
    with pytest.raises(ValueError, match="otra instalación"):
        server.status()


def test_a_stale_server_does_not_claim_an_agent_of_a_different_app_at_a_bundle_path(tmp_path):
    launchd = FakeLaunchd()
    server, bundle = _moved(tmp_path, launchd)
    bundle.repair()
    other = plistlib.loads(server.path.read_bytes())
    other["AssociatedBundleIdentifiers"] = ["local.someone.else"]
    server.path.write_bytes(plistlib.dumps(other))
    with pytest.raises(ValueError, match="otra instalación"):
        server.status()


def test_a_repair_that_overlaps_switching_the_schedule_off_does_not_bring_it_back(tmp_path):
    import threading
    launchd = FakeLaunchd()
    server, bundle = _moved(tmp_path, launchd)
    result = []
    with bundle._locked():  # the person's switch holds the label; the repair saw the plist exist and must read it only after the switch
        worker = threading.Thread(target=lambda: result.append(bundle.repair()))
        worker.start()
        worker.join(0.3)
        assert worker.is_alive()  # waiting for the lock, not racing it
        server._set_enabled(False)
    worker.join(5)
    assert result == [False]
    assert not bundle.path.exists() and not launchd.loaded


def test_the_scheduled_run_knows_the_window_program_that_posts_the_daily_notice_as_hunter(tmp_path, monkeypatch):
    """The scheduled run does not inherit the launcher's environment; the notice needs BUSQUEDA_VENTANA."""
    monkeypatch.setenv("BUSQUEDA_VENTANA", "/Applications/Hunter.app/Contents/MacOS/busqueda")
    schedule = Schedule(tmp_path / "repo", tmp_path / "LaunchAgents", FakeLaunchd())
    schedule.set_enabled(True)
    env = plistlib.loads(schedule.path.read_bytes())["EnvironmentVariables"]
    assert env["BUSQUEDA_VENTANA"] == "/Applications/Hunter.app/Contents/MacOS/busqueda"
