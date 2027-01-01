"""The door of Hunter's own form window (tooling/ventana/Formulario.swift): /llenar/ventana/*.

Only the window's native code calls it, with the credential the launcher handed it over the pipe next to the
entry link (`App.mint_window_credential`); a page in that window never sees the credential, and a Chrome extension
or the phone has none. «Llenar en Hunter» (`abrir`) grants a pass, and `llenar` spends it once per page load: the
same stage rules and `prefill.plan` as the extension's /llenar/valores, with `prefill.restrict` on a page outside
the known systems. Such a page takes the pass only on the site of the role's own posting (`prefill.sites`); any other
host answers 409 naming it, and the window fills there only after the person says yes to that host in a native dialog
the page cannot press (`confirm`). The person's standing answers (`respuestas_fijas`) apply only here, never to the extension. Nothing here submits a form or reads one;
the three doors about sending (`enviar`, `medida`, `resultado`) belong to `envio_ui`, which this module only hands the window's checked request.
The two about company sign-ins (`entrar`, `portal`) belong to `portales_ui`: the password never comes here, only a host and an outcome word.

`adelanto` serves «Adelantar sin ti hasta Revisión» (`tooling/adelanto.py`): the window asks which role of the person's run it opens
next, behind their windows, and tells how far each got in one word. `abrir` with `adelanto` opens only the role being worked on, at
its Workday first step, with the same scripts plus adelanto_ventana.js, which reads that word and presses nothing.

`agente` is the form agent's turn (`agente_formulario`): once per load, only after that load's own fill and only while its
pass lasts, for the main frame. The model runs outside the app lock; what comes back are decisions the page applies onto
controls still empty, with its own guards.
"""
import json
import re
import secrets
import threading
import time
import urllib.parse
from typing import Any
from pathlib import Path

from tooling import adelanto, agente_formulario as agent, paso_workday, prefill, uploads

from tooling import rutas

MAX_JSON = 300_000           # bytes per window request, as the extension's
HEADER = "X-Ventana-Clave"
AGENT_TTL = 1800             # seconds a fill's record waits for its one agent turn, as long as the pass
MAX_VISITS = 50
INTENT_TTL = 30             # seconds a press waits for its window to open
BRIDGE = Path(__file__).resolve().parent / "puente_ventana.js"
ADVANCE = Path(__file__).resolve().parent / "avanzar_ventana.js"
AHEAD = Path(__file__).resolve().parent / "adelanto_ventana.js"


