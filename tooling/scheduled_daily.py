"""launchd entry point. No scheduling or credential reads happen at import time.

It runs daily.sh in a private temp folder and holds no lock: each step takes the app's lock itself
(`pipeline_db.lock`), only around its database, state and cache reads and writes, so the app's screens
keep answering while a step reads boards, mail or a model."""
import os
import subprocess
import sys
import tempfile

if __name__ == "__main__" and not __package__:
    # Launched by path, as an agent written before the package-name launch does: run this module as
    # `-m tooling.scheduled_daily` from its root, so the tooling imports below resolve. An import under the
    # bare name never reaches this, so importing the module schedules nothing.
    os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    os.execv(sys.executable, [sys.executable, "-m", "tooling.scheduled_daily", *sys.argv[1:]])

from tooling import pipeline_db  # noqa: E402 - reached only under the package name, after the by-path hand-over above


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
