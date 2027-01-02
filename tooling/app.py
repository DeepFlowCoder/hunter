#!/usr/bin/env python3
"""
app.py — the local app: the whole daily loop in a browser, no terminal.

Screens: Oportunidades (the lanes Por decidir, En curso and Después), Todas (all eligible
decisions), Vacante (score, JD, private application packet), Tu semana, Lo que busco and
Fuentes (including an opt-in daily schedule). workflow.py owns stage clocks and decision history;
applications.py copies the winning profile/lane's CV and a note template.
Discovery and scoring still use the CLI's modules and rubric.

Only this Mac, only you:
  - listens on 127.0.0.1 and refuses any other Host header (DNS rebinding);
  - screens require a session cookie, which only a one-time entry link sets.
    The two fixed font files are public on the local server. The token is
    minted when the server starts listening (and again on SIGUSR2), written
    to a 0600 file in a 0700 directory of yours, read
    and deleted by tooling/app.sh, and expires after two minutes;
  - every POST carries the session's CSRF token; pages load no external
    assets (CSP default-src 'none') and send no Referer to other sites;
  - other exceptions to the cookie: Google's OAuth redirect, accepted only with
    the single-use `state` this server issued, and /llenar/*, the prefill
    extension's door: POST JSON on the loopback Host only, with its paired
    token and exact chrome-extension:// Origin (tooling/prefill_ui.py).

Phone access (D1, off by default): the person runs `tailscale serve` themself
once (docs/telefono.md); the server keeps listening on 127.0.0.1 and, only
while enabled in Fuentes, also answers requests whose Host is exactly the
paired tailnet hostname. The phone joins with a single-use pairing link (5
minutes, QR on screen) or the 8-digit code beside it typed in the home-screen
app (POST /emparejar, 5 tries), both minted only from an authenticated session.
A browser paired that way keeps a signing key it never exports; the Mac stores
only the public half, and after a restart the phone signs a single-use challenge
of this run for a fresh session on the tailnet Host (tooling/phone_ui.py).

Usage (tooling/app.sh does this for you):
  python3 -m tooling.app --app --puerto 18094 --entrada PATH
"""
import os
import json
import re
import sys
import time
import io
import contextlib
import shutil
import signal
import secrets
import argparse
import datetime
import threading
import urllib.parse
import http.server
import http.cookies
from typing import BinaryIO
from tooling import adelanto, aviso_fila, apns, correo_proceso_ui, claude_code, filevault, discover, expiry, gmail_alerts, mail_llm, linkedin_alerts, pipeline_db, phone, second_reader, failures, triage, workflow, referrals_ui, fit_ui, cv_compare_ui, fit_review_ui, capture, capture_mail, bank_ui, recordings_ui, prep_ui, ensayo_ui, oferta_ui, drafting, drafting_ui, cv_ui, por_enviar_ui, preparando_ui, caso_auto, caso_ui, llm_jobs, loopback, prefill, prefill_ui, formulario_ui, portales_ui, envio_ui, paquete, ui_text, icono, uploads, rutas, home_ui, inicio_ui, copiloto_ui, agente_tarjeta_ui, agente_formulario_ui, respuestas_fijas_ui, decidir_ui, intake_ui, vacante_ui, historial_ui, documents_ui, settings_ui, datos_ui, datos_zip, sources, sources_ui, gmail_guide_ui, phone_guide_ui, profile_ui, survey_ui, memoria_ui, perfil_publico_ui, phone_ui
from tooling.phone_pairing import PairingMixin, tokens_match
from tooling import app_core as core
from tooling.app_core import ENTRY_TTL, _sources, capture_one, db_rows
from tooling.cards_html import capture_form_html
from tooling.decision_cards_html import day_words
from tooling.profile_edit import private_profiles
from tooling.ui_base import BRAND_MARK, COPY_SCRIPT, CSS, GUARD_SCRIPT, HEAD_ICONS, ICON_GEAR, ICON_PLUS, ICON_PATH, NAV, NAV_ICONS, PHONE_COLORS, SECTION, SUBVIEWS, SHEET_SCRIPT, UNDO_STAGE_SCRIPT, LANE_OF, _e, _hidden, empty_html, segmented_html
from tooling.daily_schedule import Schedule

# A phone's row of views (the frame's `views-row`) scrolls sideways: the current view is brought to its middle, so it is
# never off screen; again once the fonts load, since the segments widen when the page's own font replaces the fallback.
VIEWS_SCRIPT = """
{
  const centre = () => document.querySelectorAll('.views-row').forEach(row => {
    const on = row.querySelector('[aria-current]');
    if (on) row.scrollLeft += on.getBoundingClientRect().left - row.getBoundingClientRect().left - (row.clientWidth - on.offsetWidth) / 2;
  });
  centre(); document.fonts.ready.then(centre);
}
"""
PORT = 18094     # el 8094 es de finco; tooling/app.sh y extension/manifest.json repiten este número
MAX_BODY = uploads.MAX_BODY  # bytes per form POST; each raw-body upload's own ceiling is declared by its screen (tooling/rutas.py)
SOCKET_TIMEOUT = 30      # bounds request reads: a stalled request ends by itself instead of holding a thread
                         # forever; _send lifts it while streaming a file, so a paused reader never cuts a download
ERROR_TITLES = {400: "No se pudo completar", 403: "Sin permiso", 404: "No lo encuentro",
                413: "Demasiado texto", 500: "Algo falló"}
SCREEN_LABEL = {"/": "Oportunidades", "/historial": "Historial",
                "/biblioteca": "Biblioteca", "/ajustes": "Ajustes", "/capturar": "Mandar una vacante"}
FAILURE_TEXT = "Algo falló al abrir esta pantalla. Hunter lo guardó en su registro privado; vuelve a intentarlo."


