"""Tus datos (tooling/datos_zip.py): the export and the import of a .zip or a folder.

Intent (the request to export and import data): borrar todo de Hunter de la compu y poder volver a llenarlo
importando un folder o un .zip. Hecho cuando: ida y vuelta idéntica; cada rechazo falla sin su guarda; un cambio fallido
devuelve lo anterior; la carpeta del proyecto entra sin código ni .git. Every file here is synthetic.
"""
import hashlib
import json
import os
import sqlite3
import zipfile

import pytest

from tooling import datos_zip, pipeline_db
from tooling.process_lock import ProcessLock
from tooling.datos_zip import Rechazo, Stage

NOW = datos_zip.datetime.datetime(2026, 12, 10, 19, 36, 0).astimezone()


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


def package(zip_path, base=None):
    stage = Stage(base)
    try:
        datos_zip.stage_zip(str(zip_path), stage)
        return stage, datos_zip.inspect(stage)
    except BaseException:
        stage.discard()
        raise


@pytest.fixture
def mine(tmp_path):
    root = tmp_path / "origen"
    root.mkdir()
    db = make_search(str(root))
    out = tmp_path / "Hunter-datos.zip"
    datos_zip.export(str(root), str(out), db=db, now=NOW)
    return root, db, out


def test_export_lists_every_file_with_its_hash_and_leaves_out_what_stays_on_this_mac(mine):
    root, db, out = mine
    with zipfile.ZipFile(out) as z:
        manifest = json.loads(z.read("hunter-datos.json"))
        names = set(z.namelist())
        assert manifest["formato"] == 1 and manifest["fecha"].startswith("2026-12-10")
        for e in manifest["archivos"]:
            data = z.read(e["ruta"])
            assert (len(data), hashlib.sha256(data).hexdigest()) == (e["tamano"], e["sha256"])
    for left_out in ("respaldos", "models", "transcription-env", ".lock", ".log", "/tmp/", "__pycache__",
                     "gmail_state", "phone.json", "navegador", "import_record", "Extensión", "antes-de-importar"):
        assert not any(left_out in n for n in names), left_out
    assert {"data/pipeline.sqlite", "data/memoria/perfil.json", "data/profiles/datos.yaml", "Opportunities/acme/cv.md", "recordings/r1.m4a",
            "canal-versiones", "hunter-datos.json"} <= names
    assert "persona@example.com" not in b"".join(zipfile.ZipFile(out).read(n) for n in names).decode("utf-8", "ignore")


def test_the_company_sign_ins_of_the_form_window_stay_in_webkits_own_store_and_out_of_the_export(tmp_path):
    """Intent (the form window's plan, item 6): «Llenar en Hunter» keeps the person's company sign-ins in WebKit's
    persistent store on this Mac only (~/Library/WebKit/<app>, beside the data folder, never in it), so an export of the
    search carries none. Here the store sits next to a synthetic search, as it does for the app."""
    home = tmp_path / "home"
    store = home / "Library" / "WebKit" / "es.hunter.busqueda" / "WebsiteData" / "Default"
    store.mkdir(parents=True)
    (store / "cookies.db").write_text("session=SECRETO-DE-LA-EMPRESA")
    root = home / "Library" / "Application Support" / "Mi búsqueda"
    root.mkdir(parents=True)
    db = make_search(str(root))
    out = tmp_path / "Hunter-datos.zip"
    datos_zip.export(str(root), str(out), db=db, now=NOW)
    with zipfile.ZipFile(out) as z:
        names = z.namelist()
        blob = b"".join(z.read(n) for n in names)
    assert not any("WebKit" in n or "cookies" in n for n in names) and b"SECRETO-DE-LA-EMPRESA" not in blob


def test_the_database_travels_as_sqlite_backup_taken_under_the_lock(tmp_path):
    root = tmp_path / "r"
    root.mkdir()
    db = make_search(str(root))
    events = []

    class Lock:
        def __enter__(self):
            events.append("in")

        def __exit__(self, *a):
            events.append("out")
    datos_zip.export(str(root), str(tmp_path / "x.zip"), db=db, lock=Lock(), now=NOW)
    assert events == ["in", "out"]
    with zipfile.ZipFile(tmp_path / "x.zip") as z:
        copy = tmp_path / "copia.sqlite"
        copy.write_bytes(z.read("data/pipeline.sqlite"))
    assert sqlite3.connect(copy).execute("SELECT COUNT(*) FROM opportunities").fetchone() == (2,)


