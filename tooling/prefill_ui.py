"""Prefill views: «Mis datos», browser pairing, and the extension's JSON calls.

Authenticated pages go through app dispatch with the session and CSRF token.
/llenar/* is the one door for the Chrome extension: POST JSON on 127.0.0.1
only, an exact chrome-extension:// Origin and the paired token. Nothing here
submits a form or talks to any employer.
"""
import base64
import datetime
import hashlib
import json
import re
import secrets
import urllib.parse

try:
    import ui_text
except ImportError:
    from tooling import ui_text

try:
    import applications
    import bank_ui as ui
    import datos
    import documents
    import prefill
except ImportError:
    from tooling import applications, bank_ui as ui, datos, documents, prefill

e, hidden = ui.e, ui.hidden
CODE_TTL = 300               # seconds a pairing code stays valid
CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
MAX_JSON = 300_000           # bytes per extension request
SENT = {"Applied", "Submitted"}


def _vacante(key):
    return "/vacante?k=" + urllib.parse.quote(key, safe="")


def freeze_html(row, csrf):
    """After «Sí, hoy»: offer to keep the exact PDF prefill uploaded as the sent copy."""
    if row.get("status") not in SENT:
        return ""
    try:
        uploads = [r["file"] for r in prefill.receipts(row) if r.get("file")]
        sent = {r["sha256"] for r in documents.receipts(row)}
    except (OSError, ValueError, KeyError):
        return ""
    if not uploads or uploads[-1]["sha256"] in sent:
        return ""
    return (f'<form method=post action=/prellenado/congelar class=row>'
            f'<input type=hidden name=csrf value="{e(csrf)}"><input type=hidden name=k value="{e(row["key"])}">'
            f'<button>Guardar como copia enviada el PDF que subió el prellenado</button>'
            f'<span class=hint>{e(ui_text.document(uploads[-1]["source"]))}</span></form>')


