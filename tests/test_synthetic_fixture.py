"""The synthetic search of tests/bench_screens.py keeps to its own folder.

Intent source: the fixture's promise that every private path points into its temp directory, which the speed
bench, the UX export and the public page's pictures stand on, and the bug this guards: a private-path setting
handed down by the shell survived `isolate` when the fixture did not bind it. With `HUNTER_DATOS` handed down a
screen would read that data folder, and with `PIPELINE_BACKUP_DIR` a save would keep its backup in that folder
and prune an older one there.
"""
import json
import os
import subprocess
import sys
from pathlib import Path

from tooling import daily_schedule

ROOT = Path(__file__).resolve().parents[1]
# Every setting the app takes a private path from: the project's own list and the four read outside it.
SETTINGS = daily_schedule.DATA_ENV + ("PIPELINE_ROOT", "PIPELINE_BACKUP_DIR", "PIPELINE_SNAPSHOT_DIR", "HUNTER_DATOS")
# Isolation rebinds the process itself, so it is observed in a process of its own. The app's modules fix most
# private paths when they load; a path they read later is taken from the environment, which is listed too.
PROBE = """
import json, os, sys
root, home, outside = sys.argv[1:]
sys.path.insert(0, root)
from tests import bench_screens as bench
bench.isolate(home)
from tooling import app
held = {f"{name}.{key}": str(value) for name, module in sorted(sys.modules.items()) if name.startswith("tooling.")
        for key, value in vars(module).items()
        if isinstance(value, (str, os.PathLike)) and str(value).startswith(outside)}
print(json.dumps({"environment": {k: v for k, v in os.environ.items() if v.startswith(outside)}, "modules": held}))
"""


def test_isolation_leaves_no_inherited_private_path(tmp_path):
    outside, home = tmp_path / "outside", tmp_path / "home"
    home.mkdir()
    inherited = {name: str(outside / name.lower()) for name in SETTINGS}
    done = subprocess.run([sys.executable, "-c", PROBE, str(ROOT), str(home), str(outside)],
                          env={**os.environ, **inherited}, capture_output=True, text=True, timeout=120)
    assert done.returncode == 0, done.stderr[-2000:]
    assert json.loads(done.stdout.splitlines()[-1]) == {"environment": {}, "modules": {}}
    assert not outside.exists()


# Intent source: the same promise, for the app tests/measure_ux.py serves over the fixture, and the bug this
# guards: its schedule looked for a packaged app's Info.plist two folders above its root, one above the fixture.
AROUND = """
import json, os, sys
from pathlib import Path
root, home, around = sys.argv[1:]
sys.path.insert(0, root)
touched = set()
sys.addaudithook(lambda event, args: touched.update(
    os.fsdecode(a) for a in args if isinstance(a, (str, bytes, os.PathLike)) and os.fsdecode(a).startswith(around)))
from tests import measure_ux
app, client, keys, server = measure_ux.start(Path(home))
client.get("/")
server.shutdown()
server.server_close()
print(json.dumps(sorted(os.path.relpath(p, around) for p in touched if not (p + os.sep).startswith(home + os.sep))))
"""


def test_the_served_synthetic_app_touches_nothing_around_its_folder(tmp_path):
    home = tmp_path / "above" / "beside" / "home"
    home.mkdir(parents=True)
    done = subprocess.run([sys.executable, "-c", AROUND, str(ROOT), str(home), str(tmp_path)],
                          capture_output=True, text=True, timeout=300)
    assert done.returncode == 0, done.stderr[-2000:]
    assert json.loads(done.stdout.splitlines()[-1]) == []