def test_round_trip_into_an_empty_folder_is_identical_to_the_zip_and_counts_what_it_brings(mine, tmp_path):
    root, db, out = mine
    stage, pkg = package(out)
    assert pkg.resumen == {"vacantes": 2, "perfiles": 2, "documentos": 3, "historias": 2, "archivos": len(pkg.files),
                           "fecha": "2026-12-10", "con_lista": True}
    new = tmp_path / "nueva"
    done = datos_zip.apply(pkg, str(new), now=NOW)
    assert done == {"archivos": len(pkg.files), "respaldo": None}
    with zipfile.ZipFile(out) as z:
        for rel in pkg.files:
            assert (new / rel).read_bytes() == z.read(rel), rel
    assert set(tree(new)) == set(pkg.files)
    assert not [n for n in os.listdir(new) if n.startswith(".importando-")]
    stage.discard()


def test_an_existing_search_is_saved_in_a_zip_first_and_this_macs_own_state_stays(mine, tmp_path):
    root, db, out = mine
    dest = tmp_path / "destino"
    dest.mkdir()
    make_search(str(dest), rows=("Vieja",))
    (dest / "data" / "gmail_state.json").write_text('{"connected": false}', encoding="utf-8")
    (dest / "data" / "import_record.json").write_text('{"imported_on": "2026-11-20"}', encoding="utf-8")  # the package's source has its own
    before = tree(dest)
    stage, pkg = package(out)
    done = datos_zip.apply(pkg, str(dest), db=str(dest / "data" / "pipeline.sqlite"), now=NOW)
    assert os.path.basename(done["respaldo"]) == "Hunter-datos-2026-12-10-193600.zip"
    with zipfile.ZipFile(done["respaldo"]) as z:
        copy = tmp_path / "vieja.sqlite"
        copy.write_bytes(z.read("data/pipeline.sqlite"))
        assert sqlite3.connect(copy).execute("SELECT title FROM opportunities").fetchall() == [("Vieja",)]
    assert (dest / "data" / "gmail_state.json").read_text(encoding="utf-8") == '{"connected": false}'
    assert (dest / "data" / "respaldos" / "pipeline_2026-12-01.sqlite").read_text(encoding="utf-8") == "copia diaria"
    assert before["data/gmail_state.json"] == tree(dest)["data/gmail_state.json"]
    assert (dest / "data" / "import_record.json").read_text(encoding="utf-8") == '{"imported_on": "2026-11-20"}'
    assert sqlite3.connect(dest / "data" / "pipeline.sqlite").execute("SELECT COUNT(*) FROM opportunities").fetchone() == (2,)
    stage.discard()


def test_the_import_record_names_the_import_day_and_is_closed_once(tmp_path):
    """Intent (approved plan «Hunter como usuario», part tarjetas-de-decision): «Lo que falta» stays after an import until the person closes it."""
    root = str(tmp_path)
    assert datos_zip.import_record(root) == {} and not datos_zip.finish_setup(root, "2026-12-11")
    datos_zip.record_import(root, "2026-12-10")
    assert datos_zip.import_record(root) == {"imported_on": "2026-12-10"}
    assert datos_zip.finish_setup(root, "2026-12-11")
    assert datos_zip.import_record(root) == {"imported_on": "2026-12-10", "done_on": "2026-12-11"}
    assert not datos_zip.finish_setup(root, "2026-12-12")  # nothing waits any more
    assert datos_zip.import_record(root)["done_on"] == "2026-12-11"
    datos_zip.record_import(root, "2026-12-13")  # a later import asks again
    assert datos_zip.import_record(root) == {"imported_on": "2026-12-13"}
    (tmp_path / "data" / "import_record.json").write_text("{dañado", encoding="utf-8")
    assert datos_zip.import_record(root) == {}


