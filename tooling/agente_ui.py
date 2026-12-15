"""Tu copiloto, the tab: a chat with an agent that reads through closed lookups and proposes cards that already exist.

`Views` is built and routed in app.make_handler. The answer arrives whole, with the lookups it made and the exact
text each returned; the ripples show the four states (rest, listening, looking up, done). The model and the provider
are chosen per use in Ajustes → Claude y gastos, never here: the tab names them and links there. Every button on a
proposed card is the one its own screen already has; the copilot sends nothing.
"""
import json
import os
import re
import threading
import time

try:
    import agente
    import app_core as core
    import bank
    import cards_html
    import claude_code
    import copiloto
    import datos
    import discover
    import decision_cards
    import decision_cards_html
    import documents
    import flow_html
    import funnel_metrics
    import linkedin_connections
    import mail_replies
    import outreach
    import pipeline_db
    import providers
    import second_reader as sr
    import ui_text
    import vocabulario
    import workflow
    from app_core import db_rows
    from conversacion import find_roles
    from ui_base import _e, _hidden
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling import (agente, app_core as core, bank, cards_html, claude_code, copiloto, datos, decision_cards,
                         decision_cards_html, discover, documents, flow_html, funnel_metrics,
                         linkedin_connections, mail_replies, outreach, pipeline_db, providers, second_reader as sr, ui_text, vocabulario, workflow)
    from tooling.app_core import db_rows
    from tooling.conversacion import find_roles
    from tooling.ui_base import _e, _hidden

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
            self.reasons = {(r["key"], r["day"]): r["reason"]
                            for r in db_rows("SELECT key, day, reason FROM app_decisions WHERE COALESCE(reason, '') != ''")} \
                if agente.FREE_TEXT else {}  # a written reason is read only for a lookup that may quote it
            self.today = core._today()
            self.sit = views.copilot.situation(h, self.candidates_, self.rows, self.hist)
            # The same inputs as the Conversación's cards (answered mail, messages already sent), so a proposal never
            # offers a step the rules have already settled.
            self.cards = decision_cards.build(self.sit, self.rows, self.hist, mail_replies.load_events(), outreach.records())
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

    def why(self, res, item=str):
        """The reason a role scored as it did. The rules' reason is fixed wording; the fit reading's caution quotes the
        person's own lists, so it goes through `item` (the caller's check on a value the person typed)."""
        reason, caution = cards_html.why_parts(res)
        if caution and (res.get("fit") or {}).get("status") in ("ok", "filtered"):
            caution = self._caution(res, caution, item)
        return (reason[:1].lower() + reason[1:] if reason else "") + (f"; ojo: {caution}" if caution else "")

    def _caution(self, res, caution, item):
        """The fit reading's caution with each value of the person's own «avoid» list judged by `item` before the list is
        formatted; every other caution is wording and numbers Hunter wrote."""
        avoid = cards_html.caution_avoid(res)
        return f"toca lo que evitas ({', '.join(item(a) for a in avoid)})" if avoid else caution

    def _find(self, key):
        return next((r for r in [*self.candidates_, *self.rows] if r.get("key") == key), None)

    def current(self, row):
        """The role as it stands now, None when the search no longer has it: a label keeps the row it was given earlier in
        the visit, which may be a stage behind or gone."""
        return self._find(row.get("key"))

    def role(self, key):
        row = self._find(key)
        if not row:
            return None
        jd, res = "", row.get("result")
        if agente.FREE_TEXT and self._own_jd(row):
            try:
                jd, scored = core.score_row(row, self.profiles_)
                res = res or scored
            except (OSError, ValueError, KeyError):
                jd = ""
        return row, jd.split("\n---\n", 1)[-1].strip() if jd else "", res

    @staticmethod
    def _own_jd(row):
        """True only for the JD.md inside the Opportunities folder the role's slug maps to."""
        path = row.get("jd_path") or ""
        root = os.path.realpath(discover.OPPS_DIR)
        real = os.path.realpath(path) if path else ""
        return bool(real) and os.path.basename(real) == "JD.md" and real.startswith(root + os.sep)

    def stage(self, row):
        status = row.get("status") or ""
        return workflow.STAGES.get(status) or copilot_stage(status)

    def criteria(self, res, item=str):
        if (res.get("fit") or {}).get("status") in ("ok", "filtered"):  # the score comes from the verified reading, not these fractions
            return f"puntaje por encaje con tus listas: {self.why(res, item) or 'sin detalle'}"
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
        """What En curso offers for this stage, in the same order: the booked interview first, then the stage's own step.
        The deadline is Hunter's normal pace for the stage, never a date the company gave."""
        status = row.get("status") or ""
        pace = f" (plazo normal de la etapa: {clock['due']})" if clock.get("due") else ""
        if status in flow_html.PREPARING:
            return "continuar la postulación" + pace
        if status in workflow.INTERVIEWS:
            if clock.get("booking"):
                when, ahead = flow_html.interview_when(clock["booking"], self.today)
                return (f"entrevista {when}: preparar la entrevista" if ahead else
                        f"la entrevista fue {when}: contar cómo te fue")
            return "preparar la entrevista, todavía sin fecha agendada" + pace
        if status == "Offer":
            return "revisar la oferta" + pace
        return "ver el siguiente paso de la etapa en la vacante" + pace

    def find(self, words):
        return find_roles(self.rows, words)

    def counts(self, shown=str):
        m = funnel_metrics.summarize(self.rows, self.hist)
        weeks = funnel_metrics.screen_by_week(self.rows, self.hist, self.today)
        lines = [f"Vacantes descubiertas: {m['discovered']}", f"Postuladas: {m['submitted']}",
                 f"Llegaron a primera llamada: {m['screened']}",
                 "Etapas hoy: " + ", ".join(f"{k} {v}" for k, v in m["stages"].items())]
        lines += [f"Semana del {monday}: {sub} postuladas, {scr} con primera llamada" for monday, sub, scr in weeks]
        lines += [f"Tipo de puesto «{shown(lane)}»: {n} postuladas, {s} con primera llamada" for lane, (n, s) in m["by_lane"].items()]
        return "\n".join(lines)

    def history(self):
        by_key = {r["key"]: r for r in self.rows}
        recent = [h for h in self.hist if h.get("key") in by_key and h.get("op") not in workflow.AUTOMATIC][-24:]
        return [({**h, "reason": self.reasons.get((h["key"], h.get("snapshot_date")))}, by_key[h["key"]])
                for h in reversed(recent)]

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

    def master(self):
        """The master CV without its header block (name and contact lines), then Mis datos masked and every known name
        scrubbed by the lookup. A CV laid out some other way keeps its first lines out too: they are the likeliest to hold both."""
        path = documents.CV_ROOT / "maestro.md"
        if not path.is_file():
            return ""
        lines = datos.mask(path.read_text(encoding="utf-8"), self.mine or {}).splitlines()
        i = 0
        while i < len(lines) and not lines[i].strip():
            i += 1
        if i < len(lines) and lines[i].startswith("# "):
            i += 1
            while i < len(lines) and lines[i].strip() and not lines[i].startswith("#") and i < 8:
                i += 1
        return "\n".join(lines[i:]).strip()

    def stories(self):
        try:
            return [{"title": s.get("title", ""), "body": s.get("body", "")} for s in bank.library()
                    if s.get("kind") == "story"]
        except (OSError, ValueError, TypeError):
            return []

    def contacts(self, company):
        return [c.get("position", "") if agente.FREE_TEXT else "" for c in self.connections.for_role(company)]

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
        if claude_code.QUOTA_BLOCK:  # from the first visit: nothing to turn on or sign in to for a chat that cannot answer
            return _page(h, self.blocked(sel), empty=True, lines=BLOCKED_LINES)
        if not agente.activated() or (not providers.uses_key(sel["provider"])
                                      and claude_status()["signed_in"]
                                      and agente.confirmed_account() != claude_status()["account"]):
            return _page(h, self.activation(h, sel), empty=True)
        thread = agente.thread_of(h.sess)
        status = None if providers.uses_key(sel["provider"]) else claude_status()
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
        body = ["<h1>Tu copiloto</h1>", _ripples(state, looked, question), failure, turns, pending, lookups,
                self._failed(thread)]
        if status is None:
            body.append("<p class=warn>Tu copiloto todavía no sirve con clave de API; por ahora la Conversación te deja "
                        "hacer una pregunta revisada. Para usar esta pestaña elige tu suscripción de Claude en "
                        "<a href=/ajustes/claude>Ajustes → Claude y gastos</a>.</p>")
        elif not (status["installed"] and status["signed_in"]):
            body.append(f"<p class=warn>{_e(status['detail'])}</p>")
        elif status["blocked"]:
            body.append(f"<p class=warn>{_e(status['blocked'])}</p>")
        elif thread.full():
            body.append("<p>Esta conversación ya tiene seis vueltas o intentos. Empieza una nueva para seguir.</p>")
        elif agente.used_today() >= agente.DAILY_QUESTIONS:
            body.append(f"<p>Hoy llegaste a las {agente.DAILY_QUESTIONS} preguntas del freno diario; vuelve mañana.</p>")
        elif not working:
            body.append(self._form(csrf, thread, agente.take_draft(h.sess)))
        body.append(self._footer(csrf, sel, provider, thread))
        _page(h, "".join(body), empty=not (thread.turns or working))

    def initial(self, sel):
        """(provider, model, saved): a saved choice for this use is kept; otherwise the plan with sonnet where Claude Code is
        installed (the tab then guides the sign-in if it is missing) and Anthropic with sonnet where it is not."""
        if (sr._state().get("modelos") or {}).get(agente.USE):
            return sel["provider"], sel["model"], True
        if claude_status()["installed"]:
            return "claude_plan", "sonnet", False
        return "anthropic", "claude-sonnet-5-5", False

    @staticmethod
    def blocked(sel):
        """The tab that cannot answer, told by the selection just read: no invitation to type, and the reviewed question of
        the Conversación is mentioned only for a provider that has it (a key, never the subscription)."""
        provider = providers.PROVIDERS[sel["provider"]]
        uses = f"{provider['company']}, modelo {ui_model({'model': sel['model']})}"
        if providers.uses_key(sel["provider"]):
            why = ("Esta pestaña todavía no sirve con clave de API. Mientras tanto, la <a href=/>Conversación</a> te deja "
                   "hacer una pregunta revisada: ves el texto exacto antes de enviarlo.")
        else:
            why = _e(claude_code.QUOTA_BLOCK)
        return ("<h1>Tu copiloto</h1>" + _ripples("rest", lines=BLOCKED_LINES) +
                f"<div class=box><h2>Todavía no puede contestar</h2><p>{why}</p>"
                f"<p class=hint>Ahora tiene elegido: {_e(uses)}. Lo cambias en "
                "<a href=/ajustes/claude>Ajustes → Claude y gastos</a>.</p></div>")

    def activation(self, h, sel):
        provider_id, model, _ = self.initial(sel)
        provider = providers.PROVIDERS[provider_id]
        who = (f"{provider['company']}, con tu suscripción de Claude y el modelo {ui_model({'model': model})}, por medio de "
               "tu programa Claude Code" if provider_id == "claude_plan" else
               f"{provider['company']} ({provider['short']}), modelo {ui_model({'model': model})}")
        extra = "" if provider_id == "claude_plan" else (
            "<p class=warn>Ahora el copiloto de esta pestaña solo sirve con tu suscripción de Claude. "
            "<a href=/ajustes/claude>Elígela en Ajustes</a> y vuelve aquí.</p>")
        status = claude_status()
        blocked = "" if provider_id != "claude_plan" or (status["signed_in"] and status["account"]) else (
            f"<p class=warn>{_e(status['detail'] if not status['signed_in'] else 'No pude identificar la cuenta de Claude Code con sesión; no puedes encenderlo hasta que pueda.')}</p>")
        confirm = blocked if provider_id != "claude_plan" or blocked else (
            f"<form method=post action=/copiloto/activar>{_hidden(h.sess['csrf'])}"
            "<p class=warn>Tu suscripción incluye un límite de uso. Si en tu cuenta de Claude está encendido el «uso "
            "adicional», Claude Code puede cobrarte créditos cuando ese límite se acaba, y Hunter no puede leer ese ajuste. "
            "Por eso solo lo enciendes si ya lo apagaste. La confirmación vale para la cuenta que tiene sesión ahora; "
            "si cambias de cuenta, la pido otra vez.</p>"
            "<label><input type=checkbox name=extra_off value=1 required> Confirmo que el uso adicional de mi cuenta de "
            "Claude está apagado.</label>"
            "<button class=\"btn p\">Encender Tu copiloto</button></form>")
        return ("<h1>Tu copiloto</h1>" + _ripples("rest") +
                "<div class=box><h2>Antes de encenderlo</h2>"
                "<p>Un copiloto con quien hablas. Contesta tus preguntas consultando tus datos y te propone tarjetas; nunca "
                "envía nada por ti.</p><p><b>Lo que puede leer</b>, solo cuando una pregunta lo necesita: tus vacantes (empresa, puesto, "
                "ciudad), tu perfil de búsqueda con tu sueldo mínimo y su moneda, tus puntajes, etapas, fechas, conteos e "
                "historial de etapas y tus contactos solo como «persona 1».</p><p><b>Lo que no envía por ahora:</b> el texto de "
                "los anuncios, tus notas, los motivos del historial, tu CV ni tus historias de entrevista; tus palabras tampoco: al modelo le llega una frase de Hunter por cada tema que nombras.</p><p><b>Lo que nunca sale:</b> correos, "
                "nombres de personas y grabaciones de entrevistas reales. Hunter reconoce los nombres de tus contactos y los tuyos. "
                f"De lo que escribes tú, y de tus preguntas anteriores, solo sale cada frase cuyas palabras Hunter reconoce; si ninguna lo es, te pide que la escribas de otra forma sin enviar nada.</p><p><b>Quién lo recibe:</b> {_e(who)}.</p>"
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
        usage = (f"Hoy llevas {used} de {agente.DAILY_QUESTIONS} preguntas." if not providers.uses_key(sel["provider"])
                 else "")
        new = (f"<form method=post action=/copiloto/nueva>{_hidden(csrf)}<button class=\"btn t\">Nueva conversación</button></form>"
               if thread.turns or thread.failures else "")
        return (f"<p class=meta>Sale de tu Mac tu pregunta, lo hablado antes en esta conversación (hasta "
                f"{agente.MAX_TURNS} vueltas) y lo que devuelve cada consulta, sin correos ni los nombres que Hunter conoce; "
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
        partial = "".join(f"<p class=hint>De «{_e(r['label'])}» no pude comprobar ningún texto libre (anuncio, notas, CV o historias): "
                          "la respuesta usa solo los datos que sí aparecen.</p>" for r in turn["received"] if r.get("bare"))
        proposals = ""
        for n, p in enumerate(turn["proposals"], 1):
            if p["kind"] == "card":
                proposals += decision_cards_html.card_html(p["card"], h.sess["csrf"], today, f"p{n}", h._profiles())
            else:
                proposals += f"<p><a class=\"btn t\" href=\"{_e(p['href'])}\">Ir a {_e(p['name'])}</a></p>"
        return (f"<div class=turn><p class=you>{_e(turn['question'])}</p><div class=said>{said}{dropped}{partial}</div>{used}{proposals}"
                f"<details><summary>{'Ver lo que preparó Hunter y su entrega' if turn.get('uncertain') else 'Ver lo que recibió el modelo'}</summary><p class=hint>Tu pregunta y estas consultas "
                f"como Hunter las preparó; cada bloque de abajo dice si se entregó, si no se envió o si no consta la entrega:</p>{self._receipt(turn['sent'], turn['received'], turn.get('refused', ()), turn.get('uncertain', ()))}</details></div>")

    # ---- what the person does
    def activar(self, h, form):
        if claude_code.QUOTA_BLOCK:  # no consent is saved and no provider changes for a chat that stays blocked
            h._flash("err", claude_code.QUOTA_BLOCK)
            return h._redirect(ROUTE)
        if form.get("extra_off") != "1":
            h._flash("err", "Para encender Tu copiloto confirma que el uso adicional de tu cuenta de Claude está apagado.")
            return h._redirect(ROUTE)
        with self.app.lock:
            provider, model, saved = self.initial(sr.selection(agente.USE))
            if provider != "claude_plan":
                h._flash("err", "Elige tu suscripción de Claude en Ajustes → Claude y gastos para encender Tu copiloto.")
                return h._redirect(ROUTE)
            account = claude_status()["account"]
            if not account:
                h._flash("err", "No pude identificar la cuenta de Claude Code con sesión; no enciendo Tu copiloto.")
                return h._redirect(ROUTE)
            if not saved:
                sr.set_selection(agente.USE, provider, model)
            agente.set_activated(True, extra_off=True, account=account)
        h._redirect(ROUTE)

    def interruptor(self, h, form):
        """Switching off is one click; switching on is the activation screen, which names what is read and who receives it."""
        if form.get("estado") != "off":
            return h._redirect(ROUTE)
        with self.app.lock:
            agente.set_activated(False)
        h._flash("ok", "Tu copiloto quedó apagado. Para volver a usarlo, enciéndelo otra vez.")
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
        if not agente.activated():
            return h._redirect(ROUTE)
        sel = sr.selection(agente.USE)
        thread = agente.thread_of(h.sess)
        suggested = form.get("sugerida", "")
        question = " ".join((copiloto.SUGGESTED[int(suggested)] if suggested.isdigit() and int(suggested) < len(copiloto.SUGGESTED)
                             else form.get("pregunta", "")).split())[:agente.MAX_QUESTION]
        uses_key = providers.uses_key(sel["provider"])
        if claude_code.QUOTA_BLOCK:  # refused before the program is asked anything about the account
            h._flash("err", claude_code.QUOTA_BLOCK)
            return h._redirect(ROUTE)
        status = None if uses_key else claude_status()
        problem = (("Escribe una pregunta." if not question else "") or
                   ("Esta pestaña todavía no sirve con clave de API." if uses_key else "") or
                   (status["detail"] if not (status["installed"] and status["signed_in"]) else "") or
                   (status["blocked"] if status["blocked"] else "") or
                   (claude_code.ACCOUNT_CHANGED if agente.confirmed_account() != status["account"] else "") or
                   ("Ya hay una pregunta en camino." if thread.running else "") or
                   ("Esta conversación ya tiene seis vueltas o intentos; empieza una nueva." if thread.full() else "") or
                   (f"Llegaste al freno de {agente.DAILY_QUESTIONS} preguntas de hoy." if agente.used_today() >= agente.DAILY_QUESTIONS else ""))
        source = None if problem else Source(self, h)  # built once, after the cheap refusals, for the check and the answer
        if source and agente.needs_rewording(question, thread.labels, agente.name_pattern(source.names(), source.own_names())):
            problem = agente.REFORMULATE
        if problem:
            h._flash("err", problem)
            return h._redirect(ROUTE)
        tools = agente.Tools(source, thread.labels, allowed=agente.permit())
        today = core._today()
        thread.running, thread.pending, thread.live = True, question, []
        thread.serial += 1
        serial = thread.serial
        thread.touch()
        self._start_cleanup()

        def work():
            thread.error = ""
            started = thread.launched  # the earlier receipt stays until a new delivery replaces it
            try:
                with self.app.lock:  # the brake is checked and spent in one step, so two questions cannot both pass it
                    if agente.used_today() >= agente.DAILY_QUESTIONS:
                        raise claude_code.Failed(f"Llegaste al freno de {agente.DAILY_QUESTIONS} preguntas de hoy.")
                    if not tools.allowed():
                        raise claude_code.Failed("Tu copiloto está apagado.")
                    agente.count_question()
                result = agente.run(tools, thread, question, today, sel["model"])
                with self.app.lock:
                    thread.turns.append({"question": question, "sentences": result["sentences"], "dropped": result["dropped"],
                                         "lookups": result["lookups"], "sent": result["sent"], "received": list(tools.received),
                                         "refused": list(tools.refused),
                                         "uncertain": list(tools.uncertain), "proposals": list(tools.proposals), "labels": thread.labels})
                    thread.touch()
            except claude_code.Failed as exc:
                thread.error = str(exc)
            except Exception:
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
    from_ui = {"sonnet": "Claude Sonnet", "opus": "Claude Opus", "haiku": "Claude Haiku"}
    return from_ui.get(sel["model"]) or ui_text.MODELS.get(sel["model"], "otro modelo")


def switch_html(csrf):
    """Ajustes → Claude y gastos: the one switch of Tu copiloto and whether Claude Code is ready for it.

    Off is one click; on opens the activation screen, so the person always sees what is read and who receives it."""
    on = agente.activated()
    if claude_code.QUOTA_BLOCK:
        return ("<div class=box><h3>Tu copiloto</h3>"
                f"<p><b>{'Encendido' if on else 'Apagado'}.</b> {_e(claude_code.QUOTA_BLOCK)}</p>"
                + (f"<form method=post action=/copiloto/interruptor class=row>{_hidden(csrf, estado='off')}"
                   "<button>Apagar Tu copiloto</button></form>" if on else "") + "</div>")
    status = claude_status()
    ready = ("Claude Code está instalado y con sesión." if status["installed"] and status["signed_in"] else status["detail"])
    action = (f"<form method=post action=/copiloto/interruptor class=row>{_hidden(csrf, estado='off')}"
              "<button>Apagar Tu copiloto</button></form>" if on else
              "<p><a class=\"btn t\" href=/copiloto>Ver qué lee y encender Tu copiloto</a></p>")
    return ("<div class=box><h3>Tu copiloto</h3>"
            f"<p><b>{'Encendido' if on else 'Apagado'}.</b> Una pestaña para hablar con un copiloto que consulta tus datos y "
            f"te propone tarjetas. {_e(ready)}</p>{action}</div>")
