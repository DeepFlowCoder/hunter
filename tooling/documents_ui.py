"""Documentos: CV master and variants, PDFs and the Finder hand-off. `Views` is built and routed in app.make_handler."""
import re
import base64
import binascii
import urllib.parse
from tooling import pipeline_db, workflow, applications, cv_master, documents, ui_text, second_reader, uploads
from tooling import app_core as core
from tooling.app_core import _enrich, db_rows
from tooling.flow_html import _sent_documents, closed_label, folded_html
from tooling.ui_base import PDF_SCRIPT, _e, _hidden, empty_html, head_html, segmented_html


from tooling import rutas

# Read once at import: the spool ceiling is the product's, not a test's patch of the handler's constant.
SPOOL_MAESTRO = uploads.MAX_UPLOAD


def _variant_guide():
    """Where a variant goes and what it is called: preparation copies only `<variant>.docx|.md|.pdf` from there."""
    names = ''.join(f'<li><code>{_e(v)}.docx</code> · {_e(ui_text.VARIANTS[v])}</li>' for v in pipeline_db.CV_VARIANTS)
    return ('<p>Cada variante va en la carpeta <b>variantes</b>, dentro de tu carpeta de CV, con el nombre de su '
            'tipo de puesto. Por ejemplo, tu CV para datos y negocio se llama <code>Data-GTM.docx</code>.</p>'
            f'<ul>{names}</ul>'
            '<p class=hint>Mejor en Word (.docx). También sirve el mismo nombre terminado en .md (Markdown) o .pdf. '
            'Al preparar una vacante, Hunter copia la variante de su tipo de puesto. Solo en tu Mac.</p>')


def _fit_note(fit):
    text, over = documents.fit_note(fit)
    return f'<p class={"warn" if over else "hint"}>{_e(text)}</p>'


