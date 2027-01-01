"""Tus datos: export to a .zip and import from a .zip or a folder (`docs/compartir.md`).

The package is `data/`, `Opportunities/`, `recordings/` and `canal-versiones` of the person's data folder, with a
`hunter-datos.json` that lists every file's path, size and sha256. Everything checkable is checked before a byte is
written to the live folders; the change itself is a journaled set of renames that is undone if any step fails,
including the final re-read against the package. Keys never travel: they live in the Keychain, which nothing here reads.
"""
import contextlib
import datetime
import hashlib
import json
import os
import re
import shutil
import sqlite3
import sys
import tempfile
import zipfile
import zlib

from tooling import state_file
from tooling.version import VERSION

FORMATO = 1
MANIFIESTO = "hunter-datos.json"
TOPS = ("data", "Opportunities", "recordings")
CANAL = "canal-versiones"
MAX_FILES = 50_000
MAX_BYTES = 2 * 1024 ** 3
ANTES = "antes-de-importar"
DB_REL = "data/pipeline.sqlite"
# Never exported and never replaced by an import: copies, models and caches that a Mac rebuilds, the state tied to
# this Mac's own connections (Gmail, phone, paired Chrome), which would claim a link whose key is not in this Keychain,
# and `ofertas-cifradas`, sealed offer mail that opens only with this Mac's Keychain key and is deleted on a schedule.
EXCLUDED_DIRS = {"respaldos", "models", "transcription-env", "tmp", "__pycache__", "ofertas-cifradas", ANTES}
EXCLUDED_SUFFIXES = (".lock", ".log", ".tmp", ".saving")
# state_file writes through `.private-*` beside the target; a crash between creating and removing it leaves one behind.
# `portales.json.corrupt-…` is what state_file keeps when it repairs a damaged Mis portales file: as per-Mac as the file itself.
EXCLUDED_PREFIXES = (".private-", "portales.json.corrupt-", "portales_uso.jsonl.corrupt-")
# What this Mac imported and when the person finished setting it up again: it describes this Mac, so it never travels.
RECORD_REL = "data/import_record.json"
MACHINE_FILES = {"data/gmail_state.json", "data/phone.json", "data/apns.json", "data/prellenado/navegador.json",
                 "data/prellenado/envio/permisos.json", "data/prellenado/envio/intentos.json", "data/prellenado/portales.json",
                 "data/prellenado/portales_uso.jsonl", RECORD_REL}
CHUNK = 1 << 20

_rename = os.rename  # tests replace it to break the swap midway


class Rechazo(ValueError):
    """The package was refused; the text says why and nothing was written."""


def excluded(rel):
    parts = rel.split("/")
    return (rel in MACHINE_FILES or any(p in EXCLUDED_DIRS for p in parts)
            or parts[-1].endswith(EXCLUDED_SUFFIXES) or parts[-1].startswith(EXCLUDED_PREFIXES)
            or parts[-1] == ".DS_Store")


def safe_rel(name):
    """A relative, normalised path with no `..`, drive or backslash tricks; Rechazo otherwise."""
    if not name or "\x00" in name or "\\" in name:
        raise Rechazo(f"Ruta no válida en el paquete: «{name[:80]}».")
    if name.startswith("/") or re.match(r"^[A-Za-z]:", name):
        raise Rechazo(f"El paquete trae una ruta absoluta: «{name[:80]}».")
    parts = [p for p in name.split("/") if p not in ("", ".")]
    if not parts or ".." in parts:
        raise Rechazo(f"El paquete trae una ruta con «..»: «{name[:80]}».")
    return "/".join(parts)


def _sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(CHUNK), b""):
            h.update(block)
    return h.hexdigest()


def _tops_in(root):
    return [t for t in TOPS if os.path.isdir(os.path.join(root, t)) and not os.path.islink(os.path.join(root, t))]


