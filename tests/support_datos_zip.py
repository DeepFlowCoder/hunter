"""Helpers and fixtures of test_datos_zip.py that other test files share; imported from here, never from the test file."""
import hashlib
import json
import os
import sqlite3
from tooling import pipeline_db


def make_search(root, rows=("Analista A", "Analista B"), extra=True):
    """A «Mi búsqueda» with one of everything the package carries and one of everything it leaves out."""
    files = {
        "data/targets.yaml": "companies: []\n",
        "data/profiles/datos.yaml": "titles: {analista: 20}\n",
        "data/profiles/ops.yaml": "titles: {operaciones: 20}\n",
        "data/cv/maestro.md": "# CV sintético\n",
        "data/memoria/perfil.json": json.dumps({"version": 1, "topics": {}}),
        "data/banco/historias/h1.md": "---\nid: h1\n---\nUna historia.\n",
        "data/banco/historias/h2.md": "---\nid: h2\n---\nOtra historia.\n",
        "Opportunities/acme/cv.md": "cv para acme\n",
        "Opportunities/acme/nota.md": "nota\n",
        "recordings/r1.m4a": "audio sintético",
        "canal-versiones": "prueba\n",
    }
    leave = {
        "data/respaldos/pipeline_2026-12-01.sqlite": "copia diaria",
        "data/models/m.bin": "modelo",
        "data/transcription-env/bin/python": "py",
        "data/pipeline.sqlite.app.lock": "",
        "data/search-errors.log": "traceback",
        "data/tmp/x": "temporal",
        "data/__pycache__/a.pyc": "pyc",
        "data/gmail_state.json": json.dumps({"connected": True, "email": "persona@example.com"}),
        "data/phone.json": "{}",
        "data/prellenado/navegador.json": json.dumps({"token_sha256": "0" * 64}),
        "data/import_record.json": json.dumps({"imported_on": "2026-12-01"}),
        "Extensión de Chrome/manifest.json": "{}",
        "antes-de-importar/Hunter-datos-viejo.zip": "viejo",
        "data/.private-abc123": "{interrupted write, a secret",
        "data/profiles/.private-def456": "titles: {leftover: 1}\n",
    }
    for rel, text in {**files, **(leave if extra else {})}.items():
        path = os.path.join(root, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
    db = os.path.join(root, "data", "pipeline.sqlite")
    con = sqlite3.connect(db)
    pipeline_db.ensure_schema(con)
    for i, title in enumerate(rows):
        con.execute("INSERT INTO opportunities(key, company, title, status) VALUES (?,?,?,?)", (f"k{i}", "Acme", title, "New"))
    con.commit()
    con.close()
    return db


def tree(root, skip=()):
    out = {}
    for folder, _, names in os.walk(root):
        for n in names:
            full = os.path.join(folder, n)
            rel = os.path.relpath(full, root)
            if not any(rel.startswith(s) for s in skip):
                out[rel] = hashlib.sha256(open(full, "rb").read()).hexdigest()
    return out