# ---------- "Buscar ahora" ----------
class Search:
    """One background search at a time: Gmail, inbox, boards (network without
    the lock), then triage (network outside it). Status lives in memory for the page;
    `read` and `unread` count the sources that answered and those that did not."""

    def __init__(self, app):
        self.app, self.thread = app, None
        self.status = {"running": False, "started": "", "finished": "", "finished_on": "", "finished_at": "", "lines": [],
                       "first": False, "ended": None, "read": 0, "unread": 0}

    def start(self, first=False):
        """`first`: the search «Crear perfil y buscar» starts; the home shows its progress as a card."""
        if self.thread and self.thread.is_alive():
            return False
        self.status = {"running": True, "started": datetime.datetime.now().strftime("%H:%M"),
                       "finished": "", "finished_on": "", "finished_at": "", "lines": [], "first": first, "ended": None,
                       "read": 0, "unread": 0}
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()
        return True

    def last(self):
        """The newest search that is over: this one, or the daily one its boards' report speaks of."""
        return sources.last_search(self.status, discover.REPORTS_DIR, self.app.gmail_state)

    def _line(self, label, text, ok=True):
        self.status["lines"].append((label, text, ok))

    def _error(self, label, error, text=None, source=True):
        """A source that did not answer (`source`), or the search itself failing. A page that would not answer reads in
        the person's words, without its address; the raw reason goes to the private log."""
        self.status["unread"] += source
        plain = None
        if isinstance(error, discover.FetchError):
            plain = sources.plain_failure(error.reason, error.status == 429, error.retry_at)
            if error.status == 429:
                self.status.setdefault("waiting", []).append(label)
        self._line(label, text or plain or f"{type(error).__name__}: {error}", False)
        if not failures.record(label, error):
            self._line("Diagnóstico", "No pude guardar la traza privada de la búsqueda", False)

    @contextlib.contextmanager
    def _source(self, label):
        try:
            yield
        except (Exception, SystemExit) as error:
            self._error(label, error)

    def _run(self):
        a = self.app
        try:
            gm = {}
            with self._source("Gmail"):
                gm = gmail_alerts.load_state(a.gmail_state)
            if gm.get("needs_reconnect"):
                self._line("Gmail", sources.RECONNECT, False)
            if gm.get("connected"):
                with self._source("Gmail"):
                    try:
                        on_other, recheck = gmail_alerts.mail_handlers(a.gmail_state, lock=a.lock, model=mail_llm.reader)
                        s = gmail_alerts.sync(a.keychain, http=a.gmail_http, client=a.client_factory(),
                                              targets_path=a.targets_path, state_path=a.gmail_state,
                                              lock=a.lock, on_other=on_other, recheck=recheck)
                        self._line("Gmail", f"{ui_text.n(s['messages'], 'alerta', 'alertas')}, {ui_text.n(len(s['new']), 'vacante nueva', 'vacantes nuevas')}")
                        self.status["read"] += 1
                        for e in s.get("mail_events") or []:
                            label = {"reply": "respondió", "rejection": "rechazo", "invite": "invitación",
                                     "opportunity": "oportunidad"}[e["kind"]]
                            self._line("Correo", f"{e.get('company') or 'un reclutador'}: {label}")
                    except gmail_alerts.Revoked as e:
                        self._error("Gmail", e, f"Google cerró el acceso: {sources.RECONNECT}")
                with self._source("Tus correos Vacante"):
                    http = a.capture_client_factory()
                    def submit(form):
                        return capture_one(form, triage.load_profiles(), targets_path=a.targets_path,
                                           http=http, lock=a.lock)
                    mailed = capture_mail.sync(submit, keychain=a.keychain, http=a.gmail_http,
                                                state_path=a.gmail_state, lock=a.lock)
                    self._line("Tus correos Vacante", f"{ui_text.n(mailed['captured'], 'capturada', 'capturadas')}, {ui_text.n(mailed['pending'], 'pendiente', 'pendientes')}")
                    self.status["read"] += 1
            with self._source("Correos guardados"):
                raws = linkedin_alerts.read_inputs(inbox=a.inbox_dir)
                if raws:
                    s = linkedin_alerts.run(raws, targets_path=a.targets_path, client=a.client_factory(), lock=a.lock)
                    self._line("Correos guardados", ui_text.n(len(s['new']), 'vacante nueva', 'vacantes nuevas'))
                    self.status["read"] += 1
            if os.path.isfile(a.targets_path):
                with self._source("Bolsas"):
                    s = discover.run(a.targets_path, client=a.client_factory(), lock=a.lock,
                                     log=io.StringIO(),
                                     on_error=lambda target, error: self._error(f"Bolsa · {target['company']}", error))
                    self._line(*sources.board_summary(s))
                    self.status["read"] += len(s["targets"])
                    for r in s.get("retried") or []:
                        if r["recovered"]:  # an unrecovered one already has its error line
                            self._line(f"Bolsa · {r['company']}", sources.RECOVERED)
                with self._source("Descripciones"):
                    s = linkedin_alerts.resolve_pending(targets_path=a.targets_path,
                                                        client=a.client_factory(), lock=a.lock)
                    if s["resolved"] or s["board_failed"]:
                        self._line("Descripciones",
                                   f"{ui_text.n(len(s['resolved']), 'resuelta', 'resueltas')} desde la bolsa oficial, "
                                   f"{s['still_needs_jd']} siguen pendientes", not s["board_failed"])
            else:
                self._line("Bolsas", "aún no hay empresas objetivo (Fuentes)", False)
            with self._source("Vigencia"):
                s = expiry.run(client=a.client_factory(), page=a.capture_client_factory(), today=core._today(), lock=a.lock,
                               log=io.StringIO())
                if s["checked"]:
                    self._line("Vigencia", f"{ui_text.n(s['checked'], 'revisada', 'revisadas')} en su sitio, "
                                           f"{ui_text.n(len(s['closed']), 'caducada', 'caducadas')}")
            d = triage.run_daily(triage.load_profiles(), n=10, targets_path=a.targets_path,
                                 caller=second_reader.Caller(), lock=a.lock)
            if d.get("connections_error"):
                self._line("Conexiones", d["connections_error"], False)
            sr = d["second_reader"]
            read = (f" · evaluación: {ui_text.n(sr['calls'] - sr['failed'], 'lectura nueva', 'lecturas nuevas')}"
                    + (f", {ui_text.n(sr['failed'], 'consulta fallida', 'consultas fallidas')} (ver Claude y gastos)" if sr["failed"] else "")
                    if sr["calls"] else "")
            self._line("Puntaje", f"{ui_text.n(len(d['scored']), 'calificada', 'calificadas')}, {len(d['needs_jd'])} sin descripción{read}")
            with self._source("Caso listo"):
                a.caso_auto.after_search()
        except Exception as e:  # the page must say it failed, never hang on "buscando"
            self._error("Error", e, source=False)
        finally:
            now = datetime.datetime.now()
            self.status["running"] = False
            # The hour alone is what Decidir's search box says; the sidebar names the day too, since the server
            # can stay up past midnight.
            self.status["finished"], self.status["finished_on"] = now.strftime("%H:%M"), now.date().isoformat()
            # To the second, so the home can tell this search's own board report (written before this) from the
            # daily search's, written by another process after it (inicio_ui.Views._last_search).
            self.status["finished_at"] = now.isoformat(timespec="seconds")
            self.status["ended"] = time.monotonic()