@pytest.mark.parametrize("fail_on", [1, 3, 5, 6])
def test_a_failed_swap_gives_back_exactly_what_was_there(mine, tmp_path, monkeypatch, fail_on):
    root, db, out = mine
    dest = tmp_path / "destino"
    dest.mkdir()
    make_search(str(dest), rows=("Vieja",))
    before = tree(dest)
    stage, pkg = package(out)
    calls = []
    real = os.rename

    def broken(a, b):
        calls.append(a)
        if len(calls) == fail_on:
            raise OSError("disco lleno")
        real(a, b)
    monkeypatch.setattr(datos_zip, "_rename", broken)
    with pytest.raises(OSError):
        datos_zip.apply(pkg, str(dest), now=NOW)
    monkeypatch.setattr(datos_zip, "_rename", real)
    assert len(calls) >= fail_on
    after = tree(dest, skip=("antes-de-importar",))
    assert after == {k: v for k, v in before.items() if not k.startswith("antes-de-importar")}
    assert not [n for n in os.listdir(dest) if n.startswith(".importando-")]
    stage.discard()


def test_a_copy_that_does_not_match_the_package_when_reread_is_undone(mine, tmp_path, monkeypatch):
    root, db, out = mine
    dest = tmp_path / "destino"
    dest.mkdir()
    make_search(str(dest), rows=("Vieja",))
    before = tree(dest)
    stage, pkg = package(out)
    real = datos_zip.shutil.copyfile

    def corrupt(src, dst, **kw):
        real(src, dst, **kw)
        if dst.endswith("h1.md"):
            with open(dst, "ab") as f:
                f.write(b"x")
    monkeypatch.setattr(datos_zip.shutil, "copyfile", corrupt)
    with pytest.raises(Rechazo, match="Al releer"):
        datos_zip.apply(pkg, str(dest), now=NOW)
    assert {k: v for k, v in tree(dest).items() if not k.startswith("antes-de-importar")} == \
        {k: v for k, v in before.items() if not k.startswith("antes-de-importar")}
    stage.discard()


def test_a_crash_between_renames_is_undone_by_recuperar(mine, tmp_path):
    root, db, out = mine
    dest = tmp_path / "destino"
    dest.mkdir()
    make_search(str(dest), rows=("Vieja",), extra=False)
    before = tree(dest)
    work = dest / ".importando-x"
    work.mkdir()
    (work / "anterior").mkdir()
    os.rename(dest / "data", work / "anterior" / "data")  # the crash: data/ moved aside, nothing put in its place
    (work / "diario.json").write_text(json.dumps([[str(dest / "data"), str(work / "anterior" / "data")]]), encoding="utf-8")
    datos_zip.recuperar(str(dest))
    assert tree(dest) == before and not work.exists()


def write_zip(path, entries, manifest="auto"):
    """entries: name -> bytes | (bytes, external_attr)."""
    with zipfile.ZipFile(path, "w") as z:
        listed = []
        for name, value in entries.items():
            data, attr = value if isinstance(value, tuple) else (value, 0o100644 << 16)
            info = zipfile.ZipInfo(name, (2026, 12, 10, 0, 0, 0))
            info.external_attr = attr
            z.writestr(info, data)
            listed.append({"ruta": name, "tamano": len(data), "sha256": hashlib.sha256(data).hexdigest()})
        if manifest == "auto":
            z.writestr("hunter-datos.json", json.dumps({"formato": 1, "version": "1.3", "fecha": "2026-12-10T00:00:00", "archivos": listed}))
        elif manifest:
            z.writestr("hunter-datos.json", manifest)


GOOD = {"data/targets.yaml": b"companies: []\n"}


def corrupt_db():
    return b"SQLite format 3\x00" + b"\xff" * 4096


REJECTIONS = [
    ("absolute", {"/etc/passwd": b"x", **GOOD}, "ruta absoluta"),
    ("dotdot", {"data/../../fuera.txt": b"x", **GOOD}, "«..»"),
    ("symlink", {"data/enlace": (b"/etc/passwd", 0o120777 << 16), **GOOD}, "un enlace"),
    ("special", {"data/tuberia": (b"", 0o010644 << 16), **GOOD}, "un archivo especial"),
    ("corrupt-db", {"data/pipeline.sqlite": corrupt_db(), **GOOD}, "pipeline.sqlite|PRAGMA|base de vacantes"),
    ("no-root", {"leeme.txt": b"hola"}, "No encontré data/"),
]


