"""launchd entry point. No scheduling or credential reads happen at import time."""
import os
import subprocess
import sys
import tempfile

try:
    import pipeline_db
    from process_lock import ProcessLock
except ImportError:
    from tooling import pipeline_db
    from tooling.process_lock import ProcessLock


def run(root=None, runner=None):
    root = root or pipeline_db.ROOT
    runner = runner or subprocess.run
    # The lock also covers opportunity files and their folder map. A separate
    # TMPDIR keeps pipeline_db.WORK out of other checkouts' shared temp file.
    lock = ProcessLock(pipeline_db.DB + ".app.lock")
    with tempfile.TemporaryDirectory(prefix="job-search-daily-") as tmp:
        env = {**os.environ, "TMPDIR": tmp, "DAILY_DEFER_TRIAGE": "1"}
        with lock:
            discovery_rc = runner(["/bin/bash", os.path.join(root, "tooling", "daily.sh")],
                                  cwd=root, env=env, check=False).returncode
        # triage owns short lock scopes itself; the parent must not retain a
        # process lock while its child waits on Anthropic (or on that lock).
        python = env.get("PYTHON") or sys.executable
        triage_rc = runner([python, os.path.join(root, "tooling", "triage.py"), "daily", "--report"],
                           cwd=root, env=env, check=False).returncode
        with lock:
            runner([python, os.path.join(root, "tooling", "daily_notice.py"), "send"],
                   cwd=root, env=env, check=False)
        return discovery_rc or triage_rc


if __name__ == "__main__":
    raise SystemExit(run())
