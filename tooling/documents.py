"""Private per-application documents. Writers must hold the shared app lock.

Old packets and originals stay in place. Sent PDFs use exclusive creation;
only their local receipt manifest is updated, never a previous sent file.
Every generated document (CV, cover note, interview prep) gets a PDF printed
beside its editable source with headless Chrome (or WebKit, see `_motor`); a sent copy is never reprinted.
"""
import difflib
import hashlib
import html
import io
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import xml.etree.ElementTree as ET
import zipfile

try:
    import applications as a
    import datos
    import discover
except ImportError:
    from tooling import applications as a, datos, discover

CV_ROOT = Path(os.environ.get("CV_DIR") or Path(discover.ROOT) / "data" / "cv")
ALLOWED = {".md", ".txt", ".pdf", ".docx"}
MAX_PDF = 650_000  # base64 + form encoding fits the app's 1 MB request cap
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
CHROMES = (CHROME, str(Path.home() / "Applications" / "Google Chrome.app" / "Contents" / "MacOS" / "Google Chrome"))


def role_root(row):
    if row.get("folder"):
        return a._inside(row["folder"], discover.OPPS_DIR)
    saved = a.packet(row)
    if saved is None:
        raise ValueError("Primero prepara la carpeta de postulación.")
    return a._inside(saved[0].parent.parent, discover.OPPS_DIR)