@pytest.mark.parametrize("name,entries,message", REJECTIONS, ids=[r[0] for r in REJECTIONS])
def test_each_rejection_says_why_and_writes_nothing(tmp_path, name, entries, message):
    zip_path = tmp_path / "malo.zip"
    write_zip(zip_path, entries)
    base = tmp_path / "staging"
    base.mkdir()
    before = tree(tmp_path)
    with pytest.raises(Rechazo, match=message):
        package(zip_path, str(base))
    assert os.listdir(base) == []  # the staging folder is gone and nothing was written beside it
    assert tree(tmp_path) == before and not (tmp_path / "fuera.txt").exists()


def test_too_many_files_and_too_many_bytes_are_refused_by_their_limits(tmp_path, monkeypatch):
    zip_path = tmp_path / "grande.zip"
    write_zip(zip_path, {f"data/a{i}.txt": b"abc" for i in range(4)})
    monkeypatch.setattr(datos_zip, "MAX_FILES", 3)
    with pytest.raises(Rechazo, match="más de 3 archivos"):
        package(zip_path)
    monkeypatch.setattr(datos_zip, "MAX_FILES", 50_000)
    monkeypatch.setattr(datos_zip, "MAX_BYTES", 10)
    with pytest.raises(Rechazo, match="más de 2 GB"):
        package(zip_path)


def test_a_zip_with_too_many_entries_outside_the_package_is_refused_before_anything_is_read(tmp_path, monkeypatch):
    """Only the early count in stage_zip can refuse this: code and .git entries are never staged, so Stage.add never sees them."""
    zip_path = tmp_path / "codigo.zip"
    write_zip(zip_path, {**GOOD, **{f"tooling/m{i}.py": b"x" for i in range(4)}})
    monkeypatch.setattr(datos_zip, "MAX_FILES", 3)
    with pytest.raises(Rechazo, match="más de 3 archivos"):
        package(zip_path)


def test_a_zip_that_opens_to_more_than_the_limit_outside_the_package_is_refused_before_anything_is_read(tmp_path, monkeypatch):
    """Only the early size sum in stage_zip can refuse this: the excess lies in an entry that is never staged, and the staged ones (data plus the list) fit under the patched limit."""
    zip_path = tmp_path / "pesado.zip"
    write_zip(zip_path, {**GOOD, "tooling/grande.bin": b"x" * 10_000})
    monkeypatch.setattr(datos_zip, "MAX_BYTES", 5_000)
    with pytest.raises(Rechazo, match="más de 2 GB"):
        package(zip_path)


def test_a_zip_that_lies_about_an_entrys_size_is_refused_while_reading(tmp_path, monkeypatch):
    zip_path = tmp_path / "mentira.zip"
    write_zip(zip_path, {"data/a.txt": b"x" * 100, **GOOD}, manifest=False)
    real = zipfile.ZipFile.infolist

    def shrunk(self):
        out = real(self)
        for i in out:
            if i.filename == "data/a.txt":
                i.file_size = 10
        return out
    monkeypatch.setattr(zipfile.ZipFile, "infolist", shrunk)
    with pytest.raises(Rechazo, match="dañado o cifrado"):
        package(zip_path)


def test_a_changed_file_fails_its_hash_and_a_file_missing_from_the_list_is_refused(tmp_path):
    entries = {"data/targets.yaml": b"companies: []\n", "data/notas.md": b"original"}
    zip_path = tmp_path / "huella.zip"
    write_zip(zip_path, entries)
    with zipfile.ZipFile(zip_path) as z:
        manifest = z.read("hunter-datos.json")
    write_zip(zip_path, {"data/targets.yaml": b"companies: []\n", "data/notas.md": b"cambiado!"}, manifest=manifest)
    with pytest.raises(Rechazo, match="huella"):
        package(zip_path)
    write_zip(zip_path, {**entries, "data/extra.md": b"no listado"}, manifest=manifest)
    with pytest.raises(Rechazo, match="huella"):
        package(zip_path)


