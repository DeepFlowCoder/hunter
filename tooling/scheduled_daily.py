"""launchd entry point. No scheduling or credential reads happen at import time.

It runs daily.sh in a private temp folder and holds no lock: each step takes the app's lock itself
(`pipeline_db.lock`), only around its database, state and cache reads and writes, so the app's screens
keep answering while a step reads boards, mail or a model."""
import os
import subprocess
import sys
import tempfile

try:
    import pipeline_db
except ImportError:
    from tooling import pipeline_db


def run(root=None, runner=None):
    root = root or pipeline_db.ROOT
    runner = runner or subprocess.run
    with tempfile.TemporaryDirectory(prefix="job-search-daily-") as tmp:
        env = {**os.environ, "TMPDIR": tmp}
        env.setdefault("PYTHON", sys.executable)  # launchd's PATH may name another python3 than the one running this
        return runner(["/bin/bash", os.path.join(root, "tooling", "daily.sh")],
                      cwd=root, env=env, check=False).returncode


if __name__ == "__main__":
    raise SystemExit(run())