def _new(path, data):
    """Create only, including for sent files and repeat preparation."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        return False
    with os.fdopen(fd, "wb") as stream:
        stream.write(data)
    if path.read_bytes() != data:
        raise OSError("No pude verificar el documento guardado.")
    return True


def _docx(markdown, data=None):
    """Editable, plain paragraphs from the Markdown text with Mis datos filled in; no new claims."""
    markdown = datos.fill(markdown, datos.current() if data is None else data)[0]
    ns = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    ET.register_namespace("w", ns)
    document = ET.Element(f"{{{ns}}}document")
    body = ET.SubElement(document, f"{{{ns}}}body")
    for line in markdown.splitlines():
        paragraph = ET.SubElement(body, f"{{{ns}}}p")
        run = ET.SubElement(paragraph, f"{{{ns}}}r")
        text = ET.SubElement(run, f"{{{ns}}}t")
        text.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
        text.text = line
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", '<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>')
        archive.writestr("_rels/.rels", '<?xml version="1.0"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>')
        archive.writestr("word/document.xml", ET.tostring(document, encoding="utf-8", xml_declaration=True))
    return out.getvalue()


def text(path):
    path = Path(path)
    if path.suffix in {".md", ".txt"}:
        return path.read_text(encoding="utf-8")
    if path.suffix == ".docx":
        with zipfile.ZipFile(path) as archive:
            info = archive.getinfo("word/document.xml")
            if info.file_size > 2_000_000:
                raise ValueError("El documento es demasiado grande para comparar.")
            root = ET.fromstring(archive.read(info))
        ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
        return "\n".join("".join(p.itertext()) for p in root.findall(".//w:p", ns))
    raise ValueError("Para comparar texto usa la variante editable (Markdown o DOCX). El PDF se conserva tal cual.")


def _variant_editable(chosen, preferred):
    for directory in (a.VARIANTS_DIR, a.LEGACY_VARIANTS_DIR):
        for extension in dict.fromkeys((preferred, ".md", ".docx")):
            if extension not in {".md", ".docx"}:
                continue
            candidate = a._inside(Path(directory) / (chosen + extension), directory)
            if candidate.is_file():
                return candidate
    raise ValueError("Falta la variante editable para comparar; conserva el PDF enviado y revisa ambos archivos.")


def _diff(source, current, chosen):
    lines = lambda path: [line + "\n" for line in text(path).splitlines()]
    return "".join(difflib.unified_diff(lines(source), lines(current),
                                        fromfile="Variante " + chosen, tofile=current.name))


def organize(root, packet, manifest, company):
    root = a._inside(root, discover.OPPS_DIR)
    company = discover._safe(company, 40)
    chosen = manifest["variant"]
    stem = f"CV_{company}_{chosen}"
    for name in ("CV", "Prep", "Entrevistas"):
        a._inside(root / name, root).mkdir(parents=True, exist_ok=True, mode=0o700)
    docs = {"root": str(root.relative_to(Path(discover.OPPS_DIR).resolve())),
            "note": f"CoverLetter_{company}.md", "cv": ""}
    # Prefer the existing packet (possibly edited) to the untouched variant.
    source = a._inside(packet / manifest["cv"], packet) if manifest.get("cv") else None
    if source is None or source.suffix not in {".md", ".docx"} or not source.is_file():
        source = None
        for directory in (a.VARIANTS_DIR, a.LEGACY_VARIANTS_DIR):
            for extension in (".docx", ".md"):
                candidate = a._inside(Path(directory) / (chosen + extension), directory)
                if candidate.is_file():
                    source = candidate
                    break
            if source:
                break
    if source:
        target = a._inside(root / "CV" / (stem + source.suffix), root)
        _new(target, source.read_bytes())
        docs["cv"] = str(target.relative_to(root))
        if source.suffix == ".md":
            editable = a._inside(root / "CV" / (stem + ".docx"), root)
            _new(editable, _docx(target.read_text(encoding="utf-8")))
            docs["cv"] = str(editable.relative_to(root))
    # A PDF-only variant cannot be safely converted into an editable CV.
    note = a._inside(root / docs["note"], root)
    _new(note, a._inside(packet / "Nota.md", packet).read_bytes())
    # The note stays a template until completed, so only the CV is printed here.
    ensure_pdfs(root, only=[root / "CV" / (stem + ".md")])
    changes = a._inside(root / "CV" / "cambios.md", root)
    initial = "No hay editable para comparar; revisión manual pendiente."
    if docs["cv"] and not changes.exists():
        try:
            current = a._inside(root / docs["cv"], root)
            initial = _diff(_variant_editable(chosen, current.suffix), current, chosen) or "Sin cambios de texto contra la variante."
        except (OSError, ValueError, KeyError, zipfile.BadZipFile, ET.ParseError):
            initial = "No se pudo comparar el texto; revisión manual pendiente."
    _new(changes, (f"# Cambios contra la variante\n\nVariante: {chosen}\n"
                   f"Perfil: {manifest.get('profile', '')}\nCarril: {manifest.get('lane', '')}\n\n"
                   "Preparación inicial: copia del paquete sin cambios adicionales.\n"
                   "Diferencias contra la variante: revisión PENDIENTE en Documentos → Comparar.\n"
                   "Verificación contra data/cv/maestro.md y notas de precisión: PENDIENTE.\n"
                   f"\n## Comparación inicial de texto\n\n```diff\n{initial}\n```\n\n"
                   "Registra aquí cada cambio, la línea de la JD que lo motiva y su evidencia.\n"
                   "Documentos → Comparar muestra el diff actual de texto; no verifica afirmaciones.\n").encode())
    return docs


def receipts(row):
    root = role_root(row)
    path = a._inside(root / ".sent-documents.json", root)
    if not path.exists():
        return []
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, list):
        raise ValueError("El registro de PDFs enviados no es válido.")
    return data


def freeze(row, kind, data, today):
    if kind not in {"cv", "cover"} or not data.startswith(b"%PDF-") or len(data) > MAX_PDF:
        raise ValueError("Elige CV o carta y un PDF de hasta 650 KB.")
    root = role_root(row)
    saved = a.packet(row)
    if saved is None:
        raise ValueError("Primero prepara la postulación.")
    chosen = saved[1]["variant"]
    company = discover._safe(row.get("company"), 40)
    # "_enviado" keeps sent copies apart from the PDFs printed from editable sources.
    base = (f"CV/CV_{company}_{chosen}" if kind == "cv" else f"CoverLetter_{company}") + "_enviado"
    digest = hashlib.sha256(data).hexdigest()
    previous = receipts(row)
    for record in previous:
        path = a._inside(root / record["path"], root)
        if (record["kind"] == kind and record["sha256"] == digest and path.is_file()
                and hashlib.sha256(path.read_bytes()).hexdigest() == digest):
            return record
    version = 1
    while True:
        name = base + (f"_v{version}" if version > 1 else "") + ".pdf"
        path = a._inside(root / name, root)
        if _new(path, data):
            break
        version += 1
    record = {"path": name, "kind": kind, "sha256": digest, "saved_on": today, "variant": chosen}
    discover._write_atomic(str(a._inside(root / ".sent-documents.json", root)),
                           json.dumps(previous + [record], ensure_ascii=False, indent=2))
    discover.append_decision(str(root), f"{today} — PDF enviado guardado: {name}")
    return record


def file_path(row, relative):
    root = role_root(row) if row is not None else Path(CV_ROOT).resolve()
    path = a._inside(root / relative, root)
    if path.suffix.lower() not in ALLOWED or any(p.startswith(".") for p in Path(relative).parts) or not path.is_file():
        raise ValueError("No encuentro ese documento.")
    return path


def files(row=None):
    root = role_root(row) if row is not None else Path(CV_ROOT).resolve()
    if not root.is_dir():
        return []
    out = []
    for path in sorted(root.rglob("*")):
        relative = str(path.relative_to(root))
        try:
            file_path(row, relative)
        except (ValueError, OSError):
            continue
        out.append(relative)
    return out


def comparison(row):
    saved = a.packet(row)
    if saved is None:
        raise ValueError("Primero prepara la postulación.")
    _, manifest = saved
    current = a.attachment(row, "cv")
    return _diff(_variant_editable(manifest["variant"], current.suffix), current, manifest["variant"])


def _md_inline(text):
    text = html.escape(text, quote=False)
    text = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", text)
    return re.sub(r"\*(.+?)\*", r"<em>\1</em>", text)


# The one print stylesheet for every generated PDF. Letter page; the side
# margins leave A4 (6 mm narrower, 18 mm taller) printing without clipping.
_PDF_CSS = (
    "@page{size:Letter;margin:16mm 17mm}"
    "body{font-family:'Helvetica Neue',Helvetica,Arial,sans-serif;font-size:10.5pt;line-height:1.35;"
    "color:#1a1a1a;margin:0}"
    "h1{font-size:18pt;margin:0 0 4pt;letter-spacing:-.01em}"
    "h2{font-size:11pt;text-transform:uppercase;letter-spacing:.06em;"
    "border-bottom:1px solid #999;padding-bottom:2pt;margin:12pt 0 5pt;break-after:avoid}"
    "h3{font-size:10.5pt;margin:8pt 0 2pt;break-after:avoid}"
    "p{margin:0 0 4pt;orphans:3;widows:3}ul{margin:2pt 0 6pt;padding-left:16pt}"
    "li{margin:0 0 2pt;break-inside:avoid}")


# CV-only stylesheet, modeled on the person's 2-page reference CV. Everything scales from the body
# size so stepping it down (CV_SIZES) shrinks the whole page evenly. Letter with 12.7/13 mm margins;
# an A4 sheet is 6 mm narrower and 18 mm taller, so it prints without clipping too.
CV_STYLE = 1  # bump when _cv_css changes: PDFs printed with another version show out of date
CV_PAGES = 2
CV_SIZES = (10, 9.5, 9.25, 9)  # pt, largest first; the smallest never goes below 9


CV_MARGINS = ("12.7", "13")  # mm, top/bottom and sides: the @page of _cv_css, also given to WebKit


def _cv_css(pt, height=None):
    return (
        "@page{size:" + (f"215.9mm {height:.1f}mm" if height else "Letter") + ";margin:" + " ".join(
            m + "mm" for m in CV_MARGINS) + "}"
        "body{font-family:'Helvetica Neue',Helvetica,Arial,sans-serif;font-size:" + f"{pt:g}" + "pt;line-height:1.25;"
        "color:#1a1a1a;margin:0}"
        "h1{font-size:2em;line-height:1.15;margin:0 0 .15em;font-weight:700}"
        "p{margin:0 0 .25em;orphans:3;widows:3}"
        "p.headline{font-size:1.05em;font-weight:600;color:#1f4e79;margin:0 0 .35em}"
        "p.contact{font-size:.85em;color:#666;margin:0 0 .1em}"
        "h2{font-size:1em;font-weight:700;text-transform:uppercase;letter-spacing:.08em;color:#1f4e79;"
        "border-bottom:.5pt solid #bbb;padding-bottom:.15em;margin:.65em 0 .25em;break-after:avoid}"
        "h2.first{border-top:1pt solid #333;padding-top:.4em;margin-top:.6em}"
        "h3{font-size:1em;font-weight:700;margin:.45em 0 0;break-after:avoid}"
        "p.meta{font-style:italic;color:#555;font-size:.92em;margin:0 0 .15em;break-after:avoid}"
        "ul{margin:.1em 0 .2em;padding-left:1.2em;list-style:square}"
        "li{margin:0 0 .06em;break-inside:avoid}li::marker{font-size:.8em}"
        "p.meta+ul>li:first-child{break-before:avoid}")


def _md_to_html(markdown, title="", css=_PDF_CSS, cv=False):
    """Headings #/##/###, '- ' bullets, **bold** and *italic*; nothing more.

    A CV also marks what the CV stylesheet styles: the paragraphs before the first ## are the
    headline and the contact lines; the paragraph right after a ### is its italic 'City | dates' line.
    """
    lines, in_list, seen_h2, after_h3, top = [], False, False, False, 0
    for raw in markdown.splitlines():
        line = raw.strip()
        if line.startswith("- "):
            if not in_list:
                lines.append("<ul>")
                in_list = True
            lines.append("<li>" + _md_inline(line[2:].strip()) + "</li>")
            after_h3 = False
            continue
        if in_list:
            lines.append("</ul>")
            in_list = False
        if line.startswith("### "):
            lines.append("<h3>" + _md_inline(line[4:]) + "</h3>")
            after_h3 = True
            continue
        if line.startswith("## "):
            lines.append("<h2" + ("" if seen_h2 or not cv else " class=first") + ">" + _md_inline(line[3:]) + "</h2>")
            seen_h2 = True
        elif line.startswith("# "):
            lines.append("<h1>" + _md_inline(line[2:]) + "</h1>")
        elif line:
            mark = ""
            if cv and after_h3:
                mark = " class=meta"
            elif cv and not seen_h2 and lines:
                top += 1
                mark = " class=headline" if top == 1 else " class=contact"
            lines.append("<p" + mark + ">" + _md_inline(line) + "</p>")
        if line:
            after_h3 = False
    if in_list:
        lines.append("</ul>")
    return ("<!doctype html><html><head><meta charset=utf-8><title>" + html.escape(title) +
            "</title><style>" + css + "</style></head><body>" + "".join(lines) + "</body></html>")


# Where the launcher leaves the window program's path (tooling/app.sh), for a server that was
# already running when the window started; app.main() points it beside the entry file.
VENTANA_ARCHIVO = None


def _ventana():
    """The window program that prints with WebKit, if one is installed.

    BUSQUEDA_VENTANA comes from the launcher that started this server. A server that was already
    running reads the same path from the file the launcher leaves in the private entry folder,
    trusted only while that folder is ours and closed to others. The program itself may belong
    to an administrator who installed Hunter for several accounts, so its owner is not checked.
    """
    candidates = [os.environ.get("BUSQUEDA_VENTANA")]
    if VENTANA_ARCHIVO:
        try:
            folder = Path(VENTANA_ARCHIVO).parent.stat()
            if folder.st_uid == os.getuid() and not folder.st_mode & 0o077:
                candidates.append(Path(VENTANA_ARCHIVO).read_text().strip())
        except OSError:
            pass
    for path in candidates:
        if path and Path(path).is_file() and os.access(path, os.X_OK):
            return path
    return None


def _motor(chrome=None):
    """(name, program) that prints PDFs: Chrome when installed, else Hunter's own window program.

    The window program (tooling/ventana) prints with the WebKit of the Mac; its launcher
    exports BUSQUEDA_VENTANA and also leaves the path where a server that was already running
    can read it (`_ventana`). Chrome stays first so the CVs already sent keep their exact layout.
    """
    found = chrome or next((c for c in CHROMES if Path(c).is_file()), None)
    if found and Path(found).is_file():
        return "Chrome", str(found)
    webkit = _ventana()
    if webkit:
        return "WebKit", webkit
    raise ValueError("No encontré Google Chrome en Aplicaciones; instálalo para generar el PDF. "
                     "No cambié ningún archivo y tu documento editable sigue disponible.")


def _replace(target, data):
    """Atomic private write: the old file stays until the new bytes are verified."""
    target = Path(target)
    fd, temporary = tempfile.mkstemp(dir=target.parent, prefix=".pdf-")
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
        os.replace(temporary, target)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)
    if target.read_bytes() != data:
        raise OSError("No pude verificar el PDF generado.")


_PAGES = re.compile(rb"<<[^<>]*?/Type\s*/Pages\b[^<>]*?>>")


def pdf_pages(data):
    """Page count of a printed PDF from its page tree (/Type /Pages /Count n), or None if unreadable.

    The root node has the largest count. Chrome writes the tree as plain objects; WebKit's output
    is read the same way and a PDF whose tree is compressed returns None rather than a guess.
    """
    counts = [int(m.group(1)) for node in _PAGES.findall(data) for m in re.finditer(rb"/Count\s+(\d+)", node)]
    return max(counts) if counts else None


def _print(motor, program, runner, page, name, geometry=()):
    """One print of `page` (an HTML file) to PDF bytes; raises the plain-Spanish failure.

    `geometry` is what WebKit needs on its command line because it lays pages out from its print
    settings, not from @page: the margins in mm, then optionally the page height in mm.
    """
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "documento.pdf"
        try:
            # The throwaway profile stores nothing worth encrypting, so a mock keychain keeps Chrome
            # from reaching the person's macOS Keychain, or waiting on its dialog when none is found.
            command = ([program, "--headless=new", "--disable-gpu", "--no-pdf-header-footer",
                        "--no-first-run", "--use-mock-keychain", "--user-data-dir=" + str(Path(tmp) / "perfil"),
                        "--print-to-pdf=" + str(out), Path(page).resolve().as_uri()]
                       if motor == "Chrome" else [program, "--pdf", str(page), str(out), *geometry])
            result = (runner or subprocess.run)(command, check=False, capture_output=True, timeout=120)
        except subprocess.TimeoutExpired:
            raise ValueError(f"{motor} tardó demasiado en generar {name}; el anterior se conserva.")
        except OSError:
            raise ValueError(f"No pude abrir {'Google Chrome' if motor == 'Chrome' else motor} "
                             f"para generar {name}; el anterior se conserva.")
        data = out.read_bytes() if out.is_file() else b""
    # Chrome's exit status also covers its shutdown after the PDF is on disk: on a heavily loaded Mac
    # it has exited nonzero after writing a whole PDF. So a nonzero exit fails the print only when
    # the file is missing or cut off (no %%EOF).
    whole = motor == "Chrome" and data.rstrip().endswith(b"%%EOF")
    if (result.returncode and not whole) or not data.startswith(b"%PDF"):
        raise ValueError(f"{motor} no pudo generar {name}; el anterior se conserva.")
    return data


def _overflow_lines(print_at, pt, pages, counted):
    """About how many lines of text spill past `pages` pages at `pt`, or None when pages are not countable.

    Prints the same CV on one tall page, bisecting its height (a page is one print) until it just
    fits: that height is the content's length, and what exceeds the target pages' height is the
    overflow. The 1.25 line height matches _cv_css.
    """
    usable = 279.4 - 2 * 12.7  # Letter height minus its margins, mm
    low, high = usable * pages, usable * counted
    for _ in range(7):
        middle = (low + high) / 2
        counted = pdf_pages(print_at(middle + 2 * float(CV_MARGINS[0])))
        if counted is None:
            return None
        low, high = (middle, high) if counted > 1 else (low, middle)
    return max(1, round((high - usable * pages) / (pt * 1.25 * 25.4 / 72)))


def render_pdf(markdown, target, runner=None, chrome=None, data=None, kind="doc", pages=CV_PAGES):
    """Print one Markdown document to `target` with headless Chrome, or with WebKit without it.

    Selectable text, no browser header or footer. The previous PDF is kept
    unless the printer succeeded and the bytes look like a PDF; a whole PDF from
    Chrome (header through %%EOF) counts even when Chrome exits nonzero.
    [phone]-style markers print as the person's Mis datos; the source text is
    not changed.

    kind='cv' prints with the CV stylesheet and steps the body size down through CV_SIZES until
    the PDF has at most `pages` pages. At the smallest size it keeps that print and records how many
    lines overflow; the size, page count and overflow go in the PDF's private stamp (datos.layout).
    """
    target = Path(target)
    motor, program = _motor(chrome)
    markdown = datos.fill(markdown, datos.current() if data is None else data)[0]
    with tempfile.TemporaryDirectory() as tmp:
        page = Path(tmp) / "documento.html"

        def print_at(pt=None, height=None):
            page.write_text(_md_to_html(markdown, target.stem, _cv_css(pt, height), True) if kind == "cv" else
                            _md_to_html(markdown, target.stem), encoding="utf-8")
            geometry = (*CV_MARGINS, *([f"{height:.1f}"] if height else [])) if kind == "cv" else ()
            return _print(motor, program, runner, page, target.name, geometry)

        if kind != "cv":
            data = print_at()
        else:
            for pt in CV_SIZES:
                data = print_at(pt)
                counted = pdf_pages(data)
                if counted is None or counted <= pages:
                    break
            overflow = 0
            if counted is not None and counted > pages:
                overflow = _overflow_lines(lambda height: print_at(pt, height), pt, pages, counted)
    _replace(target, data)
    if kind == "cv":
        datos.layout(target, style=CV_STYLE, pt=pt, pages=counted, overflow=overflow, target=pages)
    return target


def regenerate_pdfs(runner=None, chrome=None):
    """Rebuild maestro.pdf and each variant PDF that has a sibling .md.

    A PDF without a sibling .md is never touched. Each new PDF replaces the
    old one only after the printer returned success and the bytes look like a PDF.
    """
    root = Path(CV_ROOT).resolve()
    _motor(chrome)
    sources = []
    if (root / "maestro.md").is_file():
        sources.append(root / "maestro.md")
    variants = root / "variantes"
    if variants.is_dir():
        sources.extend(sorted(variants.glob("*.md")))
    if not sources:
        raise ValueError("No hay maestro.md ni variantes .md para convertir a PDF.")
    made, data = [], datos.current()
    for md in sources:
        text_ = md.read_text(encoding="utf-8")
        target = render_pdf(text_, md.with_suffix(".pdf"), runner, chrome, data, kind="cv",
                            pages=datos.stamped(md.with_suffix(".pdf")).get("target", CV_PAGES))
        datos.record(target, datos.fingerprint(text_, data))
        made.append(str(target.relative_to(root)))
    return made


def _data():
    """Mis datos, or None when the file is unreadable: staleness checks never break a page."""
    try:
        return datos.current()
    except (OSError, ValueError):
        return None


def old_style(pdf):
    """A CV PDF printed with an older CV stylesheet than CV_STYLE (or before there was one)."""
    return datos.stamped(pdf).get("style") != CV_STYLE


def layout(pdf):
    """How a CV PDF printed: {'pages', 'pt', 'overflow', 'target'} from its stamp, {} for one never measured."""
    stamp = datos.stamped(pdf)
    return {k: stamp[k] for k in ("pages", "pt", "overflow", "target") if k in stamp} if isinstance(stamp.get("pages"), int) else {}


def fit_note(fit):
    """(text, over): what to tell the person about a CV's pages; over when it ran past the target."""
    pages, size, goal = fit["pages"], f"{fit['pt']:g}", fit.get("target", CV_PAGES)
    if fit.get("overflow"):
        return (f"{pages} páginas a {size} pt: sobran unas {fit['overflow']} líneas sobre las {goal} "
                "páginas meta. Acorta el texto del CV.", True)
    return f"{pages} {'página' if pages == 1 else 'páginas'} · letra de {size} pt.", False