def test_a_newer_format_is_refused_and_an_older_unlisted_one_is_not_guessed(tmp_path):
    zip_path = tmp_path / "formato.zip"
    write_zip(zip_path, GOOD, manifest=json.dumps({"formato": 2, "archivos": []}))
    with pytest.raises(Rechazo, match="formato más nuevo"):
        package(zip_path)
    write_zip(zip_path, GOOD, manifest=json.dumps({"formato": "uno", "archivos": []}))
    with pytest.raises(Rechazo, match="formato válido"):
        package(zip_path)


def test_a_database_that_fails_integrity_check_is_refused(tmp_path, mine):
    root, db, out = mine
    raw = bytearray(open(db, "rb").read())
    for i in range(4096 * 2, 4096 * 3):
        raw[i] = 0xAB
    page = bytes(raw)
    write_zip(tmp_path / "danada.zip", {"data/pipeline.sqlite": page, **GOOD})
    with pytest.raises(Rechazo, match="pipeline.sqlite|integrity_check|base de vacantes"):
        package(tmp_path / "danada.zip")


def offer_tree(stage, folder, prefix=""):
    for dirpath, dirs, names in os.walk(folder):
        for n in names:
            full = os.path.join(dirpath, n)
            rel = prefix + os.path.relpath(full, folder).replace(os.sep, "/")
            with open(full, "rb") as f:
                stage.offer(rel, iter([f.read()]), os.path.getmtime(full))


def test_the_project_folder_brings_only_its_data_never_code_or_git(mine, tmp_path):
    project = tmp_path / "hunter"
    make_search(str(project), extra=False)
    (project / "tooling").mkdir()
    (project / "tooling" / "app.py").write_text("print('codigo')\n", encoding="utf-8")
    (project / ".git").mkdir()
    (project / ".git" / "config").write_text("[core]\n", encoding="utf-8")
    (project / "docs").mkdir()
    (project / "docs" / "app.md").write_text("docs\n", encoding="utf-8")
    stage = Stage()
    offer_tree(stage, str(project), "hunter/")
    pkg = datos_zip.inspect(stage)
    assert pkg.root_rel == "hunter" and pkg.manifest is None
    assert pkg.resumen["vacantes"] == 2 and not pkg.resumen["con_lista"]
    assert not any(r.startswith(("tooling", ".git", "docs")) for r in pkg.files)
    assert not any(r.startswith(("tooling", ".git", "docs")) for r in stage.files)
    new = tmp_path / "nueva"
    datos_zip.apply(pkg, str(new), now=NOW)
    assert not (new / "tooling").exists() and not (new / ".git").exists()
    assert (new / "Opportunities" / "acme" / "cv.md").read_text(encoding="utf-8") == "cv para acme\n"
    stage.discard()


def test_a_copy_of_mi_busqueda_is_found_with_or_without_a_wrapping_folder(tmp_path):
    root = tmp_path / "Mi búsqueda"
    make_search(str(root), extra=False)
    for prefix, expected in (("", ""), ("Mi búsqueda/", "Mi búsqueda")):
        stage = Stage()
        offer_tree(stage, str(root), prefix)
        assert datos_zip.inspect(stage).root_rel == expected
        stage.discard()


def test_two_candidate_folders_are_refused_instead_of_guessed(tmp_path):
    stage = Stage()
    stage.offer("uno/data/a.txt", iter([b"a"]))
    stage.offer("dos/data/b.txt", iter([b"b"]))
    with pytest.raises(Rechazo, match="más de una carpeta"):
        datos_zip.inspect(stage)
    stage.discard()


@pytest.mark.parametrize("name", ["/abs/data/x", "data/../x", "C:/data/x", "data\\x", ""])
def test_folder_files_with_unsafe_names_are_refused(name):
    stage = Stage()
    with pytest.raises(Rechazo):
        stage.offer(name, iter([b"a"]))
    stage.discard()