def exportable(root):
    """Relative paths of the files that travel, sorted. Links and special files are left out."""
    out = []
    for top in _tops_in(root):
        for folder, dirs, names in os.walk(os.path.join(root, top)):
            rel_folder = os.path.relpath(folder, root).replace(os.sep, "/")
            dirs[:] = sorted(d for d in dirs if not excluded(f"{rel_folder}/{d}") and not os.path.islink(os.path.join(folder, d)))
            for n in names:
                rel, full = f"{rel_folder}/{n}", os.path.join(folder, n)
                if not excluded(rel) and os.path.isfile(full) and not os.path.islink(full):
                    out.append(rel)
    canal = os.path.join(root, CANAL)
    if os.path.isfile(canal) and not os.path.islink(canal):
        out.append(CANAL)
    return sorted(out)


def _db_copy(db, folder):
    """A consistent copy of the live database through sqlite's own backup, so a half-written page never travels."""
    out = os.path.join(folder, "pipeline.sqlite")
    src = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    dst = sqlite3.connect(out)
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()
    return out


def export_name(today=None):
    return f"Hunter-datos-{(today or datetime.date.today()).isoformat()}.zip"


def _copy(src, dest):
    """A private copy of one file, its date kept: the .zip records each file's date."""
    os.makedirs(os.path.dirname(dest), mode=0o700, exist_ok=True)
    return shutil.copy2(src, dest)


def export(root, out_path, db=None, lock=None, now=None):
    """Writes the package to `out_path`; returns the manifest.

    With `lock`, the files and the database are copied into a private folder while it is held, and the .zip is built
    from that copy after it is released: a writer waits only for the copy, never for the compression or the download.
    Without one the caller already keeps writers out (an import's own backup runs inside its lock) and the live files
    are read directly."""
    now = now or datetime.datetime.now().astimezone()
    work = tempfile.mkdtemp(prefix="hunter-export-")
    try:
        with (lock if lock is not None else contextlib.nullcontext()):
            files = exportable(root)
            copy = _db_copy(db, work) if db and os.path.isfile(db) and os.path.commonpath([root, db]) == root else None
            db_rel = os.path.relpath(db, root).replace(os.sep, "/") if copy and db else None
            if copy and db_rel not in files:
                files.append(db_rel)
                files.sort()
            snapshot = {rel: (copy if rel == db_rel and copy else os.path.join(root, rel)) for rel in files}
            if lock is not None:
                snapshot = {rel: src if rel == db_rel else _copy(src, os.path.join(work, "archivos", rel))
                            for rel, src in snapshot.items()}
        entries = []
        tmp = out_path + ".parte"
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
            for rel, src in snapshot.items():
                h, size = hashlib.sha256(), 0
                st = os.stat(src)
                info = zipfile.ZipInfo(rel, datetime.datetime.fromtimestamp(st.st_mtime).timetuple()[:6])
                info.compress_type = zipfile.ZIP_DEFLATED
                info.external_attr = 0o100600 << 16
                with open(src, "rb") as f, z.open(info, "w", force_zip64=True) as w:
                    for block in iter(lambda: f.read(CHUNK), b""):
                        h.update(block)
                        size += len(block)
                        w.write(block)
                entries.append({"ruta": rel, "tamano": size, "sha256": h.hexdigest()})
                if src.startswith(work + os.sep):
                    os.remove(src)  # zipped: the copies and the .zip together never hold the data twice over
            manifest = {"formato": FORMATO, "version": VERSION, "fecha": now.isoformat(timespec="seconds"),
                        "archivos": entries}
            z.writestr(MANIFIESTO, json.dumps(manifest, ensure_ascii=False, indent=1))
        os.replace(tmp, out_path)
        return manifest
    except BaseException:
        with contextlib.suppress(OSError):
            os.remove(out_path + ".parte")
        raise
    finally:
        shutil.rmtree(work, ignore_errors=True)


