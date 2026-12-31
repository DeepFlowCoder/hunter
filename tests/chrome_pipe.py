"""Headless Chrome for the extension tests, over --remote-debugging-pipe.

No debugging port, a throwaway profile under tmp, and only file:// pages from
tests/fixtures: nothing reaches the network or the person's own Chrome profile.
"""
import json
import os
from pathlib import Path
import selectors
import signal
import time

import pytest

# CI sets PREFILL_TEST_CHROME to the runner's Chrome; on a Mac the app bundle is the default.
CHROME = os.environ.get("PREFILL_TEST_CHROME") or "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
FIXTURES = Path(__file__).parent / "fixtures" / "prellenado"
EXTENSION = Path(__file__).parent.parent / "extension"


NO_CHROME_REASON = "needs Google Chrome"
# Chrome's answer to a command that may run JavaScript when the document it was sent to had not answered it by the time
# the next document's host attached (kTargetClosedMessage in Chromium's content/browser/devtools/devtools_session.cc).
NAVIGATED = "Inspected target navigated or closed"
# Seconds close() gives Browser.close to answer and Chrome to exit before killing its group, and the cap before it declares the group stuck.
CLOSE_REQUEST_TIMEOUT = 5
CLOSE_GRACE = 5
CLOSE_KILL_TIMEOUT = 30


