"""Seed synthetic private files in the checkout and audit that pytest neither reads nor changes them.

The CI job runs `seed` before pytest, loads this module as a pytest plugin to record any access under
the checkout's data/, Opportunities/ or recordings/ folders, runs pytest, then runs `verify`. In a parallel
run every worker process records its own accesses and the controller writes them all to the one log.
"""
import hashlib
import json
import os
from pathlib import Path
import sys

import pytest

FOLDERS = ("data", "Opportunities", "recordings")
FILES = {
    "data/targets.yaml": "- company: Synthetic Co\n  bucket: global\n  ats: greenhouse\n  token: synth\n",
    "data/contactos.yaml": "contacts: []\n",
    "data/profiles/synthetic.yaml": "name: synthetic\nlabel: Synthetic\ntitles: {engineer: 25}\n",
    "data/targeting_profile.yaml": "titles: {engineer: 25}\n",
    "data/encuesta.json": '{"q_do": "synthetic"}\n',
    "data/memoria/perfil.json": '{"version": 1, "topics": {}}\n',
    "data/perfil_publico.json": '{"hash": "synthetic"}\n',
    "data/misma_empresa.json": '{"pending": null}\n',
    "data/gmail_state.json": '{"connected": false}\n',
    "data/mail_events.json": '{"events": []}\n',
    "data/daily_notice.json": '{"sent": []}\n',
    "data/phone.json": '{"host": "", "enabled": false}\n',
    "data/pipeline.sqlite": "SQLite format 3\x00synthetic-proof",
    "data/pipeline.xlsx": "synthetic xlsx proof",
    "data/pipeline_data.js": "window.PIPELINE_DB = 'synthetic-proof';\n",
    "data/pipeline.sql": "-- synthetic proof\n",
    "data/opp_folder_map.json": "{}",
    "data/jh_tasks.json": '{"tasks": []}\n',
    "data/board_discovery.sqlite": "SQLite format 3\x00synthetic-proof",
    "data/postular.yaml": "first_name: Synthetic\n",
    "data/prellenado/estado.json": "{}",
    "data/linkedin/Connections.csv": "First Name,Last Name,Company,Position\nSynth,Person,Synthetic Co,Engineer\n",
    "data/linkedin/inbox/synthetic.eml": "Subject: Synthetic alert\n\nSynthetic body\n",
    "data/cv/maestro.md": "# Synthetic master CV\n\n- Built synthetic proof tools.\n",
    "data/cv/variantes/Synthetic.md": "# Synthetic variant\n",
    "data/banco/historias/h1.md": "---\nid: h1\n---\nSynthetic story.\n",
    "data/segundo_lector/estado.json": "{}",
    "data/segundo_lector/uso.jsonl": "",
    "data/evaluations/e.json": "{}",
    "data/respaldos/pipeline_2026-12-01.sqlite": "SQLite format 3\x00synthetic-backup",
    "data/publicar_privado.txt": "# synthetic private terms\nSynthetic Person\nother-synthetic-project\n",
    "data/ux-review/sentinel.txt": "synthetic proof sentinel\n",
    "Opportunities/Synthetic-Co_Engineer/JD.md": "# Synthetic JD\n\nSynthetic role.\n",
    "Opportunities/Synthetic-Co_Engineer/README.md": "# Synthetic role\n",
    "recordings/synthetic.m4a": "synthetic audio proof",
}


def _digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def seed(root, manifest):
    root = Path(root)
    for folder in FOLDERS:
        if (root / folder).exists():
            raise SystemExit(f"refusing to seed over existing private folder: {root / folder}")
    hashes = {}
    for rel, text in FILES.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode("utf-8"))
        hashes[rel] = _digest(path)
    Path(manifest).write_text(json.dumps(hashes, indent=2))
    print(f"seeded {len(hashes)} synthetic private files")


def verify(root, manifest, log):
    root = Path(root)
    expected = json.loads(Path(manifest).read_text())
    changed = []
    for rel, digest in expected.items():
        path = root / rel
        if not path.is_file() or _digest(path) != digest:
            changed.append(rel)
    extra = []
    for folder in FOLDERS:
        for path in sorted((root / folder).rglob("*")):
            if path.is_file() and str(path.relative_to(root)) not in expected:
                extra.append(str(path.relative_to(root)))
    try:
        accesses = json.loads(Path(log).read_text())
    except FileNotFoundError:
        accesses = ["missing audit log"]
    if changed or extra or accesses:
        print(f"seeded private files failed: changed={changed} extra={extra} reads={accesses}", file=sys.stderr)
        return 1
    print(f"verified {len(expected)} synthetic private files unchanged and unread")
    return 0


_WATCH = []
if os.environ.get("HUNTER_SEEDED_ROOT"):
    _root = os.path.realpath(os.environ["HUNTER_SEEDED_ROOT"])
    _WATCH = [os.path.realpath(os.path.join(_root, name)) for name in FOLDERS]
_ACCESSES = []
_SEEN = set()
_WORKER_KEY = "seeded_private_accesses"


def _watched(path, mode=None):
    if isinstance(path, bytes):
        path = os.fsdecode(path)
    if not isinstance(path, (str, os.PathLike)):
        return None
    path = os.fspath(path)
    if not os.path.isabs(path):
        if mode is None:
            return None  # shutil.rmtree's os.open uses relative names with dir_fd; not a checkout path
        path = os.path.abspath(path)
    real = os.path.realpath(path)
    for base in _WATCH:
        if real == base or real.startswith(base + os.sep):
            return real
    return None


def _audit(event, args):
    if event not in ("open", "os.listdir", "os.scandir", "os.remove", "os.rename", "os.mkdir"):
        return
    real = _watched(args[0] if args else None, args[1] if len(args) > 1 else None)
    if real is None:
        return
    key = (event, real)
    if key in _SEEN:
        return
    _SEEN.add(key)
    _ACCESSES.append({"event": event, "path": real})


if _WATCH:
    sys.addaudithook(_audit)


@pytest.hookimpl(optionalhook=True)
def pytest_testnodedown(node, error):
    """On the controller of a parallel run (pytest-xdist): each worker's accesses join the one log the controller
    writes. A worker that hands none over, because it died, counts as an access, so the audit fails rather than
    passing on a log that lacks that worker's reads."""
    if not _WATCH:
        return
    handed = getattr(node, "workeroutput", {}).get(_WORKER_KEY)
    if handed is None:
        _ACCESSES.append({"event": "worker ended without its audit", "path": node.gateway.id})
    else:
        _ACCESSES.extend(handed)


def pytest_sessionfinish(session, exitstatus):
    log = os.environ.get("HUNTER_SEEDED_LOG")
    if not (_WATCH and log):
        return
    workeroutput = getattr(session.config, "workeroutput", None)
    if workeroutput is not None:  # a worker of a parallel run: the controller writes the log for every worker
        workeroutput[_WORKER_KEY] = _ACCESSES
        return
    Path(log).write_text(json.dumps(_ACCESSES, indent=2))
    if _ACCESSES:
        session.exitstatus = 1
        print(f"seeded private files were accessed: {_ACCESSES[:5]}", file=sys.stderr)


if __name__ == "__main__":
    command = sys.argv[1]
    if command == "seed":
        seed(sys.argv[2], sys.argv[3])
    elif command == "verify":
        raise SystemExit(verify(sys.argv[2], sys.argv[3], sys.argv[4]))
    else:
        raise SystemExit(f"unknown command: {command}")