def test_what_is_missing_after_import_never_reads_the_keychain(monkeypatch):
    import subprocess

    def boom(*a, **k):
        raise AssertionError("the Keychain was read")
    monkeypatch.setattr(subprocess, "run", boom)
    titles = [t for t, *_ in datos_zip.lo_que_falta()]
    assert titles == ["Llave de IA", "Gmail", "Extensión de Chrome", "Búsqueda diaria", "Teléfono"]


def test_a_database_that_opens_but_fails_integrity_check_is_refused(tmp_path):
    db = tmp_path / "rota.sqlite"
    con = sqlite3.connect(db)
    con.execute("CREATE TABLE opportunities(key TEXT, score INTEGER)")
    con.execute("CREATE INDEX ix_score ON opportunities(score)")
    con.executemany("INSERT INTO opportunities VALUES (?, ?)", [(f"k{i}", i) for i in range(20)])
    con.commit()
    root = con.execute("SELECT rootpage FROM sqlite_master WHERE name = 'ix_score'").fetchone()[0]
    con.close()
    raw = bytearray(db.read_bytes())
    for i in range(4096 - 30, 4096 - 10):  # the index page's cells: the table still reads, the index no longer matches it
        raw[(root - 1) * 4096 + i] ^= 0x5A
    db.write_bytes(bytes(raw))
    assert sqlite3.connect(db).execute("SELECT COUNT(*) FROM opportunities").fetchone() == (20,)
    write_zip(tmp_path / "rota.zip", {"data/pipeline.sqlite": bytes(raw), **GOOD})
    with pytest.raises(Rechazo, match="PRAGMA integrity_check"):
        package(tmp_path / "rota.zip")


def test_importing_a_package_without_recordings_replaces_them_too_and_keeps_this_macs_own_files(mine, tmp_path):
    """Intent (plan): reemplaza todo, nunca mezcla dos bases. The old recordings are in the backup .zip, not beside the new database."""
    root, db, out = mine
    stage = Stage()
    offer_tree(stage, str(root))
    for rel in [r for r in stage.files if r.startswith("recordings/")]:
        os.remove(os.path.join(stage.dir, rel))
        del stage.files[rel]
    pkg = datos_zip.inspect(stage)
    dest = tmp_path / "destino"
    dest.mkdir()
    make_search(str(dest), rows=("Vieja",))
    (dest / "data" / "respaldos" / "mio.sqlite").write_text("mío", encoding="utf-8")
    done = datos_zip.apply(pkg, str(dest), now=NOW)
    assert not (dest / "recordings" / "r1.m4a").exists()
    assert (dest / "data" / "respaldos" / "mio.sqlite").read_text(encoding="utf-8") == "mío"
    with zipfile.ZipFile(done["respaldo"]) as z:
        assert "recordings/r1.m4a" in z.namelist()
    stage.discard()


def test_an_imported_file_keeps_the_dates_of_the_package(mine, tmp_path):
    root, db, out = mine
    stage, pkg = package(out)
    new = tmp_path / "nueva"
    staged = os.path.join(stage.dir, "data", "cv", "maestro.md")
    os.utime(staged, (1_600_000_000, 1_600_000_000))
    datos_zip.apply(pkg, str(new), now=NOW)
    assert int(os.path.getmtime(new / "data" / "cv" / "maestro.md")) == 1_600_000_000  # not the moment of the import
    stage.discard()


def test_recuperar_at_start_undoes_a_cut_import_and_clears_a_copy_that_has_no_journal(tmp_path):
    root = tmp_path / "r"
    root.mkdir()
    make_search(str(root), rows=("Vieja",), extra=False)
    before = tree(root)
    cut = root / ".importando-a"
    (cut / "anterior").mkdir(parents=True)
    os.rename(root / "data", cut / "anterior" / "data")
    (cut / "diario.json").write_text(json.dumps([[str(root / "data"), str(cut / "anterior" / "data")]]), encoding="utf-8")
    unfinished = root / ".importando-b" / "nuevo" / "data"
    unfinished.mkdir(parents=True)
    (unfinished / "a").write_text("x", encoding="utf-8")
    datos_zip.recuperar(str(root))
    assert tree(root) == before and not [n for n in os.listdir(root) if n.startswith(".importando")]


