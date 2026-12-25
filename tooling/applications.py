"""Private, deterministic application packets. No model, network or sending.

All writes run under the app's lock. Repeat preparation preserves human edits.
"""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import urllib.parse

try:
    import discover
    import pipeline_db as db
    import state_file
except ImportError:
    from tooling import discover, state_file
    from tooling import pipeline_db as db


VARIANTS_DIR = Path(os.environ.get("CV_VARIANTS_DIR") or Path(discover.ROOT) / "data" / "cv" / "variantes")
LEGACY_VARIANTS_DIR = Path(os.environ.get("CV_LEGACY_VARIANTS_DIR") or Path(discover.ROOT) / "data" / "cv-variants")
COVER_TEMPLATE = Path(discover.ROOT) / "templates" / "cover-letter.md"
EXTENSIONS = (".pdf", ".docx", ".md")


def _inside(path, root):
    path, root = Path(path).resolve(), Path(root).resolve()
    if not path.is_relative_to(root) or path == root:
        raise ValueError("La carpeta de postulación debe estar dentro de Opportunities.")
    return path


def _rebased(stored):
    """A packet prepared before the data moved keeps the old absolute path; its tail after
    «Opportunities» is the same relative folder under the current one."""
    root = Path(discover.OPPS_DIR)
    stored = Path(stored)
    if stored.resolve().is_relative_to(root.resolve()) or root.name not in stored.parts:
        return stored
    parts = stored.parts
    tail = parts[len(parts) - parts[::-1].index(root.name):]
    return root.joinpath(*tail)


def variant(row, result):
    chosen = row.get("cv_variant") if row.get("cv_variant_manual") else result.get("cv_variant")
    chosen = chosen or db.classify_variant(row.get("title"), result.get("lane"))
    if chosen not in db.CV_VARIANTS:
        raise ValueError("La variante de CV no es válida; revisa el perfil.")
    return chosen


def official_url(row):
    """Resolved LinkedIn rows can retain a LinkedIn identity; use the JD header.

    Never extract a URL from the job's prose or guess an employer URL.
    """
    candidates = [row.get("url") or ""]
    if row.get("jd_path"):
        header = Path(row["jd_path"]).read_text(encoding="utf-8").split("\n---\n", 1)[0]
        match = re.search(r"^- \*\*URL:\*\* (\S+)\s*$", header, re.M)
        if match:
            candidates.append(match.group(1))
    for url in candidates:
        try:
            parts = urllib.parse.urlsplit(url)
            if (parts.scheme in {"https", "http"} and parts.hostname and not parts.username and not parts.password
                    and not discover.is_never_fetch(url)):
                return url
        except ValueError:
            continue
    return ""


def ensure_folder(row, today):
    """The role's own folder under Opportunities, made with its README when it has none. -> its path."""
    folder = row.get("folder")
    role = discover.Role("manual", row.get("company") or "", "app", row["key"], row.get("title") or "",
                         url=row.get("url") or "", location=row.get("location") or "")
    if not folder:
        fmap = db.load_fmap()
        name = discover.folder_name(role, set(fmap.values()))
        folder = _inside(Path(discover.OPPS_DIR) / name, discover.OPPS_DIR)
        state_file.write(folder / "README.md", discover.render_readme(role, today))
        fmap[row["slug"]] = name
        state_file.write(db.FMAP_PATH, json.dumps(fmap, ensure_ascii=False, indent=2, sort_keys=True))
    folder = _inside(folder, discover.OPPS_DIR)
    readme = _inside(folder / "README.md", folder)
    if not readme.exists():
        state_file.write(readme, discover.render_readme(role, today))
    return folder


def prepare(row, result, today):
    chosen = variant(row, result)
    folder = ensure_folder(row, today)
    identity = hashlib.sha256(row["key"].encode()).hexdigest()[:12]
    packet = _inside(folder / "Postulacion" / f"{identity}-{chosen}", discover.OPPS_DIR)
    packet.mkdir(parents=True, exist_ok=True)
    manifest_path = _inside(packet / "packet.json", packet)
    manifest = state_file.read_for_write(manifest_path, {}) or {
        "key": row["key"], "variant": chosen, "profile": result.get("profile") or "",
        "lane": result.get("lane") or "", "created": today, "official_url": official_url(row), "cv": ""}
    if manifest.get("key") != row["key"] or manifest.get("variant") != chosen:
        raise ValueError("La carpeta guardada corresponde a otra postulación.")
    cv = manifest.get("cv")
    cv_target = _inside(packet / cv, packet) if cv else None
    if cv_target is None or not cv_target.is_file():
        for directory in (VARIANTS_DIR, LEGACY_VARIANTS_DIR):
            for ext in (".docx", ".md", ".pdf"):
                source = Path(directory) / (chosen + ext)
                if source.is_file():
                    source = _inside(source, directory)
                    target = _inside(packet / ("CV" + ext), packet)
                    if not target.exists():
                        shutil.copyfile(source, target)
                    manifest["cv"] = target.name
                    break
            if manifest.get("cv"):
                break
    note = _inside(packet / "Nota.md", packet)
    if not note.exists():
        template = Path(COVER_TEMPLATE).read_text(encoding="utf-8")
        text = (f"# Nota por completar — {row.get('company') or ''}\n\n"
                f"Puesto: {row.get('title') or ''}\nVariante: {chosen}\n\n"
                "Borrador desde plantilla: completa la evidencia y revisa cada afirmación antes de usarlo.\n\n"
                + template)
        state_file.write(note, text)
    try:
        import documents
    except ImportError:
        from tooling import documents
    manifest["documents"] = documents.organize(folder, packet, manifest, row.get("company") or "")
    state_file.write(manifest_path, json.dumps(manifest, ensure_ascii=False, indent=2))
    con = db.connect()
    cv_path = _inside(packet / manifest["cv"], packet) if manifest.get("cv") else ""
    if manifest["documents"].get("cv"):
        cv_path = _inside(folder / manifest["documents"]["cv"], folder)
    con.execute("UPDATE opportunities SET application_path=?,cv_path=?,cv_variant=?,folder_path=?, "
                "has_opp_folder=1,opp_folder=?,cv_file=?,cl_file=? WHERE key=?",
                (str(packet), str(cv_path), chosen, str(folder), folder.name,
                 Path(cv_path).name if cv_path else "", manifest["documents"]["note"], row["key"]))
    db.commit_back(con)
    return manifest


def packet(row):
    if not row.get("application_path"):
        return None
    folder = _inside(_rebased(row["application_path"]), discover.OPPS_DIR)
    manifest = json.loads(_inside(folder / "packet.json", folder).read_text(encoding="utf-8"))
    if manifest.get("key") != row["key"]:
        raise ValueError("La carpeta guardada corresponde a otra postulación.")
    return folder, manifest


def attachment(row, kind):
    saved = packet(row)
    if saved is None:
        raise ValueError("Primero prepara la postulación.")
    folder, manifest = saved
    name = manifest.get("cv") if kind == "cv" else "Nota.md" if kind == "nota" else ""
    if not name:
        raise ValueError("Ese archivo todavía no está preparado.")
    path = _inside(folder / name, folder)
    organized = manifest.get("documents") or {}
    relative = organized.get("cv" if kind == "cv" else "note")
    if relative:
        root = _inside(Path(discover.OPPS_DIR) / organized["root"], discover.OPPS_DIR)
        if root != folder.parent.parent:
            raise ValueError("La carpeta guardada corresponde a otra postulación.")
        path = _inside(root / relative, root)
    if path.suffix not in EXTENSIONS:
        raise ValueError("Formato de archivo no permitido.")
    return path