class Views:
    def routes(self):
        return [
            rutas.Route("GET", "/documentos", self.documentos),
            rutas.Route("GET", "/documentos/archivo", self.documento_archivo, lock="own"),
            rutas.Route("GET", "/documentos/comparar", self.comparar_documento),
            rutas.Route("GET", "/documentos/maestro", self.maestro),
            rutas.Route("POST", "/documentos/pdf", self.guardar_pdf),
            rutas.Route("POST", "/documentos/finder", self.documentos_finder),
            rutas.Route("POST", "/documentos/regenerar", self.regenerar_pdfs),
            rutas.Route("POST", "/documentos/maestro", self.guardar_maestro),
            rutas.Route("POST", "/documentos/maestro/subir", self.maestro_subir, upload=SPOOL_MAESTRO),
        ]

    def __init__(self, app):
        self.app = app

    def documentos(self, h):
        section = h.q.get("seccion", "roles")
        key = h.q.get("k", "")
        current = "/documentos" if section == "roles" else f"/documentos?seccion={section}"
        tabs = segmented_html("Secciones de Documentos", [("/documentos", "Por vacante"),
                                                           ("/documentos?seccion=variantes", "Variantes"),
                                                           ("/documentos?seccion=maestro", "Maestro")], current)
        body = [head_html("Documentos", "Qué preparaste y qué enviaste a cada empresa."), tabs]
        script = ""
        if section == "maestro" and not cv_master.exists():
            body.append(self._create_master(h))
            script = uploads.SCRIPT
        elif section in {"variantes", "maestro"}:
            names = documents.files()
            if section == "maestro":
                names = [n for n in names if n in {"maestro.md", "maestro.pdf"}]
                stale = [p for p in documents.stale_pdfs() if p == "maestro.pdf"]
            else:
                names = [n for n in names if n.startswith("variantes/")]
                stale = [p for p in documents.stale_pdfs() if p.startswith("variantes/")]
            body.append('<div class=box><h3>' + ('Maestro' if section == "maestro" else 'Variantes y notas de precisión') + '</h3>')
            body.append(self._document_links(h, None, names))
            if stale:
                body.append('<p class=warn>PDF desactualizado: el .md es más nuevo que ' + _e(', '.join(stale)) +
                            '. Usa Regenerar PDF en la pestaña Maestro.</p>')
                if any(documents.old_style(documents.CV_ROOT / p) for p in stale):
                    body.append('<p class=warn>Algunos se imprimieron con el formato anterior del CV.</p>')
            if section == "variantes":
                body.append(_variant_guide())
            else:
                body.append('<p><a class=btn href=/documentos/maestro>Editar tu CV maestro</a></p>'
                            '<p class=hint>Lo editas aquí o en la carpeta de CV. Solo en tu Mac.</p>'
                            f'<form method=post action=/documentos/regenerar>{_hidden(h.sess["csrf"])}'
                            '<button class=p>Regenerar PDF</button></form>'
                            '<p class=hint>Actualiza el PDF del CV maestro y de las variantes editables. '
                            'Se conservan los documentos que solo tienen PDF.</p>'
                            f'<p><a class="btn t" href=/cv>Escribir una variante con {_e(second_reader.credit("cv"))} desde el maestro</a></p>')
            body.append(f'<form method=post action=/documentos/finder>{_hidden(h.sess["csrf"], seccion=section)}'
                        + ('<button>Abrir la carpeta variantes</button>' if section == "variantes"
                           else '<button>Abrir en Finder</button>') + '</form></div>')
        elif key:
            row = core.find_row(key, self.app.targets_path)
            if row is None:
                return h._plain(404, "No encuentro esa vacante.")
            try:
                names = documents.files(row)
                records = documents.receipts(row)
                labels = []
                for record in records:
                    documents.file_path(row, record["path"])  # raises for a receipt whose file is gone
                    # The receipt identifies the exact bytes uploaded, not
                    # a claim that the app submitted the employer's form.
                    labels.append(f'<li>{_e(ui_text.date(record["saved_on"]))} · copia enviada</li>')
                body.append(f'<div class=box><h3>{_e(row["company"])} · {_e(row["title"])}</h3>'
                            '<p class=hint>Documentos guardados en esta Mac.</p>'
                            f'<p><a href="/vacante?k={urllib.parse.quote(key, safe="")}">Volver a la vacante</a></p>'
                            + self._document_links(h, row, names)
                            + f'<form method=post action=/documentos/finder class=row>{_hidden(h.sess["csrf"], k=key)}'
                            '<button>Abrir en Finder</button></form></div>')
                body.append('<div class=box><h3>PDFs que guardaste como enviados</h3><ul>'
                            + (''.join(labels) or '<li>Aún no guardaste una copia enviada.</li>') + '</ul>'
                            '<p class=hint>Solo tú confirmas qué archivo usaste. Se conservan todas las versiones; '
                            'guardar aquí no cambia la etapa de la vacante.</p></div>')
                if row.get("application_path"):
                    saved = applications.packet(row)
                    if saved is not None and not (saved[1].get("documents") or {}).get("cv"):
                        body.append('<p class=warn>Falta una variante editable. Si solo tienes el PDF, '
                                    'puedes conservarlo como enviado; agrega DOCX o Markdown a tus variantes para preparar un editable.</p>')
                    k = urllib.parse.quote(key, safe="")
                    body.append(f'<p><a class=btn href="/documentos/comparar?k={k}">Comparar con la variante</a></p>'
                                f'<form method=post action=/documentos/pdf class=box data-pdf-upload>{_hidden(h.sess["csrf"], k=key)}'
                                '<h3>Guardar el PDF que enviaste</h3><label for=pdf-kind>Documento</label>'
                                '<select id=pdf-kind name=tipo><option value=cv>CV</option><option value=cover>Carta de presentación</option></select>'
                                '<label for=sent-pdf>PDF enviado · hasta 650 KB</label><input id=sent-pdf type=file accept="application/pdf,.pdf" required>'
                                '<input type=hidden name=pdf><p class=hint data-pdf-status>Selecciona la copia exacta que enviaste. '
                                'Necesita JavaScript para leer el archivo.</p><button class=p disabled>Guardar copia enviada</button></form>')
                    body.append(f'<script nonce="{h.nonce}">' + PDF_SCRIPT + '</script>')
            except (OSError, ValueError, KeyError) as exc:
                body.append(f'<p class=warn>{_e(exc)}</p>')
        else:
            fmap = pipeline_db.load_fmap()
            rows = [r for r in (_enrich(r, fmap, {}, checks={}) for r in db_rows("SELECT * FROM opportunities ORDER BY company,title"))
                    if r.get("application_path") or _sent_documents(r)]
            live = [r for r in rows if (r.get("status") or "") in workflow.STAGES or r.get("status") in ("", None, "Hold")]
            for row in live:
                k = urllib.parse.quote(row["key"], safe="")
                stage = workflow.STAGES.get(row.get("status") or "", "En pausa" if row.get("status") == "Hold" else "Por decidir")
                body.append(f'<div class=box><h3><a href="/documentos?k={k}">{_e(row["company"])}</a></h3>'
                            f'<p>{_e(row["title"])} · {_e(stage)}</p></div>')
            if not rows:
                body.append(empty_html("/documentos", "Aún no hay documentos",
                                       "Cuando prepares una postulación, sus documentos aparecerán aquí.",
                                       ("/decidir", "Ir a Decidir")))
            elif not live:
                body.append(empty_html("/documentos", "Nada en curso",
                                       "Los documentos de las vacantes cerradas quedan en la lista de abajo."))
            body.append(folded_html("Cerradas", [r for r in rows if r.get("status") and r["status"] not in workflow.STAGES
                                                 and r["status"] != "Hold"],
                                    lambda r: closed_label(r.get("status") or "")))
        h.page("/documentos", "Documentos", ''.join(body), script=script)

    def _create_master(self, h):
        """Maestro with no master yet: the person's CV file read on this Mac, or the text typed here, reviewed in the
        editor before anything is saved. Regenerar PDF stays for variants with a .md."""
        names = documents.files()
        variants = [n for n in names if n.startswith("variantes/") and n.endswith(".md")]
        return ('<div class=box><h3>Crea tu CV maestro</h3>'
                '<p>Los borradores, las cartas y el CV completo solo usan hechos de tu CV maestro. Aún no tienes uno.</p>'
                + (self._document_links(h, None, ["maestro.pdf"]) if "maestro.pdf" in names else '')
                + uploads.zone(h.sess["csrf"], "/documentos/maestro/subir", "Elegir mi CV…",
                               "o arrástralo aquí. PDF, DOCX, Markdown o TXT.", ".pdf,.docx,.md,.txt", primary=True)
                + '<p class=hint>Hunter lo lee solo en tu Mac, sin ninguna IA, y te muestra el texto para revisarlo '
                  'antes de guardarlo.</p>'
                  '<p><a class="btn t" href=/documentos/maestro>Escribirlo aquí</a></p>'
                + (f'<form method=post action=/documentos/regenerar>{_hidden(h.sess["csrf"])}'
                   '<button>Regenerar PDF</button></form>'
                   '<p class=hint>Actualiza el PDF de las variantes editables.</p>' if variants else '')
                + f'<form method=post action=/documentos/finder>{_hidden(h.sess["csrf"], seccion="maestro")}'
                  '<button>Abrir en Finder</button></form></div>')

    def maestro(self, h, text=None, error=None, back=""):
        """The master's editor: what the person typed, the CV they just picked (read, never saved yet) or the
        master as it is. Nothing is written until «Guardar CV maestro».

        A note sentence the person called true (drafting_ui.to_master leaves it in the session) comes added at the
        end of the text, once; `back` is the note's page, where saving returns."""
        picked = h.sess.get("maestro_leido")
        adding = h.sess.pop("maestro_agregar", None) if text is None else None
        if text is None:
            text = picked if picked is not None else (
                cv_master.path().read_text(encoding="utf-8") if cv_master.exists() else "")
        if adding:
            text, back = text.rstrip("\n") + "\n- " + adding["line"] + "\n", adding["volver"]
        note = ('<p class=flash>Leí tu CV en este Mac, sin ninguna IA. Revisa que el texto esté completo y en orden '
                'antes de guardarlo.</p>' if picked is not None else '')
        if adding:
            note += (f'<p class=flash>Agregué al final: «{_e(adding["line"])}». Muévela al puesto donde ocurrió si '
                     'quieres y guarda; después vuelves a tu nota.</p>')
        body = ((f'<p class="flash err">{_e(error)}</p>' if error else '')
                + head_html("Tu CV maestro", "Todo lo que Hunter redacta por ti sale de este texto, y cada afirmación "
                                             "se verifica contra él.")
                + note
                + f'<form method=post action=/documentos/maestro class=box>{_hidden(h.sess["csrf"], **({"volver": back} if back else {}))}'
                  '<label for=texto>Texto de tu CV</label>'
                  f'<textarea id=texto name=texto rows=24 spellcheck=false>{_e(text)}</textarea>'
                  '<details><summary>Cómo darle formato</summary><p class=hint>«# » antes de tu nombre en la primera '
                  'línea; «## » antes de cada sección, como Experiencia o Educación; «### Puesto — Empresa» para '
                  'cada puesto, con la ciudad y las fechas en la línea de abajo; «- » al inicio de cada viñeta. '
                  'Si escribes [email] o [phone] en lugar de tus datos, Hunter los llena con Mis datos al imprimir '
                  'y no los manda a la IA.</p></details>'
                  '<div class=row><button class=p>Guardar CV maestro</button>'
                  f'<a class=btn href="{_e(back or "/documentos?seccion=maestro")}">Cancelar</a></div>'
                + ('<p class=hint>Se guarda antes una copia del actual, con su fecha, en la carpeta anteriores.</p>'
                   if cv_master.exists() else '')
                + '</form>')
        h.page("/documentos", "Tu CV maestro", body, parent=("/documentos?seccion=maestro", "Documentos"))

    def guardar_maestro(self, h, form):
        text, back = form.get("texto", ""), h._back(form, "")
        try:
            changed = cv_master.save(text, core._today())
        except (ValueError, OSError) as exc:
            return self.maestro(h, text, str(exc), back)
        h.sess.pop("maestro_leido", None)
        h._flash("ok", ("CV maestro guardado. Tu nota se verificó de nuevo con él." if back else "CV maestro guardado.") if changed
                 else "Sin cambios: tu CV maestro ya decía eso.")
        h._redirect(back or "/documentos?seccion=maestro")

    def maestro_subir(self, h):
        """The CV picked or dropped for the master: read from a scratch file that is gone before the reply, and
        held in the session until the person saves it from the editor."""
        def work(h):
            with uploads.scratch(uploads.read_body(h), h.q.get("nombre", ""), cv_master.TYPES) as cv:
                h.sess["maestro_leido"] = cv_master.from_file(cv)
            return "/documentos/maestro"
        uploads.answer(h, work)

    def _document_links(self, h, row, names):
        """One line per document: its PDF first, then the editable source."""
        key = urllib.parse.quote(row["key"], safe="") if row else ""
        states = {e["pdf"]: e for e in documents.role_pdfs(documents.role_root(row))} if row else {}
        stale = set(documents.stale_pdfs()) if row is None else set()
        groups = {}
        for n in names:
            groups.setdefault(n.rsplit(".", 1)[0], []).append(n)
        items = []
        for stem, group in groups.items():
            pdf = stem + ".pdf"
            url = lambda n: "/documentos/archivo?k=" + key + "&amp;ruta=" + urllib.parse.quote(n, safe="")
            label = re.sub(r" · (PDF|editable)$", "", ui_text.document(pdf if pdf in group else group[0]))
            parts = [f"<b>{_e(label)}</b>"]
            if pdf in group:
                parts.append(f'<a class="btn t" href="{url(pdf)}&amp;ver=1">Abrir PDF</a> '
                             f'<a class=btn href="{url(pdf)}">Descargar PDF</a>')
            for n in group:
                if n != pdf:
                    parts.append(f'<a href="{url(n)}">{"Descargar en Word" if n.endswith(".docx") else "Ver texto"}</a>')
            entry = states.get(pdf) or {}
            fit = entry.get("layout") or (documents.layout(documents.CV_ROOT / pdf) if row is None and pdf in group else {})
            if entry.get("style"):
                parts.append("<p class=warn>PDF desactualizado: se imprimió con el formato anterior del CV. "
                             "Regenerar PDF lo imprime con el formato nuevo.</p>")
            elif entry.get("state") == "desactualizado" or pdf in stale:
                parts.append("<p class=warn>PDF desactualizado: cambiaste el documento después de generarlo.</p>")
            elif entry.get("state") == "falta":
                parts.append("<p class=warn>Todavía no tiene PDF.</p>")
            elif entry.get("state") == "por_completar":
                parts.append("<p class=hint>Al terminarla, quita «Nota por completar» del título para generar su PDF.</p>")
            elif entry.get("state") == "enviado":
                parts.append("<p class=hint>Este PDF es la copia que enviaste; se conserva tal cual.</p>")
            if fit and entry.get("state") != "enviado":
                parts.append(_fit_note(fit))
            if entry.get("error"):
                parts.append(f"<p class=warn>{_e(entry['error'])}</p>")
            items.append("<li>" + " ".join(parts) + "</li>")
        pending = [e for e in states.values() if e["state"] in ("falta", "desactualizado")]
        regenerate = (f'<form method=post action=/documentos/regenerar class=row>{_hidden(h.sess["csrf"], k=row["key"])}'
                      f'<button>Regenerar PDF</button><span class=hint>{len(pending)} por actualizar. '
                      'Si falla, se conserva el PDF anterior.</span></form>') if pending and row else ""
        return '<ul class=docs>' + (''.join(items) or '<li>Sin documentos todavía.</li>') + '</ul>' + regenerate

    def documento_archivo(self, h):
        """Runs outside the app lock (its route is declared lock="own"): the lock covers finding the role and reading the
        document, and the answer goes out after it, so a reader that pauses the download keeps no screen waiting."""
        with self.app.lock:
            row = core.find_row(h.q["k"], self.app.targets_path) if h.q.get("k") else None
            if h.q.get("k") and row is None:
                return h._plain(404, "No encuentro esa vacante.")
            try:
                path = documents.file_path(row, h.q.get("ruta", ""))
                text, copy = ((path.read_text(encoding="utf-8"), None) if path.suffix in {".md", ".txt"}
                              else ("", uploads.snapshot(path)))
            except (OSError, ValueError):
                return h._plain(404, "No encuentro ese documento.")
        if copy is None:
            body = f'<h1>{_e(ui_text.document(path.name))}</h1><div class=box><pre>{_e(text)}</pre></div>'
            return h.page("/documentos", path.name, body)
        ctype = "application/pdf" if path.suffix == ".pdf" else "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        disposition = "inline" if h.q.get("ver") else "attachment"
        with copy:
            h._send(200, copy, ctype,
                    [("Content-Disposition", disposition + "; filename*=UTF-8''" + urllib.parse.quote(path.name, safe=""))])

    def comparar_documento(self, h):
        row = core.find_row(h.q.get("k", ""), self.app.targets_path)
        if row is None:
            return h._plain(404, "No encuentro esa vacante.")
        try:
            diff = documents.comparison(row)
            body = '<div class=box><pre>' + _e(diff or "Sin cambios de texto contra la variante.") + '</pre></div>'
        except (OSError, ValueError, KeyError, documents.zipfile.BadZipFile, documents.ET.ParseError) as exc:
            body = '<p class=warn>' + _e(str(exc)) + '</p>'
        h.page("/documentos", "Comparar", '<h1>Comparar con la variante</h1><p class=sub>Comparación de texto. '
                  'Verifica cada afirmación contra el maestro y sus notas de precisión; registra la revisión en CV/cambios.md.</p>' + body)

    def guardar_pdf(self, h, form):
        key = form.get("k", "")
        try:
            row = core.find_row(key, self.app.targets_path)
            if row is None:
                raise ValueError("No encuentro esa vacante.")
            data = base64.b64decode(form.get("pdf", ""), altchars=b"-_", validate=True)
            documents.freeze(row, form.get("tipo", ""), data, core._today())
            h._flash("ok", 'Copia enviada guardada. Las anteriores se conservan.')
        except (OSError, ValueError, binascii.Error) as exc:
            h._flash("err", str(exc))
        h._redirect("/documentos?k=" + urllib.parse.quote(key, safe=""))

    def documentos_finder(self, h, form):
        key, section = form.get("k", ""), form.get("seccion", "")
        variants = not key and section == "variantes"
        try:
            row = core.find_row(key, self.app.targets_path) if key else None
            if key and row is None:
                raise ValueError("No encuentro esa vacante.")
            documents.open_finder(row, variants=variants)
            h._flash("ok", "Carpeta variantes abierta en Finder." if variants else "Carpeta abierta en Finder.")
        except (OSError, ValueError, documents.subprocess.TimeoutExpired) as exc:
            h._flash("err", str(exc))
        if not key and section in {"variantes", "maestro"}:
            return h._redirect("/documentos?seccion=" + section)
        h._redirect("/documentos?k=" + urllib.parse.quote(key, safe=""))

    def regenerar_pdfs(self, h, form):
        if form.get("k"):
            return self._regenerar_rol(h, form)
        try:
            made = documents.regenerate_pdfs()
            h._flash("ok", "PDF regenerado: " + ", ".join(made) + ".")
        except (OSError, ValueError, documents.subprocess.TimeoutExpired) as exc:
            h._flash("err", str(exc))
        h._redirect("/documentos?seccion=maestro")

    def _regenerar_rol(self, h, form):
        key = form["k"]
        back = {"vacante": "/vacante?k=", "borrador": "/borrador?k="}.get(form.get("volver"), "/documentos?k=") + \
            urllib.parse.quote(key, safe="")
        row = core.find_row(key, self.app.targets_path)
        if row is None:
            return h._plain(404, "No encuentro esa vacante.")
        try:
            made, failed = documents.ensure_pdfs(documents.role_root(row))
        except (OSError, ValueError) as exc:
            made, failed = [], [str(exc)]
        if failed:
            h._flash("err", "No se pudo generar el PDF: " + " ".join(dict.fromkeys(failed)))
        elif made:
            h._flash("ok", "PDF listo: " + ", ".join(re.sub(r" · PDF$", "", ui_text.document(m)) for m in made) + ".")
        else:
            h._flash("ok", "Los PDF ya estaban al día.")
        h._redirect(back)
