"""«Permitir que Hunter envíe»: the screen where the person gives one permission for one role, and the four doors of
Hunter's form window that decide a send (`/llenar/ventana/enviar`, `medida`, `resultado`).

The screen shows the role's finished case (the PDF, the note, the answers Hunter places, saved standing ones included) and is the only place a permit
is given: one role per press, never from a notification or a phone. The door `enviar` answers with `enviar_ventana.js`
only when `envio_auto.may_send` allows and the attempt was written first; nothing else in the product returns that text.
`Views` is built and routed in app.make_handler; `formulario_ui` hands it the window's requests after its own checks.
"""
import datetime
import json
import time
import urllib.parse
from pathlib import Path

from tooling import applications, documents, envio_auto, failures, prefill, state_file
from tooling.bank_ui import hidden
from tooling import respuestas_datos, respuestas_fijas
from tooling.respuestas_datos import DEMOGRAPHICS, PREFER_NOT
from tooling.ui_base import _e, fill_here_html

from tooling import rutas

ENVIAR_JS = Path(__file__).resolve().parent / "enviar_ventana.js"
READING_STATES = {"ready", "filling", "help", "missing", "check", "step"}
IN_PROGRESS = 600           # seconds an attempt with no outcome still reads as being sent
THANKS = {"confirmation", "confirmed", "thanks", "thank-you", "success", "submitted"}  # a vacancy page continues with one of these after sending
MAX_SENT = 300              # entries of the form's snapshot a send may carry


