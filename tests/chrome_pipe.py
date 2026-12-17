"""Headless Chrome for the extension tests, over --remote-debugging-pipe.

No debugging port, a throwaway profile under tmp, and only file:// pages from
tests/fixtures: nothing reaches the network or the person's own Chrome profile.
"""
import json
import os
from pathlib import Path
import select
import signal
import time

import pytest

# CI sets PREFILL_TEST_CHROME to the runner's Chrome; on a Mac the app bundle is the default.
CHROME = os.environ.get("PREFILL_TEST_CHROME") or "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
FIXTURES = Path(__file__).parent / "fixtures" / "prellenado"
EXTENSION = Path(__file__).parent.parent / "extension"


NO_CHROME_REASON = "needs Google Chrome"


def has_chrome():
    return os.access(CHROME, os.X_OK)


needs_chrome = pytest.mark.skipif(not has_chrome(), reason=NO_CHROME_REASON)


class Chrome:
    def __init__(self, profile, extra=()):
        to_r, to_w = os.pipe()
        from_r, from_w = os.pipe()
        # Duplicate above 2 first, so the dup2 file actions never alias fds 3 and 4.
        high = [os.dup(fd) for fd in (to_r, from_w)]
        actions = [(os.POSIX_SPAWN_DUP2, high[0], 3), (os.POSIX_SPAWN_DUP2, high[1], 4),
                   (os.POSIX_SPAWN_OPEN, 1, "/dev/null", os.O_WRONLY, 0),
                   (os.POSIX_SPAWN_OPEN, 2, "/dev/null", os.O_WRONLY, 0)]
        # Without --use-mock-keychain the first HTTPS page makes Chrome fetch its encryption key from
        # the macOS Keychain through the system framework, past the conftest `security` stub: under a
        # HOME with no keychain that opens a «keychain not found» dialog and the page never loads.
        args = [CHROME, "--headless=new", f"--user-data-dir={profile}", "--remote-debugging-pipe",
                "--no-first-run", "--no-default-browser-check", "--disable-sync", "--use-mock-keychain",
                "--disable-background-networking", "--disable-component-update", *extra, "about:blank"]
        self.pid = os.posix_spawn(CHROME, args, dict(os.environ), file_actions=actions)
        for fd in (to_r, from_w, *high):
            os.close(fd)
        self.write, self.read, self.buffer, self.next = to_w, from_r, b"", 0

    def send(self, method, params=None, session=None, timeout=20):
        self.next += 1
        message = {"id": self.next, "method": method, "params": params or {}}
        if session:
            message["sessionId"] = session
        os.write(self.write, json.dumps(message).encode() + b"\0")
        deadline = time.monotonic() + timeout
        while True:
            while b"\0" not in self.buffer:
                left = deadline - time.monotonic()
                if left <= 0 or not select.select([self.read], [], [], left)[0]:
                    raise TimeoutError(f"Chrome did not answer {method}")
                chunk = os.read(self.read, 1 << 20)
                if not chunk:
                    raise RuntimeError("Chrome closed the pipe")
                self.buffer += chunk
            raw, self.buffer = self.buffer.split(b"\0", 1)
            answer = json.loads(raw)
            if answer.get("id") == self.next:
                if "error" in answer:
                    raise RuntimeError(f"{method}: {answer['error']}")
                return answer.get("result", {})

    def open(self, url):
        target = self.send("Target.createTarget", {"url": url})["targetId"]
        session = self.send("Target.attachToTarget", {"targetId": target, "flatten": True})["sessionId"]
        page = Page(self, target, session)
        # A new target starts as a finished about:blank; wait for the real page.
        page.wait(f"location.href === {json.dumps(url)} && document.readyState === 'complete'")
        return page

    def close(self):
        try:
            self.send("Browser.close", timeout=5)
        except (OSError, RuntimeError, TimeoutError):
            pass
        for _ in range(50):
            if os.waitpid(self.pid, os.WNOHANG)[0]:
                break
            time.sleep(0.1)
        else:
            os.kill(self.pid, signal.SIGKILL)
            os.waitpid(self.pid, 0)
        os.close(self.write)
        os.close(self.read)


class Page:
    def __init__(self, chrome, target, session):
        self.chrome, self.target, self.session = chrome, target, session

    def eval(self, expression, context=None, wait=False, gesture=False):
        params = {"expression": expression, "returnByValue": True, "awaitPromise": wait, "userGesture": gesture}
        if context:
            params["contextId"] = context
        answer = self.chrome.send("Runtime.evaluate", params, self.session)
        if "exceptionDetails" in answer:
            raise AssertionError(answer["exceptionDetails"].get("exception", {}).get("description")
                                 or answer["exceptionDetails"])
        return answer["result"].get("value")

    def wait(self, condition, timeout=10, context=None):
        deadline = time.monotonic() + timeout
        while not self.eval(f"Boolean({condition})", context):
            if time.monotonic() > deadline:
                raise TimeoutError(condition)
            time.sleep(0.05)

    def isolated(self):
        """A content-script-like world: same DOM, separate JS globals."""
        frame = self.chrome.send("Page.getFrameTree", session=self.session)["frameTree"]["frame"]["id"]
        return self.chrome.send("Page.createIsolatedWorld", {"frameId": frame, "worldName": "mi-busqueda"},
                                self.session)["executionContextId"]

    def close(self):
        self.chrome.send("Target.closeTarget", {"targetId": self.target})
