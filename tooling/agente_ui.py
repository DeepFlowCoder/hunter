"""Tu copiloto, the tab: a chat with an agent that reads through closed lookups and proposes cards that already exist.

`Views` is built and routed in app.make_handler. The answer arrives whole, with the lookups it made and the exact
text each returned; the ripples show the four states (rest, listening, looking up, done). The model and the provider
are chosen per use in Ajustes → Claude y gastos, never here: the tab names them and links there. Every button on a
proposed card is the one its own screen already has; the copilot sends nothing.
"""
import json
import re
import threading
import time

try:
    import agente
    import agente_key
    import app_core as core
    import applications
    import bank
    import cards_html
    import claude_code
    import copiloto
    import datos
    import decision_cards
    import decision_cards_html
    import discover
    import documents
    import failures
    import flow_html
    import funnel_metrics
    import linkedin_connections
    import mail_replies
    import outreach
    import pipeline_db
    import providers
    import second_reader as sr
    import vocabulario
    import ui_text
    import workflow
    from app_core import db_rows
    from conversacion import find_roles
    from ui_base import _e, _hidden, head_html
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling import (agente, agente_key, app_core as core, applications, bank, cards_html, claude_code, copiloto,
                         datos, decision_cards, decision_cards_html, discover, documents, failures, flow_html, funnel_metrics,
                         linkedin_connections, mail_replies, outreach, pipeline_db, providers, second_reader as sr, ui_text, vocabulario, workflow)
    from tooling.app_core import db_rows
    from tooling.conversacion import find_roles
    from tooling.ui_base import _e, _hidden, head_html

ROUTE = "/copiloto"
STATUS_TTL = 60
REAP_SECONDS = 60
_LABEL = re.compile(r"[Vv]acante [A-Z]{1,2}\b|[Pp]ersona \d+")
_status = {"at": 0.0, "value": None}
_probe = threading.Lock()  # one `claude auth status` at a time, never under the app lock

# The ripples are the approved drawing: a dot and four rings, one pass per step. Each ring moves to the place of the next, so a
# pass ends on the resting picture and a page refresh never jumps. Rest is one slow pass every 6 s, listening the same pass
# in reverse, looking one 1 s pass per lookup (--n). Reduced motion keeps the rings still; the state is in the text below.
CSS = """
.copilot h1{margin-bottom:var(--sp-2)}
.copilot .mark{display:block;width:144px;height:144px;margin:var(--sp-2) auto}
.copilot.empty .mark{width:200px;height:200px}
.mark *{transform-box:fill-box;transform-origin:center}
.mark .halo,.mark .dot{fill:var(--bar)}.mark .halo{opacity:.1}
.mark .o{fill:none;stroke:var(--bar);stroke-width:2;vector-effect:non-scaling-stroke}
.mark .o{transform:scale(var(--s,1));opacity:var(--r)}
.mark .o0{--s:.45;--r:0;--z:1;--q:.85}.mark .o1{--r:.85;--z:1.6;--q:.55}.mark .o2{--r:.55;--z:1.375;--q:.3}
.mark .o3{--r:.3;--z:1.273;--q:.14}.mark .o4{--r:.14;--z:1.214;--q:0}
.mark[data-s=rest] .o{animation:ola-rest 6s ease-in-out infinite}
.mark[data-s=listening] .dot{transform:scale(1.2)}
.mark[data-s=listening] .o{animation:ola 2s ease-in-out 1 reverse}
.mark.play .o{animation:ola 1s ease-in-out 1}
.mark.play .dot{animation:gota 1s ease-in-out 1}
@keyframes ola{to{transform:scale(var(--z));opacity:var(--q)}}
@keyframes ola-rest{33%{transform:scale(var(--z));opacity:var(--q)}33.1%,100%{transform:scale(var(--s,1));opacity:var(--r)}}
@keyframes gota{30%{transform:scale(.78)}}
@media (prefers-reduced-motion:reduce){.mark .o,.mark .dot{animation:none!important}}
.ripple-note{text-align:center;color:var(--muted);margin:0 0 var(--sp-4);font-size:var(--t-sm)}
.lookups{list-style:none;display:flex;flex-wrap:wrap;gap:var(--sp-2);justify-content:center;padding:0;margin:0 0 var(--sp-4)}
.lookups li{background:var(--chip);color:var(--fg);border-radius:var(--r-2);padding:var(--sp-1) var(--sp-3);font-size:var(--t-sm)}
.turn{margin:0 0 var(--sp-5)}.turn .you{font-weight:600;margin:0 0 var(--sp-2)}
.turn .said{background:var(--card);border:1px solid var(--line);border-radius:var(--r-3);padding:var(--sp-3) var(--sp-4)}
.copilot form.ask{display:flex;gap:var(--sp-2);flex-wrap:wrap;margin:var(--sp-4) 0}
.copilot form.ask textarea{flex:1 1 240px;min-height:44px}
.copilot .suggested{display:flex;gap:var(--sp-2);flex-wrap:wrap;margin:0 0 var(--sp-4)}
.copilot .meta{color:var(--muted);font-size:var(--t-sm)}
"""
SCRIPT = """
const field = document.querySelector('[data-copilot-field]');
const mark = document.querySelector('.mark');
const note = document.querySelector('.ripple-note');
const LINES = %s;
function show(state) { mark.dataset.s = state; note.textContent = LINES[state]; }
if (field && mark && mark.dataset.s !== 'looking') {
  field.addEventListener('input', () => { mark.classList.remove('play'); show(field.value.trim() ? 'listening' : 'rest'); });
}
// Each lookup is played once, one pass and its name at a time, whatever the refreshes. The count already played belongs to
// the question that made it (data-q); the answer waits for the passes still owed, and the mark then rests.
if (mark) {
  const state = mark.dataset.s, q = mark.dataset.q;
  {
    const names = JSON.parse(mark.dataset.names || '[]');
    const same = sessionStorage.getItem('copilotQ') === q;
    let seen = same ? +(sessionStorage.getItem('copilotSeen') || 0) : (state === 'looking' ? 0 : names.length);
    sessionStorage.setItem('copilotQ', q); sessionStorage.setItem('copilotSeen', seen);
    const queue = names.slice(seen);
    const quiet = () => mark.dataset.s === 'listening';  // typing wins over any pass or timer still running
    const next = () => {
      if (quiet()) return;
      if (queue.length) {
        const name = queue.shift();
        sessionStorage.setItem('copilotSeen', ++seen);
        mark.classList.remove('play'); void mark.getBoundingClientRect(); mark.classList.add('play');
        note.textContent = 'Consulta ' + name + '…';
        setTimeout(next, 1000);
        return;
      }
      mark.classList.remove('play');
      if (state === 'looking') { setTimeout(() => location.reload(), 1000); return; }
      if (state === 'done') { show('done'); setTimeout(() => { if (!quiet()) show('rest'); }, 2500); }
      else show('rest');
    };
    next();
  }
}
"""
STATE_LINES = {"rest": "Pregúntame lo que quieras de tu búsqueda.", "listening": "Te escucho.",
               "looking": "Consultando tus datos…", "done": "Listo."}
