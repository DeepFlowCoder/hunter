"""Every tooling module imports its siblings by package name, so a stray file cannot replace one.

Intent: the request that each tooling module be imported under one name. A file named capture.py that was
not Hunter's got into capture_mail.py's `import capture` during an audit. Each module must load its own sibling
even when a folder on sys.path holds a file under every sibling's bare name.
"""
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOLING = ROOT / "tooling"
MODULES = sorted(p.stem for p in TOOLING.glob("*.py") if p.stem != "__init__")


def test_a_stray_file_under_a_sibling_name_never_replaces_it(tmp_path):
    stray = tmp_path / "stray"
    stray.mkdir()
    for name in MODULES:
        (stray / f"{name}.py").write_text('raise SystemExit("a stray file was imported")\n', encoding="utf-8")
    code = (
        "import importlib, json, sys\n"
        f"names = {MODULES!r}\n"
        "for name in names:\n"
        "    importlib.import_module('tooling.' + name)\n"
        "bare = sorted(name for name in names if name in sys.modules)\n"
        "print(json.dumps({'bare': bare, 'capture': sys.modules['tooling.capture'].__file__}))\n"
    )
    result = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, timeout=300,
                            env={**os.environ, "PYTHONPATH": str(stray)})
    assert result.returncode == 0, result.stderr[-2000:]
    loaded = json.loads(result.stdout.strip().splitlines()[-1])
    assert loaded["bare"] == []
    assert loaded["capture"] == str(TOOLING / "capture.py")