# ---------- the app ----------
class App(PairingMixin):
    def __init__(self, port=PORT, entry_path=None, *, targets_path=None, gmail_state=None, inbox_dir=None,
                 keychain=None, apns_keychain=None, gmail_http=None, client_factory=None, schedule=None, phone_state=None):
        self.port, self.entry_path = port, entry_path
        self.targets_path = targets_path or discover.TARGETS_PATH
        self.gmail_state = gmail_state or gmail_alerts.STATE_PATH
        self.inbox_dir = inbox_dir or linkedin_alerts.INBOX_DIR
        self.phone_state = phone_state or phone.STATE_PATH
        self.keychain = keychain or gmail_alerts.Keychain()
        self.apns_keychain = apns_keychain or gmail_alerts.Keychain(service=apns.SERVICE)
        self.gmail_http = gmail_http
        self.client_factory = client_factory or discover.PoliteClient
        self.capture_client_factory = client_factory or capture.client
        self.lock = pipeline_db.lock()
        failures.bind(self.lock)
        self.data_root = os.path.abspath(paquete.data_folder() or discover.ROOT)  # where data/, Opportunities/ and recordings/ live
        self.schedule = schedule or Schedule(discover.ROOT)
        self.entry_lock = threading.RLock()  # reentrant: SIGUSR2 mints from the main thread
        self.browser_entries = {}     # one-time links for the person's browser: token -> expiry
        self.sessions = {}            # session id -> {"csrf": str, "via": str, "flash": (kind, text) | None}
        self.entries = {}             # launcher's one-time links: token -> expiry; each lives until its own redemption
        self.entry_file_token = None  # the token currently written in the entry file
        self.init_pairing()
        self.passes = prefill.Passes()  # «Llenar en Hunter»: one fill per role and page load
        self.avisos = aviso_fila.Avisos()  # the Mac notice when the fill run or a «Preparar N» batch stops
        self.adelanto = adelanto.Adelanto()  # «Adelantar sin ti hasta Revisión»: the roles a second form window prepares
        self.window_credentials = []  # what the launcher handed the Mac window next to its entry link; newest last
        self.oauth = {}               # state -> (pending, expires_at, id of the session that asked, asked from Hunter's window)
        self.search = Search(self)
        self.caso_auto = caso_auto.Runner(self)  # the finished case, prepared in the background once activated
        self.fit_run = fit_ui.Run()   # «Leer con el modelo» on /comparar
        self.fit_caller = second_reader.Caller  # tests swap in a Caller with a simulated transport
        self.scores = {}              # page-view scoring memo (score_row)
        self.server = None
        self.cookie = f"busqueda_{port}"
        self.device_cookie = f"busqueda_dispositivo_{port}"

    # entry link
    def mint_entry(self):
        with self.entry_lock:
            return self._mint_entry()

    def _mint_entry(self):
        token = secrets.token_urlsafe(32)
        now = datetime.datetime.now().timestamp()
        self.entries = {t: exp for t, exp in self.entries.items() if exp > now}
        self.entries[token] = now + ENTRY_TTL
        if self.entry_path:
            d = os.path.dirname(os.path.abspath(self.entry_path))
            st = os.stat(d)
            if st.st_uid != os.getuid() or st.st_mode & 0o077:
                raise SystemExit(f"app: {d} must be a 0700 directory of yours; not writing the entry link")
            # The window's credential goes first: the launcher reads it once the entry file shows up.
            for path, text in ((self.entry_path + "-ventana", self.mint_window_credential()), (self.entry_path, token)):
                tmp = path + ".tmp"
                fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
                with os.fdopen(fd, "w") as f:
                    f.write(text)
                os.replace(tmp, path)
            self.entry_file_token = token
        return token


    def mint_window_credential(self):
        """The form window's own credential (formulario_ui). It lives as long as this server, so a window opened
        from an older launcher keeps working; only the newest few are kept."""
        with self.entry_lock:
            token = secrets.token_urlsafe(32)
            self.window_credentials = (self.window_credentials + [token])[-8:]
            return token

    def window_credential_ok(self, token):
        with self.entry_lock:
            return any(tokens_match(c, str(token)) for c in self.window_credentials)

    def mint_browser_entry(self):
        """A link a Mac session asks for to sign the person's own browser in. Kept apart from the
        launcher's link (and its file): spending one never invalidates the other."""
        with self.entry_lock:
            now = datetime.datetime.now().timestamp()
            self.browser_entries = {t: exp for t, exp in self.browser_entries.items() if exp > now}
            token = secrets.token_urlsafe(33)
            self.browser_entries[token] = now + ENTRY_TTL
            return token

    def redeem_entry(self, token):
        """Trade a one-time link for the right to a session; True once per valid link."""
        token = token or ""
        with self.entry_lock:
            now = datetime.datetime.now().timestamp()
            for links in (self.browser_entries, self.entries):
                for t in list(links):
                    if tokens_match(t, token):
                        return links.pop(t) > now and self._forget_entry_file(t, links is self.entries)
            return False

    def _forget_entry_file(self, token, launcher):
        """The file holds the newest launcher link; spending that one removes it, spending an older
        one leaves the newer link in place for the opener waiting on it."""
        if launcher and self.entry_path and self.entry_file_token == token:
            self.entry_file_token = None
            try:
                os.remove(self.entry_path)
            except OSError:
                pass
        return True

    def new_session(self, via="local"):
        sid = secrets.token_urlsafe(32)
        self.sessions[sid] = {"csrf": secrets.token_urlsafe(24), "via": via, "flash": None}
        return sid

    def phone_cfg(self):
        return phone.shown(self.phone_state)

    @property
    def redirect_uri(self):
        return f"http://127.0.0.1:{self.port}/"

    def serve(self):
        self.server = loopback.Server(("127.0.0.1", self.port), make_handler(self))
        self.port = self.server.server_address[1]
        self.cookie = f"busqueda_{self.port}"
        failures.install_thread_hook()
        try:
            self.caso_auto.after_scheduled()  # a daily search that finished while the app was closed
        except Exception as exc:
            failures.record("Caso listo", exc)
        return self.server

    def shutdown_soon(self):
        if self.server is None:  # TERM before the listener exists: nothing to shut down, just leave
            raise SystemExit(0)
        threading.Thread(target=self.server.shutdown, daemon=True).start()