class Stage:
    """Files of an incoming package, written one by one under a private folder; nothing outside it is touched."""

    def __init__(self, base=None):
        self.dir = tempfile.mkdtemp(prefix="hunter-import-", dir=base)
        os.chmod(self.dir, 0o700)
        self.files, self.bytes, self.times, self.seen = {}, 0, {}, 0

    def discard(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def offer(self, name, chunks, mtime=None):
        """A folder's file: counted against the limits, stored only when it can belong to a package (code and .git never are).
        Returns whether it was stored; the caller still has to read and drop a body that was not."""
        rel = safe_rel(name)
        self.seen += 1
        if self.seen > MAX_FILES:
            raise Rechazo(f"La carpeta trae más de {MAX_FILES:,} archivos.")
        if not candidate(rel):
            return False
        self.add(rel, chunks, mtime)
        return True

    def add(self, name, chunks, mtime=None):
        """Stores one file after the path and the limits pass; `chunks` yields its bytes."""
        rel = safe_rel(name)
        if rel in self.files:
            raise Rechazo(f"El paquete trae dos veces «{rel}».")
        if len(self.files) + 1 > MAX_FILES:
            raise Rechazo(f"El paquete trae más de {MAX_FILES:,} archivos.")
        dest = os.path.join(self.dir, rel)
        os.makedirs(os.path.dirname(dest), mode=0o700, exist_ok=True)
        size = 0
        fd = os.open(dest, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as f:
            for block in chunks:
                size += len(block)
                if self.bytes + size > MAX_BYTES:
                    raise Rechazo("El paquete pesa más de 2 GB.")
                f.write(block)
        self.bytes += size
        self.files[rel] = size
        if mtime:
            self.times[rel] = mtime
            with contextlib.suppress(OSError):
                os.utime(dest, (mtime, mtime))


def _kind_bad(info):
    mode = info.external_attr >> 16
    kind = mode & 0o170000
    if kind == 0o120000:
        return "un enlace"
    if kind not in (0, 0o100000, 0o040000):
        return "un archivo especial"
    return None


def stage_zip(path, stage):
    """Validates every entry of the .zip (names, kinds, counts, sizes) before extracting the relevant ones."""
    try:
        z = zipfile.ZipFile(path)
    except (zipfile.BadZipFile, OSError):
        raise Rechazo("Ese archivo no es un .zip que Hunter pueda leer.") from None
    with z:
        infos = [i for i in z.infolist() if not i.filename.endswith("/")]
        if len(infos) > MAX_FILES:
            raise Rechazo(f"El .zip trae más de {MAX_FILES:,} archivos.")
        if sum(i.file_size for i in infos) > MAX_BYTES:
            raise Rechazo("El .zip pesa más de 2 GB al abrirse.")
        seen = set()
        for i in infos:
            rel = safe_rel(i.filename)
            bad = _kind_bad(i)
            if bad:
                raise Rechazo(f"El .zip trae {bad}: «{rel[:80]}». Hunter solo importa archivos normales.")
            if rel in seen:
                raise Rechazo(f"El .zip trae dos veces «{rel}».")
            seen.add(rel)
        for i in infos:
            rel = safe_rel(i.filename)
            if not candidate(rel):
                continue
            try:
                # ZipExtFile never yields more than the entry's declared size, so a .zip that lies about it fails
                # its CRC here instead of filling the disk.
                with z.open(i) as f:
                    stage.add(rel, iter(lambda: f.read(CHUNK), b""), datetime.datetime(*i.date_time).timestamp())
            except (zipfile.BadZipFile, zlib.error, RuntimeError, NotImplementedError):
                raise Rechazo(f"«{rel[:80]}» está dañado o cifrado dentro del .zip.") from None


def candidate(rel):
    """Whether a path can belong to a package: data/, Opportunities/, recordings/, canal-versiones or the list,
    at the top or one folder down (a wrapping folder). Anything else, such as code or .git, is never staged."""
    parts = rel.split("/")
    for depth in (0, 1):
        if len(parts) > depth and (parts[depth] in TOPS and len(parts) > depth + 1
                                   or len(parts) == depth + 1 and parts[depth] in (CANAL, MANIFIESTO)):
            return not excluded("/".join(parts[depth:]))
    return False


class Paquete:
    def __init__(self, stage, root_rel, files, manifest, resumen):
        self.stage, self.root_rel, self.files, self.manifest = stage, root_rel, files, manifest
        self.resumen: dict | None = resumen

    def path(self, rel):
        return os.path.join(self.stage.dir, self.root_rel, rel)


def inspect(stage):
    """Finds the package root, applies every rejection and counts what it brings. Rechazo means: write nothing."""
    roots = set()
    for rel in stage.files:
        parts = rel.split("/")
        for depth in (0, 1):
            if len(parts) > depth and (parts[depth] in TOPS or len(parts) == depth + 1 and parts[depth] in (CANAL, MANIFIESTO)):
                roots.add("/".join(parts[:depth]))
                break
    marked = {r for r in roots if any(rel.startswith((r + "/" if r else "") + t + "/") for rel in stage.files for t in TOPS)}
    if "" in marked:  # a folder holding data/ itself wins over any deeper look-alike
        marked = {""}
    if not marked:
        raise Rechazo("No encontré data/ ni Opportunities/ en lo que elegiste. Elige un .zip de Hunter, una copia de "
                      "«Mi búsqueda» o la carpeta del proyecto.")
    if len(marked) > 1:
        raise Rechazo("Hay más de una carpeta con data/ u Opportunities/ en lo que elegiste; elige solo una.")
    root_rel = next(iter(marked))
    prefix = root_rel + "/" if root_rel else ""
    files = {}
    for rel in stage.files:
        if not rel.startswith(prefix):
            continue
        inner = rel[len(prefix):]
        if inner == MANIFIESTO or (candidate(inner) and not excluded(inner)):
            files[inner] = stage.files[rel]
    manifest = files.pop(MANIFIESTO, None)
    listed = None
    if manifest is not None:
        listed = _read_manifest(os.path.join(stage.dir, prefix, MANIFIESTO))
    if not files:
        raise Rechazo("No encontré ningún archivo de datos en lo que elegiste.")
    pkg = Paquete(stage, root_rel, files, listed, None)
    if listed is not None:
        _check_list(pkg, listed)
    if DB_REL in files:
        _check_db(pkg.path(DB_REL))
    pkg.resumen = _summary(pkg)
    return pkg


def _read_manifest(path):
    try:
        with open(path, encoding="utf-8") as f:
            m = json.load(f)
    except (OSError, ValueError):
        raise Rechazo("La lista de archivos (hunter-datos.json) no se puede leer.") from None
    fmt = m.get("formato") if isinstance(m, dict) else None
    if not isinstance(fmt, int) or isinstance(fmt, bool) or fmt < 1:
        raise Rechazo("La lista de archivos (hunter-datos.json) no tiene un formato válido.")
    if fmt > FORMATO:
        raise Rechazo(f"Este paquete es de un formato más nuevo (formato {fmt}); esta Hunter lee hasta el {FORMATO}. "
                      "Actualiza Hunter e inténtalo de nuevo.")
    if not isinstance(m.get("archivos"), list):
        raise Rechazo("La lista de archivos (hunter-datos.json) no trae «archivos».")
    return m


def _check_list(pkg, m):
    listed = {}
    for e in m["archivos"]:
        if not isinstance(e, dict) or not isinstance(e.get("tamano"), int) or not isinstance(e.get("sha256"), str):
            raise Rechazo("La lista de archivos (hunter-datos.json) tiene una entrada que no entiendo.")
        listed[safe_rel(str(e.get("ruta")))] = e
    for rel in pkg.files:
        if rel not in listed:
            raise Rechazo(f"«{rel}» está en el paquete pero no en su lista de archivos: la huella no coincide.")
    for rel, e in listed.items():
        if excluded(rel):
            continue
        if rel not in pkg.files:
            raise Rechazo(f"«{rel}» está en la lista pero falta en el paquete: la huella no coincide.")
        full = pkg.path(rel)
        if os.path.getsize(full) != e["tamano"] or _sha(full) != e["sha256"]:
            raise Rechazo(f"«{rel}» no coincide con su huella (sha256) de la lista: el paquete cambió después de exportarse.")


def _check_db(path):
    try:
        con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        try:
            verdict = con.execute("PRAGMA integrity_check").fetchall()
        finally:
            con.close()
    except sqlite3.Error as e:
        raise Rechazo(f"La base de vacantes del paquete no se puede abrir ({e}).") from None
    if verdict != [("ok",)]:
        raise Rechazo("La base de vacantes del paquete no pasa PRAGMA integrity_check; no se importó nada.")


def _count(con, sql):
    try:
        return con.execute(sql).fetchone()[0]
    except sqlite3.Error:
        return 0


def _summary(pkg):
    vacantes = 0
    if DB_REL in pkg.files:
        con = sqlite3.connect(f"file:{pkg.path(DB_REL)}?mode=ro", uri=True)
        try:
            vacantes = _count(con, "SELECT COUNT(*) FROM opportunities")
        finally:
            con.close()
    perfiles = sum(1 for r in pkg.files if re.fullmatch(r"data/profiles/[^/]+\.ya?ml", r)) + ("data/targeting_profile.yaml" in pkg.files)
    documentos = sum(1 for r in pkg.files if r.startswith(("Opportunities/", "data/cv/")))
    historias = sum(1 for r in pkg.files if re.fullmatch(r"data/banco/historias/[^/]+\.md", r))
    if pkg.manifest:
        fecha = str(pkg.manifest.get("fecha", ""))[:10]
    else:
        times = [pkg.stage.times[(pkg.root_rel + "/" if pkg.root_rel else "") + r] for r in pkg.files
                 if (pkg.root_rel + "/" if pkg.root_rel else "") + r in pkg.stage.times]
        fecha = datetime.date.fromtimestamp(max(times)).isoformat() if times else ""
    return {"vacantes": vacantes, "perfiles": perfiles, "documentos": documentos, "historias": historias,
            "archivos": len(pkg.files), "fecha": fecha, "con_lista": pkg.manifest is not None}


def _recreated(work, path):
    """True for a live folder the server made again since the cut (its lock file lives in data/): outside `work`, empty or only *.lock."""
    if path.startswith(work + os.sep) or os.path.islink(path):
        return False
    return all(n.endswith(".lock") for _, _, names in os.walk(path) for n in names)


def _undo(work, steps):
    """Replays the journal backwards. Returns whether some step could not be undone and still has its data inside `work`."""
    for i, (src, dst) in enumerate(reversed(steps)):
        try:
            # A live folder the server re-created since (its lock file lives in data/) must not block putting the old one back.
            if os.path.lexists(dst) and os.path.isdir(src) and _recreated(work, src):
                os.rename(src, os.path.join(work, f"sobrante-{i}"))
            if os.path.lexists(dst) and not os.path.lexists(src):
                os.rename(dst, src)
        except OSError:
            pass
    return any(os.path.lexists(dst) and dst.startswith(work + os.sep) for _, dst in steps)


def recuperar(root):
    """Run at start: undoes an import a crash left half done (journals replayed backwards) and removes copies with no journal."""
    for name in sorted(os.listdir(root)) if os.path.isdir(root) else []:
        work = os.path.join(root, name)
        journal = os.path.join(work, "diario.json")
        if not name.startswith(".importando-"):
            continue
        if not os.path.isfile(journal):  # a crash while the new copy was still being built: nothing was moved yet
            shutil.rmtree(work, ignore_errors=True)
            continue
        try:
            with open(journal, encoding="utf-8") as f:
                steps = json.load(f)
        except (OSError, ValueError):
            continue
        if _undo(work, steps):  # the old copy is still in `work`: deleting it would lose the person's data
            print(f"datos: no pude deshacer una importación a medias; lo anterior sigue en {work}", file=sys.stderr)
        else:
            shutil.rmtree(work, ignore_errors=True)


def _preserved(root, top):
    """Excluded paths inside a live top: they stay with this Mac when the rest is replaced."""
    out = []
    base = os.path.join(root, top)
    for folder, dirs, names in os.walk(base):
        rel_folder = os.path.relpath(folder, root).replace(os.sep, "/")
        for d in list(dirs):
            if excluded(f"{rel_folder}/{d}"):
                out.append(f"{rel_folder}/{d}")
                dirs.remove(d)
        out += [f"{rel_folder}/{n}" for n in names if excluded(f"{rel_folder}/{n}")]
    return out


def apply(pkg, root, db=None, lock=None, now=None):
    """Replaces the live folders with the package. Returns {"archivos": n, "respaldo": path or None}.

    Order: (1) a .zip of what exists in antes-de-importar, (2) the new folders are built beside the live ones,
    (3) renames swap them, journaled so a failure undoes every one, (4) every file is re-read against the package;
    a mismatch undoes the swap too. Only then is the old copy deleted."""
    now = now or datetime.datetime.now().astimezone()
    with (lock if lock is not None else contextlib.nullcontext()):
        os.makedirs(root, exist_ok=True)
        backup = None
        if exportable(root):
            os.makedirs(os.path.join(root, ANTES), mode=0o700, exist_ok=True)
            backup = os.path.join(root, ANTES, "Hunter-datos-" + now.strftime("%Y-%m-%d-%H%M%S") + ".zip")
            export(root, backup, db=db, now=now)
        work = tempfile.mkdtemp(prefix=".importando-", dir=root)
        journal, steps = os.path.join(work, "diario.json"), []

        def move(src, dst):
            steps.append([src, dst])
            state_file.write(journal, json.dumps(steps))  # atomic: a crash never leaves a half-written journal
            _rename(src, dst)

        try:
            fresh = os.path.join(work, "nuevo")
            for rel in pkg.files:
                dest = os.path.join(fresh, rel)
                os.makedirs(os.path.dirname(dest), exist_ok=True)
                shutil.copy2(pkg.path(rel), dest)  # keeps the package's dates: newest-CV and stale-PDF checks read them
            old = os.path.join(work, "anterior")
            os.makedirs(old)
            # Every top the live folder has is replaced, also one the package lacks: two searches are never mixed.
            # The backup .zip holds what goes aside; this Mac's own files move into the new top first.
            entries = [t for t in TOPS if os.path.isdir(os.path.join(root, t)) or os.path.isdir(os.path.join(fresh, t))]
            if CANAL in pkg.files:
                entries.append(CANAL)
            for entry in entries:
                live = os.path.join(root, entry)
                if entry in TOPS:
                    os.makedirs(os.path.join(fresh, entry), exist_ok=True)
                    if os.path.isdir(live):
                        for rel in _preserved(root, entry):
                            target = os.path.join(fresh, rel)
                            os.makedirs(os.path.dirname(target), exist_ok=True)
                            move(os.path.join(root, rel), target)
                if os.path.lexists(live):
                    move(live, os.path.join(old, entry))
                move(os.path.join(fresh, entry), live)
            for rel, size in pkg.files.items():
                dest = os.path.join(root, rel)
                if not os.path.isfile(dest) or os.path.getsize(dest) != size or _sha(dest) != _sha(pkg.path(rel)):
                    raise Rechazo(f"Al releer «{rel}» no coincide con el paquete; devolví tus datos anteriores.")
        except BaseException:
            stuck = _undo(work, steps)
            if not stuck:  # a rename that cannot be undone leaves the old copy in `work` for recuperar()
                shutil.rmtree(work, ignore_errors=True)
            raise
        os.remove(journal)  # the import is final: a crash while deleting `work` must not be undone at the next start
        shutil.rmtree(work, ignore_errors=True)
    return {"archivos": len(pkg.files), "respaldo": backup}


def import_record(root):
    """{"imported_on": ISO day, "done_on": ISO day or absent} for this Mac's last import; {} when it never imported."""
    try:
        with open(os.path.join(root, RECORD_REL), encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) and data.get("imported_on") else {}


def _save_record(root, record):
    state_file.write(os.path.join(root, RECORD_REL), json.dumps(record))


def record_import(root, today):
    """A finished import: from now on Ajustes offers «Lo que falta» until the person closes it."""
    _save_record(root, {"imported_on": str(today)[:10]})


def finish_setup(root, today):
    """The person says what was missing is in place. -> False when there is no import waiting for it."""
    record = import_record(root)
    if not record or record.get("done_on"):
        return False
    _save_record(root, {**record, "done_on": str(today)[:10]})
    return True


def lo_que_falta():
    """What a new Mac still has to set up; nothing here reads the Keychain, so the list is the same for everyone."""
    return [("Llave de IA", "El .zip nunca lleva llaves. Si quieres que Claude o DeepSeek lean vacantes, pon la tuya.",
             "/ajustes/claude", "Ajustes → Claude y gastos"),
            ("Gmail", "Vuelve a conectar tu cuenta para leer tus alertas.", "/fuentes", "Fuentes y conexiones"),
            ("Extensión de Chrome", "Cárgala otra vez en Chrome para llenar formularios.", "/prellenado", "Mis datos"),
            ("Búsqueda diaria", "Enciéndela de nuevo en esta Mac.", "/fuentes", "Fuentes y conexiones"),
            ("Teléfono", "Empareja tu teléfono otra vez desde esta Mac.", "/ajustes/telefono", "Ajustes → Teléfono")]
