"""Chrome.close must take the browser and every helper it started with it, even when a busy machine delays Chrome.

A stub runs in Chrome's place over the debugging pipes. It starts a helper in its own process group that ignores
SIGTERM, then either answers Browser.close and exits or ignores the request. Chrome.close must leave neither process.
"""
import json
import os
import signal
import sys
import time

import pytest

from tests import chrome_pipe
from tests.chrome_pipe import Chrome

STUB = "#!" + sys.executable + "\n" + r'''
import json, os, subprocess, sys, time
state_path = os.environ["CHROME_STUB_STATE"]
helper = subprocess.Popen([sys.executable, "-c",
    "import signal, time; signal.signal(signal.SIGTERM, signal.SIG_IGN); time.sleep(600)"])
state = {"pid": os.getpid(), "pgid": os.getpgid(0), "sid": os.getsid(0), "helper": helper.pid}
tmp = state_path + ".tmp"
with open(tmp, "w") as f:
    json.dump(state, f)
os.replace(tmp, state_path)
if os.environ["CHROME_STUB_MODE"] == "unresponsive":
    time.sleep(600)
buffer = b""
while True:
    chunk = os.read(3, 65536)
    if not chunk:
        break
    buffer += chunk
    while b"\0" in buffer:
        raw, buffer = buffer.split(b"\0", 1)
        message = json.loads(raw)
        if message.get("method") == "Browser.close":
            os.write(4, json.dumps({"id": message["id"], "result": {}}).encode() + b"\0")
            if os.environ["CHROME_STUB_MODE"] == "slow-exit":
                time.sleep(600)
            sys.exit(0)
'''


@pytest.fixture
def stub(tmp_path, monkeypatch):
    script = tmp_path / "chrome"
    script.write_text(STUB)
    script.chmod(0o755)
    state = tmp_path / "state.json"
    monkeypatch.setattr(chrome_pipe, "CHROME", str(script))
    monkeypatch.setenv("CHROME_STUB_STATE", str(state))
    return state


def _wait_for(path, timeout=5):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if path.exists():
            try:
                return json.loads(path.read_text())
            except json.JSONDecodeError:
                pass
        time.sleep(0.02)
    raise AssertionError(f"the Chrome stub did not write {path}")


def _cleanup(chrome):
    if chrome.closed:
        return
    try:
        os.killpg(chrome.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass
    try:
        os.waitpid(chrome.pid, os.WNOHANG)
    except ChildProcessError:
        pass
    try:
        os.close(chrome.write)
        os.close(chrome.read)
    except OSError:
        pass


def test_close_kills_a_helper_left_after_the_browser_exits(stub, monkeypatch, tmp_path):
    monkeypatch.setenv("CHROME_STUB_MODE", "graceful")
    chrome = Chrome(tmp_path / "profile")
    try:
        state = _wait_for(stub)
        assert (state["pgid"], state["sid"]) == (state["pid"], state["pid"])
        chrome.close()
        with pytest.raises(ProcessLookupError):
            os.kill(state["helper"], 0)
        with pytest.raises(ProcessLookupError):
            os.killpg(state["pgid"], 0)
    finally:
        _cleanup(chrome)
    chrome.close()  # a second close is harmless


def test_close_kills_the_group_when_the_browser_hangs_after_answering(stub, monkeypatch, tmp_path):
    monkeypatch.setenv("CHROME_STUB_MODE", "slow-exit")
    monkeypatch.setattr(chrome_pipe, "CLOSE_GRACE", 0.2)
    chrome = Chrome(tmp_path / "profile")
    try:
        state = _wait_for(stub)
        chrome.close()
        with pytest.raises(ProcessLookupError):
            os.kill(state["helper"], 0)
        with pytest.raises(ProcessLookupError):
            os.killpg(state["pgid"], 0)
    finally:
        _cleanup(chrome)


def test_close_kills_the_group_when_chrome_ignores_the_request(stub, monkeypatch, tmp_path):
    monkeypatch.setenv("CHROME_STUB_MODE", "unresponsive")
    monkeypatch.setattr(chrome_pipe, "CLOSE_REQUEST_TIMEOUT", 0.2)
    monkeypatch.setattr(chrome_pipe, "CLOSE_GRACE", 0.2)
    chrome = Chrome(tmp_path / "profile")
    try:
        state = _wait_for(stub)
        chrome.close()
        with pytest.raises(ProcessLookupError):
            os.kill(state["helper"], 0)
        with pytest.raises(ProcessLookupError):
            os.killpg(state["pgid"], 0)
    finally:
        _cleanup(chrome)