class Navigated(RuntimeError):
    """Chrome dropped the command: the page moved to another document, or closed, before the one it reached answered."""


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
        # Without --force-prefers-no-reduced-motion, Chrome on a Mac takes prefers-reduced-motion from the system's
        # Reduce Motion setting, which the hosted macOS runner has on, so every test would run the reduced-motion
        # paths there and the full-motion ones on Linux. Chrome checks the switch before the system setting; a test
        # of a reduced-motion path sets it with Emulation.setEmulatedMedia, which wins over the switch.
        args = [CHROME, "--headless=new", f"--user-data-dir={profile}", "--remote-debugging-pipe",
                "--no-first-run", "--no-default-browser-check", "--disable-sync", "--use-mock-keychain",
                "--disable-background-networking", "--disable-component-update", "--force-prefers-no-reduced-motion",
                *extra, "about:blank"]
        # Its own session gives Chrome a private process group, so close() can signal every helper it
        # starts without touching the test runner or the person's own browser.
        self.pid = os.posix_spawn(CHROME, args, dict(os.environ), file_actions=actions, setsid=True)
        for fd in (to_r, from_w, *high):
            os.close(fd)
        self.write, self.read, self.buffer, self.next, self.events = to_w, from_r, b"", 0, []
        self.closed = False

    def receive(self, deadline, missing):
        """Chrome's next message, an answer or an event; TimeoutError(missing) if none comes by the deadline."""
        while b"\0" not in self.buffer:
            left = deadline - time.monotonic()
            if left <= 0:
                raise TimeoutError(missing)
            # select() refuses any fd at or above FD_SETSIZE (1024): in a full test run, a pipe can get a
            # higher number. A selector polls the fd whatever its number.
            with selectors.DefaultSelector() as selector:
                selector.register(self.read, selectors.EVENT_READ)
                if not selector.select(left):
                    raise TimeoutError(missing)
            chunk = os.read(self.read, 1 << 20)
            if not chunk:
                raise RuntimeError("Chrome closed the pipe")
            self.buffer += chunk
        raw, self.buffer = self.buffer.split(b"\0", 1)
        return json.loads(raw)

    def send(self, method, params=None, session=None, timeout=20):
        self.next += 1
        message = {"id": self.next, "method": method, "params": params or {}}
        if session:
            message["sessionId"] = session
        os.write(self.write, json.dumps(message).encode() + b"\0")
        deadline = time.monotonic() + timeout
        while True:
            answer = self.receive(deadline, f"Chrome did not answer {method}")
            if "method" in answer:
                self.events.append(answer)
            elif answer.get("id") == self.next:
                if "error" in answer:
                    error = Navigated if answer["error"].get("message") == NAVIGATED else RuntimeError
                    raise error(f"{method}: {answer['error']}")
                return answer.get("result", {})

    def event(self, session, match, deadline, missing):
        """The params of the session's first event, kept or still to come, that match(method, params) accepts. The
        session's events before it are dropped: each wait starts after the last one's event."""
        while True:
            for i, event in enumerate(self.events):
                if event.get("sessionId") == session and match(event["method"], event["params"]):
                    self.events = [e for e in self.events[:i] if e.get("sessionId") != session] + self.events[i + 1:]
                    return event["params"]
            message = self.receive(deadline, missing)
            if "method" in message:
                self.events.append(message)

    def open(self, url):
        target = self.send("Target.createTarget", {"url": url})["targetId"]
        session = self.send("Target.attachToTarget", {"targetId": target, "flatten": True})["sessionId"]
        page = Page(self, target, session)
        # A new target starts as a finished about:blank; wait for the real page.
        page.wait(f"location.href === {json.dumps(url)} && document.readyState === 'complete'")
        return page

    def close(self):
        """Asks Chrome to close, then kills its process group and returns once no browser or helper is left."""
        if self.closed:
            return
        try:
            self.send("Browser.close", timeout=CLOSE_REQUEST_TIMEOUT)
        except (OSError, RuntimeError, TimeoutError):
            pass
        else:
            deadline = time.monotonic() + CLOSE_GRACE
            while time.monotonic() < deadline and not self._reaped():
                time.sleep(0.05)
        self._kill_group()
        os.close(self.write)
        os.close(self.read)
        self.closed = True

    def _reaped(self):
        try:
            return bool(os.waitpid(self.pid, os.WNOHANG)[0])
        except ChildProcessError:
            return True

    def _kill_group(self):
        """SIGKILLs every process in the launch's group and waits until all are gone and the browser is reaped."""
        deadline = time.monotonic() + CLOSE_KILL_TIMEOUT
        while True:
            try:
                os.killpg(self.pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                pass
            reaped = self._reaped()
            try:
                os.killpg(self.pid, 0)
            except ProcessLookupError:
                if reaped:
                    return
            except PermissionError:
                pass
            if time.monotonic() >= deadline:
                raise RuntimeError(f"Chrome process group {self.pid} was still alive after {CLOSE_KILL_TIMEOUT} s")
            time.sleep(0.05)


class Page:
    def __init__(self, chrome, target, session):
        self.chrome, self.target, self.session, self.watched = chrome, target, session, False

    def navigate(self, url, timeout=10):
        """Page.navigate, returning once the document it ends on, past any redirect, has loaded."""
        deadline = time.monotonic() + timeout
        self.watch()
        result = self.chrome.send("Page.navigate", {"url": url}, self.session)
        if result.get("errorText"):
            raise RuntimeError(f"Page.navigate: {result['errorText']}")
        self.loaded(result["loaderId"], deadline)

    def goes(self, start, timeout=10):
        """Runs start(), which sends the page to another document, and returns once that document has loaded.

        Nothing is asked of the page in between. Chrome holds what is sent once the browser has started the move and
        gives it to the next document, but answers «Inspected target navigated or closed» to a question the document
        being left had received and not answered when the next one commits, and a question that reaches the page
        before the move starts is answered by the document being left. The next document's own events say when it
        has committed and loaded.
        A page restored from the back-forward cache commits as BackForwardCacheRestore and fires no load: it is not
        the document awaited, so only a page that then loads again (the deck reloads such a page) ends the wait."""
        deadline = time.monotonic() + timeout
        self.watch()
        before = self.chrome.send("Page.getFrameTree", session=self.session)["frameTree"]["frame"]["loaderId"]
        start()
        loader = self.chrome.event(
            self.session, lambda method, p: method == "Page.frameNavigated" and p["type"] == "Navigation"
            and "parentId" not in p["frame"] and p["frame"]["loaderId"] != before,
            deadline, "the page did not go to another document")["frame"]["loaderId"]
        self.loaded(loader, deadline)

    def watch(self):
        if not self.watched:
            self.chrome.send("Page.enable", session=self.session)
            self.chrome.send("Page.setLifecycleEventsEnabled", {"enabled": True}, self.session)
            self.watched = True

    def loaded(self, loader, deadline):
        self.chrome.event(self.session, lambda method, p: method == "Page.lifecycleEvent" and p["name"] == "load"
                          and p["loaderId"] == loader, deadline, "the page's next document did not load")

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
        """Once the browser has started a move to another document, Chrome holds each new poll for the next document,
        but a poll that already reached the document being left, and that it had not answered when the next one
        commits, is answered Navigated (see goes()). That poll read neither document, so the wait goes on."""
        deadline = time.monotonic() + timeout
        while True:
            try:
                if self.eval(f"Boolean({condition})", context):
                    return
            except Navigated:
                pass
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


def settle_page(page):
    """Wait for a page change's cross-document view transition to be over.

    The transition starts with the new document's first paint, after the frame's animation-frame callbacks run, so a
    task scheduled after the frame is the first moment it can be seen. While it runs, hit-testing lands on the
    transition's snapshot and not on the page; `document.getAnimations()` does not report the transition itself, so
    the root's :active-view-transition pseudo-class is what says it is over.
    """
    page.eval("new Promise(done => requestAnimationFrame(() => requestAnimationFrame(() => setTimeout(done, 0))))",
              wait=True)
    page.wait("(!CSS.supports('selector(:active-view-transition)') || "
              "!document.documentElement.matches(':active-view-transition')) && "
              "document.getAnimations({subtree: true}).every(a => a.playState !== 'running')")
