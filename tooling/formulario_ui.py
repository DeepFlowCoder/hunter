"""The door of Hunter's own form window (tooling/ventana/Formulario.swift): /llenar/ventana/*.

Only the window's native code calls it, with the credential the launcher handed it over the pipe next to the
entry link (`App.mint_window_credential`); a page in that window never sees the credential, and a Chrome extension
or the phone has none. «Llenar en Hunter» (`abrir`) grants a pass, and `llenar` spends it once per page load: the
same stage rules and `prefill.plan` as the extension's /llenar/valores, with `prefill.restrict` on a page outside
the known systems. Such a page takes the pass only on the site of the role's own posting (`prefill.sites`); any other
host answers 409 naming it, and the window fills there only after the person says yes to that host in a native dialog
the page cannot press (`confirm`). The person's standing answers (`respuestas_fijas`) apply only here, never to the extension. Nothing here submits a form or reads one.
"""
import json
import re
import secrets
import threading
import time
import urllib.parse
from pathlib import Path

from tooling import agente_formulario as agent, prefill, uploads

from tooling import rutas

MAX_JSON = 300_000           # bytes per window request, as the extension's
HEADER = "X-Ventana-Clave"
AGENT_TTL = 1800             # seconds a fill's record waits for its one agent turn, as long as the pass
MAX_VISITS = 50
INTENT_TTL = 30             # seconds a press waits for its window to open
BRIDGE = Path(__file__).resolve().parent / "puente_ventana.js"


class Views:
    def routes(self):
        return [
            rutas.Route("ANY", "/llenar/ventana/", lambda h: self.api(h, h.route_path), before_session=True, prefix=True),
            rutas.Route("POST", "/formulario/visita", self.visita,
                        mac_only="Llenar en Hunter es solo de la Mac."),
        ]

    def __init__(self, app, prefill_views):
        self.app, self.prefill = app, prefill_views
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
                   "/llenar/ventana/agente": self.agente}.get(path)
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
            return self._json(h, 403, error=str(exc))
        except (ValueError, OSError) as exc:
            return self._json(h, 422, error=str(exc))

    def _preparing(self, key):
        row = self.prefill.find_row(str(key or ""))
        if row is None or row.get("status") not in prefill.PREPARING:
            raise LookupError("Esa vacante ya no está por enviar: llenar con Hunter solo es para las que preparas.")
        return row

    def abrir(self, body):
        """«Llenar en Hunter»: the page to open for a role being prepared, and a pass for it."""
        row = self._preparing(body.get("key"))
        url = prefill.apply_url(row)
        if not url:
            raise ValueError("No sé qué página abre el formulario de esta vacante: ábrelo tú desde su enlace.")
        scripts = [(prefill.EXTENSION_DIR / "form.js").read_text(encoding="utf-8"), BRIDGE.read_text(encoding="utf-8")]
        self.app.passes.grant(row["key"])
        # The window names the press it opened for; without a valid one nobody reads the form's receipts.
        with self.lock:
            intent = self.intents.pop(str(body.get("visita") or ""), None)
            owner = intent[1] if intent and intent[0] == row["key"] and intent[2] > time.monotonic() else ""
            self.visits = dict(list(self.visits.items())[-MAX_VISITS:]) | {row["key"]: owner}
        return {"key": row["key"], "company": row.get("company") or "", "title": row.get("title") or "", "url": url,
                "scripts": scripts}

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
        if unlisted and passes.expires(row["key"]) is not None:  # without a pass, no question: the page stays quiet
            host = urllib.parse.urlsplit(url).hostname or ""
            if prefill.site(host) not in prefill.sites(row) and body.get("confirm") != host:
                raise prefill.OffSite(host)
        passed = (passes.take(row["key"], load, unlisted) or (system == "workday" and passes.again(row["key"], load))
                  or (not unlisted and passes.second(row["key"], load)))
        if not passed:
            raise PermissionError("No hay un pase de Hunter para llenar esta página: pulsa «Llenar en Hunter» en la vacante.")
        return self.prefill.fill_plan("/llenar/valores", row, system, url, {"fields": body.get("fields")}, None,
                                      standing=self._is_the_roles_form(url, row, system, body.get("main") is True))

    def _is_the_roles_form(self, url, row, system, main):
        """Whether this load is positively the chosen role's own form, in the window's top frame: only then do the person's
        standing answers (a salary is saved for one role) reach the page. A known system's form that matches no saved
        role still fills as the extension would, without them."""
        if system == prefill.ANY_SYSTEM or not main:
            return False
        try:
            return self.prefill._row(url)["key"] == row["key"]
        except LookupError:
            return False