ARCHIVE = "anteriores"  # variantes/anteriores/: where cv_gen keeps a replaced variant, never reprinted


def stale_pdfs():
    """PDFs whose sibling .md is newer, whose Mis datos changed or that printed with an old CV style."""
    root = Path(CV_ROOT).resolve()
    data, out = _data(), []
    for md in sorted(root.rglob("*.md")) if root.is_dir() else []:
        pdf = md.with_suffix(".pdf")
        if ARCHIVE in md.relative_to(root).parts:
            continue  # dated copies of replaced variants are kept as they were printed
        if pdf.is_file() and (md.stat().st_mtime > pdf.stat().st_mtime or old_style(pdf)
                              or (data is not None and datos.data_stale(pdf, md.read_text(encoding="utf-8"), data))):
            out.append(str(pdf.relative_to(root)))
    return out


# ---------- PDFs of the documents generated for one role ----------
TEMPLATE_MARK = "# Nota por completar"
PDF_ERRORS = ".pdfs.json"  # private: why the last generation of each PDF failed


def _sources(root, md):
    """The editable files behind md's PDF: the Markdown and its Word copy, if any."""
    docx = md.with_suffix(".docx")
    return [md] + ([docx] if docx.is_file() and not docx.is_symlink() else [])


def _generated(root):
    """CVs, cover notes and interview prep sheets: the documents Hunter writes."""
    found = [*root.glob("CV/*.md"), *root.glob("CoverLetter_*.md"), *root.glob("Prep/*.md")]
    return sorted(p for p in found if p.name != "cambios.md" and p.is_file() and not p.is_symlink())