_RINGS = ("<circle class=halo r=56 /><circle class=\"o o0\" r=20 /><circle class=\"o o1\" r=20 /><circle class=\"o o2\" r=32 />"
          "<circle class=\"o o3\" r=44 /><circle class=\"o o4\" r=56 /><circle class=dot r=9 />")


BLOCKED_LINES = {**STATE_LINES, "rest": "Ahora no puedo responder; abajo dice por qué."}


def _ripples(state, looked=(), question=0, lines=None):
    """The mark and its line of text, which is the state for a screen reader. `looked` are the lookups of the question in
    progress or just answered, in order: the page's script plays each one once, a pass and its name at a time."""
    rest = "done" if state == "done" else "rest"
    line = (lines or STATE_LINES)[state] if not (state == "looking" and looked) else f"Consulta {looked[-1]}…"
    names = f" data-names=\"{_e(json.dumps(list(looked), ensure_ascii=False))}\"" if looked else ""
    return (f"<svg class=mark viewBox=\"-70 -70 140 140\" data-s={state} data-rest={rest} data-q={question} "
            f"aria-hidden=true{names}>{_RINGS}</svg>"
            f"<p class=ripple-note role=status aria-live=polite>{_e(line)}</p>")


def _page(h, body, empty=False, lines=None):
    script = SCRIPT % json.dumps(lines or STATE_LINES, ensure_ascii=False)
    return h.page(ROUTE, "Tu copiloto", f"<div class=\"copilot{' empty' if empty else ''}\">{body}</div>"
                  f"<style>{CSS}</style><script nonce=\"{h.nonce}\">{script}</script>")


def claude_status():
    """The last `claude auth status`. It is read before the app lock is taken (`warm_status`), so a slow program never
    holds every other request; a cold cache is read here as a last resort."""
    if _status["value"] is None:
        warm_status()
    return _status["value"]


def warm_status():
    """Refresh the status when it is more than a minute old, on its own lock and never under the app lock.
    While the quota block stands nothing is sent, so the program is not asked about the account at all."""
    if claude_code.QUOTA_BLOCK:
        return
    if _status["value"] is not None and time.time() - _status["at"] <= STATUS_TTL:
        return
    with _probe:
        if _status["value"] is None or time.time() - _status["at"] > STATUS_TTL:
            value = claude_code.status()
            _status.update(at=time.time(), value=value)


def forget_status():
    _status["value"] = None


