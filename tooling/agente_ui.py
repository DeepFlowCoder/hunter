"""Tu copiloto, the tab: a chat with an agent that reads through closed lookups and proposes cards that already exist.

`Views` is built and routed in app.make_handler. The answer arrives whole, with the lookups it made and the exact
text each returned; the ripples show the four states (rest, listening, looking up, done). The model and the provider
are chosen per use in Ajustes → Claude y gastos, never here: the tab names them and links there. Every button on a
proposed card is the one its own screen already has; the copilot sends nothing.
"""
import re
import time
import urllib.parse

try:
    import agente
    import app_core as core
    import bank
    import cards_html
    import claude_code
    import copiloto
    import datos
    import decision_cards
    import decision_cards_html
    import documents
    import funnel_metrics
    import linkedin_connections
    import providers
    import second_reader as sr
    import workflow
    from app_core import db_rows
    from conversacion import find_roles
    from ui_base import _e, _hidden
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling import (agente, app_core as core, bank, cards_html, claude_code, copiloto, datos, decision_cards,
                         decision_cards_html, documents, funnel_metrics, linkedin_connections, providers,
                         second_reader as sr, workflow)
    from tooling.app_core import db_rows
    from tooling.conversacion import find_roles
    from tooling.ui_base import _e, _hidden

ROUTE = "/copiloto"
STATUS_TTL = 60
_LABEL = re.compile(r"[Vv]acante [A-Z]\b|[Pp]ersona \d+")
_status = {"at": 0.0, "value": None}

# The ripples draw the same dot with four rings in Hunter's own colour. One lap of a ring is a cut under reduced motion.
CSS = """
.copilot h1{margin-bottom:var(--sp-2)}
.ripples{position:relative;width:min(100%,260px);aspect-ratio:1;margin:var(--sp-4) auto;display:grid;place-items:center}
.ripples i{position:absolute;inset:0;margin:auto;width:100%;height:100%;border:2px solid var(--bar);border-radius:50%;opacity:0;transform:scale(.3)}
.ripples .core{position:relative;width:18%;aspect-ratio:1;border-radius:50%;background:var(--bar)}
.ripples[data-state=rest] i{animation:rip-out 9s ease-out infinite}
.ripples[data-state=listening] i{animation:rip-in 2.4s ease-in infinite}
.ripples[data-state=looking] i{animation:rip-out 2.4s ease-out infinite}
.ripples i:nth-child(2){animation-delay:.25s}.ripples i:nth-child(3){animation-delay:.5s}.ripples i:nth-child(4){animation-delay:.75s}
.ripples[data-state=rest] i:nth-child(2){animation-delay:2.25s}.ripples[data-state=rest] i:nth-child(3){animation-delay:4.5s}
.ripples[data-state=rest] i:nth-child(4){animation-delay:6.75s}
.ripples[data-state=listening] i:nth-child(2){animation-delay:.6s}.ripples[data-state=listening] i:nth-child(3){animation-delay:1.2s}
.ripples[data-state=listening] i:nth-child(4){animation-delay:1.8s}
.ripples[data-state=looking] i:nth-child(2){animation-delay:.6s}.ripples[data-state=looking] i:nth-child(3){animation-delay:1.2s}
.ripples[data-state=looking] i:nth-child(4){animation-delay:1.8s}
.ripples[data-state=done] i{animation:none;opacity:.6;transform:scale(.45)}
.ripples[data-state=done] i:nth-child(2){opacity:.4;transform:scale(.62)}.ripples[data-state=done] i:nth-child(3){opacity:.25;transform:scale(.8)}
.ripples[data-state=done] i:nth-child(4){opacity:.12;transform:scale(1)}
@keyframes rip-out{0%{opacity:.7;transform:scale(.2)}100%{opacity:0;transform:scale(1)}}
@keyframes rip-in{0%{opacity:0;transform:scale(1)}100%{opacity:.7;transform:scale(.2)}}
@media (prefers-reduced-motion:reduce){.ripples i{animation:none!important;opacity:.5;transform:scale(.45)}
.ripples i:nth-child(2){opacity:.35;transform:scale(.62)}.ripples i:nth-child(3){opacity:.22;transform:scale(.8)}
.ripples i:nth-child(4){opacity:.12;transform:scale(1)}}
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
const stage = document.querySelector('.ripples');
if (field && stage && stage.dataset.state !== 'looking') {
  field.addEventListener('input', () => { stage.dataset.state = field.value.trim() ? 'listening' : (stage.dataset.rest || 'rest'); });
}
if (stage && stage.dataset.state === 'looking') { setTimeout(() => location.reload(), 1500); }
"""
STATE_LINES = {"rest": "Pregúntame lo que quieras de tu búsqueda.", "listening": "Te escucho.",
               "looking": "Consultando tus datos…", "done": "Listo."}