def make_handler(app):
    jobs = llm_jobs.Jobs(app.lock)
    bank_views = bank_ui.Views(lambda key: core.find_row(key, app.targets_path), core._today)
    recording_views = recordings_ui.Views(app, lambda key: core.find_row(key, app.targets_path), core._today, jobs)
    referral_views = referrals_ui.Views(
        lambda: db_rows("SELECT key, company, title, status, score, rec FROM opportunities"),
        lambda: app.targets_path, core._today)
    fit_views = fit_ui.Views(app.lock, _hidden, app.fit_run)
    compare_views = cv_compare_ui.Views(app)
    def result(row):
        if not row.get("jd_path"):
            raise ValueError("Falta la descripción de la vacante; pégala antes de continuar.")
        return core.score_row(row, triage.load_profiles())[1]

    def likely(row):
        try:
            return drafting.likely_questions(row)
        except (ValueError, OSError, KeyError):
            return []

    prep_views = prep_ui.Views(lambda key: core.find_row(key, app.targets_path), core._today, result, likely, jobs,
                               lambda: app.capture_client_factory())
    rehearsal_views = ensayo_ui.Views(app, lambda key: core.find_row(key, app.targets_path), core._today, prep_views.assemble, roles=core.in_progress)
    prep_views.rehearsal = rehearsal_views
    offer_views = oferta_ui.Views(app)
    mail_process_views = correo_proceso_ui.Views(app)
    draft_views = drafting_ui.Views(lambda key: core.find_row(key, app.targets_path), core._today, result, workflow.history, jobs)
    cv_views = cv_ui.Views(lambda key: core.find_row(key, app.targets_path), core._today, result, jobs)
    por_enviar_views = por_enviar_ui.Views(
        app, lambda: [r["key"] for r in db_rows("SELECT key, status FROM opportunities") if r.get("status") in prefill.PREPARING],
        lambda key: core.find_row(key, app.targets_path), core._today, result, workflow.history, jobs, lambda: app.targets_path)
    prefill_views = prefill_ui.Views(app, lambda: db_rows("SELECT key, url, status, company, title FROM opportunities"),
                                     _sources, lambda key: core.find_row(key, app.targets_path), core._today, result)
    form_window_views = formulario_ui.Views(app, prefill_views)
    portal_views = portales_ui.Views(app, prefill_views)
    portal_views.form = form_window_views
    form_window_views.portals = portal_views
    prefill_views.portals = portal_views
    sending_views = envio_ui.Views(app, prefill_views, lambda: db_rows("SELECT id, key, choice, reason, against FROM app_decisions ORDER BY id"))
    form_window_views.sending = sending_views
    standing_views = respuestas_fijas_ui.Views(app, prefill_views)
    caso_views = caso_ui.Views(app)
    copilot_views = copiloto_ui.Views(app, prep_views)
    home_views = home_ui.Views(app, prep_views)
    decidir_views = decidir_ui.Views(app)
    intake_views = intake_ui.Views(app, jobs)
    vacante_views = vacante_ui.Views(app, draft_views, jobs)
    historial_views = historial_ui.Views(app)
    agent_views = agente_tarjeta_ui.Views(app)
    form_agent_views = agente_formulario_ui.Views(app)
    home_lanes = inicio_ui.Views(app, copilot_views, vacante_views.move_stage)
    preparando_views = preparando_ui.Views(app, por_enviar_views)
    preparando_views.form = form_window_views
    home_lanes.preparando = preparando_views
    vacante_views.preparando = preparando_views
    documents_views = documents_ui.Views(app)
    settings_views = settings_ui.Views(app)
    datos_views = datos_ui.Views(app)
    sources_views = sources_ui.Views(app)
    gmail_guide_views = gmail_guide_ui.Views(app)
    phone_guide_views = phone_guide_ui.Views(app)
    fit_review_views = fit_review_ui.Views(app)
    profile_views = profile_ui.Views(app, fit_review_views)
    survey_views = survey_ui.Views(app, jobs)
    memoria_views = memoria_ui.Views(app)
    publico_views = perfil_publico_ui.Views(app)
    phone_views = phone_ui.Views(app, share=prefill_views.share)

    # Every screen declares its own routes and marks (tooling/rutas.py); the table only gathers them, and a route
    # declared twice by two screens stops the app from starting.
    app_routes = [rutas.Route("GET", "/entrar", lambda h: h.entrar(h.q), before_session=True)]
    table = rutas.Table([
        ("app", app_routes), ("llm_jobs", jobs.routes()), ("recordings_ui", recording_views.routes()),
        ("bank_ui", bank_views.routes()), ("ensayo_ui", rehearsal_views.routes()), ("prep_ui", prep_views.routes()),
        ("oferta_ui", offer_views.routes()), ("correo_proceso_ui", mail_process_views.routes()), ("drafting_ui", draft_views.routes()), ("cv_ui", cv_views.routes()),
        ("por_enviar_ui", por_enviar_views.routes()), ("preparando_ui", preparando_views.routes()), ("prefill_ui", prefill_views.routes()),
        ("formulario_ui", form_window_views.routes()), ("portales_ui", portal_views.routes()), ("envio_ui", sending_views.routes()), ("respuestas_fijas_ui", standing_views.routes()), ("caso_ui", caso_views.routes()), ("home_ui", home_views.routes()),
        ("decidir_ui", decidir_views.routes()), ("intake_ui", intake_views.routes()), ("vacante_ui", vacante_views.routes()),
        ("historial_ui", historial_views.routes()), ("agente_tarjeta_ui", agent_views.routes()), ("agente_formulario_ui", form_agent_views.routes()), ("inicio_ui", home_lanes.routes()),
        ("documents_ui", documents_views.routes()), ("settings_ui", settings_views.routes()), ("datos_ui", datos_views.routes()),
        ("sources_ui", sources_views.routes()), ("gmail_guide_ui", gmail_guide_views.routes()),
        ("phone_guide_ui", phone_guide_views.routes()), ("fit_review_ui", fit_review_views.routes()),
        ("profile_ui", profile_views.routes()), ("survey_ui", survey_views.routes()), ("memoria_ui", memoria_views.routes()),
        ("perfil_publico_ui", publico_views.routes()), ("phone_ui", phone_views.routes()),
        ("referrals_ui", referral_views.routes()), ("fit_ui", fit_views.routes()), ("cv_compare_ui", compare_views.routes()),
    ])

    class Handler(http.server.BaseHTTPRequestHandler):
        GET: dict  # both route tables are set on the class once the app's routes are assembled, below
        POST: dict
        routes: object
        server_version = "busqueda"
        sys_version = ""
        timeout = SOCKET_TIMEOUT  # applied to the socket in setup: per read, so a slow but moving upload is not cut

        def log_message(self, fmt, *args):
            # Request lines that carry a credential: /entrar and /emparejar (t, a one-time token) and Google's return
            # to / after «Conectar Gmail» (state, and code: single use, with a slash in it). Never log their values.
            sys.stderr.write("app: %s\n" % re.sub(r"([?&](?:t|state|code)=)[^&\s\"'#]+", r"\1…", fmt % args))

        # ---- plumbing ----
        def _send(self, status, body: str | bytes | BinaryIO = "", ctype="text/html; charset=utf-8", headers=()):
            data = body.encode("utf-8") if isinstance(body, str) else body
            self.responded = True
            size = len(data) if isinstance(data, bytes) else os.fstat(data.fileno()).st_size  # an open file is streamed
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(size))
            if not any(k.lower() == "cache-control" for k, _ in headers):
                self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            # same-origin, not no-referrer: under no-referrer Chrome sends Origin: null on
            # every form POST, which the Origin allow-list (rightly) refuses.
            self.send_header("Referrer-Policy", "same-origin")
            nonce = getattr(self, "nonce", "")
            self.send_header("Content-Security-Policy",
                             "default-src 'none'; style-src 'unsafe-inline'; font-src 'self'; img-src 'self' data:; connect-src 'self'; media-src 'self'; manifest-src 'self'; "
                             f"script-src 'nonce-{nonce}'; form-action 'self'; frame-ancestors 'none'; "
                             "base-uri 'none'")
            for k, v in (*headers, *getattr(self, "set_cookies", ())):
                self.send_header(k, v)
            self.end_headers()
            if self.command != "HEAD":
                if not isinstance(data, bytes):
                    # A file answer can stream for longer than SOCKET_TIMEOUT while the reader pauses
                    # (the save panel stays open): the timeout bounds request reads, not this write.
                    self.connection.settimeout(None)
                    shutil.copyfileobj(data, self.wfile)
                else:
                    self.wfile.write(data)

        def _redirect(self, location, headers=()):
            self._send(303, "", headers=[("Location", location), *headers])

        def _plain(self, status, text):
            """An error or notice with a title, a way back to Oportunidades and, inside a session, the usual menu."""
            title = ERROR_TITLES.get(status, "Aviso")
            if status == 404:
                body = empty_html("/", title, f"{text} Vuelve a Oportunidades para seguir.",
                                  ("/", "Volver a Oportunidades"), heading="h1")
            else:
                back = '<p><a class="btn t" href="/">Volver a Oportunidades</a></p>'
                body = f"<h1>{_e(title)}</h1><p class=sub>{_e(text)}</p>{back}"
            if getattr(self, "sess", None) is not None:
                return self.page("/", title, body, status=status)
            self._send(status, f"<!doctype html><html lang=es><head><meta charset=utf-8>"
                               f"<meta name=viewport content=\"width=device-width,initial-scale=1\">"
                               f"<title>{_e(title)} — Hunter</title><style>{CSS}</style></head>"
                               f"<body><main>{body}</main></body></html>")

        def focus(self, title, bar, body, css="", script=""):
            """Full screen without the general navigation; `bar` carries the exit (interview mode, prep_ui)."""
            kind, text = (self.sess or {}).get("flash") or (None, "")
            if kind and self.sess is not None:
                self.sess["flash"] = None
            flash = f"<p class=\"flash {'err' if kind == 'err' else ''}\">{_e(text)}</p>" if kind else ""
            self._send(200, f"<!doctype html><html lang=es><head><meta charset=utf-8>"
                            f"<meta name=viewport content=\"width=device-width,initial-scale=1\">"
                            f"<title>{_e(title)} — Hunter</title>{HEAD_ICONS}<style>{CSS}{css}</style></head><body class=focus>"
                            f"<main>{bar}{flash}{body}</main><script nonce=\"{self.nonce}\">{GUARD_SCRIPT + script}</script></body></html>")

        def _host_ok(self):
            return self.headers.get("Host", "") in phone.allowed_hosts(app.phone_cfg(), app.port)

        def _cookie(self, name):
            c = http.cookies.SimpleCookie()
            try:
                c.load(self.headers.get("Cookie", ""))
            except http.cookies.CookieError:
                return ""
            return c[name].value if name in c else ""

        def _session(self):
            sid = self._cookie(app.cookie)
            return (sid, app.sessions[sid]) if sid in app.sessions else (None, None)

        def send_error(self, code, message=None, explain=None):
            # The standard library's own 400/501 pages: answer them through _plain so they carry
            # the same security headers as every other response.
            self.close_connection = True
            self._plain(code, "Esa petición no la entiendo; recarga la página e inténtalo de nuevo.")

        def _form(self):
            n = uploads.read_length(self, MAX_BODY, name="El formulario", allow_empty=True,
                                    too_big="El formulario es demasiado grande; quita texto e inténtalo de nuevo.")
            raw = self.rfile.read(n).decode("utf-8", errors="replace")
            return {k: v[0] for k, v in urllib.parse.parse_qs(raw, keep_blank_values=True).items()}

        def _flash(self, kind, text):
            if self.sess is not None:
                self.sess["flash"] = (kind, text)

        def _back(self, form, default="/"):
            v = form.get("volver") or default
            return v if re.match(r"^/[A-Za-z0-9/_?=&%.-]*$", v) and not v.startswith("//") else default

        # ---- dispatch ----
        def do_GET(self):
            self._dispatch("GET")

        def do_POST(self):
            self._dispatch("POST")

        def _dispatch(self, method):
            self.nonce = secrets.token_urlsafe(16)
            self.responded = False
            self.set_cookies = []
            self.body_taken = False  # uploads.read_length sets it: from then on the handler reads its own body
            try:
                return self._route(method)
            except (Exception, SystemExit) as error:  # SystemExit too: library code may call sys.exit
                self.close_connection = True
                if isinstance(error, ConnectionError):  # the other side left; nothing to record or answer
                    return None
                failures.record(failures.route(self), error)
                if self.responded:
                    return None
                try:
                    self._plain(500, FAILURE_TEXT)
                except (Exception, SystemExit) as again:
                    if not self.responded:
                        failures.record(failures.route(self), again)
                        self._send(500, f"<!doctype html><meta charset=utf-8><title>Algo falló — Hunter</title><p>{_e(FAILURE_TEXT)}</p>")
            finally:
                uploads.discard_unread(self)  # outside the app lock: draining a refused body may wait on the client

        def _route(self, method):
            if not self._host_ok():
                return self._plain(403, "Esta app solo responde en 127.0.0.1.")
            u = urllib.parse.urlsplit(self.path)
            q = {k: v[0] for k, v in urllib.parse.parse_qs(u.query).items()}
            self.q = q
            self.route_path = u.path
            fonts = {
                "/assets/fonts/spacegrotesk-latin.woff2": "spacegrotesk-latin.woff2",
                "/assets/fonts/jetbrainsmono-normal-latin.woff2": "jetbrainsmono-normal-latin.woff2",
            }
            if method == "GET" and u.path.startswith("/assets/fonts/"):
                name = fonts.get(u.path)
                if name is None:
                    return self._plain(404, "No existe ese archivo.")
                with open(os.path.join(os.path.dirname(__file__), "fonts", name), "rb") as font:
                    return self._send(200, font.read(), "font/woff2", [("Cache-Control", "public, max-age=31536000")])
            if method == "GET" and u.path.startswith(ICON_PATH):
                name = u.path[len(ICON_PATH):]
                if name not in icono.SERVIDOS:
                    return self._plain(404, "No existe ese archivo.")
                return self._send(200, icono.servido(name), "image/png", [("Cache-Control", "public, max-age=86400")])
            if method == "GET" and u.path == "/manifest.webmanifest":
                return self._send(200, json.dumps(icono.manifiesto(ICON_PATH, PHONE_COLORS["background_color"], PHONE_COLORS["theme_color"])), "application/manifest+json")
            pre = table.before(method, u.path)
            if pre is not None:
                # Answered without a browser session: the entry link, pairing, the iPhone API, the form window
                # (its launcher credential) and the Chrome extension (its paired token). Each screen declares its own.
                self.sess = None
                return pre.fn(self)
            if method == "GET" and u.path == "/" and q.get("state") in app.oauth:
                return sources_views.gmail_callback(self, q)
            self.sid, self.sess = self._session()
            phone_views.session(self)
            if self.sess is None:
                if method == "GET" and u.path == "/capturar":
                    # Strict cookies do not accompany the first cross-site
                    # bookmarklet navigation. A same-site click recovers the
                    # existing session without weakening the cookie policy.
                    return self._send(403, '<!doctype html><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">'
                                      f'<style>{CSS}</style><main><h1>Mandar una vacante</h1>'
                                      '<p>Este navegador no tiene sesión de Hunter. En la ventana de Hunter, abre <b>Mandar vacante</b> y pulsa <b>Abrir Hunter en mi navegador</b>; luego continúa aquí, tu enlace sigue precargado.</p>'
                                      f'<a class=btn href="{_e(self.path)}">Continuar con mi sesión</a></main>')
                if method == "GET" and phone_views.on_tailnet(self):
                    return phone_views.page(self)
                return self._plain(403, "Este navegador no tiene sesión de Hunter. Ábrela desde la ventana de Hunter (Mandar vacante → Abrir Hunter en mi navegador) o con tooling/app.sh abrir.")
            route = table.session(method, u.path)
            if route is None:
                return self._plain(404, "No existe esa pantalla.")
            fn = route.fn
            if u.path in ("/bienvenida", "/ajustes"): filevault.warm()  # read before the app lock, never under it
            if u.path.startswith("/ajustes/claude"):
                claude_code.warm_status()  # `claude auth status` is read here, before the app lock, never under it
            if method == "POST" and route.upload is not None:
                origin = self.headers.get("Origin")
                if (not tokens_match(self.headers.get("X-CSRF-Token", ""), self.sess["csrf"])
                        or (origin and origin not in phone.allowed_origins(app.phone_cfg(), app.port))):
                    return self._plain(403, "Formulario vencido; recarga antes de subir audio.")
                # The body is spooled to a scratch file BEFORE the lock, so a stalled upload never
                # freezes every screen; the handler reads that file unchanged and it is deleted after.
                try:
                    body = uploads.spool(self, route.upload, allow_empty=route.upload_empty)
                except uploads.TooBig as e:
                    return self._send(413, json.dumps({"error": str(e)}, ensure_ascii=False), "application/json")
                except ValueError as e:
                    self.close_connection = True
                    return self._send(400, json.dumps({"error": str(e)}, ensure_ascii=False), "application/json")
                except (TimeoutError, ConnectionError):
                    self.close_connection = True  # a stalled or cut upload: no answer is possible
                    return None
                except OSError as e:  # the scratch file itself failed: record it and say so
                    self.close_connection = True
                    failures.record(failures.route(self), e)
                    return self._send(400, json.dumps({"error": "No se pudo leer el archivo; inténtalo de nuevo."},
                                                      ensure_ascii=False), "application/json")
                real_rfile = self.rfile
                self.rfile = body
                try:
                    with app.lock:
                        return fn(self)
                finally:
                    self.rfile = real_rfile
                    body.close()
            if method == "POST":
                try:
                    form = self._form()
                except uploads.TooBig as e:
                    return self._plain(413, str(e))
                except ValueError as e:
                    return self._plain(400, str(e))
                origin = self.headers.get("Origin")
                if (not tokens_match(form.get("csrf", ""), self.sess["csrf"])
                        or (origin and origin not in phone.allowed_origins(app.phone_cfg(), app.port))):
                    return self._plain(403, "Formulario vencido: recarga la página e inténtalo de nuevo.")
                if route.mac_only is not None and self.sess.get("via") == "phone":
                    return self._plain(403, route.mac_only)
                # An "own" route takes its own short scopes (the Keychain, the window program, a model call): an
                # outer lock here would keep every page waiting during it.
                if route.lock == "own":
                    return fn(self, form)
                with app.lock:
                    return fn(self, form)
            if route.lock == "own":
                # The Keychain, the window program and `say` can wait on a dialog or a process: these lock only their own reads.
                return fn(self)
            with app.lock:
                workflow.auto_close(core._today())
                workflow.return_holds(core._today())
                offer_views.sweep()
                # One snapshot of the pending rows per request; re-read only if
                # expiring changed it. Screens reuse it through self.pending.
                self.pending = core.undispositioned(app.targets_path)
                if workflow.expire_missing(self.pending, core._today()):
                    self.pending = core.undispositioned(app.targets_path)
                return fn(self)

        # ---- entry ----
        def entrar(self, q):
            # Entry links are Mac-local: a tailnet Host (the phone) never trades one for a Mac session.
            token = q.get("t", "")
            if self.headers.get("Host", "") not in (f"127.0.0.1:{app.port}", f"localhost:{app.port}") \
                    or not app.redeem_entry(token):
                return self._plain(403, "Ese enlace ya se usó o venció. Abre Hunter desde su icono, o pide otro en la ventana: Mandar vacante → Abrir Hunter en mi navegador.")
            sid = app.new_session()
            cookie = f"{app.cookie}={sid}; HttpOnly; SameSite=Strict; Path=/"
            self._redirect("/", headers=[("Set-Cookie", cookie)])

        # ---- phone pairing ----
        # ---- layout ----
        def page(self, active, title, body, status=200, script="", parent=None):
            section = SECTION.get(active, active)
            sess = self.sess or {}
            if active != "/" and "screen-eyebrow" not in body and "<h1" in body:
                label = SCREEN_LABEL.get(section or "") or SCREEN_LABEL.get(active) or title
                body = body.replace("<h1", f'<p class=screen-eyebrow>{_e(label)}</p><h1', 1)
            if parent:
                body = f'<p class=parent-link><a href="{_e(parent[0])}">‹ {_e(parent[1])}</a></p>' + body
            flash = ""
            if self.sess and self.sess.get("flash"):
                kind, text = self.sess["flash"]
                self.sess["flash"] = None
                flash = f"<p class=\"flash {'err' if kind == 'err' else ''}\">{_e(text)}</p>"
            views = SUBVIEWS.get(section or "")
            counts = self._view_counts(section)
            lane = LANE_OF.get(active, active)

            def current(href, on):
                return " aria-current=page" if href == on else ""

            def moment(href, label):
                sub = ""
                if views and href == section:
                    sub = "<div class=views>" + "".join(
                        f"<a{current(to, lane)} href=\"{to}\">{name}"
                        f"{f'<span class=n>{counts[to]}</span>' if to in counts else ''}</a>" for to, name in views[1]) + "</div>"
                return f"<a{current(href, section)} href=\"{href}\">{NAV_ICONS[href]}{_e(label)}</a>{sub}"
            links = "".join(moment(href, label) for href, label in NAV)
            gm = gmail_alerts.shown_state(app.gmail_state)
            st, done = app.search.status, app.search.last()
            # No-break spaces keep «hoy, 14:53» or «el 2 mar 2025, 14:53» whole on one line of the narrow sidebar.
            when = done and f"{day_words(done['finished_on'], core._today())}, {done['finished']}".replace(" ", "\u00a0")
            last = "Buscando…" if st["running"] else f"Última búsqueda: {when}" if done else ""
            dot, gmail = (("", "conectado") if gm.get("connected") else (" consider", "por reconectar")
                          if gm.get("needs_reconnect") else (" idle", "sin conectar"))
            foot = (f"<div class=foot>{f'<p>{_e(last)}</p>' if last else ''}"
                    f"<p><span class=\"dot{dot}\"></span>Gmail {gmail}</p>"
                    f"<a{current('/ajustes', section)} href=/ajustes>{ICON_GEAR}Ajustes</a></div>")
            add = f"<a class=add{current('/capturar', section)} href=/capturar data-sheet=mandar>{ICON_PLUS}Mandar vacante</a>"
            sheet = ("" if section == "/capturar" else
                     "<dialog id=mandar class=sheet aria-labelledby=mandar-t><div class=sheet-head>"
                     "<h2 id=mandar-t>Mandar una vacante</h2><form method=dialog><button>Cerrar</button></form></div>"
                     f"{capture_form_html(sess['csrf'], {}, '', 'sheet')}"
                     "<p><a href=/capturar>Desde el navegador o por correo</a> · <a href=/capturar#proceso>Un proceso que ya llevas</a></p></dialog>")
            # The phone has no sidebar, so a moment's views are one segmented control on each of them, and on the
            # moment's own page when that is the first view (Proceso, Historial); a parent page hides it.
            library = ""
            if views and not parent and (active != section or section == views[1][0][0]):
                library = ("<div class=views-row>" + segmented_html(views[0], [(to, name, counts.get(to)) for to, name in views[1]], lane,
                                                                    cls="segmented views") + "</div>")
            # With scripts on, the home follows a running search itself (inicio_ui.SEARCH_SCRIPT).
            home = active.split("?")[0] == "/"
            refresh = "<noscript><meta http-equiv=refresh content=5></noscript>" if st["running"] and home and status == 200 else ""
            job = sess.get('llm_job')
            claude_link = ('<p><a href=/claude>' + _e(job['label'] if job['running'] else 'Ver resultado de Claude') + '</a></p>') if job and not getattr(self, 'quiet_claude_link', False) else ''
            if parent:
                script += ('const fitTitle = () => document.querySelectorAll(".topbar .top-title").forEach(t => {'
                           ' t.hidden = false; t.hidden = t.scrollWidth > t.clientWidth; });'
                           'fitTitle(); document.fonts && document.fonts.ready.then(fitTitle);')
            plus = (f'<a class=icon href=/capturar data-sheet=mandar aria-label="Mandar vacante"'
                    f'{current("/capturar", section)}>{ICON_PLUS}</a>')
            gear = f'<a class=icon href=/ajustes aria-label=Ajustes{current("/ajustes", section)}>{ICON_GEAR}</a>'
            topbar = (f'<header class="topbar has-parent"><a class=back href="{_e(parent[0])}">‹ {_e(parent[1])}</a>'
                      f'<b class=top-title>{_e(title)}</b><span class=top-act>{plus}{gear}</span></header>') if parent else \
                     f'<header class=topbar><span class=logo>{BRAND_MARK}Hunter</span>{plus}{gear}</header>'
            self._send(status, f"<!doctype html><html lang=es><head><meta charset=utf-8>"
                            f"<meta name=viewport content=\"width=device-width,initial-scale=1\">{refresh}"
                            f"<title>{_e(title)} — Hunter</title>{HEAD_ICONS}<style>{CSS}</style></head><body>"
                            f"<a class=skip href=#contenido>Saltar al contenido</a>"
                            f"<div class=app><nav class=side aria-label=Principal><div class=logo>{BRAND_MARK}Hunter</div>{add}{links}{foot}</nav>"
                            f"{topbar}"
                            f"<main id=contenido tabindex=-1>{library}{flash}{claude_link}{body}</main></div>"
                            f"<nav class=mobile-tabs aria-label=Pestañas>"
                            + "".join(f'<a{current(href, section)} href="{href}">{NAV_ICONS[href]}<span>{label}</span></a>' for href, label in NAV)
                            + f"</nav>{sheet}<script nonce=\"{self.nonce}\">{COPY_SCRIPT + GUARD_SCRIPT + SHEET_SCRIPT + VIEWS_SCRIPT + UNDO_STAGE_SCRIPT + recordings_ui.SCRIPT + uploads.SCRIPT + uploads.CARPETA_SCRIPT + sources_ui.GMAIL_RETURN_SCRIPT + script}</script></body></html>")

        def _view_counts(self, section):
            """How many items each view of Biblioteca holds, by route: what the frame draws beside its name. The
            lanes of Oportunidades carry none. The screen that already listed one hands it in through `self.counts`."""
            counts = dict(getattr(self, "counts", None) or {})
            if section == "/biblioteca" and not counts:
                with app.lock:
                    counts = home_views.library_counts()
            return counts

        def _profiles(self):
            return triage.load_profiles()

        def _schedule_status(self):
            try:
                state = app.schedule.status()
                label = {"on": "Cada mañana · 06:30", "off": "Búsqueda diaria apagada",
                         "unloaded": "Horario guardado, sin activar"}[state]
                return state, label
            except (OSError, ValueError) as e:
                return "error", str(e)

        def _gmail_reconnect(self):
            if not gmail_alerts.shown_state(app.gmail_state).get("needs_reconnect"):
                return ""
            return ("<p class=warn><b>Reconecta Gmail.</b> Google cerró el acceso de Hunter a tu Gmail; la lectura de "
                    "alertas queda en pausa hasta que reconectes. Si Google lo cierra cada 7 días, "
                    f"<a href=/gmail/guia>así lo evitas</a>. {sources_ui.connect_link(self, app, 'Reconecta Gmail', 't')}</p>")

        def _example_warning(self):
            if private_profiles():
                return ""
            link = "/bienvenida" if "/bienvenida" in self.GET else "/perfil"
            return (f"<p class=warn>Calificando con el perfil de <b>ejemplo</b>. "
                    f"<a href=\"{link}\">Crea tu perfil</a> para que los puntajes sean tuyos.</p>")


    Handler.GET, Handler.POST = table.pages("GET"), table.pages("POST")
    Handler.routes = table  # the assembled routes with their marks (tests/test_app_route_marks.py)
    return Handler