class Source:
    """The data a question's lookups read, taken once under the app lock when the question starts."""

    def __init__(self, views, h):
        app = views.app
        with app.lock:
            self.profiles_ = h._profiles()
            self.targets_path = app.targets_path
            self.candidates_, _ = core.queues(self.profiles_, app.targets_path, app.scores)
            fmap, sources, captured = pipeline_db.load_fmap(), core._sources(), core._captured_keys()
            # Enriched like every screen's rows: `jd_path` is only ever the role's own JD.md, never a raw column.
            self.rows = [core._enrich(r, fmap, sources, captured) for r in db_rows("SELECT * FROM opportunities")]
            self.hist = workflow.history()
            self.today = core._today()
            self.sit = views.copilot.situation(h, self.candidates_, self.rows, self.hist)
            # The same inputs as the Conversación's cards (answered mail, messages already sent), so a proposal never
            # offers a step the rules have already settled.
            self.saved = outreach.records()
            self.cards = decision_cards.build(self.sit, self.rows, self.hist, mail_replies.load_events(), self.saved)
            self.decisions = db_rows("SELECT key, day, choice, reason FROM app_decisions ORDER BY id")
        self.connections = linkedin_connections.load(targets_path=self.targets_path)
        try:
            self.mine = datos.current()
        except (OSError, ValueError):
            self.mine = {}

    def names(self):
        return [c["name"] for people in self.connections.by_company.values() for c in people]

    def own_names(self):
        """The person's own name, whole and by part, from Mis datos: it never leaves, whatever the text it sits in."""
        data = self.mine or {}
        return [str(data.get(k) or "").strip() for k in ("name", "first_name", "last_name")]

    def candidates(self):
        return self.candidates_

    def why(self, res):
        """The reason a role scored as it did, in wording Hunter wrote: the model's own reason and quotes stay on the Mac."""
        reason, caution = cards_html.why_parts(res)
        if (res.get("fit") or {}).get("status") in ("ok", "filtered"):
            caution = cards_html.caution_label(res)
        return (reason[:1].lower() + reason[1:] if reason else "") + (f"; ojo: {caution}" if caution else "")

    def _find(self, key):
        return next((r for r in [*self.candidates_, *self.rows] if r.get("key") == key), None)

    def current(self, row):
        """The role as it stands now, None when the search no longer has it: a label keeps the row it was given earlier in
        the visit, which may be a stage behind or gone."""
        return self._find(row.get("key"))

    def role(self, key):
        row = self._find(key)
        return (row, row.get("result")) if row else None

    def stage(self, row):
        status = row.get("status") or ""
        return workflow.STAGES.get(status) or copilot_stage(status)

    def criteria(self, res):
        if (res.get("fit") or {}).get("status") in ("ok", "filtered"):  # the score comes from the verified reading, not these fractions
            return f"puntaje por encaje con tus listas: {self.why(res) or 'sin detalle'}"
        fractions, top = res.get("fractions") or {}, res.get("dim_max") or {}
        return ", ".join(f"{cards_html.DIM_ES[k].lower()} {fractions[k]:.0f} de {top.get(k, 0):g}"
                         for k in cards_html.DIM_ES if k in fractions and k in top) or "sin desglose"

    def deadline(self, row):
        c = workflow.clock(row, self.hist, self.today)
        return f"Plazo de la etapa: {c['due'] or 'sin plazo'} ({c['age']} días en ella)" if c["age"] is not None else ""

    def in_progress(self):
        out = []
        for row in self.rows:
            if (row.get("status") or "") in workflow.STAGES:
                out.append((row, workflow.clock(row, self.hist, self.today)))
        return out

    def next_step(self, row, clock):
        """The step Proceso offers for this stage (`flow_html.next_step`), with the booked interview's day and the stage's
        normal pace, which is Hunter's own and never a date the company gave."""
        label, _ = flow_html.next_step(row, clock, self.hist, self.today, self.saved)
        booked = ""
        if clock.get("booking") and (row.get("status") or "") in workflow.INTERVIEWS:
            when, ahead = flow_html.interview_when(clock["booking"], self.today)
            booked = f" (entrevista {when})" if ahead else f" (la entrevista fue {when})"
        pace = f" (plazo normal de la etapa: {clock['due']})" if clock.get("due") else ""
        return f"{label}{booked}{pace}"

    def find(self, words):
        return find_roles(self.rows, words)

    def counts(self, shown=str):
        m = funnel_metrics.summarize(self.rows, self.hist)
        weeks = funnel_metrics.screen_by_week(self.rows, self.hist, self.today)
        lines = [f"Vacantes descubiertas: {m['discovered']}", f"Postuladas: {m['submitted']}",
                 f"Llegan a primera llamada: {ui_text.rate(m['screened'], m['submitted'])}",
                 "Etapas hoy: " + ", ".join(f"{k} {v}" for k, v in m["stages"].items())]
        lines += [f"Semana del {monday}: {sub} postuladas, {scr} con primera llamada" for monday, sub, scr in weeks]
        lines += [f"Tipo de puesto «{shown(lane)}»: {n} postuladas, {s} con primera llamada" for lane, (n, s) in m["by_lane"].items()]
        return "\n".join(lines)

    def history(self):
        by_key = {r["key"]: r for r in self.rows}
        recent = [h for h in self.hist if h.get("key") in by_key and h.get("op") not in workflow.AUTOMATIC][-24:]
        return [(h, by_key[h["key"]]) for h in reversed(recent)]

    def profiles(self):
        return self.profiles_

    def profile_facts(self, p, shown=str):
        """The profile's facts, each value the person typed passed through `shown` before it becomes text."""
        aim = p.get("aim") or {}
        geo = p.get("geography") or {}
        apply_at, floor = _thresholds(p)
        def many(items):
            return ", ".join(shown(str(i)) for i in items)
        facts = [f"objetivo {shown(str(aim['primary_target']))}" if aim.get("primary_target") else "",
                 f"nivel {many(aim['level'])}" if aim.get("level") else "",
                 f"lugares {many([*(geo.get('tier1') or []), *(geo.get('tier2') or [])])}"
                 if geo.get("tier1") or geo.get("tier2") else "",
                 f"títulos {many(titles)}" if (titles := (aim.get("title_points") or {})) else "",
                 f"niveles {many(levels)}" if (levels := ((p.get("seniority") or {}).get("points") or {})) else "",
                 f"postular desde {apply_at:g} de 100, considerar desde {floor:g}"]
        return [f for f in facts if f]

    def floor(self, p):
        """The minimum salary with the currency the profile itself holds, never one matched by amount from another record."""
        amount = (p.get("comp") or {}).get("hard_floor")
        currency = str((p.get("comp") or {}).get("currency") or "").upper()
        currency = currency if currency in vocabulario.CURRENCIES else ""  # a currency Hunter knows, never any three letters
        return (f"sueldo mínimo {amount:g} {currency} al año" if currency
                else f"sueldo mínimo {amount:g} al año (la moneda no está confirmada)")

    def contacts(self, company):
        """The people the person knows at a company: agente counts and labels them and reads each position only through
        `facts.position`; no name or position is read out."""
        return self.connections.for_role(company)

    # ---- free text, handed only to `facts`, which sends catalog facts and never a word of it
    def posting(self, row):
        """The role's own JD.md inside Opportunities, without its header; '' when it has none. The path comes from the
        enriched row of the same key, never from a raw column."""
        mine = next((r for r in self.rows if r.get("key") == row.get("key")), None) or {}
        if not mine.get("jd_path"):
            return ""
        try:
            text = applications._inside(mine["jd_path"], discover.OPPS_DIR).read_text(encoding="utf-8")
        except (OSError, ValueError):
            return ""
        return text.split("\n---\n", 1)[-1]

    def notes(self, row):
        mine = next((r for r in self.rows if r.get("key") == row.get("key")), None) or row
        return mine.get("notes_raw") or ""

    def reason(self, key, day, choice):
        """The reason saved with the person's decision on `key` (`choice` on `day`; the latest when no day is given)."""
        mine = [d for d in self.decisions if d["key"] == key and d["choice"] == choice and (not day or d["day"] == day)]
        return (mine[-1]["reason"] or "") if mine else ""

    def master_cv(self):
        try:
            return applications._inside(documents.CV_ROOT / "maestro.md", documents.CV_ROOT).read_text(encoding="utf-8")
        except (OSError, ValueError):
            return ""

    @staticmethod
    def bank():
        try:
            return bank.library()
        except (OSError, ValueError):
            return []

    @staticmethod
    def interview_stages():
        return workflow.INTERVIEWS

    CARD_KINDS = ("apply", "interview", "stuck", "sent", "reply")

    def card(self, key):
        """The decision card the rules already draw for this role, whatever its kind: it keeps its own buttons and gates."""
        mine = [c for c in self.cards if c["kind"] in self.CARD_KINDS and (c.get("row") or {}).get("key") == key]
        return min(mine, key=lambda c: self.CARD_KINDS.index(c["kind"]), default=None)


