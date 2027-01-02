"""Prefill views: «Mis datos», browser pairing, and the extension's JSON calls.

Authenticated pages go through app dispatch with the session and CSRF token.
/llenar/* is the one door for the Chrome extension: POST JSON on 127.0.0.1
only, an exact chrome-extension:// Origin and the paired token. Nothing here
submits a form. /llenar/capturar can request the public page the person sent (as ＋ does) and a company's
official board and, when the model reading is on, send the description to the chosen AI provider;
/llenar/postular saves a decision through the one gate Decidir uses (decision.decide).
"""
import base64
import datetime
import hashlib
import json
import os
import re
import secrets
import threading
import urllib.parse
from typing import Any

from tooling import ui_text

from tooling import app_core as core, applications, bank_ui as ui, capture, datos, decision, discover, documents, fit_ui, grouping
from tooling import linkedin_alerts as li, paquete, paso_workday, prefill, respuestas_fijas, second_reader, triage, uploads

from tooling import rutas

e, hidden = ui.e, ui.hidden
CODE_TTL = 300               # seconds a pairing code stays valid
CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
MAX_JSON = 300_000           # bytes per extension request
SENT = prefill.SENT
LINKEDIN_HOST = re.compile(r"(?:[a-z0-9-]+\.)*linkedin\.com")
READERS = []                 # background model readings started by /llenar/capturar
MAX_FIELD = 300              # characters of Puesto, Empresa and Ciudad
MIN_SHARED_DESCRIPTION = 200  # characters of shared text that count as a posting's description
SHARED_ADDRESS = re.compile(r"https?://[^\s<>]+")
NEEDS_DESCRIPTION = "Faltan datos de la vacante: abre Hunter y pega su descripción."
ASK_ROLE = "Confirma el puesto y la empresa para guardarla."
MAX_TEXT = 60_000            # characters of a posting's description sent back to the paste box


def _vacante(key):
    return "/vacante?k=" + urllib.parse.quote(key, safe="")


def freeze_html(row, csrf):
    """After «Sí, hoy»: offer to keep the exact PDF prefill uploaded as the sent copy."""
    if row.get("status") not in SENT:
        return ""
    return _freeze_offer(row, csrf)