def _sent_paths(root):
    path = root / ".sent-documents.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else []
    except (OSError, ValueError):
        data = []
    return {r.get("path") for r in data if isinstance(r, dict)} if isinstance(data, list) else set()


def _errors(root):
    try:
        data = json.loads((root / PDF_ERRORS).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _pdf_entry(root, md, sent, errors, data=None):
    pdf = md.with_suffix(".pdf")
    relative = str(pdf.relative_to(root))
    sources = _sources(root, md)
    newest = max(sources, key=lambda p: p.stat().st_mtime)
    md_text = md.read_text(encoding="utf-8")
    cv = md.parent.name == "CV"
    entry = {"source": str(md.relative_to(root)), "pdf": relative, "error": "",
             "editable": str(sources[-1].relative_to(root))}
    if relative in sent:
        entry["state"] = "enviado"  # a sent copy is kept exactly as sent
    elif md_text.lstrip().startswith(TEMPLATE_MARK):
        entry["state"] = "por_completar"
    elif not pdf.is_file() or pdf.is_symlink():
        entry["state"] = "falta"
    elif newest.stat().st_mtime > pdf.stat().st_mtime:
        entry["state"] = "desactualizado"
    elif data is not None and datos.data_stale(pdf, md_text, data):
        entry["state"] = "desactualizado"
        entry["_data"] = True  # printed other Mis datos: the editable files themselves did not change
    elif cv and old_style(pdf):
        entry["state"] = "desactualizado"
        entry["_style"] = True
        entry["style"] = True  # shown as such: the document did not change, its printed look did
    else:
        entry["state"] = "listo"
    if entry["state"] in {"falta", "desactualizado"}:
        entry["error"] = str(errors.get(relative) or "")
    if cv and pdf.is_file():
        entry["layout"] = layout(pdf)
    entry["_newest"] = newest
    entry["_text"] = md_text
    return entry


def role_pdfs(root):
    """One entry per generated document: its PDF, editable source and state."""
    root = Path(root).resolve()
    if not root.is_dir():
        return []
    sent, errors, data = _sent_paths(root), _errors(root), _data()
    out = []
    for md in _generated(root):
        entry = _pdf_entry(root, md, sent, errors, data)
        for private in [k for k in entry if k.startswith("_")]:
            del entry[private]
        out.append(entry)
    return out


def ensure_pdfs(root, only=None, runner=None, chrome=None):
    """Create each missing or out-of-date PDF in a role folder.

    Never raises for one document: a failure keeps the previous PDF and its
    plain-Spanish reason is stored for the app. Returns (made, errors).
    """
    root = Path(root).resolve()
    if not root.is_dir():
        return [], []
    sent, errors, data = _sent_paths(root), _errors(root), _data()
    wanted = {Path(p).resolve() for p in only} if only is not None else None
    made, failed = [], []
    for md in _generated(root):
        if wanted is not None and md.resolve() not in wanted:
            continue
        entry = _pdf_entry(root, md, sent, errors, data)
        if entry["state"] not in {"falta", "desactualizado"}:
            continue
        source, docx = entry["_newest"], md.with_suffix(".docx")
        # Only Mis datos changed: reprint from the Markdown, which keeps the markers,
        # unless the Word copy was edited by hand (its text is then the newest truth).
        if (entry.get("_data") or entry.get("_style")) and not (docx.is_file() and datos.stamped(root / entry["pdf"]).get("docx") != _sha(docx)):
            source = md
        try:
            used = data if data is not None else datos.current()
            render_pdf(text(source), root / entry["pdf"], runner, chrome, used,
                       kind="cv" if entry["source"].startswith("CV/") else "doc",
                       pages=datos.stamped(root / entry["pdf"]).get("target", CV_PAGES))
            datos.record(root / entry["pdf"], datos.fingerprint(entry["_text"], used),
                         _sha(docx) if docx.is_file() else "")
            errors.pop(entry["pdf"], None)
            made.append(entry["pdf"])
        except (OSError, ValueError, zipfile.BadZipFile, ET.ParseError) as exc:
            reason = str(exc) if isinstance(exc, ValueError) else f"No pude generar {entry['pdf']}; el anterior se conserva."
            errors[entry["pdf"]] = reason
            failed.append(reason)
    if made or failed:
        _replace(root / PDF_ERRORS, json.dumps(errors, ensure_ascii=False, indent=2).encode())
    return made, failed


def current_pdf(root, kind):
    """The newest generated CV ('cv') or cover note ('nota') of a role, or None."""
    prefix = "CV/" if kind == "cv" else "CoverLetter_"
    entries = [(e, (Path(root).resolve() / e["source"]).stat().st_mtime) for e in role_pdfs(root)
               if e["source"].startswith(prefix)]
    return max(entries, key=lambda x: (x[1], x[0]["source"]))[0] if entries else None


def is_stale(pdf):
    """A generated PDF whose editable source changed, or whose Mis datos changed, after it was printed."""
    pdf = Path(pdf)
    md, data = pdf.with_suffix(".md"), _data()
    return (any(s.is_file() and s.stat().st_mtime > pdf.stat().st_mtime
                for s in (md, pdf.with_suffix(".docx")))
            or (data is not None and md.is_file() and datos.data_stale(pdf, md.read_text(encoding="utf-8"), data)))


def reprint_changed(runner=None, chrome=None):
    """After Mis datos changed: reprint only the PDFs whose printed values differ.

    Covers data/cv (maestro and variants) and every role folder's unsent
    generated documents. Sent copies and Markdown/Word sources are never touched.
    Returns (made, failed).
    """
    made, failed, data = [], [], _data()
    if data is None:
        return made, failed
    cv = Path(CV_ROOT).resolve()
    stale = [r for r in stale_pdfs()
             if datos.data_stale(cv / r, (cv / r).with_suffix(".md").read_text(encoding="utf-8"), data)]
    if stale:
        try:
            _motor(chrome)
            for relative in stale:
                md = cv / Path(relative).with_suffix(".md")
                text_ = md.read_text(encoding="utf-8")
                target = render_pdf(text_, md.with_suffix(".pdf"), runner, chrome, data, kind="cv",
                            pages=datos.stamped(md.with_suffix(".pdf")).get("target", CV_PAGES))
                datos.record(target, datos.fingerprint(text_, data))
                made.append(relative)
        except (OSError, ValueError) as exc:
            failed.append(str(exc))
    opps = Path(discover.OPPS_DIR)
    for folder in sorted(opps.rglob("CV")) if opps.is_dir() else []:
        root = folder.parent.resolve()
        if not folder.is_dir() or folder.is_symlink():
            continue
        sent, errors = _sent_paths(root), _errors(root)
        only = [md for md in _generated(root) if _pdf_entry(root, md, sent, errors, data).get("_data")]
        if only:
            done, bad = ensure_pdfs(root, only=only, runner=runner, chrome=chrome)
            made += done
            failed += bad
    return made, failed


def open_finder(row=None, runner=None, variants=False):
    """Reveal a role's folder; with no role the CV folder, or with `variants` the one preparation copies a CV from."""
    if row is not None:
        root = role_root(row)
    else:
        library = Path(a.VARIANTS_DIR if variants else CV_ROOT)
        # the person fills these folders, so a new search gets them empty and private, parents included:
        # mkdir(parents=True) would leave a missing CV folder above variantes readable by others
        for folder in reversed([f for f in (library, *library.parents) if not f.exists()]):
            folder.mkdir(mode=0o700, exist_ok=True)
        root = library.resolve()
    if not root.is_dir():
        raise ValueError("La carpeta aún no existe. Agrega primero tus documentos privados.")
    if runner is None:
        # BUSQUEDA_MOSTRAR is the test override paquete.show also reads; importing paquete here would
        # add a module cycle (documents -> paquete -> providers -> recordings -> documents).
        program = os.environ.get("BUSQUEDA_MOSTRAR") or "/usr/bin/open"
        result = subprocess.run([program, str(root)], check=False, capture_output=True, timeout=5)
    else:
        result = runner(["/usr/bin/open", "--", str(root)], check=False, capture_output=True, timeout=5)
    if result.returncode:
        raise ValueError("No pude abrir Finder. Abre la carpeta desde tu Mac.")