def _thresholds(profile):
    try:
        import triage
    except ImportError:  # pragma: no cover - exercised when imported as a package
        from tooling import triage
    return triage._thresholds(profile)


def copilot_stage(status):
    return {"Skipped": "Descartada", "Hold": "En pausa", "Ghosted": "Cerrada por silencio"}.get(status, status or "Por decidir")


class Views:
    def __init__(self, app, copilot_views, jobs):
        self.app, self.copilot, self.jobs = app, copilot_views, jobs
        self._reaper = None
        self._closed = threading.Event()

    # ---- what the person sees
    def tab(self, h):
        h.quiet_claude_link = True
        csrf = h.sess["csrf"]
        sel = sr.selection(agente.USE)
        provider = providers.PROVIDERS[sel["provider"]]
        uses_key = providers.uses_key(sel["provider"])
        if claude_code.QUOTA_BLOCK and not uses_key:  # from the first visit: nothing to turn on or sign in to for a chat that cannot answer
            return _page(h, self.blocked(sel), empty=True, lines=BLOCKED_LINES)
        if not agente.on(sel["provider"]) or (not uses_key and claude_status()["signed_in"]
                                              and agente.confirmed_account() != claude_status()["account"]):
            return _page(h, self.activation(h, sel), empty=True)
        thread = agente.thread_of(h.sess)
        status = None if uses_key else claude_status()
        working = thread.running
        today = core._today()
        turns = "".join(self._turn(h, t, today) for t in thread.turns)
        failure = f"<p class=\"flash err\">{_e(thread.error)}</p>" if thread.error else ""
        thread.error = ""
        pending = lookups = ""
        if working:
            pending = f"<div class=turn><p class=you>{_e(thread.pending)}</p><p class=hint>Consultando tus datos…</p></div>"
            lookups = ("<ul class=lookups>" + "".join(f"<li>Consultó {_e(n)}</li>" for n in thread.live) + "</ul>"
                       "<p class=meta><a class=\"btn t\" href=/copiloto>Ver si ya contestó</a></p>")
        last = thread.attempt
        state = "looking" if working else "done" if last["ok"] and thread.turns else "rest"
        looked, question = ((thread.live, thread.serial) if working else (last["lookups"], last["serial"]))
        question = f"{thread.id}-{question}"
        body = [head_html("Tu copiloto"), _ripples(state, looked, question), failure, turns, pending, lookups,
                self._failed(thread)]
        if status is not None and not (status["installed"] and status["signed_in"]):
            body.append(f"<p class=warn>{_e(status['detail'])}</p>")
        elif status is not None and status["blocked"]:
            body.append(f"<p class=warn>{_e(status['blocked'])}</p>")
        elif thread.full():
            body.append("<p>Esta conversación ya tiene seis vueltas o intentos. Empieza una nueva para seguir.</p>")
        elif status is not None and agente.used_today() >= agente.DAILY_QUESTIONS:
            body.append(f"<p>Hoy llegaste a las {agente.DAILY_QUESTIONS} preguntas del freno diario; vuelve mañana.</p>")
        elif not working:
            body.append(self._form(csrf, thread, agente.take_draft(h.sess)))
        body.append(self._footer(csrf, sel, provider, thread))
        _page(h, "".join(body), empty=not (thread.turns or working))

    def initial(self, sel):
        """(provider, model, saved): a saved choice for this use is kept; otherwise the plan with sonnet where Claude Code is
        installed (the tab then guides the sign-in if it is missing) and Anthropic with sonnet where it is not."""
        if sr.saved_choice(agente.USE):
            return sel["provider"], sel["model"], True
        status = claude_status()  # None while the quota block stands: the program is not asked anything then
        if status and status["installed"]:
            return "claude_plan", "sonnet", False
        return "anthropic", "claude-sonnet-5-5", False

    @staticmethod
    def blocked(sel):
        """The tab that cannot answer with the plan, told by the selection just read: no invitation to type."""
        provider = providers.PROVIDERS[sel["provider"]]
        uses = f"{provider['company']}, modelo {ui_model({'model': sel['model']})}"
        return (head_html("Tu copiloto") + _ripples("rest", lines=BLOCKED_LINES) +
                f"<div class=box><h2>Todavía no puede contestar</h2><p>{_e(claude_code.QUOTA_BLOCK)}</p>"
                f"<p class=hint>Ahora tiene elegido: {_e(uses)}. Lo cambias en "
                "<a href=/ajustes/claude>Ajustes → Claude y gastos</a>; con una clave de API sí contesta.</p></div>")

    def activation(self, h, sel):
        provider_id, model, _ = self.initial(sel)
        provider = providers.PROVIDERS[provider_id]
        plan = provider_id == "claude_plan"
        who = (f"{provider['company']}, con tu suscripción de Claude y el modelo {ui_model({'model': model})}, por medio de "
               "tu programa Claude Code" if plan else
               f"{provider['company']} ({provider['short']}), modelo {ui_model({'model': model})}, con tu clave de API")
        extra = "" if plan else (
            "<p class=hint>Tu clave se lee del Llavero solo cuando envías una pregunta. Cada pregunta gasta de tu presupuesto "
            "diario (el mismo de los demás usos de Hunter) y Hunter reserva su peor caso antes de enviar.</p>")
        status = claude_status() if plan else None
        blocked = "" if not plan or (status["signed_in"] and status["account"]) else (
            f"<p class=warn>{_e(status['detail'] if not status['signed_in'] else 'No pude identificar la cuenta de Claude Code con sesión; no puedes encenderlo hasta que pueda.')}</p>")
        key_form = (f"<form method=post action=/copiloto/activar>{_hidden(h.sess['csrf'])}"
                    f"<button class=\"btn p\">Encender Tu copiloto con {_e(provider['short'])}</button></form>")
        confirm = key_form if not plan else blocked or (
            f"<form method=post action=/copiloto/activar>{_hidden(h.sess['csrf'])}"
            "<p class=warn>Tu suscripción incluye un límite de uso. Si en tu cuenta de Claude está encendido el «uso "
            "adicional», Claude Code puede cobrarte créditos cuando ese límite se acaba, y Hunter no puede leer ese ajuste. "
            "Por eso solo lo enciendes si ya lo apagaste. La confirmación vale para la cuenta que tiene sesión ahora; "
            "si cambias de cuenta, la pido otra vez.</p>"
            "<label><input type=checkbox name=extra_off value=1 required> Confirmo que el uso adicional de mi cuenta de "
            "Claude está apagado.</label>"
            "<button class=\"btn p\">Encender Tu copiloto</button></form>")
        return (head_html("Tu copiloto") + _ripples("rest") +
                "<div class=box><h2>Antes de encenderlo</h2>"
                "<p>Un copiloto con quien hablas. Contesta tus preguntas consultando tus datos y te propone tarjetas; nunca "
                "envía nada por ti.</p><p><b>Lo que puede leer</b>, solo cuando una pregunta lo necesita: tus vacantes (empresa, puesto, "
                "ciudad), tu perfil de búsqueda con tu sueldo mínimo y su moneda, tus puntajes, etapas, fechas, conteos e "
                "historial de etapas y tus contactos solo como «persona 1».</p><p><b>De tus textos solo salen hechos de "
                "catálogo:</b> de los anuncios, tus notas, los motivos de tus decisiones, tu CV maestro, tus historias de "
                "entrevista y los puestos de tus contactos, Hunter saca con reglas fijas habilidades, temas, idiomas, "
                "modalidad, años de experiencia, sueldo publicado, motivo de descarte, tipo de puesto y cuántas historias "
                "cubren cada tema, con palabras de su propia lista, y nunca envía una palabra de esos textos; tus "
                "palabras tampoco: al modelo le llega una frase de Hunter por cada tema que nombras.</p><p><b>Lo que nunca sale:</b> correos, "
                "nombres de personas y grabaciones de entrevistas reales. Hunter reconoce los nombres de tus contactos y los tuyos. "
                f"Si tu pregunta no nombra un tema que Hunter conozca, te pide que la escribas de otra forma sin enviar nada.</p><p><b>Quién lo recibe:</b> {_e(who)}.</p>"
                f"<p class=hint>{_e(provider['policy'])}</p>{extra}"
                f"<p class=hint>Lo enciendes una vez; el texto exacto de cada envío queda a la vista y puedes apagarlo en "
                f"Ajustes → Claude y gastos.</p>{confirm}</div>")

    def _form(self, csrf, thread, draft):
        suggested = "".join(f"<button name=sugerida value={i} class=\"btn t\">{_e(q)}</button>"
                            for i, q in enumerate(copiloto.SUGGESTED))
        return (f"<form class=ask method=post action=/copiloto/enviar>{_hidden(csrf)}"
                f"<label class=visually-hidden for=pregunta>Tu pregunta</label>"
                f"<textarea id=pregunta name=pregunta rows=2 maxlength={agente.MAX_QUESTION} data-copilot-field "
                f"placeholder=\"Pregúntale a tu copiloto\">{_e(draft)}</textarea>"
                f"<button class=\"btn p\">Preguntar</button><div class=suggested>{suggested}</div></form>")

    @staticmethod
    def _receipt(sent, received, refused, uncertain=()):
        """The whole text Hunter built for the program (kept before it knows how much was read), then what each lookup returned, then the refusals returned in their place."""
        pre = "<pre style=\"white-space:pre-wrap\">"
        got = "".join(f"<h4>{_e(r['label'])}</h4>{pre}{_e(r['text'])}</pre>" for r in received)
        no = ("<h4>Respuestas de rechazo</h4>" + "".join(f"{pre}{_e(r['label'])}: {_e(r['text'])}</pre>" for r in refused)
              if refused else "")
        maybe = ("".join(f"<h4>{'Entrega incierta' if r.get('sent', True) else 'No enviado'}</h4><p class=hint>"
                         f"{_e(agente.UNCERTAIN if r.get('sent', True) else agente.NOT_SENT)}</p>"
                         f"{pre}{_e(r['label'])}: {_e(r['text'])}</pre>" for r in uncertain))
        return f"{pre}{_e(sent)}</pre>{got}{no}{maybe}"

    def _failed(self, thread):
        """Every attempt of this visit that started the program and did not end in an answer, newest first. The kept
        text is what Hunter tried to hand over in full; a failed attempt cannot show how much the model received."""
        out = ""
        for n, failed in enumerate(reversed(thread.failures)):
            out += (f"<details{' open' if n == 0 else ''}><summary>Lo que Hunter intentó entregar (intento fallido): "
                    f"{_e(failed['question'])}</summary>"
                    "<p class=hint>Hunter lanzó Claude Code e intentó entregarle este texto completo; no pudo confirmar cuánto alcanzó el modelo a leer; "
                    "lo que sigue es lo que devolvieron tus consultas:</p>"
                    f"{self._receipt(failed['sent'], failed['received'], failed.get('refused', ()), failed.get('uncertain', ()))}</details>")
        return out

    def _footer(self, csrf, sel, provider, thread):
        model = ui_model(sel)
        used = agente.used_today()
        if providers.uses_key(sel["provider"]):
            budget = sr.shown_usage()
            usage = ("No pude leer tu archivo de presupuesto; hasta que se pueda leer no se hará ninguna llamada."
                     if budget.get("unreadable") else
                     f"Hoy llevas ≈ US${budget['usd']:.2f} de US${budget['limit_usd']:.2f} de tu presupuesto diario.")
        else:
            usage = f"Hoy llevas {used} de {agente.DAILY_QUESTIONS} preguntas."
        new = (f"<form method=post action=/copiloto/nueva>{_hidden(csrf)}<button class=\"btn t\">Nueva conversación</button></form>"
               if thread.turns or thread.failures else "")
        return (f"<p class=meta>Sale de tu Mac la frase que Hunter arma por cada tema que nombras, las respuestas anteriores de esta "
                f"conversación (hasta {agente.MAX_TURNS} vueltas) y lo que devuelve cada consulta, sin correos ni los nombres que Hunter conoce; "
                f"lo recibe {_e(provider['company'])}. Usa {_e(provider['short'])} · {_e(model)}. "
                f"<a href=/ajustes/claude>Cambiarlo en Ajustes</a>. {_e(usage)}</p>{new}")

    def _turn(self, h, turn, today):
        labels = turn["labels"]
        names = {v["label"]: v for v in labels.vacancies.values()}

        def real(match):
            label = match.group(0)
            label = label[0].lower() + label[1:]
            if label in names:
                return (f"<a href=\"{agente.href(names[label]['row']['key'])}\"><b>{_e(names[label]['name'])}</b></a>")
            return f"<b>{_e(labels.people.get(label, label))}</b>"
        said = "".join(f"<p>{_LABEL.sub(real, _e(s))}</p>" for s in turn["sentences"]) or (
            "<p>Con lo que consulté no alcanza para responder eso. Prueba otra pregunta.</p>")
        dropped = (f"<p class=hint>Descarté {turn['dropped']} {'oración' if turn['dropped'] == 1 else 'oraciones'} con una "
                   "cifra o una etiqueta que no estaba en lo que consulté.</p>" if turn["dropped"] else "")
        used = ("<ul class=lookups>" + "".join(f"<li>Consultó {_e(n)}</li>" for n in turn["lookups"]) + "</ul>") if turn["lookups"] else ""
        asked = (f"<p class=hint>Hunter preguntó: {_e(turn['asked'])}</p>" if turn.get("asked") else "")
        proposals = ""
        for n, p in enumerate(turn["proposals"], 1):
            if p["kind"] == "card":
                proposals += decision_cards_html.card_html(p["card"], h.sess["csrf"], today, f"p{n}", h._profiles())
            else:
                proposals += f"<p><a class=\"btn t\" href=\"{_e(p['href'])}\">Ir a {_e(p['name'])}</a></p>"
        return (f"<div class=turn><p class=you>{_e(turn['question'])}</p><div class=said>{said}{dropped}</div>{asked}{used}{proposals}"
                f"<details><summary>{'Ver lo que preparó Hunter y su entrega' if turn.get('uncertain') else 'Ver lo que recibió el modelo'}</summary><p class=hint>Tu pregunta y estas consultas "
                f"como Hunter las preparó; cada bloque de abajo dice si se entregó, si no se envió o si no consta la entrega:</p>{self._receipt(turn['sent'], turn['received'], turn.get('refused', ()), turn.get('uncertain', ()))}</details></div>")

    # ---- what the person does
    def activar(self, h, form):
        try:
            with self.app.lock:
                provider, model, saved = self.initial(sr.selection(agente.USE))
                if providers.uses_key(provider):  # one yes for this company, after the screen that named what it receives
                    if not saved:
                        sr.set_selection(agente.USE, provider, model)
                    agente.set_key_consent(provider, True)
                    return h._redirect(ROUTE)
            if claude_code.QUOTA_BLOCK:  # no consent is saved and no provider changes for a chat that stays blocked
                h._flash("err", claude_code.QUOTA_BLOCK)
                return h._redirect(ROUTE)
            if form.get("extra_off") != "1":
                h._flash("err", "Para encender Tu copiloto confirma que el uso adicional de tu cuenta de Claude está apagado.")
                return h._redirect(ROUTE)
            with self.app.lock:
                provider, model, saved = self.initial(sr.selection(agente.USE))
                if provider != "claude_plan":
                    h._flash("err", "La elección de proveedor cambió; vuelve a abrir Tu copiloto.")
                    return h._redirect(ROUTE)
                account = claude_status()["account"]
                if not account:
                    h._flash("err", "No pude identificar la cuenta de Claude Code con sesión; no enciendo Tu copiloto.")
                    return h._redirect(ROUTE)
                if not saved:
                    sr.set_selection(agente.USE, provider, model)
                agente.set_activated(True, extra_off=True, account=account)
        except OSError as exc:
            h._flash("err", str(exc))
        h._redirect(ROUTE)

    def interruptor(self, h, form):
        """Switching off is one click; switching on is the activation screen, which names what is read and who receives it."""
        if form.get("estado") != "off":
            return h._redirect(ROUTE)
        try:
            with self.app.lock:
                agente.set_activated(False)
            h._flash("ok", "Tu copiloto quedó apagado. Para volver a usarlo, enciéndelo otra vez.")
        except OSError as exc:
            h._flash("err", str(exc))
        h._redirect("/ajustes/claude")

    def borrador(self, h, form):
        """A line from the Conversación waits in the session, never in an address or on disk, until the field shows it."""
        agente.keep_draft(h.sess, " ".join(form.get("q", "").split())[:agente.MAX_QUESTION])
        self._start_cleanup()  # a draft nobody ever sends must expire too
        h._redirect(ROUTE)

    def nueva(self, h, form):
        h.sess.pop("copiloto_hilo", None)
        h._redirect(ROUTE)

    def _start_cleanup(self):
        if self._reaper is None:
            self._reaper = threading.Thread(target=self._reap, daemon=True)
            self._reaper.start()

    def close(self):
        """Stops the cleanup with the server, so it never outlives it."""
        self._closed.set()

    def _reap(self):
        while not self._closed.wait(REAP_SECONDS):
            with self.app.lock:
                agente.expire_threads(self.app.sessions)

    def enviar(self, h, form):
        try:
            sel = sr.strict_selection(agente.USE)
        except sr.state_file.Unreadable as exc:
            h._flash("err", str(exc))
            return h._redirect(ROUTE)
        if not agente.on(sel["provider"]):
            return h._redirect(ROUTE)
        thread = agente.thread_of(h.sess)
        suggested = form.get("sugerida", "")
        question = " ".join((copiloto.SUGGESTED[int(suggested)] if suggested.isdigit() and int(suggested) < len(copiloto.SUGGESTED)
                             else form.get("pregunta", "")).split())[:agente.MAX_QUESTION]
        uses_key = providers.uses_key(sel["provider"])
        if claude_code.QUOTA_BLOCK and not uses_key:  # refused before the program is asked anything about the account
            h._flash("err", claude_code.QUOTA_BLOCK)
            return h._redirect(ROUTE)
        status = None if uses_key else claude_status()
        problem = (("Escribe una pregunta." if not question else "") or
                   ((status["detail"] if not (status["installed"] and status["signed_in"]) else "") if status else "") or
                   ((status["blocked"] or "") if status else "") or
                   ((claude_code.ACCOUNT_CHANGED if agente.confirmed_account() != status["account"] else "") if status else "") or
                   ("Ya hay una pregunta en camino." if thread.running else "") or
                   ("Esta conversación ya tiene seis vueltas o intentos; empieza una nueva." if thread.full() else "") or
                   (f"Llegaste al freno de {agente.DAILY_QUESTIONS} preguntas de hoy."
                    if not uses_key and agente.used_today() >= agente.DAILY_QUESTIONS else ""))
        problem = problem or (agente.REFORMULATE if agente.needs_rewording(question, thread.labels) else "")
        if problem:
            h._flash("err", problem)
            return h._redirect(ROUTE)
        source = Source(self, h)
        asked = " ".join(agente.request_of(question, thread.labels))
        tools = agente.Tools(source, thread.labels, allowed=agente.permit(sel["provider"]))
        today = core._today()
        thread.running, thread.pending, thread.live = True, question, []
        thread.serial += 1
        serial = thread.serial
        thread.touch()
        self._start_cleanup()

        source_route = failures.route(h)  # taken now: the worker outlives the request

        def work():
            thread.error = ""
            started = thread.launched  # the earlier receipt stays until a new delivery replaces it
            try:
                with self.app.lock:  # the brake is checked and spent in one step, so two questions cannot both pass it
                    if not uses_key and agente.used_today() >= agente.DAILY_QUESTIONS:
                        raise claude_code.Failed(f"Llegaste al freno de {agente.DAILY_QUESTIONS} preguntas de hoy.")
                    if not tools.allowed():
                        raise claude_code.Failed("Tu copiloto está apagado.")
                    if not uses_key:
                        agente.count_question()
                if uses_key:  # the budget reservation and the key read happen inside; the network runs outside the app lock
                    result = agente_key.run(tools, thread, question, today, sel, self.app.lock)
                else:
                    result = agente.run(tools, thread, question, today, sel["model"])
                with self.app.lock:
                    thread.turns.append({"question": question, "sentences": result["sentences"], "dropped": result["dropped"],
                                         "lookups": result["lookups"], "sent": result["sent"], "asked": asked, "received": list(tools.received),
                                         "refused": list(tools.refused),
                                         "uncertain": list(tools.uncertain), "proposals": list(tools.proposals), "labels": thread.labels})
                    thread.touch()
            except claude_code.Failed as exc:
                thread.error = str(exc)
            except Exception as exc:
                failures.record(source_route, exc)
                thread.error = "No pude completar la pregunta. Intenta de nuevo."
            finally:
                if thread.error and thread.launched > started:
                    thread.failures.append({"question": question, "sent": thread.last_sent,
                                            "received": list(tools.received), "refused": list(tools.refused),
                                            "uncertain": list(tools.uncertain)})
                thread.attempt = {"serial": serial, "lookups": [r["label"] for r in tools.received], "ok": not thread.error}
                thread.running = False
            return ROUTE

        with self.app.lock:
            try:
                self.jobs.start(h, work, label="Tu copiloto está consultando…", back=ROUTE, key="copiloto")
            except ValueError as exc:
                thread.running = False
                h._flash("err", str(exc))
        h._redirect(ROUTE)


