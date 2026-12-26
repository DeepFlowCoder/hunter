"""Reentrant thread + process lock for the app and its scheduled daily run."""
import fcntl
import os
import threading


class ProcessLock:
    def __init__(self, path):
        self.path = path
        self.thread = threading.RLock()
        self.depth = 0
        self.owner = None  # ident of the thread holding the lock, so a test can tell whose fetch is under it
        self.fd = None

    def __enter__(self):
        self.thread.acquire()
        try:
            if self.depth == 0:
                os.makedirs(os.path.dirname(os.path.abspath(self.path)), exist_ok=True)
                self.fd = os.open(self.path, os.O_CREAT | os.O_RDWR, 0o600)
                try:
                    fcntl.flock(self.fd, fcntl.LOCK_EX)
                except BaseException:
                    os.close(self.fd)
                    self.fd = None
                    raise
                self.owner = threading.get_ident()
            self.depth += 1
            return self
        except BaseException:
            self.thread.release()
            raise

    def __exit__(self, *exc):
        try:
            self.depth -= 1
            if self.depth == 0:
                self.owner = None
                if self.fd is not None:  # close releases flock even when the operation failed
                    os.close(self.fd)
                self.fd = None
        finally:
            self.thread.release()