class Views:
    def routes(self):
        return [
            rutas.Route("ANY", "/llenar/ventana/", lambda h: self.api(h, h.route_path), before_session=True, prefix=True),
            rutas.Route("POST", "/formulario/visita", self.visita,
                        mac_only="Llenar en Hunter es solo de la Mac."),
        ]

    def __init__(self, app, prefill_views):
        self.app, self.prefill = app, prefill_views
        self.sending: Any = None  # envio_ui.Views, set by app.make_handler: the doors that decide a send
        self.portals: Any = None  # portales_ui.Views, set by app.make_handler: the sign-in doors (`entrar`, `portal`)
        # (role, load) -> {"kept", "until", "used"}: the one agent turn of a load. The entry stays after its turn, so a later
        # fill of the same load (Workday's next step) cannot open a second billable turn.
        self.waiting, self.lock = {}, threading.Lock()
        self.visits = {}  # role -> the visit of Hunter whose press the window really opened its form for
        self.intents = {}  # one-use token -> (role, visit, expiry): a press waiting to be matched with an opened window

    def visita(self, h, form):
        """A press of «Llenar en Hunter» asks for a token naming its visit; the window sends it back when it opens, so the
        visit is bound to the window that really opened. A press that only brings an open window forward never uses
        its token, and a failed registration returns no token, so the press opens nothing."""
        now = time.monotonic()
        with self.lock:
            self.intents = {t: v for t, v in self.intents.items() if v[2] > now}
            row = self.prefill.find_row(str(form.get("clave") or ""))
            if row is None or len(self.intents) >= MAX_VISITS:
                return h._send(404, "{}", "application/json")
            token = secrets.token_urlsafe(16)
            self.intents[token] = (row["key"], h.sid, now + INTENT_TTL)
        return h._send(200, json.dumps({"visita": token}), "application/json")

    def _json(self, h, status, **data):
        h._send(status, json.dumps(data, ensure_ascii=False), "application/json; charset=utf-8")

    def api(self, h, path):
        if h.command != "POST":
            return self._json(h, 405, error="Usa la ventana de Hunter.")
        if h.headers.get("Host", "") not in {f"127.0.0.1:{self.app.port}", f"localhost:{self.app.port}"}:
            return self._json(h, 403, error="El formulario solo responde en 127.0.0.1.")
        # A browser page always sends an Origin; the window's own requests are native and send none.
        if h.headers.get("Origin") is not None or not self.app.window_credential_ok(h.headers.get(HEADER, "")):
            return self._json(h, 401, error="Solo la ventana de Hunter puede usar esta dirección.")
        if (h.headers.get("Content-Type") or "").split(";")[0].strip().lower() != "application/json":
            return self._json(h, 415, error="Petición no válida.")
        try:
            size = uploads.read_length(h, MAX_JSON, name="El formulario", allow_empty=True)
            body = json.loads(h.rfile.read(size) or b"{}")
            if not isinstance(body, dict):
                raise ValueError
        except uploads.TooBig:
            return self._json(h, 413, error="El formulario es demasiado grande.")
        except ValueError:
            return self._json(h, 400, error="Petición no válida.")
        handler = {"/llenar/ventana/abrir": self.abrir, "/llenar/ventana/llenar": self.llenar,
                   "/llenar/ventana/agente": self.agente, "/llenar/ventana/adelanto": self.adelanto}
        if self.sending:
            handler.update({"/llenar/ventana/enviar": self.sending.enviar, "/llenar/ventana/medida": self.sending.medida,
                            "/llenar/ventana/clic": self.sending.clic,
                            "/llenar/ventana/resultado": self.sending.resultado})
        if self.portals:
            handler.update({"/llenar/ventana/entrar": self.portals.entrar, "/llenar/ventana/portal": self.portals.portal})
        handler = handler.get(path)
        if handler is None:
            return self._json(h, 404, error="No existe esa dirección.")
        try:
            if handler == self.agente:  # the model's turn takes the app lock only where it reads or writes
                return self._json(h, 200, **handler(body))
            with self.app.lock:
                return self._json(h, 200, **handler(body))
        except prefill.OffSite as exc:
            return self._json(h, 409, error=str(exc), confirm=exc.host)
        except LookupError as exc:
            return self._json(h, 404, error=str(exc))
        except PermissionError as exc:  # no pass: the window stays quiet, it is no failure of the page
            return self._json(h, 403, error=str(exc), **({"retirada": True} if getattr(exc, "withdrawn", False) else {}))
        except (ValueError, OSError) as exc:
            return self._json(h, 422, error=str(exc))

    def _preparing(self, key):
        row = self.prefill.find_row(str(key or ""))
        if row is None or row.get("status") not in prefill.PREPARING:
            raise LookupError("Esa vacante ya no está por enviar: llenar con Hunter solo es para las que preparas.")
        return row

    def abrir(self, body):
        """«Llenar en Hunter»: the page to open for a role being prepared, and a pass for it. With `adelanto`, the role the
        run is working ahead on, at its Workday first step."""
        row = self._preparing(body.get("key"))
        ahead = body.get("adelanto") is True
        if ahead and self.app.adelanto.working() != row["key"]:
            raise PermissionError("Hunter no está adelantando esta vacante.")
        url = paso_workday.first_step(row) if ahead else prefill.apply_url(row)
        if not url:
            raise ValueError("No sé qué página abre el formulario de esta vacante: ábrelo tú desde su enlace.")
        # form_window.js and form_workday.js go first: form.js reads them while it loads (the extension never has form_window.js).
        scripts = [(prefill.EXTENSION_DIR / name).read_text(encoding="utf-8") for name in ("form_window.js", "form_workday.js", "form.js")]
        # The advance script goes before the bridge: the bridge starts its first fill while it loads and reads the step from it.
        scripts += [ADVANCE.read_text(encoding="utf-8"), BRIDGE.read_text(encoding="utf-8")]
        if ahead:
            scripts.append(AHEAD.read_text(encoding="utf-8"))
        self.app.passes.grant(row["key"])
        # The window names the press it opened for; without a valid one nobody reads the form's receipts. A window working ahead
        # opened for the press of «Adelantar».
        with self.lock:
            intent = self.intents.pop(str(body.get("visita") or ""), None)
            owner = intent[1] if intent and intent[0] == row["key"] and intent[2] > time.monotonic() else ""
            if ahead:
                owner = self.app.adelanto.owner
            self.visits = dict(list(self.visits.items())[-MAX_VISITS:]) | {row["key"]: owner}
        return {"key": row["key"], "company": row.get("company") or "", "title": row.get("title") or "", "url": url,
                "scripts": scripts}

    def adelanto(self, body):
        """«Adelantar sin ti hasta Revisión»: `siguiente` names the role the window opens next ("" once the run is over), and
        `estado` records how far a window got. Which roles, and in what order, is the person's press on the walk."""
        run = self.app.adelanto
        if body.get("paso") == "siguiente":
            def takes(key):
                row = self.prefill.find_row(key)
                return row is not None and row.get("status") in prefill.PREPARING and paso_workday.first_step(row) is not None
            return {"key": run.next(takes)}
        n = body.get("n", 0)
        if body.get("paso") != "estado" or body.get("estado") not in adelanto.WORDS or type(n) is not int or not 0 <= n <= 999:
            raise ValueError("Petición no válida.")
        if not run.report(str(body.get("key") or ""), body["estado"], n):
            raise LookupError("Hunter no está adelantando esa vacante.")
        return {"ok": True}

    def _system(self, url, row, main):
        """The system of the page this load shows, or ANY_SYSTEM for a page nobody listed (https, never LinkedIn).
        Only the window's top frame may stand for such a page: a frame of someone else (a chat widget, an alert form)
        never takes the pass."""
        try:
            system = prefill.route(url)[0]
        except ValueError:
            prefill.any_page(url)
            if not main:
                raise PermissionError("Una página que no conozco solo se llena desde su marco principal.") from None
            return prefill.ANY_SYSTEM
        try:
            found = self.prefill._row(url)
        except LookupError:
            return system  # a known system's form that matches no role: the pass names the role, as the person's pick does
        if found["key"] != row["key"]:
            raise ValueError("Esta página es de otra vacante de tu lista: no la lleno con esta.")
        return system

    def llenar(self, body):
        """What to put in the page this load shows. The address is the one WebKit reports for the window, never
        one the page gave; a page that is not the role's own form is refused before the pass is spent."""
        row = self._preparing(body.get("key"))
        url, load = str(body.get("url") or ""), str(body.get("load") or "")
        system = self._system(url, row, body.get("main") is True)
        if not load:
            raise ValueError("Petición no válida.")
        unlisted = system == prefill.ANY_SYSTEM
        passes = self.app.passes
        if body.get("only") is True:  # a Workday summary with no field: whose page it is, asked without spending the pass, filling or leaving a receipt
            if system != "workday" or body.get("main") is not True or passes.expires(row["key"]) is None:
                raise PermissionError("No hay un pase de Hunter para leer esta página: pulsa «Llenar en Hunter» en la vacante.")
            found, step = prefill.vacancy(row, url), paso_workday.page(row, url)
            return {"company": row.get("company") or "", "title": row.get("title") or "", "fields": [], "warnings": [],
                    **({"vacancy": {**(found or {}), **({"page": step} if step else {})}} if found or step else {})}
        if unlisted and passes.expires(row["key"]) is not None:  # without a pass, no question: the page stays quiet
            host = urllib.parse.urlsplit(url).hostname or ""
            if prefill.site(host) not in prefill.sites(row) and body.get("confirm") != host:
                raise prefill.OffSite(host)
        passed = (passes.take(row["key"], load, unlisted) or (system == "workday" and passes.again(row["key"], load))
                  or (not unlisted and passes.second(row["key"], load)))
        if not passed:
            raise PermissionError("No hay un pase de Hunter para llenar esta página: pulsa «Llenar en Hunter» en la vacante.")
        kept = {} if body.get("main") is True and agent.ready() else None  # nothing is kept for an agent that cannot act
        read: dict = {}
        result = self.prefill.fill_plan("/llenar/valores", row, system, url, {"fields": body.get("fields")}, None, keep=kept, read=read,
                                       standing=system != prefill.ANY_SYSTEM and body.get("main") is True)
        if self.sending:
            self.sending.filled(row, load, read)  # a later send of this load is only of the case this fill was made from
        before = self.waiting.get((row["key"], load))
        if body.get("main") is True and kept and (before is None or not before["used"]):
            if agent.has_work(kept["fields"], kept["decisions"], kept["data"], row["key"], unlisted, capped=False) and agent.ready():
                with self.lock:
                    self.waiting = {k: v for k, v in self.waiting.items() if v["until"] > time.time()}
                    current = self.waiting.get((row["key"], load))
                    # A turn being accepted or run keeps its entry: replacing it would leave its stop and its spend on different dicts.
                    if current is None or not (current["used"] or current.get("running")):
                        self.waiting[(row["key"], load)] = {"kept": kept, "until": time.time() + AGENT_TTL, "used": False}
                        result["agente"] = True
        return result

    def agente(self, body):
        """The form agent's one turn for a load, after its fill: -> the decisions to apply and the fixed help sentences. A
        refusal to run (not activated, no budget, no key) answers with `agente_error`. `scope` is the ids of the controls the page found inside the application form; nothing outside it is described to the model."""
        key, load = str(body.get("key") or ""), str(body.get("load") or "")
        scope = body.get("scope")
        if body.get("stop") is True:  # the person touched the page: the running turn sends no further request
            with self.app.lock:
                row = self._preparing(key)
                with self.lock:
                    held = self.waiting.get((row["key"], load))
                    if held is not None:
                        held["stopped"] = True
            return {"stopped": True}
        with self.app.lock:
            row = self._preparing(key)
            with self.lock:
                held = self.waiting.get((row["key"], load))
                usable = (body.get("main") is True and held is not None and not held["used"] and held["until"] > time.time()
                          and not held.get("running") and self.app.passes.again(row["key"], load))
            if held is None or not usable:
                raise PermissionError("El agente solo trabaja una vez, después de llenar esta página.")
            kept = held["kept"]
            if str(body.get("url") or "").split("#")[0] != kept["url"].split("#")[0]:
                raise PermissionError("La página cambió: el agente no trabaja sobre otra.")
            ids = {i for i in scope if isinstance(i, str) and re.fullmatch(r"f\d{1,4}", i)} if isinstance(scope, list) else set()
            fields = [f for f in kept["fields"] if f["id"] in ids]
            if not fields:
                return {"agente_error": "No pude identificar con seguridad el formulario de la solicitud: el agente no actúa."}
            decisions = [d for d in kept["decisions"] if d["id"] in ids]
            if not agent.has_work(fields, decisions, kept["data"], row["key"], kept["system"] == prefill.ANY_SYSTEM):
                return {"agente_error": "Las reglas ya cubrieron lo que el agente podía llenar aquí: no actúa."}
            owner = self.visits.get(row["key"], "")
            if not owner:
                # The receipt of what the model gets is read by the visit that opened the form: with none, no request goes out.
                return {"agente_error": "No sé qué visita de Hunter abrió este formulario, así que el agente no consulta: las reglas ya llenaron lo suyo. Sigue con ellas, o cierra este formulario y ábrelo de nuevo con «Llenar en Hunter»."}
            ctx = agent.Context(row, fields, decisions, kept["data"], self.prefill.today(),
                                restricted=kept["system"] == prefill.ANY_SYSTEM, load=load,
                                owner=owner)
            with self.lock:
                held["running"] = True  # taken under the app lock that `llenar` also holds: no second fill replaces this entry from here on

        def spend():
            with self.lock:
                held["used"] = True  # a step with no compatible control and source leaves the turn for the next step

        def alive():
            with self.app.lock:
                return self.app.passes.again(row["key"], load) and not held.get("stopped")
        try:
            run = agent.run(ctx, lock=self.app.lock, alive=alive, accepted=spend)
        except agent.Unavailable as exc:
            return {"agente_error": str(exc)}
        finally:
            with self.lock:
                held["running"] = False
        out = {"fields": run["actions"], "helps": [agent.HELP[m] for m in run["helps"]], "model": run["short"]}
        with self.app.lock:
            # What the person allowed can change while the model works: nothing is handed back unless it still holds.
            changed = (not self.app.passes.again(row["key"], load) or held.get("stopped") or not agent.ready() or agent.check()["model"] != run["model"] or prefill.load_data() != kept["data"]
                       or self._preparing(key).get("status") != row.get("status"))
            if changed:
                return {"agente_error": "Algo cambió mientras el agente trabajaba (el pase, tus datos o tu intervención): no apliqué nada."}
        return out