def main(argv=None):
    ap = argparse.ArgumentParser(prog="app.py", description="The local job-search app (127.0.0.1 only).")
    ap.add_argument("--app", action="store_true", help="marker so tooling/app.sh recognizes this process")
    ap.add_argument("--puerto", type=int, default=int(os.environ.get("BUSQUEDA_PUERTO") or PORT))
    ap.add_argument("--entrada", required=True, help="file where the one-time entry token is written")
    a = ap.parse_args(argv)
    app = App(a.puerto, a.entrada)
    # Handlers before the listener exists: a launcher that sees us listening may signal at once, and
    # SIGUSR2 without a handler would end the process. Minting early is harmless; the link only works
    # once serve() answers.
    signal.signal(signal.SIGUSR2, lambda *_: app.mint_entry())
    signal.signal(signal.SIGTERM, lambda *_: app.shutdown_soon())
    from tooling import documents
    try:
        paquete.sync_extension()
    except OSError as e:
        print(f"app: no pude actualizar la copia de la extensión: {e}", file=sys.stderr)
    try:
        with app.lock:
            datos_zip.recuperar(app.data_root)  # an import cut short by a crash is undone before anything reads the folders
    except OSError as e:
        print(f"app: no pude deshacer una importación a medias: {e}", file=sys.stderr)
    documents.VENTANA_ARCHIVO = os.path.join(os.path.dirname(os.path.abspath(a.entrada)), "ventana")
    try:
        server = app.serve()
    except OSError as e:
        print(f"app: cannot listen on 127.0.0.1:{a.puerto}: {e}", file=sys.stderr)
        return 1
    app.mint_entry()
    print(f"app: listening on http://127.0.0.1:{app.port}/ (entry link in {a.entrada})", file=sys.stderr)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        try:
            os.remove(a.entrada)
        except OSError:
            pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