def _freeze_offer(row, csrf):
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
    def routes(self):
        return [
            rutas.Route("ANY", "/llenar/", lambda h: self.api(h, h.route_path), before_session=True, prefix=True),
            rutas.Route("GET", "/prellenado", self.show),
            rutas.Route("POST", "/prellenado/datos", self.save),
            rutas.Route("POST", "/prellenado/emparejar", self.pair),
            rutas.Route("POST", "/prellenado/desvincular", self.unpair),
            rutas.Route("POST", "/prellenado/extension", self.show_extension, mac_only="Solo desde la Mac."),
            rutas.Route("POST", "/prellenado/chrome", self.open_chrome, mac_only="Solo desde la Mac."),
            rutas.Route("POST", "/prellenado/respuesta", self.save_answer),
            rutas.Route("POST", "/prellenado/respuesta/borrar", self.delete_answer),
            rutas.Route("POST", "/prellenado/olvidar", self.forget),
            rutas.Route("POST", "/prellenado/congelar", self.freeze),
        ]

    def __init__(self, app, rows, sources, find_row, today, score):
        self.app, self.rows, self.sources = app, rows, sources
        self.find_row, self.today, self.score = find_row, today, score
        self.portals: Any = None  # portales_ui.Views, set by app.make_handler: «Mis portales» on Mis datos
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
            size = uploads.read_length(h, MAX_JSON, name="El formulario", allow_empty=True)
            body = json.loads(h.rfile.read(size) or b"{}")
            if not isinstance(body, dict):
                raise ValueError
        except uploads.TooBig:
            return self._json(h, 413, error="El formulario es demasiado grande.")
        except ValueError:
            return self._json(h, 400, error="Petición no válida.")
        if path == "/llenar/emparejar":
            return self.pair_browser(h, origin, body)
        if not prefill.authorized(origin, h.headers.get("X-Prellenado-Token", "")):
            return self._json(h, 401, error="La extensión no está emparejada con esta app. "
                                            "Empareja de nuevo desde Mis datos.")
        if path not in {"/llenar/vacante", "/llenar/valores", "/llenar/roles", "/llenar/capturar", "/llenar/pestana",
                        "/llenar/postular"}:
            return self._json(h, 404, error="No existe esa dirección.")
        if path in {"/llenar/capturar", "/llenar/postular"}:
            # These routes hold no app lock: capture_one and decide take it to read and write, never during the board lookup.
            try:
                return self._json(h, 200, **(self.capture(body) if path == "/llenar/capturar" else self.postular(body)))
            except (ValueError, OSError) as exc:
                return self._json(h, 422, error=str(exc))
        try:
            with self.app.lock:
                return self._json(h, 200, **self.answer(path, body, h.headers.get("X-Prellenado-Version", "")))
        except LookupError as exc:
            return self._json(h, 404, error=str(exc))
        except (ValueError, OSError) as exc:
            return self._json(h, 422, error=str(exc))

    @staticmethod
    def linkedin_job(url):
        """(job id, canonical link) of an https linkedin.com job address, else ValueError. Nothing is requested."""
        try:
            parsed = urllib.parse.urlsplit(str(url or ""))
            host = (parsed.hostname or "").lower().rstrip(".")
            plain = parsed.scheme == "https" and not parsed.port and not parsed.username and not parsed.password
        except ValueError:
            plain, host, parsed = False, "", None
        job = li.job_id_from_url(url) if plain and parsed is not None and LINKEDIN_HOST.fullmatch(host) and parsed.path.startswith("/jobs/") else None
        if not job:
            raise ValueError("Solo mando vacantes de LinkedIn: abre la vacante (/jobs/view/…) en la pestaña.")
        return job, li.canonical_url(job)

    @staticmethod
    def public_page(url):
        """The https address of a posting outside LinkedIn, else ValueError. Only its shape is judged here: capture
        refuses a name that resolves to a private address when it reads the page."""
        try:
            prefill.any_page(url)  # https, a real domain name, no port, credentials or IP address
        except ValueError:
            raise ValueError("Solo mando vacantes de LinkedIn o páginas https públicas (con dominio, sin puerto ni usuario).") from None
        return urllib.parse.urldefrag(str(url).strip())[0]

    @staticmethod
    def on_linkedin(url):
        try:
            return bool(LINKEDIN_HOST.fullmatch((urllib.parse.urlsplit(str(url or "")).hostname or "").lower().rstrip(".")))
        except ValueError:
            return False

    def capture(self, body):
        """Save the job the popup names. LinkedIn: only the address and what the person pasted, nothing is read.
        Any other public page: Hunter reads it as ＋ does, and a page it cannot read opens the paste box.
        capture_one takes the app lock itself."""
        on_linkedin = self.on_linkedin(body.get("url"))
        link = self.linkedin_job(body.get("url"))[1] if on_linkedin else self.public_page(body.get("url"))
        field = lambda name: re.sub(r"\s+", " ", str(body.get(name) or "")).strip()[:MAX_FIELD]  # noqa: E731
        text = str(body.get("texto") or "").strip()
        form = {"texto": link, "title": field("title"), "company": field("company"),
                "location": field("location"), "jd": text}
        with self.app.lock:
            had = self._descriptions()
        profiles = triage.load_profiles()
        try:
            key = core.capture_one(form, profiles, targets_path=self.app.targets_path,
                                   http=self.app.capture_client_factory(), lock=self.app.lock, read=False)
        except capture.NeedsMore as exc:
            if on_linkedin:
                raise
            found = {name: str(exc.found.get(name) or "")[:limit] for name, limit in
                     (("title", MAX_FIELD), ("company", MAX_FIELD), ("location", MAX_FIELD), ("jd", MAX_TEXT))}
            return {"outcome": "needs-more", "message": str(exc), "found": found}
        out = self._outcome(key, profiles, had)
        if out["outcome"] != "already-known" and out["score"] is not None and second_reader.enabled():
            out["reading"] = self._read_later(key, profiles)
        return out

    def share(self, url, text, title="", company=""):
        """«Mandar a Hunter» from the iPhone's share sheet: (saved, sentence for the sheet, ask or None).
        The address goes through the same capture path as the extension's popup (so a linkedin.com one is only
        recorded, never requested); the shared text becomes the description only when it is long enough to be one,
        because LinkedIn's own share text is a one-line invitation. A LinkedIn job that names no role yet answers
        `ask`, the two fields the sheet shows prefilled; the person's confirmed `title` and `company` save it."""
        url, text = str(url or "").strip(), str(text or "").strip()
        if not url:
            found = SHARED_ADDRESS.search(text)
            url = found.group(0).rstrip(".,;)") if found else ""
        if not url:
            return False, "No encontré una dirección web en lo que compartiste.", None
        text = text.replace(url, " ").strip()
        if discover.is_never_fetch(url) and not self.on_linkedin(url):
            return False, "Ese es un enlace corto de LinkedIn. Abre la vacante y comparte su dirección completa.", None
        clean = lambda value: re.sub(r"\s+", " ", str(value or "")).strip()[:MAX_FIELD]  # noqa: E731
        title, company = clean(title), clean(company)
        long = len(text) >= MIN_SHARED_DESCRIPTION
        job = self.on_linkedin(url) and bool(li.job_id_from_url(url))
        if job and not (title and company):
            # Only the person's confirmed fields name a LinkedIn role; the shared sentence just fills them in. A long
            # share's first line counts as before, because the posting itself is there to check it against.
            first = next((line.strip() for line in text.splitlines() if line.strip()), "")
            guess = first if long else " ".join(text.split())
            _, guessed_title, guessed_company = capture.fields(guess if len(guess) <= MAX_FIELD else "")
            if long and guessed_title and guessed_company:
                title, company = title or clean(guessed_title), company or clean(guessed_company)
            else:
                return False, ASK_ROLE, {"puesto": title or clean(guessed_title), "empresa": company or clean(guessed_company)}
        elif long and not job:
            # A short invitation such as «Mira esta vacante en LinkedIn» fits the same shape and would misname it.
            first = next((line.strip() for line in text.splitlines() if line.strip()), "")
            _, guessed_title, guessed_company = capture.fields(first if len(first) <= MAX_FIELD else "")
            title, company = title or guessed_title, company or guessed_company
        try:
            out = self.capture({"url": url, "texto": text if long else "", "title": title, "company": company})
        except capture.NeedsMore:
            return False, NEEDS_DESCRIPTION, None
        except (ValueError, OSError) as exc:
            return False, str(exc), None
        if out["outcome"] == "needs-more":
            return False, NEEDS_DESCRIPTION, None
        if not out["has_description"]:
            if not job:
                return False, NEEDS_DESCRIPTION, None
            return True, f"Guardada. {out['company']} usa su propia página: compártela desde «Solicitar».", None
        if out["outcome"] == "already-known":
            return True, "Ya estaba en Hunter.", None
        return True, "Lista en Decidir.", None

    def _outcome(self, key, profiles, had=None):
        """What the popup shows for a role Hunter holds: score, verdict, ruler and whether Postular fits. `had` is the
        snapshot of every row's JD.md taken before a send; without it the role was already there."""
        with self.app.lock:
            row = self.find_row(key)
            has = bool(row and row.get("jd_path"))
            result = self.score(row) if has else None
            same = decision.same_company(row, core._today()) if row and not row.get("status") else None
        # The row may be an older one (a repost of a known company and title), so compare with the snapshot of
        # every row's JD.md taken before the call rather than with the address that was sent.
        status = "already-known" if had is None else "saved" if key not in had else "description-added" if has and not had[key] else "already-known"
        out = {"outcome": status, "key": key, "company": row.get("company") or "", "title": row.get("title") or "",
               "has_description": has, "score": None, "verdict": "", "ruler": {"consider": 60, "apply": 75},
               "reading": False, "postular": False, "same_company": "", "source": "",
               "stage": core.workflow.stage_label(row.get("status") or "")}
        if result:
            best = next((prof for name, prof in profiles if name == result.get("profile")), None)
            apply_at, consider = triage._thresholds(best)
            out.update(score=round(result["final_score"]), verdict=result["recommendation"], source=fit_ui.source_short(result),
                       ruler={"consider": round(consider), "apply": round(apply_at)})
            # Postular is offered only where Decidir would let it through without a referral or a reason.
            out["postular"] = result["recommendation"] == "APPLY" and not row.get("status")
            out["same_company"] = grouping.warning(same) if same and out["postular"] else ""
        return out

    def _held(self, same):
        """What the popup shows for the one role Hunter already has (neither preparing nor sent) whose address `same`
        accepts. A role without a description gets none: the popup keeps its send form, where pasting the text completes it."""
        rows = [r for r in self.rows() if r.get("status") not in prefill.PREPARING | prefill.SENT and same(r)]
        if len(rows) != 1:
            return None
        out = self._outcome(rows[0]["key"], triage.load_profiles())
        return out if out["has_description"] else None

    def postular(self, body):
        """Postular from the popup: the same gate as Decidir (decision.decide), for an APPLY role with a description
        only. A role that needs a referral and a reason, or that does not pass, stays in Hunter."""
        key = str(body.get("key") or "")
        with self.app.lock:
            row = self.find_row(key)
            if row is None:
                raise ValueError("No encontré esa vacante.")
            if row.get("status"):
                raise ValueError("Esta vacante ya tiene una decisión en Hunter.")
            verdict = self.score(row)["recommendation"] if row.get("jd_path") else ""
        if verdict != "APPLY":
            raise ValueError("Desde aquí solo postulo las que Hunter marca Postular y tienen descripción: "
                             "decide esta en Hunter (Decidir).")
        ok, text, done, aviso = decision.decide(self.app, triage.load_profiles(), {
            "k": key, "d": "aplicar", "misma_empresa": "1" if body.get("misma_empresa") is True else ""})
        if not ok:
            raise ValueError(text)
        return {"key": key, "company": done.get("company") or "", "title": done.get("title") or "",
                "message": text, "aviso": aviso}

    def _descriptions(self):
        """{key: whether its JD.md exists} for every row, from the database and the folder map alone."""
        fmap = core.pipeline_db.load_fmap()
        rows = core.db_rows("SELECT * FROM opportunities")
        return {r["key"]: bool(core._folder(r, fmap) and os.path.isfile(os.path.join(core._folder(r, fmap), "JD.md")))
                for r in rows}

    def _read_later(self, key, profiles):
        """The rules score is saved; the model's reading follows in the background. True when it started."""
        def work():
            try:
                core._read_captured(key, profiles, lock=self.app.lock, targets_path=self.app.targets_path,
                                    caller=second_reader.Caller(lock=self.app.lock))
            except (ValueError, OSError):
                pass  # a failed reading leaves the rules score; the vacante page shows why
        thread = threading.Thread(target=work, daemon=True)
        READERS[:] = [t for t in READERS if t.is_alive()] + [thread]
        thread.start()
        return True

    def pair_browser(self, h, origin, body):
        if not self.take_code(body.get("code")):
            return self._json(h, 403, error="Ese código ya se usó o venció. Pide otro en Mis datos.")
        with self.app.lock:
            token = prefill.pair(origin, self.today())
        return self._json(h, 200, token=token)

    def _enriched(self):
        """Every row, with full details only where a role can come from (a preparing or sent one)."""
        return [self.find_row(r["key"]) or r if r.get("status") in prefill.PREPARING | prefill.SENT else r
                for r in self.rows()]

    def _row(self, url):
        rows = self._enriched()
        return prefill.match(url, rows, self.sources())

    def _roles(self, body):
        """The page's own role by address, else None; rows are enriched only where a role can come from."""
        raw = str(body.get("url") or "")
        url = prefill.any_page(raw)
        rows = self._enriched()
        return url, prefill.match_page(raw, rows), rows

    # ---- what fits the tab (read-only) ----
    @staticmethod
    def _summary(row):
        return {"key": row["key"], "company": row.get("company") or "", "title": row.get("title") or "",
                "sent": row.get("status") in prefill.SENT}

    def _linkedin_role(self, job, link):
        """The preparing or sent role of this LinkedIn job, matched by the job id in its own address. Nothing is requested."""
        found = [r for r in self._enriched() if r.get("status") in prefill.PREPARING | prefill.SENT
                 and (r["key"] == link or li.job_id_from_url(r.get("url") or "") == job)]
        preparing = [r for r in found if r.get("status") in prefill.PREPARING]
        return (preparing or found)[0] if len(preparing) == 1 or (not preparing and len(found) == 1) else None

    def _easy_apply(self, row, copy):
        """The Easy Apply panel's facts, or with `copiar` the one thing the person pressed: the CV PDF, the approved
        note, Mis datos or the saved answers. The extension only offers them; nothing is filled on LinkedIn."""
        result = self.score(row)
        saved = applications.packet(row)
        variant = saved[1]["variant"] if saved else applications.variant(row, result)
        documents.role_root(row)
        pdf, pdf_reason = prefill.choose_pdf(row, variant)
        note, note_reason = prefill.approved_note(row, result)
        data = prefill.load_data()
        answers = [x for x in data["answers"] if x.get("scope") in {"all", row["key"]} and not x.get("origin")]  # Chrome never gets a window-only rule
        if copy == "cv":
            if not pdf:
                raise ValueError(pdf_reason)
            raw = pdf.read_bytes()
            return {"file": {"name": prefill.upload_name(data), "sha256": hashlib.sha256(raw).hexdigest(),
                             "source": pdf_reason, "data": base64.b64encode(raw).decode("ascii")}}
        if copy == "nota":
            if not note:
                raise ValueError(note_reason)
            return {"text": note}
        if copy == "datos":
            lines = [f"{label.split(' (')[0]}: {data[k]}" for k, label, _ in prefill.FIELDS if data.get(k)]
            if not lines:
                raise ValueError("Faltan tus datos: llénalos una vez en Mis datos.")
            return {"text": "\n".join(lines)}
        if copy == "respuestas":
            if not answers:
                raise ValueError("Todavía no guardaste respuestas para esta vacante.")
            return {"text": "\n".join(f"{x['question']}: {x['answer']}" for x in answers)}
        if copy:
            raise ValueError("No sé qué copiar.")
        return {"key": row["key"], "company": row.get("company") or "", "title": row.get("title") or "",
                "sent": row.get("status") in prefill.SENT, "cv": bool(pdf), "cv_name": prefill.upload_name(data) if pdf else "",
                "cv_reason": pdf_reason if not pdf else "", "note": bool(note), "note_reason": note_reason or "",
                "datos": any(data.get(k) for k, _, _ in prefill.FIELDS), "answers": len(answers)}

    def pestana(self, body):
        """What fits the tab the popup is on, from the address Chrome gave the worker. It requests nothing, saves
        nothing and answers `kind`: linkedin, form (a known system), page (any other https page) or none."""
        url, copy = str(body.get("url") or ""), str(body.get("copiar") or "")
        if self.on_linkedin(url):
            try:
                job, link = self.linkedin_job(url)
            except ValueError:
                return {"kind": "none", "can_send": False, "match": None, "easy": None, "roles": [], "known": None}
            role = self._linkedin_role(job, link)
            held = None if role else self._held(lambda r: r["key"] == link or li.job_id_from_url(r.get("url") or "") == job)
            return {"kind": "linkedin", "can_send": True, "match": self._summary(role) if role else None,
                    "easy": self._easy_apply(role, copy) if role else None, "roles": [],
                    "known": held}
        if copy:
            raise ValueError("Solo copio desde una vacante de LinkedIn de tu lista.")
        try:
            prefill.any_page(url)
        except ValueError:
            return {"kind": "none", "can_send": False, "match": None, "easy": None, "roles": [], "known": None}
        rows = self._enriched()
        try:
            system = prefill.route(url)[0]
            try:
                role = self._row(url)
            except LookupError:
                role = None
        except ValueError:
            system, role = None, prefill.match_page(url, rows)
        held = None if role else self._held(lambda r: r.get("url") and prefill.same_page(url, r["url"]))
        return {"kind": "form" if system else "page", "can_send": True, "match": self._summary(role) if role else None,
                "easy": None, "roles": [] if role else prefill.preparing_roles(rows),
                "known": held}

    def answer(self, path, body, version):
        if path == "/llenar/pestana":
            return self.pestana(body)
        if path == "/llenar/roles":
            url, found, rows = self._roles(body)
            match = {"key": found["key"], "company": found.get("company") or "", "title": found.get("title") or "",
                     "sent": found.get("status") in prefill.SENT} if found else None
            return {"match": match, "roles": [] if match else prefill.preparing_roles(rows)}
        if body.get("pagina"):
            url, row, rows = self._roles(body)
            chosen = next((r for r in rows if r["key"] == body.get("role")
                           and r.get("status") in prefill.PREPARING), None)
            row = row or chosen
            if row is None:
                raise LookupError("Elige la vacante de tu lista para llenar esta página.")
            system = prefill.ANY_SYSTEM
        else:
            url = str(body.get("url") or "")
            system = prefill.route(url)[0]
            try:
                row = self._row(url)
            except LookupError:
                # A known system's form that matches no role: the person picks the role it belongs to.
                row = next((r for r in self._enriched() if r["key"] == body.get("role")
                            and r.get("status") in prefill.PREPARING), None)
                if row is None:
                    raise
        return self.fill_plan(path, row, system, url, body, version)

    def fill_plan(self, path, row, system, url, body, version="", keep=None, read=None, standing=False):
        """What the extension and the form window both get for one page of one role: the values the plan allows
        and the files to upload, with the receipt written. `version` is the extension's own; the window passes None.
        `keep`, when given, receives what the form agent needs to continue from this plan and never leaves the server:
        the descriptors, the decisions and Mis datos.
        `read`, when given, receives the exact inputs this plan was made from, so a send is bound to them and not to a second reading.
        `standing` is the form window's alone, for its top frame: the person's saved answers by type (respuestas_fijas) fill what
        the plan left, on the role's own application form or Workday step (paso_workday), which the window is then told of."""
        result = self.score(row)
        saved = applications.packet(row)
        variant = saved[1]["variant"] if saved else applications.variant(row, result)
        documents.role_root(row)  # the receipt needs the prepared folder
        pdf, pdf_reason = prefill.choose_pdf(row, variant)
        warnings = [] if pdf else [pdf_reason]
        current = prefill.extension_version()
        if version is not None and current and version != current:
            warnings.append(f"La extensión instalada es la versión {version or '?'} y la del repositorio es {current}: "
                            "pulsa Recargar en chrome://extensions.")
        data = prefill.load_data()
        if row.get("status") in prefill.SENT:
            warnings.insert(0, "Parece que ya enviaste esta postulación. Si vas a enviarla otra vez, revisa antes que no sea un duplicado.")
        out = {"company": row.get("company") or "", "title": row.get("title") or "", "system": system,
               "upload": pdf.name if pdf else "", "warnings": warnings}
        if not any(data.get(k) for k in ("first_name", "last_name", "email")):
            warnings.append("Faltan tus datos: llénalos una vez en Mis datos.")
        if path == "/llenar/vacante":
            return out
        fields = prefill.descriptors(body.get("fields"))
        note, note_reason = prefill.approved_note(row, result)
        note_file = None
        if note and any(prefill.asks_cover_file(f, system) for f in fields):
            try:
                note_file = prefill.note_pdf(note, data)
            except (ValueError, OSError) as exc:
                note_reason = f"No pude imprimir la nota aprobada como PDF, así que no la subí: {exc}"
        raw_pdf = pdf.read_bytes() if pdf and read is not None else None
        if read is not None:
            read.update(pdf=raw_pdf or b"", note=note, data=data)
        step = paso_workday.page(row, url) if standing and system == "workday" else None
        decisions = prefill.plan(fields, data, row["key"], system, note=note, note_reason=note_reason,
                                 pdf=bool(pdf), pdf_reason=pdf_reason, note_pdf=bool(note_file))
        if system == prefill.ANY_SYSTEM:
            decisions = prefill.restrict(fields, decisions)
        elif standing and (prefill.vacancy(row, url) or step):  # only the role's own application page, by the strict check
            try:
                rules = [x for x in data["answers"] if x.get("origin") and x.get("scope") in {"all", row["key"]}]
                for label in respuestas_fijas.conflicts(fields, decisions, rules, system == "workday"):
                    warnings.append(f"Guardaste dos respuestas distintas para «{label[:80]}»: usé la normal, no tu regla de la ventana. "
                                    "Borra una en Mis datos.")
                decisions = respuestas_fijas.apply(fields, decisions, data.get("standing"), row["key"], rules, row.get("company") or "",
                                                   menus=system == "workday")
            except ValueError as exc:  # a damaged block: the form fills without it and the panel says why
                warnings.append(str(exc))
        upload = note_upload = None
        if note_file and any(d["action"] == "file" and d.get("which") == "note" for d in decisions):
            name, raw = note_file
            note_upload = {"name": name, "sha256": hashlib.sha256(raw).hexdigest(), "source": "Nota aprobada"}
            out["note_file"] = {**note_upload, "data": base64.b64encode(raw).decode("ascii")}
        if pdf and any(d["action"] == "file" and d.get("which") == "resume" for d in decisions):
            raw = raw_pdf if raw_pdf is not None else pdf.read_bytes()
            upload = {"name": prefill.upload_name(data), "sha256": hashlib.sha256(raw).hexdigest(),
                      "source": pdf_reason}
            out["file"] = {**upload, "data": base64.b64encode(raw).decode("ascii")}
        if keep is not None:
            keep.update(fields=fields, decisions=decisions, data=data, system=system, url=url)
        prefill.record(row, url, system, decisions, upload, self.today(), note_upload)
        prefill.remember(fields, decisions, row, self.today())
        out["fields"] = decisions
        if version is None and system != prefill.ANY_SYSTEM:
            found = prefill.vacancy(row, url)  # the form window reads only a form that sends to the role's own application address
            if found or step:  # or, on a Workday step that has no form, only the page this answer names
                out["vacancy"] = {**(found or {}), **({"page": step} if step else {})}
        return out

    # ---- «Mis datos» ----
    def show(self, h):
        try:
            data = prefill.load_data()
        except ValueError as exc:
            h._flash("err", str(exc))
            data = {**{k: "" for k, _, _ in prefill.FIELDS}, "answers": []}
        inputs = "".join(
            f'<label for="pf-{k}">{e(label)}</label><input id="pf-{k}" name="{k}" value="{e(data[k])}" maxlength={limit}'
            + (' type=email' if k == "email" else ' type=url' if k in prefill.URL_FIELDS else '') + '>'
            for k, label, limit in prefill.FIELDS)
        out = ['<h1>Mis datos</h1><p class=sub>Hunter los pone en tu CV al imprimirlo (donde escribiste [phone], [email]…) y llenan con ellos los formularios la ventana de Hunter («Llenar en Hunter») y la extensión de Chrome: '
               'Greenhouse, Lever, Ashby, Workable, Workday, Teamtailor, BambooHR y Eightfold de las vacantes que pasaron tu puntaje mínimo. <b>Ni la ventana de Hunter ni la extensión de Chrome pulsan Enviar por ahora (la ventana lo hará solo con tu permiso para esa vacante cuando pueda retirarlo hasta el último instante)</b>; si no, revisas y '
               'envías tú. Se guarda solo en esta Mac.</p>',
               f'<form method=post action=/prellenado/datos class=box>{hidden(h)}<h3>Tus datos</h3>'
               f'<div class=two><div>{inputs}</div><div><p class=hint>Nombre completo = nombre legal + apellidos. '
               'Tu URL de LinkedIn solo se escribe como texto; nada abre LinkedIn.</p>'
               '<p class=hint>La autorización de trabajo y el preaviso se escriben solo en campos de texto que los piden '
               'por su nombre. Las preguntas Sí/No de elegibilidad se llenan únicamente con una respuesta que guardaste '
               'abajo para esa misma pregunta.</p></div></div><div class=row><button class=p>Guardar</button></div></form>']
        out.append(self.cv_html(data))
        out.append(self.browser_html(h))
        if self.portals is not None:
            out.append(self.portals.section(h))
        out.append('<div class=box><h3>Agente del formulario</h3><p class=hint>Cuando «Llenar en Hunter» deja preguntas con otra '
                   'redacción que las reglas no conocen, un modelo que tú eliges puede nombrar cuál de tus datos o respuestas guardadas '
                   'va en cada una; Hunter pone el valor. Al modelo solo van esas preguntas y los nombres de tus datos, no su valor; la solicitud no la envía nadie más que tú.</p><div class=row><a class="btn t" href=/formulario/activar>'
                   'Revisar el agente del formulario</a></div></div>')
        out.append(self.questions_html(h))
        out.append('<div class=box><h3>Qué nunca llena la extensión de Chrome</h3><ul>'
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
            out.append(f'<p style="font:700 var(--t-xl) var(--font-ui);letter-spacing:.08em">{e(code[:4])}-{e(code[4:])}</p>'
                       '<p class=hint>Escríbelo en la extensión (icono «Hunter» en Chrome). Sirve una sola vez '
                       'y vence en cinco minutos. Emparejar de nuevo reemplaza al navegador anterior.</p>')
        out.append(f'<div class=row><form method=post action=/prellenado/emparejar>{hidden(h)}'
                   f'<button>{"Emparejar de nuevo" if state else "Emparejar este navegador"}</button></form>')
        if state:
            out.append(f'<form method=post action=/prellenado/desvincular>{hidden(h)}<button>Desvincular</button></form>')
        out.append(f'</div><p class=hint>Versión de la extensión en el repositorio: {e(prefill.extension_version() or "-")}</p></div>')
        out.append(self.extension_html(h))
        return "".join(out)

    def extension_html(self, h):
        """The install guide with «Abrir Chrome» and «Mostrar la carpeta»: the Mac only."""
        if h.sess.get("via") == "phone":
            return ""
        folder = paquete.extension_folder()
        ready = os.path.isdir(folder)
        paired = bool(prefill.paired())
        mark = lambda ok: "✓ " if ok else ""
        return ('<div class=box id=extension><h3>Instalar la extensión de Chrome</h3>'
                '<p class=hint>Se hace una sola vez y toma unos cinco minutos.</p><ol>'
                '<li>Pulsa <b>Abrir Chrome</b>: se abre la página de extensiones.</li>'
                '<li>Enciende <b>Modo de desarrollador</b> (arriba a la derecha).</li>'
                '<li>Pulsa <b>Cargar descomprimida</b> y elige esta carpeta. Pulsa <b>Mostrar la carpeta</b> '
                f'para verla en el Finder. {mark(ready)}{"Carpeta lista." if ready else "La carpeta aún no existe."}'
                f'<br><span class=inf-mono>{e(folder)}</span></li>'
                '<li>Fija el icono: pieza de rompecabezas, luego la chincheta junto a «Hunter».</li>'
                '<li>Llena y guarda tus datos aquí, pulsa <b>Emparejar este navegador</b> y escribe el código en la extensión. '
                f'{mark(paired)}{"Extensión emparejada." if paired else "Sin emparejar."}</li></ol>'
                '<p class=hint>Hunter actualiza la carpeta en cada arranque; si cambia, recárgala en Chrome. '
                'Si la mueves, Chrome le da otro id y hay que emparejarla de nuevo.</p>'
                f'<div class=row><form method=post action=/prellenado/chrome>{hidden(h)}'
                '<button>Abrir Chrome</button></form>'
                f'<form method=post action=/prellenado/extension>{hidden(h)}'
                '<button>Mostrar la carpeta de la extensión</button></form></div></div>')

    def open_chrome(self, h, form):
        if not paquete.open_chrome():
            return self._done(h, "err", "No pude abrir Chrome. Ábrelo tú y escribe chrome://extensions en la barra de direcciones.")
        self._done(h, "ok", "Abrí Chrome en la página de extensiones.")

    def show_extension(self, h, form):
        folder = paquete.extension_folder()
        if not (os.path.isdir(folder) and paquete.show(folder)):
            return self._done(h, "err", "No pude abrir la carpeta de la extensión: " + folder)
        self._done(h, "ok", "Abrí la carpeta de la extensión en el Finder.")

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
            by = " · tu regla, solo la ventana" if a.get("origin") else ""
            out.append(f'<form method=post action=/prellenado/respuesta/borrar class=row>{hidden(h, aid=prefill.answer_id(a))}'
                       f'<span><b>{e(a["question"])}</b> → {e(a["answer"])} <span class=hint>({e(scope)}{by})</span></span>'
                       '<button>Borrar</button></form>')
        if not data["answers"]:
            out.append('<p class=hint>Todavía ninguna.</p>')
        out.append('<p class=hint>Para los consentimientos, las preguntas demográficas, el sueldo por vacante y la elegibilidad de la '
                   'ventana «Llenar en Hunter»: <a href=/prellenado/respuestas>Mis respuestas fijas</a>.</p></div>')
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
            prefill.save_answer(q["question"], form.get("respuesta"), scope, q["kind"], exact=bool(q.get("exact")))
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