def test_a_finished_import_leaves_no_journal_for_the_next_start_to_undo(mine, tmp_path, monkeypatch):
    root, db, out = mine
    stage, pkg = package(out)
    new = tmp_path / "nueva"
    new.mkdir()
    make_search(str(new), rows=("Vieja",), extra=False)
    real = datos_zip.shutil.rmtree
    seen = []
    monkeypatch.setattr(datos_zip.shutil, "rmtree", lambda p, **k: (seen.append(os.path.exists(os.path.join(p, "diario.json"))), real(p, **k)))
    datos_zip.apply(pkg, str(new), now=NOW)
    assert seen[-1] is False  # the journal went before the old copy was deleted
    stage.discard()


def test_recuperar_restores_data_moved_aside_even_after_the_app_lock_recreated_data(tmp_path):
    """The server takes its lock before recuperar runs, and the lock file lives in data/: it must not hide the old data."""
    root = tmp_path / "r"
    root.mkdir()
    make_search(str(root), rows=("Vieja",), extra=False)
    before = tree(root)
    cut = root / ".importando-a"
    (cut / "anterior").mkdir(parents=True)
    os.rename(root / "data", cut / "anterior" / "data")  # the crash: data/ moved aside, the new one not yet in place
    (cut / "diario.json").write_text(json.dumps([[str(root / "data"), str(cut / "anterior" / "data")]]), encoding="utf-8")
    with ProcessLock(str(root / "data" / "pipeline.sqlite.app.lock")):
        assert os.listdir(root / "data") == ["pipeline.sqlite.app.lock"]
        datos_zip.recuperar(str(root))
    assert {k: v for k, v in tree(root).items() if not k.endswith(".lock")} == before
    assert not cut.exists()


def test_recuperar_keeps_the_old_copy_when_it_cannot_put_it_back(tmp_path, monkeypatch, capsys):
    root = tmp_path / "r"
    root.mkdir()
    make_search(str(root), rows=("Vieja",), extra=False)
    cut = root / ".importando-a"
    (cut / "anterior").mkdir(parents=True)
    os.rename(root / "data", cut / "anterior" / "data")
    (cut / "diario.json").write_text(json.dumps([[str(root / "data"), str(cut / "anterior" / "data")]]), encoding="utf-8")
    monkeypatch.setattr(datos_zip.os, "rename", lambda *a: (_ for _ in ()).throw(OSError("busy")))
    datos_zip.recuperar(str(root))
    assert (cut / "anterior" / "data" / "pipeline.sqlite").exists()
    assert "sigue en" in capsys.readouterr().err


def test_recuperar_never_treats_the_staged_new_copy_as_a_recreated_folder(tmp_path):
    """A crash after the last swap step was journaled but before it ran: the staged data/ holds the person's respaldos."""
    root = tmp_path / "r"
    cut = root / ".importando-a"
    (cut / "nuevo" / "data").mkdir(parents=True)
    (cut / "anterior").mkdir()
    (root / "data" / "respaldos").mkdir(parents=True)
    (root / "data" / "vieja.txt").write_text("vieja", encoding="utf-8")
    (root / "data" / "respaldos" / "mio.sqlite").write_text("mío", encoding="utf-8")
    live, staged, old = str(root / "data"), str(cut / "nuevo" / "data"), str(cut / "anterior" / "data")
    os.rename(live + "/respaldos", staged + "/respaldos")  # step 1: this Mac's own files go into the new copy
    os.rename(live, old)  # step 2: the live folder goes aside; step 3, staged -> live, never ran
    (cut / "diario.json").write_text(json.dumps([[live + "/respaldos", staged + "/respaldos"], [live, old], [staged, live]]), encoding="utf-8")
    with ProcessLock(str(root / "data" / "pipeline.sqlite.app.lock")):  # the server re-creates data/ for its lock before recovering
        datos_zip.recuperar(str(root))
    assert (root / "data" / "vieja.txt").read_text(encoding="utf-8") == "vieja"
    assert (root / "data" / "respaldos" / "mio.sqlite").read_text(encoding="utf-8") == "mío"
    assert not cut.exists()
