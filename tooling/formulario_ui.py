"""The door of Hunter's own form window (tooling/ventana/Formulario.swift): /llenar/ventana/*.

Only the window's native code calls it, with the credential the launcher handed it over the pipe next to the
entry link (`App.mint_window_credential`); a page in that window never sees the credential, and a Chrome extension
or the phone has none. «Llenar en Hunter» (`abrir`) grants a pass, and `llenar` spends it once per page load: the
same stage rules and `prefill.plan` as the extension's /llenar/valores, with `prefill.restrict` on a page outside
the known systems. Such a page takes the pass only on the site of the role's own posting (`prefill.sites`); any other
host answers 409 naming it, and the window fills there only after the person says yes to that host in a native dialog
the page cannot press (`confirm`). Nothing here submits a form or reads one.

`agente` is the form agent's turn (`agente_formulario`): once per load, only after that load's own fill and only while its
pass lasts, for the main frame. The model runs outside the app lock; what comes back are decisions the page applies onto
controls still empty, with its own guards.
"""
import base64
import hashlib
import json
import re
import threading
import time
import urllib.parse
from pathlib import Path

from tooling import agente_formulario as agent, prefill, uploads

from tooling import rutas

MAX_JSON = 300_000           # bytes per window request, as the extension's
HEADER = "X-Ventana-Clave"
AGENT_TTL = 1800             # seconds a fill's record waits for its one agent turn, as long as the pass
BRIDGE = Path(__file__).resolve().parent / "puente_ventana.js"


class Views:
    def routes(self):
        return [
            rutas.Route("ANY", "/llenar/ventana/", lambda h: self.api(h, h.route_path), before_session=True, prefix=True),
        ]

    def __init__(self, app, prefill_views):
        self.app, self.prefill = app, prefill_views
        # (role, load) -> {"kept", "until", "used"}: the one agent turn of a load. The entry stays after its turn, so a later
        # fill of the same load (Workday's next step) cannot open a second billable turn.
        self.waiting, self.lock = {}, threading.Lock()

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
        kept = {}
        result = self.prefill.fill_plan("/llenar/valores", row, system, url, {"fields": body.get("fields")}, None, keep=kept)
        before = self.waiting.get((row["key"], load))
        if body.get("main") is True and kept and (before is None or not before["used"]):
            if agent.controls(kept["fields"], kept["decisions"]) and agent.ready():
                with self.lock:
                    self.waiting = {k: v for k, v in self.waiting.items() if v["until"] > time.time()}
                    self.waiting[(row["key"], load)] = {"kept": kept, "until": time.time() + AGENT_TTL, "used": False}
                result["agente"] = True
        return result

    def _files(self, kept):
        """The prepared files the plan left unused, by the agent's name for them."""
        return [name for name, have in (("cv", kept["pdf"]), ("nota", kept["note"])) if have]

    def agente(self, body):
        """The form agent's one turn for a load, after its fill: -> the decisions to apply, the files they need and the
        fixed help sentences. A refusal to run (not activated, no budget, no key) answers with `agente_error`. `scope` is
        the ids of the controls the page found inside the application form; nothing outside it is described to the model."""
        key, load = str(body.get("key") or ""), str(body.get("load") or "")
        scope = body.get("scope")
        with self.app.lock:
            row = self._preparing(key)
            with self.lock:
                held = self.waiting.get((row["key"], load))
                usable = (body.get("main") is True and held is not None and not held["used"] and held["until"] > time.time()
                          and self.app.passes.again(row["key"], load))
            if held is None or not usable:
                raise PermissionError("El agente solo trabaja una vez, después de llenar esta página.")
            kept = held["kept"]
            if str(body.get("url") or "").split("#")[0] != kept["url"].split("#")[0]:
                raise PermissionError("La página cambió: el agente no trabaja sobre otra.")
            ids = {i for i in scope if isinstance(i, str) and re.fullmatch(r"f\d{1,4}", i)} if isinstance(scope, list) else set()
            fields = [f for f in kept["fields"] if f["id"] in ids]
            if not fields:
                return {"agente_error": "No pude identificar con seguridad el formulario de la solicitud: el agente no actúa."}
            with self.lock:
                held["used"] = True  # spent only by a turn that has a form to work on: a first Workday step without one leaves it
            decisions = [d for d in kept["decisions"] if d["id"] in ids]
            files = self._files(kept)
            ctx = agent.Context(row, fields, decisions, kept["data"], files, self.prefill.today(),
                                restricted=kept["system"] == prefill.ANY_SYSTEM)
            raw_cv = kept["pdf"].read_bytes() if "cv" in files else b""
            digest = hashlib.sha256(raw_cv).hexdigest()

        def alive():
            with self.app.lock:
                return self.app.passes.again(row["key"], load)
        try:
            run = agent.run(ctx, lock=self.app.lock, alive=alive)
        except agent.Unavailable as exc:
            return {"agente_error": str(exc)}
        out = {"fields": run["actions"], "helps": [agent.HELP[m] for m in run["helps"]], "model": run["short"]}
        with self.app.lock:
            # What the person allowed can change while the model works: nothing is handed back unless it still holds.
            changed = (not self.app.passes.again(row["key"], load) or not agent.ready() or agent.check()["model"] != run["model"] or prefill.load_data() != kept["data"]
                       or self._preparing(key).get("status") != row.get("status")
                       or ("cv" in files and (not kept["pdf"].is_file() or hashlib.sha256(kept["pdf"].read_bytes()).hexdigest() != digest
                                              or prefill.choose_pdf(row, kept["variant"])[0] != kept["pdf"]))
                       or ("nota" in files and prefill.approved_note(row, self.prefill.score(row))[0] != kept["note_text"]))
            if changed:
                return {"agente_error": "Algo cambió mientras el agente trabajaba (el pase, tus datos o un archivo): no apliqué nada."}
            for action in run["actions"]:
                if action["action"] == "file" and action["which"] == "resume" and "file" not in out:
                    out["file"] = {"name": prefill.upload_name(kept["data"]), "sha256": digest,
                                   "source": "Agente del formulario", "data": base64.b64encode(raw_cv).decode("ascii")}
                if action["action"] == "file" and action["which"] == "note" and "note_file" not in out:
                    name, raw = kept["note"]
                    out["note_file"] = {"name": name, "sha256": hashlib.sha256(raw).hexdigest(), "source": "Nota aprobada",
                                        "data": base64.b64encode(raw).decode("ascii")}
            if run["actions"]:
                prefill.record(row, kept["url"], kept["system"] + " (agente)", run["actions"],
                               {k: v for k, v in out.get("file", {}).items() if k != "data"} or None, self.prefill.today(),
                               {k: v for k, v in out.get("note_file", {}).items() if k != "data"} or None)
        return out