def ui_model(sel):
    return providers.model_name(sel["model"])


def switch_html(csrf):
    """Ajustes → Claude y gastos: the one switch of Tu copiloto and whether the chosen engine is ready for it.

    Off is one click and turns off every provider; on opens the activation screen, so the person always sees what is
    read and who receives it."""
    on = agente.any_on()
    sel = sr.selection(agente.USE)
    off = (f"<form method=post action=/copiloto/interruptor class=row>{_hidden(csrf, estado='off')}"
           "<button>Apagar Tu copiloto</button></form>")
    if providers.uses_key(sel["provider"]):
        company = providers.PROVIDERS[sel["provider"]]["company"]
        ready = f"Usa tu clave de {company}, que se lee del Llavero solo al enviar una pregunta."
    elif claude_code.QUOTA_BLOCK:
        return ("<div class=box><h3>Tu copiloto</h3>"
                f"<p><b>{'Encendido' if on else 'Apagado'}.</b> {_e(claude_code.QUOTA_BLOCK)}</p>"
                + (off if on else "") + "</div>")
    else:
        status = claude_status()
        ready = ("Claude Code está instalado y con sesión." if status["installed"] and status["signed_in"]
                 else status["detail"])
    action = off if on else "<p><a class=\"btn t\" href=/copiloto>Ver qué lee y encender Tu copiloto</a></p>"
    return ("<div class=box><h3>Tu copiloto</h3>"
            f"<p><b>{'Encendido' if on else 'Apagado'}.</b> Una pestaña para hablar con un copiloto que consulta tus datos y "
            f"te propone tarjetas. {_e(ready)}</p>{action}</div>")