class Views:
    def __init__(self, app, rows, sources, find_row, today, score):
        self.app, self.rows, self.sources = app, rows, sources
        self.find_row, self.today, self.score = find_row, today, score
        self.code = None     # (code, expires_at): single use, minted only from a session

    # ---- pairing code ----
    def mint_code(self):
        raw = "".join(secrets.choice(CODE_ALPHABET) for _ in range(8))
        self.code = (raw, datetime.datetime.now().timestamp() + CODE_TTL)
        return raw

    def live_code(self):
        if self.code and datetime.datetime.now().timestamp() < self.code[1]:
            return self.code[0]
        return None

    def take_code(self, text):
        """Single use: any attempt spends the current code, so guessing gets one try."""
        cur, self.code = self.code, None
        text = re.sub(r"[^A-Z0-9]", "", str(text or "").upper())
        return bool(cur and text and secrets.compare_digest(cur[0], text)
                    and datetime.datetime.now().timestamp() < cur[1])

    # ---- the extension's door ----
    def _json(self, h, status, **data):
        h._send(status, json.dumps(data, ensure_ascii=False), "application/json; charset=utf-8")

    def api(self, h, path):
        if h.command != "POST":
            return self._json(h, 405, error="Usa la extensión de Hunter.")
        if h.headers.get("Host", "") not in {f"127.0.0.1:{self.app.port}", f"localhost:{self.app.port}"}:
            return self._json(h, 403, error="El prellenado solo responde en 127.0.0.1.")
        origin = h.headers.get("Origin", "")
        if not prefill.ORIGIN_RX.fullmatch(origin):
            return self._json(h, 403, error="Solo la extensión de Hunter puede usar esta dirección.")
        if (h.headers.get("Content-Type") or "").split(";")[0].strip().lower() != "application/json":
            return self._json(h, 415, error="Petición no válida.")
        try:
            size = int(h.headers.get("Content-Length") or 0)
            if size > MAX_JSON:
                h.close_connection = True
                return self._json(h, 413, error="El formulario es demasiado grande.")
            body = json.loads(h.rfile.read(size) or b"{}")
            if not isinstance(body, dict):
                raise ValueError
        except ValueError:
            return self._json(h, 400, error="Petición no válida.")
        if path == "/llenar/emparejar":
            return self.pair_browser(h, origin, body)
        if not prefill.authorized(origin, h.headers.get("X-Prellenado-Token", "")):
            return self._json(h, 401, error="La extensión no está emparejada con esta app. "
                                            "Empareja de nuevo desde Mis datos.")
        if path not in {"/llenar/vacante", "/llenar/valores"}:
            return self._json(h, 404, error="No existe esa dirección.")
        try:
            with self.app.lock:
                return self._json(h, 200, **self.answer(path, body, h.headers.get("X-Prellenado-Version", "")))
        except LookupError as exc:
            return self._json(h, 404, error=str(exc))
        except (ValueError, OSError) as exc:
            return self._json(h, 422, error=str(exc))

    def pair_browser(self, h, origin, body):
        if not self.take_code(body.get("code")):
            return self._json(h, 403, error="Ese código ya se usó o venció. Pide otro en Mis datos.")
        with self.app.lock:
            token = prefill.pair(origin, self.today())
        return self._json(h, 200, token=token)

    def _row(self, url):
        rows = [self.find_row(r["key"]) or r if r.get("status") in prefill.PREPARING else r for r in self.rows()]
        return prefill.match(url, rows, self.sources())

    def answer(self, path, body, version):
        url = str(body.get("url") or "")
        row = self._row(url)
        system = prefill.route(url)[0]
        result = self.score(row)
        saved = applications.packet(row)
        variant = saved[1]["variant"] if saved else applications.variant(row, result)
        documents.role_root(row)  # the receipt needs the prepared folder
        pdf, pdf_reason = prefill.choose_pdf(row, variant)
        warnings = [] if pdf else [pdf_reason]
        current = prefill.extension_version()
        if current and version != current:
            warnings.append(f"La extensión instalada es la versión {version or '?'} y la del repositorio es {current}: "
                            "pulsa Recargar en chrome://extensions.")
        data = prefill.load_data()
        out = {"company": row.get("company") or "", "title": row.get("title") or "", "system": system,
               "upload": pdf.name if pdf else "", "warnings": warnings}
        if not any(data.get(k) for k in ("first_name", "last_name", "email")):
            warnings.append("Faltan tus datos: llénalos una vez en Mis datos.")
        if path == "/llenar/vacante":
            return out
        fields = prefill.descriptors(body.get("fields"))
        note, note_reason = prefill.approved_note(row, result)
        decisions = prefill.plan(fields, data, row["key"], system, note=note, note_reason=note_reason,
                                 pdf=bool(pdf), pdf_reason=pdf_reason)
        upload = None
        if pdf and any(d["action"] == "file" for d in decisions):
            raw = pdf.read_bytes()
            upload = {"name": prefill.upload_name(data), "sha256": hashlib.sha256(raw).hexdigest(),
                      "source": pdf_reason}
            out["file"] = {**upload, "data": base64.b64encode(raw).decode("ascii")}
        prefill.record(row, url, system, decisions, upload, self.today())
        prefill.remember(fields, decisions, row, self.today())
        out["fields"] = decisions
        return out

    # ---- «Mis datos» ----
    def show(self, h):
        try:
            data = prefill.load_data()
        except ValueError as exc:
            h._flash("err", str(exc))
            data = {**{k: "" for k, _, _ in prefill.FIELDS}, "answers": []}
        csrf = h.sess["csrf"]
        inputs = "".join(
            f'<label for="pf-{k}">{e(label)}</label><input id="pf-{k}" name="{k}" value="{e(data[k])}" maxlength={limit}'
            + (' type=email' if k == "email" else ' type=url' if k in prefill.URL_FIELDS else '') + '>'
            for k, label, limit in prefill.FIELDS)
        out = [f'<h1>Mis datos</h1><p class=sub>Hunter los pone en tu CV al imprimirlo (donde escribiste [phone], [email]…) y la extensión de Chrome '
               'llena con ellos los formularios de Greenhouse, Lever y Ashby de las vacantes que pasaron tu compuerta. <b>Nunca pulsa Enviar</b>: revisas y '
               'envías tú. Se guarda solo en esta Mac.</p>',
               f'<form method=post action=/prellenado/datos class=box>{hidden(h)}<h3>Tus datos</h3>'
               f'<div class=two><div>{inputs}</div><div><p class=hint>Nombre completo = nombre legal + apellidos. '
               'Tu URL de LinkedIn solo se escribe como texto; nada abre LinkedIn.</p>'
               '<p class=hint>La autorización de trabajo y el preaviso se escriben solo en campos de texto que los piden '
               'por su nombre. Las preguntas Sí/No de elegibilidad se llenan únicamente con una respuesta que guardaste '
               'abajo para esa misma pregunta.</p></div></div><div class=row><button class=p>Guardar</button></div></form>']
        out.append(self.cv_html(data))
        out.append(self.browser_html(h))
        out.append(self.questions_html(h))
        out.append('<div class=box><h3>Qué nunca llena</h3><ul>'
                   '<li>Preguntas demográficas voluntarias (género, etnia, discapacidad, veterano, pronombres).</li>'
                   '<li>Sueldo esperado: es una jugada de negociación.</li>'
                   '<li>Consentimientos de marketing, SMS, WhatsApp o términos.</li>'
                   '<li>«¿Usaste IA?» y preguntas Sí/No de elegibilidad que no hayas respondido aquí.</li>'
                   '<li>Captchas y botones para postular con LinkedIn. Solo sube un PDF de tu CV; si falta, avisa y no sube nada.</li>'
                   '</ul><p class=hint>Conecta la extensión de Hunter en Chrome para usar estos datos.</p></div>')
        h.page("/perfil", "Mis datos", "".join(out))

    def cv_html(self, data):
        """«En tus CV»: every marker in data/cv and whether Mis datos has a value for it."""
        rows = datos.scan(documents.CV_ROOT, data)
        out = ['<div class=box><h3>En tus CV</h3><p class=hint>Al imprimir, Hunter cambia cada marcador por tu dato; '
               'tus archivos no cambian. Si el dato está vacío, quita el marcador y su separador.</p>']
        for row in rows:
            marks = ", ".join(f'[{e(k["key"])}] {"✓ se llena" if k["filled"] else "sin dato: se quita"}' for k in row["known"])
            unknown = "".join(f'<br>⚠ [{e(n)}] · línea {line}: Hunter no sabe qué va; lo corriges tú en el archivo.'
                              for n, line in row["unknown"])
            out.append(f'<p><b>{e(row["file"])}</b><br>{marks}{unknown}</p>')
        if not rows:
            out.append('<p class=hint>Tus CV en Markdown no tienen marcadores como [phone].</p>')
        out.append('</div>')
        return "".join(out)

    def browser_html(self, h):
        state, code = prefill.paired(), self.live_code()
        out = ['<div class=box><h3>Tu navegador</h3>']
        if state:
            out.append(f'<p>✓ Extensión emparejada el {e(ui_text.date(state.get("paired_on")))}. '
                       '<span class=hint>Conectada a este navegador.</span></p>')
        else:
            out.append('<p>Sin emparejar. Instala la extensión Hunter en Chrome y '
                       'emparéjala con un código de un solo uso.</p>')
        if code:
            out.append(f'<p style="font:700 1.625rem var(--font-mono);letter-spacing:.08em">{e(code[:4])}-{e(code[4:])}</p>'
                       '<p class=hint>Escríbelo en la extensión (icono «Hunter» en Chrome). Sirve una sola vez '
                       'y vence en cinco minutos. Emparejar de nuevo reemplaza al navegador anterior.</p>')
        out.append(f'<div class=row><form method=post action=/prellenado/emparejar>{hidden(h)}'
                   f'<button>{"Emparejar de nuevo" if state else "Emparejar este navegador"}</button></form>')
        if state:
            out.append(f'<form method=post action=/prellenado/desvincular>{hidden(h)}<button>Desvincular</button></form>')
        out.append(f'</div><p class=hint>Versión de la extensión en el repositorio: {e(prefill.extension_version() or "-")}</p></div>')
        return "".join(out)

    def questions_html(self, h):
        try:
            data = prefill.load_data()
        except ValueError:
            data = {"answers": []}
        out = ['<div class=box><h3>Preguntas que te tocan</h3><p class=hint>Las que la extensión dejó en blanco. '
               'Respóndelas una vez y se llenan solas cuando la misma pregunta vuelva a aparecer.</p>']
        items = prefill.pending()
        for q in items:
            scope = (f'<select name=alcance><option value=key>Solo para {e(q.get("company") or "esa vacante")}</option>'
                     + ('' if q["kind"] == "text" and prefill.MOTIVATION.search(prefill._clean(q["question"])) else
                        f'<option value=all{" selected" if q["kind"] == "choice" else ""}>Para todas las vacantes</option>')
                     + '</select>')
            if q["kind"] == "choice" and q.get("options"):
                answer = '<select name=respuesta>' + ''.join(f'<option>{e(o)}</option>' for o in q["options"]) + '</select>'
            else:
                answer = '<textarea name=respuesta maxlength=2500></textarea>'
            out.append(f'<form method=post action=/prellenado/respuesta class=box>{hidden(h, pid=q["id"])}'
                       f'<p><b>{e(q["question"])}</b><br><span class=hint>{e(q.get("company"))} · vista el {e(q.get("seen_on"))}</span></p>'
                       f'{answer}<div class=row>{scope}<button class=t>Guardar respuesta</button>'
                       f'<button formaction=/prellenado/olvidar>Quitar de la lista</button></div></form>')
        if not items:
            out.append('<p class=hint>Nada pendiente.</p>')
        out.append('<h3>Respuestas guardadas</h3>')
        for a in data["answers"]:
            scope = "todas las vacantes" if a.get("scope") == "all" else "una vacante"
            out.append(f'<form method=post action=/prellenado/respuesta/borrar class=row>{hidden(h, aid=prefill.answer_id(a))}'
                       f'<span><b>{e(a["question"])}</b> → {e(a["answer"])} <span class=hint>({e(scope)})</span></span>'
                       '<button>Borrar</button></form>')
        if not data["answers"]:
            out.append('<p class=hint>Todavía ninguna.</p>')
        out.append('</div>')
        return "".join(out)

    def _done(self, h, kind, text, back="/prellenado"):
        h._flash(kind, text)
        h._redirect(back)

    def save(self, h, form):
        try:
            prefill.save_data(form)
            made, failed = documents.reprint_changed()
            note = f" Actualicé {len(made)} PDF." if made else ""
            if failed:
                note += " No pude actualizar algún PDF: " + " ".join(dict.fromkeys(failed))
            self._done(h, "err" if failed else "ok", "Datos guardados en esta Mac." + note)
        except (ValueError, OSError) as exc:
            self._done(h, "err", str(exc))

    def pair(self, h, form):
        self.mint_code()
        h._redirect("/prellenado")

    def unpair(self, h, form):
        prefill.unpair()
        self.code = None
        self._done(h, "ok", "Extensión desvinculada: ya no puede pedir tus datos. Para volver, empareja de nuevo.")

    def save_answer(self, h, form):
        q = next((x for x in prefill.pending() if x["id"] == form.get("pid")), None)
        try:
            if q is None:
                raise ValueError("Esa pregunta ya no está pendiente.")
            if q["kind"] == "choice" and q.get("options") and form.get("respuesta") not in q["options"]:
                raise ValueError("Elige una de las opciones del formulario.")
            scope = "all" if form.get("alcance") == "all" else q["key"]
            prefill.save_answer(q["question"], form.get("respuesta"), scope, q["kind"])
            prefill.drop_pending(q["id"])
            self._done(h, "ok", "Respuesta guardada: se llenará cuando la misma pregunta vuelva a aparecer.")
        except (ValueError, OSError) as exc:
            self._done(h, "err", str(exc))

    def forget(self, h, form):
        prefill.drop_pending(form.get("pid", ""))
        self._done(h, "ok", "Quitada de la lista.")

    def delete_answer(self, h, form):
        try:
            prefill.delete_answer(form.get("aid", ""))
            self._done(h, "ok", "Respuesta borrada.")
        except (ValueError, OSError) as exc:
            self._done(h, "err", str(exc))

    def freeze(self, h, form):
        row = self.find_row(form.get("k", ""))
        if row is None:
            return h._plain(404, "No encuentro esa vacante.")
        try:
            uploads = [r["file"] for r in prefill.receipts(row) if r.get("file")]
            if row.get("status") not in SENT or not uploads:
                raise ValueError("Primero confirma que la enviaste; solo entonces se guarda la copia enviada.")
            saved = applications.packet(row)
            variant = saved[1]["variant"] if saved else applications.variant(row, self.score(row))
            pdf, _ = prefill.choose_pdf(row, variant)
            data = pdf.read_bytes() if pdf else b""
            if hashlib.sha256(data).hexdigest() != uploads[-1]["sha256"]:
                raise ValueError("El PDF cambió desde el prellenado: guarda tú la copia enviada en Documentos.")
            saved = documents.freeze(row, "cv", data, self.today())
            self._done(h, "ok", f"Copia enviada guardada: {saved['path']}", _vacante(row["key"]))
        except (ValueError, OSError) as exc:
            self._done(h, "err", str(exc), _vacante(row["key"]))