def _ripples(state):
    rest = "done" if state == "done" else "rest"
    return (f"<div class=ripples data-state={state} data-rest={rest} role=img aria-label=\"Ondas de Hunter: {_e(STATE_LINES[state])}\">"
            "<i></i><i></i><i></i><i></i><span class=core></span></div>"
            f"<p class=ripple-note role=status>{_e(STATE_LINES[state])}</p>")


def claude_status():
    """`claude auth status`, at most once a minute: the tab and Ajustes both read it."""
    if time.time() - _status["at"] > STATUS_TTL or _status["value"] is None:
        _status.update(at=time.time(), value=claude_code.status())
    return _status["value"]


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
            self.rows = db_rows("SELECT * FROM opportunities")
            self.hist = workflow.history()
            self.reasons = {(r["key"], r["day"]): r["reason"]
                            for r in db_rows("SELECT key, day, reason FROM app_decisions WHERE COALESCE(reason, '') != ''")}
            self.today = core._today()
            self.sit = views.copilot.situation(h, self.candidates_, self.rows, self.hist)
            self.cards = decision_cards.build(self.sit, self.rows, self.hist)
        self.connections = linkedin_connections.load(targets_path=self.targets_path)

    def names(self):
        return [c["name"] for people in self.connections.by_company.values() for c in people]

    def candidates(self):
        return self.candidates_

    def why(self, res):
        best, weak = cards_html._rules_fit(res)
        return f"encaja por {best}" + (f"; ojo: {weak}" if weak else "")

    def _find(self, key):
        return next((r for r in [*self.candidates_, *self.rows] if r.get("key") == key), None)

    def role(self, key):
        row = self._find(key)
        if not row:
            return None
        jd, res = "", row.get("result")
        if row.get("jd_path"):
            try:
                jd, scored = core.score_row(row, self.profiles_)
                res = res or scored
            except (OSError, ValueError, KeyError):
                jd = ""
        return row, jd.split("\n---\n", 1)[-1].strip() if jd else "", res

    def stage(self, row):
        status = row.get("status") or ""
        return workflow.STAGES.get(status) or copilot_stage(status)

    def criteria(self, res):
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
        nxt = workflow.NEXT.get(row.get("status") or "")
        return (f"pasar a «{workflow.STAGES.get(nxt, nxt)}» antes del {clock['due']}" if nxt and clock["due"]
                else "esperar respuesta")

    def find(self, words):
        return find_roles(self.rows, words)

    def counts(self):
        m = funnel_metrics.summarize(self.rows, self.hist)
        weeks = funnel_metrics.screen_by_week(self.rows, self.hist, self.today)
        lines = [f"Vacantes descubiertas: {m['discovered']}", f"Postuladas: {m['submitted']}",
                 f"Llegaron a primera llamada: {m['screened']}",
                 "Etapas hoy: " + ", ".join(f"{k} {v}" for k, v in m["stages"].items())]
        lines += [f"Semana del {monday}: {sub} postuladas, {scr} con primera llamada" for monday, sub, scr in weeks]
        lines += [f"Tipo de puesto «{lane}»: {n} postuladas, {s} con primera llamada" for lane, (n, s) in m["by_lane"].items()]
        return "\n".join(lines)

    def history(self):
        by_key = {r["key"]: r for r in self.rows}
        recent = [h for h in self.hist if h.get("key") in by_key and h.get("op") not in workflow.AUTOMATIC][-24:]
        return [({**h, "reason": self.reasons.get((h["key"], h.get("snapshot_date")))}, by_key[h["key"]])
                for h in reversed(recent)]

    def profiles(self):
        return self.profiles_

    def profile_facts(self, p):
        aim = p.get("aim") or {}
        geo = p.get("geography") or {}
        apply_at, floor = _thresholds(p)
        facts = [f"objetivo {aim.get('primary_target')}" if aim.get("primary_target") else "",
                 f"nivel {', '.join(map(str, aim.get('level') or []))}" if aim.get("level") else "",
                 f"lugares {', '.join(map(str, [*(geo.get('tier1') or []), *(geo.get('tier2') or [])]))}"
                 if geo.get("tier1") or geo.get("tier2") else "",
                 f"postular desde {apply_at:g} de 100, considerar desde {floor:g}"]
        return [f for f in facts if f]

    def master(self):
        path = documents.CV_ROOT / "maestro.md"
        if not path.is_file():
            return ""
        return datos.mask(path.read_text(encoding="utf-8"), datos.current())

    def stories(self):
        try:
            return [{"title": s.get("title", ""), "body": s.get("body", "")} for s in bank.library()
                    if s.get("kind") == "story"]
        except (OSError, ValueError, TypeError):
            return []

    def contacts(self, company):
        return [c.get("position", "") for c in self.connections.for_role(company)]

    def card(self, key):
        return next((c for c in self.cards if c["kind"] == "apply" and c["row"].get("key") == key), None)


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

    # ---- what the person sees
    def tab(self, h):
        h.quiet_claude_link = True
        csrf = h.sess["csrf"]
        sel = sr.selection(agente.USE)
        provider = providers.PROVIDERS[sel["provider"]]
        if not agente.activated():
            return h.page(ROUTE, "Tu copiloto", self.activation(h, sel, h.q.get("q", "")))
        thread = agente.thread_of(h.sess)
        if not providers.uses_key(sel["provider"]):
            status = claude_status()
        else:
            status = None
        working = getattr(thread, "running", False)
        today = core._today()
        turns = "".join(self._turn(h, t, today) for t in thread.turns)
        failure = f"<p class=\"flash err\">{_e(thread.error)}</p>" if getattr(thread, "error", "") else ""
        thread.error = ""
        lookups = ("<ul class=lookups aria-live=polite>" + "".join(
            f"<li>Consulta {_e(name)}</li>" for name in thread.live) + "</ul>") if working else ""
        state = "looking" if working else "done" if thread.turns else "rest"
        body = ["<div class=copilot><h1>Tu copiloto</h1>", _ripples(state), lookups, failure, turns]
        if status is None:
            body.append("<p class=warn>Tu copiloto todavía no sirve con clave de API; por ahora la Conversación te deja "
                        "hacer una pregunta revisada. Para usar esta pestaña elige tu suscripción de Claude en "
                        "<a href=/ajustes/claude>Ajustes → Claude y gastos</a>.</p>")
        elif not (status["installed"] and status["signed_in"]):
            body.append(f"<p class=warn>{_e(status['detail'])}</p>")
        elif thread.full():
            body.append("<p>Esta conversación ya tiene seis vueltas. Empieza una nueva para seguir.</p>")
        elif agente.used_today() >= agente.DAILY_QUESTIONS:
            body.append(f"<p>Hoy llegaste a las {agente.DAILY_QUESTIONS} preguntas del freno diario; vuelve mañana.</p>")
        elif not working:
            body.append(self._form(csrf, thread, h.q.get("q", "")))
        body.append(self._footer(csrf, sel, provider, thread))
        body.append("</div>")
        h.page(ROUTE, "Tu copiloto", "".join(body) + f"<style>{CSS}</style><script nonce=\"{h.nonce}\">{SCRIPT}</script>")

    def activation(self, h, sel, draft=""):
        status = claude_status()
        plan = (status["installed"] and status["signed_in"]
                and not (sr._state().get("modelos") or {}).get("asistente"))
        who = ("Anthropic, con tu suscripción de Claude y el modelo Sonnet, por medio de tu programa Claude Code"
               if plan else f"{providers.PROVIDERS[sel['provider']]['company']} ({providers.PROVIDERS[sel['provider']]['short']}), "
               f"modelo {sel['model']}")
        policy = providers.PROVIDERS["claude_plan" if plan else sel["provider"]]["policy"]
        extra = "" if plan or not providers.uses_key(sel["provider"]) else (
            "<p class=warn>Ahora el copiloto de esta pestaña solo sirve con tu suscripción de Claude. "
            "<a href=/ajustes/claude>Elígela en Ajustes</a> y vuelve aquí.</p>")
        return ("<div class=copilot><h1>Tu copiloto</h1>" + _ripples("rest") +
                "<div class=box><h2>Antes de encenderlo</h2>"
                "<p>Un copiloto con quien hablas. Contesta tus preguntas consultando tus datos y te propone tarjetas; nunca "
                "envía nada por ti.</p><p><b>Lo que puede leer</b>, solo cuando una pregunta lo necesita: tus vacantes con el "
                "texto de su anuncio, tu perfil de búsqueda con tu sueldo mínimo y su moneda, tus puntajes, etapas, fechas e "
                "historial, tus notas, tu CV sin nombre ni datos de contacto, tus historias de entrevista y tus contactos "
                "solo como «persona 1».</p><p><b>Lo que nunca sale:</b> correos, nombres de personas y grabaciones de "
                f"entrevistas reales. Revisa que tus notas no lleven nombres.</p><p><b>Quién lo recibe:</b> {_e(who)}.</p>"
                f"<p class=hint>{_e(policy)}</p>{extra}"
                f"<p class=hint>Lo enciendes una vez; el texto exacto de cada envío queda a la vista y puedes apagarlo en "
                f"Ajustes → Claude y gastos.</p><form method=post action=/copiloto/activar>{_hidden(h.sess['csrf'], q=draft)}"
                "<button class=\"btn p\">Encender Tu copiloto</button></form></div></div>")

    def _form(self, csrf, thread, draft):
        suggested = "".join(f"<button name=sugerida value={i} class=\"btn t\">{_e(q)}</button>"
                            for i, q in enumerate(copiloto.SUGGESTED))
        return (f"<form class=ask method=post action=/copiloto/enviar>{_hidden(csrf)}"
                f"<label class=visually-hidden for=pregunta>Tu pregunta</label>"
                f"<textarea id=pregunta name=pregunta rows=2 maxlength={agente.MAX_QUESTION} data-copilot-field "
                f"placeholder=\"Pregúntale a tu copiloto\">{_e(draft)}</textarea>"
                f"<button class=\"btn p\">Preguntar</button><div class=suggested>{suggested}</div></form>")

    def _footer(self, csrf, sel, provider, thread):
        model = ui_model(sel)
        used = agente.used_today()
        usage = (f"Hoy llevas {used} de {agente.DAILY_QUESTIONS} preguntas." if not providers.uses_key(sel["provider"])
                 else "")
        new = (f"<form method=post action=/copiloto/nueva>{_hidden(csrf)}<button class=\"btn t\">Nueva conversación</button></form>"
               if thread.turns else "")
        return (f"<p class=meta>Sale de tu Mac solo lo que cada consulta devuelve, y lo recibe {_e(provider['company'])}. "
                f"Usa {_e(provider['short'])} · {_e(model)}. <a href=/ajustes/claude>Cambiarlo en Ajustes</a>. {_e(usage)}</p>{new}")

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
        proposals = ""
        for n, p in enumerate(turn["proposals"], 1):
            if p["kind"] == "card":
                proposals += decision_cards_html.card_html(p["card"], h.sess["csrf"], today, f"p{n}", h._profiles())
            else:
                proposals += f"<p><a class=\"btn t\" href=\"{_e(p['href'])}\">Ir a {_e(p['name'])}</a></p>"
        received = "".join(f"<h4>{_e(r['label'])}</h4><pre style=\"white-space:pre-wrap\">{_e(r['text'])}</pre>"
                           for r in turn["received"])
        return (f"<div class=turn><p class=you>{_e(turn['question'])}</p><div class=said>{said}{dropped}</div>{used}{proposals}"
                f"<details><summary>Ver lo que recibió el modelo</summary><p class=hint>Tu pregunta y estas consultas, tal "
                f"como salieron de tu Mac:</p><pre style=\"white-space:pre-wrap\">{_e(turn['sent'])}</pre>{received}</details></div>")

    # ---- what the person does
    def activar(self, h, form):
        with self.app.lock:
            if not (sr._state().get("modelos") or {}).get("asistente"):
                status = claude_status()
                if status["installed"] and status["signed_in"]:
                    sr.set_selection(agente.USE, "claude_plan", "sonnet")
            agente.set_activated(True)
        h._redirect(ROUTE + ("?q=" + urllib.parse.quote(form["q"]) if form.get("q") else ""))

    def interruptor(self, h, form):
        with self.app.lock:
            agente.set_activated(form.get("estado") == "on")
        h._flash("ok", "Tu copiloto quedó encendido." if form.get("estado") == "on" else
                 "Tu copiloto quedó apagado. Para volver a usarlo, enciéndelo otra vez.")
        h._redirect("/ajustes/claude")

    def nueva(self, h, form):
        h.sess.pop("copiloto_hilo", None)
        h._redirect(ROUTE)

    def enviar(self, h, form):
        if not agente.activated():
            return h._redirect(ROUTE)
        sel = sr.selection(agente.USE)
        thread = agente.thread_of(h.sess)
        suggested = form.get("sugerida", "")
        question = " ".join((copiloto.SUGGESTED[int(suggested)] if suggested.isdigit() and int(suggested) < len(copiloto.SUGGESTED)
                             else form.get("pregunta", "")).split())[:agente.MAX_QUESTION]
        problem = (("Escribe una pregunta." if not question else "") or
                   ("Esta pestaña todavía no sirve con clave de API." if providers.uses_key(sel["provider"]) else "") or
                   ("Ya hay una pregunta en camino." if getattr(thread, "running", False) else "") or
                   ("Esta conversación ya tiene seis vueltas; empieza una nueva." if thread.full() else "") or
                   (f"Llegaste al freno de {agente.DAILY_QUESTIONS} preguntas de hoy." if agente.used_today() >= agente.DAILY_QUESTIONS else ""))
        if problem:
            h._flash("err", problem)
            return h._redirect(ROUTE)
        source = Source(self, h)
        tools = agente.Tools(source, thread.labels)
        today = core._today()
        thread.running, thread.error = True, ""
        agente.count_question()

        def work():
            try:
                result = agente.run(tools, thread, question, today, sel["model"])
                with self.app.lock:
                    thread.turns.append({"question": question, "sentences": result["sentences"], "dropped": result["dropped"],
                                         "lookups": result["lookups"], "sent": result["sent"], "received": list(tools.received),
                                         "proposals": list(tools.proposals), "labels": thread.labels})
                    thread.touch()
            except claude_code.Failed as exc:
                thread.error = str(exc)
            except Exception:
                thread.error = "No pude completar la pregunta. Intenta de nuevo."
            finally:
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
    return from_ui.get(sel["model"], sel["model"])


def switch_html(csrf):
    """Ajustes → Claude y gastos: the one switch of Tu copiloto and whether Claude Code is ready for it."""
    on = agente.activated()
    status = claude_status()
    ready = ("Claude Code está instalado y con sesión." if status["installed"] and status["signed_in"] else status["detail"])
    return ("<div class=box><h3>Tu copiloto</h3>"
            f"<p><b>{'Encendido' if on else 'Apagado'}.</b> Una pestaña para hablar con un copiloto que consulta tus datos y "
            f"te propone tarjetas. {_e(ready)}</p>"
            f"<form method=post action=/copiloto/interruptor class=row>{_hidden(csrf, estado='off' if on else 'on')}"
            f"<button>{'Apagar' if on else 'Encender'} Tu copiloto</button></form></div>")