class Views:
    def routes(self):
        return [
            rutas.Route("GET", "/envio", self.show),
            rutas.Route("GET", "/envio/pdf", self.pdf),
            rutas.Route("POST", "/envio/permitir", self.permit, mac_only="Solo desde la Mac."),
            rutas.Route("POST", "/envio/quitar", self.remove, mac_only="Solo desde la Mac."),
            rutas.Route("POST", "/envio/tope", self.set_cap, mac_only="Solo desde la Mac."),
        ]

    def __init__(self, app, prefill_views, decisions, clock=time.time):
        """`decisions()` -> rows of app_decisions (key, choice, reason, against)."""
        self.app, self.prefill, self.decisions, self.clock = app, prefill_views, decisions, clock
        self.fills = {}  # never trimmed (a trimmed load would read as a fresh one and lose its mixed-form veto); (role, page load) -> hashes of the case the window's fill of that load was made from

    # ---- what the person is shown and what a permit is bound to ----
    def case(self, row):
        """(hashes, files, answers): the exact case as it would go out now."""
        result = self.prefill.score(row)
        saved = applications.packet(row)
        variant = saved[1]["variant"] if saved else applications.variant(row, result)
        pdf, why = prefill.choose_pdf(row, variant)
        note, _ = prefill.approved_note(row, result)
        data = prefill.load_data()
        return self.case_of(row, pdf, pdf.read_bytes() if pdf else b"", note, data, why)

    @staticmethod
    def case_of(row, pdf, raw, note, data, why=""):
        """The case's hashes and files from the exact inputs given, so a fill and its permit can share one reading."""
        answers = [x for x in data.get("answers") or [] if x.get("scope") in {"all", row["key"]}]
        answers += Views.standing_of(row, data)
        personal = {key: data.get(key) or "" for key, _, _ in prefill.FIELDS}
        return (envio_auto.case_hashes(raw, note, {"answers": answers, "datos": personal}),
                {"pdf": pdf.name if pdf else "", "upload": prefill.upload_name(data) if pdf else "", "size": len(raw) if pdf else 0, "why": why, "note": note or "",
                 "personal": {label: personal[key] for key, label, _ in prefill.FIELDS if personal[key]}}, answers)

    @staticmethod
    def standing_of(row, data):
        """The saved standing answers the window fills on this vacancy's own page: the demographic ones, this role's salary
        and the truth certification. They join the answers the permit is bound to and the screen lists. Every other consent
        is left out because `may_send` stops at it; the certification is the one consent the window ticks that `prefill.never`
        does not recognise, so the person sees it here instead. A damaged block reads as none, as `fill_plan` does."""
        try:
            standing = respuestas_datos.clean(data.get("standing"))
        except ValueError:
            return []
        out = [{"question": label, "answer": "Prefiero no contestar" if value == PREFER_NOT else str(value), "scope": "standing"}
               for kind, label in DEMOGRAPHICS.items() if (value := standing["demographic"].get(kind))]
        if salary := standing["salary"].get(row["key"]):
            out.append({"question": "Sueldo esperado", "answer": str(salary), "scope": "standing"})
        if truth := respuestas_fijas.consent_setting(standing, "certify_truth"):
            out.append({"question": respuestas_datos.CONSENTS["certify_truth"], "answer": "Sí" if truth == "yes" else "No", "scope": "standing"})
        return out

    @staticmethod
    def view_of(hashes):
        """What the person's press is bound to: the digest of the case they were shown."""
        return envio_auto._sha(json.dumps(hashes, sort_keys=True))

    def gate_ok(self, row):
        """The score reaches the apply threshold, or the person recorded their own reason for applying."""
        if self.prefill.score(row)["recommendation"] == "APPLY":
            return True
        mine = [d for d in self.decisions() if d.get("key") == row["key"] and d.get("choice") == "To Apply"]
        return bool(mine) and bool((mine[-1].get("reason") or "").strip())

    NONE = object()

    def filled(self, row, load, read):
        """The window filled this page load from the inputs in `read`: a send of that load must be of that very case."""
        now, seen = self.case_of(row, None, read["pdf"], read["note"], read["data"])[0], self.fills.get((row["key"], str(load)), self.NONE)
        # A later pass of the same load (a Workday step) keeps the answers of the first: two cases in one load is a mixed form.
        self.fills[(row["key"], str(load))] = now if seen in (self.NONE, now) else None

    # ---- the screen ----
    def _system(self, row):
        """The application system of the role's own page, or "" when it is not one Hunter knows (the screen then only explains)."""
        url = prefill.apply_url(row) or ""
        try:
            return prefill.route(url)[0]
        except ValueError:
            return ""

    @staticmethod
    def _earlier(row, skip=None):
        """Hunter's own send is written in the role's folder; a role with no folder yet has none. `skip` is the attempt asking."""
        try:
            return envio_auto.has_receipt(documents.role_root(row), skip)
        except ValueError:
            return False

    def _earlier_other(self, row, entry):
        """Another attempt of this role (not the one now asking), a receipt of Hunter's send in its folder, or an unreadable one."""
        return (any(a["key"] == row["key"] and a["id"] != entry["id"] and a["outcome"] != "cancelada" for a in envio_auto.attempts())
                or self._earlier(row, entry["id"]))

    def state_of(self, row, now=None):
        """One word for the role's permit, read by the screen and by the vacancy's page: activo, cambio (the case moved
        since it was given), enviando (the press is armed or running), enviada/rechazada/desconocida (an attempt happened)
        or ninguno."""
        now = self.clock() if now is None else now
        earlier = envio_auto.attempt_of(row["key"])
        if earlier:
            if earlier["outcome"]:
                return envio_auto.outcome_of(earlier)
            return "enviando" if now - earlier["at"] <= IN_PROGRESS else "desconocida"  # a press that never reported is not «now»
        if envio_auto.uncertain(row["key"]):
            return "desconocida"
        if envio_auto.applied(row["key"]):
            return "confirmada"
        if self._earlier(row):
            return "desconocida"
        permit = envio_auto.live(row["key"], now)
        if not permit:
            return "ninguno"
        return "activo" if permit["case"] == self.case(row)[0] else "cambio"

    def show(self, h):
        row = self.prefill.find_row(h.q.get("k", ""))
        if row is None or row.get("status") not in prefill.PREPARING:
            return h._plain(404, "Esa vacante no está en preparación.")
        try:
            return self._show(h, row)
        except state_file.Unreadable as exc:
            failures.record("envio", exc)
            h.page("/por-enviar", "Permiso para enviar",
                   "<h1>Permiso para enviar</h1><p class=warn>No pude leer tus registros de envío en esta Mac, así que Hunter no envía "
                   "nada. Llenar y enviar a mano sigue igual. Revisa que la carpeta de datos de Hunter se pueda leer.</p>")

    def _show(self, h, row):
        now = self.clock()
        permit = envio_auto.live(row["key"], now)
        hashes, files, answers = self.case(row)
        system = self._system(row)
        mine, total = envio_auto.unlock_progress(system)
        state = self.state_of(row, now)
        earlier = state not in ("ninguno", "activo", "cambio")
        out = [f"<h1>Permiso para enviar · {_e(row.get('company'))} — {_e(row.get('title'))}</h1>",
               "<p class=sub>Hunter llena la página de la empresa y la deja lista. El permiso, cuando Hunter pueda usarlo para enviar, es de esta "
               "vacante, se usa una vez y vence en 24 horas; lo quitas con un clic.</p>"
               + ("" if envio_auto.WITHDRAWAL_PROVEN else "<p class=hint>Por ahora Hunter solo llena y deja lista la página: "
                  "el clic de enviar sigue siendo tuyo hasta que pueda retirar el permiso hasta el último instante.</p>"),
               "<div class=box><h3>Lo que saldría</h3><ul>"
               f"<li>CV: {_e(files['pdf'] or 'no hay PDF: no hay nada que enviar')}"
               + (f' · <a href="/envio/pdf?k={urllib.parse.quote(row["key"], safe="")}&v={hashes["cv"]}" target=_blank>Ver este PDF</a>' if files["pdf"] else "") + "</li>"
               + "".join(f"<li>{_e(label)}: {_e(value)}</li>" for label, value in files["personal"].items())
               + (f"<li>Nota aprobada, que Hunter pega como texto si el formulario la pide (si pide un archivo, Hunter lo adjunta al llenar, pero el clic de enviar es solo tuyo):<blockquote>{_e(files['note'])}</blockquote></li>"
                  if files["note"] else "<li>Nota: ninguna</li>")
               + "".join(f"<li>{_e(a.get('question'))}: {_e(a.get('answer'))}</li>" for a in answers)
               + "</ul><p class=hint>Si cambias el PDF, la nota o una respuesta después, el permiso deja de valer.</p></div>"]
        conditions = ["Sigue en preparación y pasa tu puntaje, o tiene tu razón guardada para postular.",
                      "Es la página propia de esta vacante, en un sistema que ya ganó el envío y que no prohíbe los envíos automáticos.",
                      "Todo lo obligatorio tiene respuesta de tus datos; sin captcha, contraseña ni pregunta sobre IA.",
                      "Si la página pide un consentimiento, el clic es tuyo: enviar nunca decide uno, aunque la ventana marque los que guardaste. La única excepción es la certificación de que lo que escribiste es verdad: si la guardaste, sale en la lista de arriba. No tocaste la página; hay un solo botón final.",
                      "Solo envía un formulario que puede comprobar: cada respuesta es una que Hunter puso y no cambió, y el único archivo es tu CV. Si no, el clic es tuyo.",
                      f"No llegaste al tope diario ({envio_auto.cap()}) y no hubo un intento antes."]
        out.append("<div class=box><h3>Hunter solo envía si todo esto se cumple</h3><ul>"
                   + "".join(f"<li>{_e(c)}</li>" for c in conditions)
                   + "</ul><p class=hint>Si algo falla, no envía nada: deja la página lista para tu clic y te dice por qué en una línea.</p></div>")
        if system in envio_auto.SYSTEMS:
            line = ("ya ganó el envío" if envio_auto.unlocked(system)
                    else f"aún no gana el envío: {mine} de {envio_auto.UNLOCK_SYSTEM} postulaciones tuyas en este sistema "
                         f"y {total} de {envio_auto.UNLOCK_TOTAL} en total, confirmadas y sin corregir un campo")
            out.append(f"<p>El sistema ({_e(system)}) {_e(line)}.</p>")
        else:
            out.append("<p class=warn>No conozco el sistema de esta página: Hunter la llena si puede, pero no la envía. El clic es tuyo.</p>")
        if earlier:
            said = {"enviando": "Hunter está enviándola ahora.", "confirmada": "La página confirmó que llegó.",
                    "rechazada": "La página la rechazó o marcó algo por corregir.",
                    "desconocida": "No pude saber si llegó."}[state]
            out.append(f"<p class=warn>Esta vacante ya tuvo un intento de envío. {_e(said)} Hunter no lo repite: revisa su página tú.</p>")
            pending = envio_auto.attempt_of(row["key"])
            if pending and pending["outcome"] is None and not pending.get("armed"):
                out.append(f"<form method=post action=/envio/quitar>{hidden(h, k=row['key'])}"
                           "<button class=t>Cancelar el envío antes del clic</button></form>")
            elif permit and not pending:
                # Your own click left the send uncertain, but a permit stored before it is still yours to take back.
                out.append(f"<form method=post action=/envio/quitar>{hidden(h, k=row['key'])}"
                           "<button class=t>Quitar el permiso guardado</button></form>")
        elif permit:
            end = time.localtime(permit["expires"])
            day = {0: "hoy", 1: "mañana"}.get((datetime.date(*end[:3]) - datetime.date.today()).days, time.strftime("el %d/%m", end))
            until = f"{day} a las {time.strftime('%H:%M', end)}"
            out.append(("<p class=warn>El permiso ya no vale: cambió algo de lo que viste. Dalo de nuevo.</p>" if state == "cambio"
                        else f"<p class=ok>Permiso activo hasta {until}. " + ("Hunter envía solo cuando la página esté lista y no la toques." if envio_auto.WITHDRAWAL_PROVEN
                                                                else "Se conserva, pero Hunter solo llena y deja lista la página: enviar todavía te toca a ti.") + "</p>")
                       + f"<form method=post action=/envio/quitar class=row>{hidden(h, k=row['key'])}"
                       "<button class=t>Quitar el permiso</button></form>")
        if not earlier:
            ok = bool(files["pdf"]) and system in envio_auto.SYSTEMS
            out.append(f"<form method=post action=/envio/permitir class=row>{hidden(h, k=row['key'], vista=self.view_of(hashes))}"
                       f"<button class=p{'' if ok else ' disabled'}>{'Permitir que Hunter envíe esta vacante' if envio_auto.WITHDRAWAL_PROVEN else 'Guardar el permiso (enviar sigue siendo tu clic por ahora)'}</button></form>")
        out.append(f"<form method=post action=/envio/tope class=row>{hidden(h, k=row['key'])}"
                   f"<label>Tope de envíos por día <input type=number name=tope min=1 max={envio_auto.MAX_CAP} "
                   f"value={envio_auto.cap()}></label><button>Guardar tope</button></form>"
                   "<p class=hint>Es un techo, no una meta: cuando Hunter pueda enviar, solo lo hará con el permiso que tú diste.</p>")
        if h.q.get("abrir") == "1" and state == "activo":
            # The permission opens this one role's page in Hunter's window with no second click (the window alone has this handler).
            # It presses the «Llenar en Hunter» button itself, so the visit is registered and a failure is said by the one copy of that code.
            out.append(fill_here_html(row["key"], h.nonce)
                       + f'<script nonce="{_e(h.nonce)}">document.querySelector("[data-llenar-clave][data-listo]")?.click();</script>')
        h.page("/por-enviar", "Permiso para enviar", "".join(out))

    def pdf(self, h):
        """The exact PDF whose digest the permit is bound to, so the person can read it where they give the permission."""
        row = self.prefill.find_row(h.q.get("k", ""))
        if row is None or row.get("status") not in prefill.PREPARING:
            return h._plain(404, "Esa vacante no está en preparación.")
        saved = applications.packet(row)
        variant = saved[1]["variant"] if saved else applications.variant(row, self.prefill.score(row))
        path, _ = prefill.choose_pdf(row, variant)
        if not path:
            return h._plain(404, "No hay PDF de tu CV para esta vacante.")
        raw = path.read_bytes()
        if envio_auto.case_hashes(raw, "", {})["cv"] != h.q.get("v", ""):
            return h._plain(404, "Ese PDF cambió desde que abriste el permiso: vuelve a abrir la pantalla.")
        h._send(200, raw, "application/pdf", [("Content-Disposition", "inline; filename=" + json.dumps(path.name))])

    def _back(self, h, key, kind, text, extra=""):
        h._flash(kind, text)
        h._redirect("/envio?k=" + urllib.parse.quote(key, safe="") + extra)

    def permit(self, h, form):
        row = self.prefill.find_row(form.get("k", ""))
        if row is None or row.get("status") not in prefill.PREPARING:
            return h._plain(404, "Esa vacante no está en preparación.")
        hashes, files, _ = self.case(row)
        try:
            if form.get("vista") != self.view_of(hashes):
                raise ValueError("Lo que saldría cambió desde que abriste esta pantalla: míralo de nuevo.")
            if not files["pdf"]:
                raise ValueError("No hay PDF de tu CV para esta vacante: no hay nada que enviar.")
            if self._system(row) not in envio_auto.SYSTEMS:
                raise ValueError("No conozco el sistema de esta página: Hunter no la envía, el clic es tuyo.")
            if self._earlier(row):
                raise ValueError("Esta vacante ya tuvo un envío de Hunter: no lo repite.")
            envio_auto.grant(row["key"], hashes, self.clock())
        except (ValueError, OSError) as exc:
            return self._back(h, row["key"], "err", str(exc))
        self._back(h, row["key"], "ok", ("Permiso dado: Hunter abre la página de esta vacante y envía solo si todo se cumple." if envio_auto.WITHDRAWAL_PROVEN
                    else "Permiso guardado: Hunter abre la página y la deja lista; enviar todavía te toca a ti."), "&abrir=1")

    def remove(self, h, form):
        key = form.get("k", "")
        removed = envio_auto.revoke(key)
        row = self.prefill.find_row(key)
        if row is not None:
            self._receipt(row)  # a cancelled attempt is written to the receipt too, so a restored role is not blocked as sent
        self._back(h, key, "ok", "Permiso quitado." if removed else "Esta vacante no tenía permiso.")

    def set_cap(self, h, form):
        try:
            envio_auto.set_cap(int(form.get("tope", "")))
        except (ValueError, OSError) as exc:
            return self._back(h, form.get("k", ""), "err", str(exc))
        self._back(h, form.get("k", ""), "ok", "Tope diario guardado.")

    # ---- the window's doors (formulario_ui has already checked credential, loopback Host and no Origin) ----
    def _role(self, body):
        row = self.prefill.find_row(str(body.get("key") or ""))
        if row is None:
            raise LookupError("Esa vacante ya no está en tu lista.")
        return row

    @staticmethod
    def _left(fields):
        """Reasons the form on screen now leaves to the person, from the same classification the fill uses."""
        return [reason for reason in (prefill.never(f) for f in prefill.descriptors(fields)) if reason]

    @staticmethod
    def _sent(raw):
        """The form's snapshot as it will be written down: bounded labels, kinds and values, never anything else."""
        if not isinstance(raw, list) or not 0 < len(raw) <= MAX_SENT:
            raise ValueError("Lectura no válida.")
        out = []
        for item in raw:
            if not isinstance(item, dict) or not all(isinstance(item.get(k), str) for k in ("label", "name", "value")):
                raise ValueError("Lectura no válida.")
            if item.get("type") == "file" and item["value"].endswith("|?"):
                raise ValueError("Lectura no válida.")  # an attachment whose bytes were never identified is no receipt
            if len(item["label"]) > 300 or len(item["name"]) > 300 or len(item["value"]) > 3000 or len(str(item.get("type") or "")) > 20:
                raise ValueError("Lectura no válida.")  # a receipt that would cut a value is no receipt: Hunter abstains
            out.append({"label": item["label"], "name": item["name"], "type": str(item.get("type") or ""), "value": item["value"]})
        return out

    @staticmethod
    def _file_ok(sent, files, cv):
        """Exactly one file goes out, and it is the CV that was shown: the name the fill gives the upload, the size and
        the SHA-256 of the bytes the window read from that field (`cv` is the digest of the PDF of the case)."""
        attached = [x["value"] for x in sent if x["type"] == "file" and x["value"]]
        return attached == [f"{files['upload']}|{files['size']}|{cv}"]

    def enviar(self, body):
        """The window asks whether Hunter may press this role's send button now. No permit: silence (PermissionError);
        a failed condition: its one line; all of them: the attempt and its exact receipt are written, then the script comes back."""
        row = self._role(body)
        key, load, url, now = row["key"], str(body.get("load") or ""), str(body.get("url") or ""), self.clock()
        reading = body.get("reading")
        if envio_auto.uncertain(key):  # answered before the permit and without reading the page: a new load must not meet silence
            return {"ok": False, "uncertain": True, "reason": "Ya pulsaste Enviar y no sé si llegó. No lo repitas: revisa la página de la empresa.", "code": "incierto"}
        if not envio_auto.live(key, now) or not load or not self.app.passes.again(key, load):
            raise PermissionError("Sin permiso para esta página.")
        if not envio_auto.WITHDRAWAL_PROVEN:  # the click is the person's: the page's content is never asked for
            return {"ok": False, "reason": envio_auto.VERDICTS["retirada"], "code": "retirada"}
        if reading is None:
            return {"need": "reading"}  # a permit is live: only now does the page get read
        counts = [reading.get(n) for n in ("drift", "prefilled")] if isinstance(reading, dict) else []
        if (not isinstance(reading, dict) or reading.get("state") not in READING_STATES or not isinstance(reading.get("touched"), bool)
                or not isinstance(reading.get("forbids"), bool) or any(not isinstance(n, int) or isinstance(n, bool) for n in counts)):
            raise ValueError("Lectura no válida.")
        left, sent = self._left(reading.get("fields")), self._sent(reading.get("sent"))
        try:
            system = prefill.route(url)[0]
        except ValueError:
            system = prefill.ANY_SYSTEM
        hashes, files, _ = self.case(row)
        if self.fills.get((key, load)) is None or self.fills[(key, load)] != hashes:
            return {"ok": False, "reason": envio_auto.VERDICTS["llenado_previo"], "code": "llenado_previo"}
        code, line = envio_auto.may_send(
            key=key, row=row, system=system, own_page=bool(system in envio_auto.SYSTEMS and prefill.vacancy(row, url)),
            gate_ok=self.gate_ok(row), case=hashes, left=left, now=now,
            earlier=self._earlier(row),
            reading={"state": reading["state"], "reason": str(reading.get("reason") or "")[:20], "touched": reading["touched"],
                     "forbids": reading["forbids"], "drift": reading["drift"], "prefilled": reading["prefilled"]})
        if code == "ok" and not self._file_ok(sent, files, hashes["cv"]):
            code, line = "archivo", envio_auto.VERDICTS["archivo"]
        if code == "ok" and not envio_auto.WITHDRAWAL_PROVEN:
            code, line = "retirada", envio_auto.VERDICTS["retirada"]
        if code != "ok":
            return {"ok": False, "reason": line, "code": code}
        try:
            attempt = envio_auto.begin_attempt(key, load=load, system=system, url=url, now=now, sent=sent)
        except (ValueError, OSError) as exc:
            return {"ok": False, "reason": str(exc)}
        try:
            envio_auto.write_receipt(documents.role_root(row), attempt)
        except (OSError, ValueError, KeyError) as exc:
            failures.record("envio", exc)
            envio_auto.finish(attempt["id"], "cancelada", now)  # no receipt, no press: nothing was sent
            return {"ok": False, "reason": "No pude guardar el recibo del envío."}
        return {"ok": True, "script": ENVIAR_JS.read_text(encoding="utf-8") + f"\nvoid HunterEnviar.press({json.dumps(attempt['id'])});"}

    def clic(self, body):
        """The press asks for the last word, right before it clicks: the attempt is armed only if nobody cancelled it,
        it is this load and the form still shows exactly what the receipt says."""
        row = self._role(body)
        entry = envio_auto.attempt_of(row["key"])
        if entry is None or str(body.get("attempt")) != entry["id"]:
            raise PermissionError("Nada que enviar.")
        reason = ""
        if entry["armed"]:
            reason = "Este envío ya se intentó: Hunter no lo repite."  # a second ask never cancels a press already authorized
        elif row.get("status") not in prefill.PREPARING:
            reason = envio_auto.VERDICTS["estado"]
        elif self.case(row)[0] != entry["case"]:
            reason = envio_auto.VERDICTS["caso_cambio"]
        elif body.get("forbids") is not False:
            reason = envio_auto.VERDICTS["prohibido"]
        elif not isinstance(body.get("fields"), list) or any(x in envio_auto.BLOCKING_LEFT for x in self._left(body["fields"])):
            reason = envio_auto.VERDICTS["restriccion"]  # a question the person always answers appeared since the reading
        elif self.clock() >= entry.get("expires", 0):
            reason = envio_auto.VERDICTS["sin_permiso"]
        elif not self.gate_ok(row):
            reason = envio_auto.VERDICTS["puntaje"]
        elif not envio_auto.unlocked(entry["system"]):
            reason = envio_auto.VERDICTS["sin_ganar"].format(mine=envio_auto.unlock_progress(entry["system"])[0], need=envio_auto.UNLOCK_SYSTEM)
        elif envio_auto.applied(row["key"]) or self._earlier_other(row, entry):
            reason = envio_auto.VERDICTS["intento_previo"]
        elif envio_auto.sent_today(self.clock(), entry["id"]) >= envio_auto.cap():
            reason = envio_auto.VERDICTS["tope"].format(cap=envio_auto.cap())  # counted on the day of the click, this one not yet in
        if not reason and not entry["armed"]:
            reason = envio_auto.arm(entry["id"], str(body.get("load") or ""), self._sent(body.get("sent")), self.clock())
        if reason and not entry["armed"]:
            envio_auto.finish(entry["id"], "cancelada", self.clock())
            self._receipt(row)
        return {"ok": not reason, "reason": reason}

    def _receipt(self, row):
        entry = next((a for a in reversed(envio_auto.attempts()) if a["key"] == row["key"]), None)
        if entry:
            try:
                envio_auto.write_receipt(documents.role_root(row), entry)
            except (OSError, ValueError, KeyError) as exc:
                failures.record("envio", exc)

    def medida(self, body):
        """The person pressed the send button themselves: note it with how many of Hunter's fills they corrected. The click
        stays on record as an uncertain send from this moment: no page that follows credits it (`resultado`)."""
        row = self._role(body)
        changed = body.get("changed")
        if not isinstance(changed, int) or isinstance(changed, bool) or not 0 <= changed <= 500:
            raise ValueError("Medida no válida.")
        if body.get("complete") is False:
            changed = None  # an answer nobody here wrote: not a count of corrections, and never a clean sample
        url = str(body.get("url") or "")
        try:
            system = prefill.route(url)[0]
        except ValueError:
            return {"ok": True, "recorded": False}
        if system not in envio_auto.SYSTEMS or not prefill.vacancy(row, url) or row.get("status") not in prefill.PREPARING:
            return {"ok": True, "recorded": False}
        click = str(body.get("click") or "")[:64]
        envio_auto.record_application(row["key"], system, "persona", changed, self.clock(), body.get("load") or "", unsure=True, click=click)
        return {"ok": True, "recorded": True}

    def resultado(self, body):
        """How an armed attempt of Hunter ended (cancelled before the click, or unknown: no page, same or later load, is ever
        read as proof that it arrived) and, for the person's own click, a thank-you of this very vacancy that only keeps the
        click on record as an uncertain send. Nothing is credited, never on another site or vacancy."""
        row = self._role(body)
        now = self.clock()
        entry = envio_auto.attempt_of(row["key"])
        by = None
        load, confirmed = str(body.get("load") or ""), body.get("confirmed")
        if body.get("attempt") is not None:
            closed = next((a for a in envio_auto.attempts() if a["id"] == body.get("attempt") and a["key"] == row["key"]), None)
            if closed and closed["outcome"] == "cancelada" and load == closed["load"] and body.get("outcome") in ("cancelada", "sin_clic"):
                return {"ok": True, "outcome": "cancelada"}  # the refusal is already on record: say it again, write nothing
            if entry is None or entry["outcome"] is not None or body.get("attempt") != entry["id"] or load != entry["load"] or body.get("outcome") not in (*envio_auto.OUTCOMES, "sin_clic"):
                raise ValueError("Resultado no válido.")
            outcome = body["outcome"]
            if outcome == "sin_clic":
                outcome = "cancelada"  # Hunter's own check proved the button was never pressed: the armed press is over
            elif outcome == "cancelada" and entry["armed"]:
                return {"ok": True, "outcome": "enviando"}  # a refusal of a repeated ask never undoes the press already authorized
            elif outcome in ("confirmada", "rechazada") and not entry["armed"]:
                raise ValueError("Resultado no válido.")  # a page cannot report a result of a press that was never authorized
        elif isinstance(confirmed, bool) and confirmed and entry and entry["outcome"] is None and entry["armed"] \
                and load != entry["load"] and now - entry["at"] <= 3600 and self._attributable(row, body):
            outcome = "desconocida"  # a thank-you of a later load may be an old one: a page can only be a sample, never a proof of its own press
            by = "hunter"  # tells the window whose press the page follows, so its sentence never blames the person's click
        elif isinstance(confirmed, bool) and confirmed and self._attributable(row, body) and envio_auto.mark_unknown(row["key"], load, now):
            # A thank-you of a later load may be an old one and nothing ties it to the click: the sample is neither credited
            # nor counted as delivered, but the click stays on record so nothing sends this vacancy again.
            return {"ok": True, "outcome": "desconocida"}
        else:
            raise PermissionError("Nada que resolver.")
        done = envio_auto.finish(entry["id"], outcome, now)
        if done:
            self._receipt(row)
        return {"ok": True, "outcome": outcome, **({"by": by} if by else {})}

    @staticmethod
    def _attributable(row, body):
        """A thank-you counts only when it is shown on this very role's own page: the same site is not the same vacancy."""
        parts = urllib.parse.urlsplit(str(body.get("url") or ""))
        path = parts.path.rstrip("/")
        if path.rsplit("/", 1)[-1].lower() in THANKS:  # the vacancy's own page with a thank-you segment after it
            parts = parts._replace(path=path.rsplit("/", 1)[0])
        try:
            return bool(prefill.vacancy(row, urllib.parse.urlunsplit(parts)))
        except ValueError:
            return False
