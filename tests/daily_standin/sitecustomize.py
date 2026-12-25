"""The network of the scheduled run's step processes in tests/test_daily_locks.py, which alone puts this folder on
PYTHONPATH (Python imports sitecustomize at every start).

Board addresses are answered from the recorded fixtures named in DAILY_STANDIN, every other address with a 404; the
first board read waits, bounded, until the test lets it go; each read notes whether this process held the app's lock
then; a connection that would leave this machine, and the notice programs, are refused."""
import fcntl
import io
import json
import os
import socket
import subprocess
import time
import urllib.error
import urllib.request
import urllib.response
from email.message import Message

CONF = json.loads(os.environ["DAILY_STANDIN"])
_mine = set()  # descriptors of the lock file this process holds an exclusive flock on

_flock, _close = fcntl.flock, os.close


def _is_lock(fd):
    try:
        return os.fstat(fd).st_ino == os.stat(CONF["lock"]).st_ino
    except OSError:
        return False


def flock(fd, operation):
    _flock(fd, operation)
    number = fd if isinstance(fd, int) else fd.fileno()
    if operation & fcntl.LOCK_EX and _is_lock(number):
        _mine.add(number)
    elif operation & fcntl.LOCK_UN:
        _mine.discard(number)


def close(fd):
    _mine.discard(fd)  # closing the descriptor is how ProcessLock lets go
    _close(fd)


fcntl.flock, os.close = flock, close


def _open(self, fullurl, data=None, timeout=None):
    url = fullurl.full_url if isinstance(fullurl, urllib.request.Request) else fullurl
    with open(CONF["log"], "a", encoding="utf-8") as f:
        f.write(json.dumps({"url": url, "held": bool(_mine)}) + "\n")
    if url in CONF["boards"] and not os.path.exists(CONF["reached"]):
        with open(CONF["reached"], "w", encoding="utf-8"):
            pass
        deadline = time.monotonic() + 60  # a test that never lets go still ends
        while not os.path.exists(CONF["gate"]) and time.monotonic() < deadline:
            time.sleep(0.02)
    path = CONF["boards"].get(url)
    if path is None:
        raise urllib.error.HTTPError(url, 404, "Not Found", Message(), io.BytesIO(b""))
    with open(path, "rb") as f:
        return urllib.response.addinfourl(io.BytesIO(f.read()), Message(), url, code=200)


urllib.request.OpenerDirector.open = _open

_connect = socket.socket.connect


def connect(self, address):
    if self.family in (socket.AF_INET, socket.AF_INET6) and address[0] not in ("127.0.0.1", "::1", "localhost"):
        raise OSError(f"the test network refuses {address[0]}")
    return _connect(self, address)


socket.socket.connect = connect

_popen_init = subprocess.Popen.__init__


def popen_init(self, args, *rest, **kwargs):
    program = os.path.basename(str(args[0] if isinstance(args, (list, tuple)) else args))
    if program in ("osascript", "claude"):
        raise FileNotFoundError(program)  # the notice and the Claude plan stay off this run
    _popen_init(self, args, *rest, **kwargs)


subprocess.Popen.__init__ = popen_init
