"""Oportunidades, the home: one sentence on the week, then one lane of roles. `Views` is built and routed in
app.make_handler.

Por decidir is the deck (`deck_ui`) over every role that waits for a decision. En curso and Después are Decidir's
list beside one open card. A role in motion opens with what it asks for, as `decision_cards.build` decides it (a
mail to deal with, an application to confirm, an interview, a passed deadline), else with the step
`flow_html.next_step` offers; every button posts to the route its own screen uses. On the phone those lanes are
Proceso's rows, each opening the role's page. Nothing here calls a model or moves a stage on its own: «Decidir
ahora» is the one route of its own, and takes a paused role back through `workflow.resume_hold`.
"""
import datetime
import json
import time
import urllib.parse
from typing import Any

from tooling import (agente_tarjeta_ui, app_core as core, caso_ui, datos_zip, decision_cards, decision_cards_html, deck_ui, envio_auto, gmail_alerts, pregunta_envio, revision,
                     documents, failures, funnel_metrics, grouping, interviews, mail_recruiters, mail_replies,
                     ofertas, outreach, panorama, panorama_ui, preparando_ui, proceso_ui, second_reader, state_file, survey, triage, ui_text, vistas,
                     workflow)
from tooling.app_core import db_rows
from tooling.bank_ui import pdf_actions
from tooling.cards_html import verdict_html, verdict_summary_html
from tooling.decision import applied_companies
from tooling.flow_html import interview_when, next_step, week_sentence
from tooling.profile_edit import private_profiles
from tooling.ui_base import FILL_SCRIPT, _e, _hidden, empty_html, is_new

from tooling import rutas

LANES = (("panorama", "Panorama"), ("decidir", "Por decidir"), ("curso", "En curso"), ("despues", "Después"))
MAIL_ASKS = ("process", "assign", "opportunity")  # the cards about mail outside the lanes, drawn above them
MAIL_ASKS_SHOWN = 3
ASKS = ("reply", "offer", "sent", "gone", "interview", "stuck")  # the cards of decision_cards.build a role in motion opens with
NEXT_LABELS = {"Applied": "Ya la envié", "Phone Screen": "Tengo entrevista", "Technical": "Pasé a técnica",
               "Onsite": "Pasé a final", "Offer": "Tengo oferta"}
FIRST_SEARCH_MINUTES = 30  # the card that closes the first search stays this long, then the lanes carry on alone
# While a search runs the page asks for the first-search card every two seconds and swaps it in place. Without that
# card (another search) the page reloads every five seconds as it always did.
SEARCH_SCRIPT = """(function(){var box=document.getElementById('primera-busqueda');
if(!box){(function again(){setTimeout(function(){if(window.hunterBusy&&window.hunterBusy())again();else location.reload()},5000)})();return}
var failed=0,last=null;function tick(){fetch('/busqueda/estado',{credentials:'same-origin',headers:{Accept:'application/json'}})
.then(function(r){if(!r.ok)throw 0;return r.json()})
.then(function(d){failed=0;if(d.html!==last){last=d.html;box.innerHTML=d.html;
if(box.hasAttribute('data-tint'))box.querySelectorAll('.btn.p').forEach(function(a){a.classList.replace('p','t')})}if(d.running)setTimeout(tick,2000)})
.catch(function(){if(++failed<5)setTimeout(tick,5000)})}
setTimeout(tick,2000)})();"""
WELCOME = "Hola, soy Hunter. Te ayudo a decidir a qué vacantes postular y a no perder el hilo de ninguna."
NOT_A_SOURCE = {"Diagnóstico"}  # a failure line about Hunter's own log, not a place the search reads


def lane_href(lane, key=""):
    return f"/?carril={lane}" + (f"&k={urllib.parse.quote(key, safe='')}" if key else "")


def failed_clause(lines, waiting=()):
    """What a search could not do, from its lines (`Search.status["lines"]`, or those `sources.last_search` takes from
    the boards' report), as the predicate of a sentence about it: the
    sources it could not read, by name in the order it met them, and whether the search itself stopped on an error
    (its "Error" line). Empty when nothing failed. The first search's card and the notice above the lane after any
    other search share it, so both name the same sources."""
    names = [label for label, _, ok in lines if not ok and label not in NOT_A_SOURCE]
    if any(n.startswith("Bolsa · ") for n in names):
        names = [n for n in names if n != "Bolsas"]  # the boards' summary line; each failed board has its own
    names = list(dict.fromkeys(names))
    read = [n for n in names if n != "Error" and n not in waiting]
    parts = ([f"no pudo leer {', '.join(read)}"] if read else []) + (["se detuvo por un error"] if "Error" in names else [])
    if waiting:
        parts.append(f"dejó en espera {', '.join(dict.fromkeys(waiting))}")
    return " y ".join(parts)


def _role_name(row):
    return " · ".join(x for x in (row.get("company"), row.get("title") or "(sin título)") if x)


class Views:
    preparando: Any = None  # set by app.make_handler: Preparando's groups (preparando_ui.Views)

    def routes(self):
        return [
            rutas.Route("GET", "/", self.inicio),
            rutas.Route("GET", "/telefono/decidir.json", self.deck_json),
            rutas.Route("GET", "/busqueda/estado", self.busqueda),
            rutas.Route("GET", "/proceso", lambda h: h._redirect("/?carril=curso")),
            rutas.Route("POST", "/panorama/ver", self.panorama_ver),
            rutas.Route("GET", "/en-curso", lambda h: h._redirect("/?carril=curso")),
            rutas.Route("GET", "/entrevistas", lambda h: h._redirect("/?carril=curso")),
            rutas.Route("POST", "/conversacion/correo", self.correo),
            rutas.Route("POST", "/conversacion/pendientes", self.pendientes, mac_only="Esto se marca solo desde la Mac."),
            rutas.Route("POST", "/decidir/ahora", self.ahora),
        ]

    def __init__(self, app, copilot, move_stage):
        """`copilot` reads the situation the cards come from (copiloto_ui); `move_stage(key, to, expected)` is the role
        screen's own stage change (vacante_ui), which closing a rejection uses."""
        self.app, self.copilot, self.move_stage = app, copilot, move_stage

    # ---- above the lane ----
    def _first_search(self, found, passing, filled=True):
        """The card of the first search, inside the box the page's script keeps current: one line per source the
        search has finished with (`Search.status["lines"]`), and when it ends what it found, the sources it could not
        read by name, and a way to the roles, or, when no source answered (`read`, `unread`), that the sources failed
        and a way to them.
        `found`: roles in the pipeline; `passing`: those that pass the person's filter. `filled`: its button is the
        screen's one filled button (not while the deck below holds its own)."""
        st = self.app.search.status
        lines = "".join(f"<li>{_e(label)}: {_e(text if ok else text.removesuffix('.') + ' · con aviso')}</li>"
                        for label, text, ok in st["lines"])
        if st["running"]:
            return ("<h2>Tu primera búsqueda</h2><p>Busco en tus fuentes. Puedes seguir aquí; te aviso cuando termine.</p>"
                    f"<ul>{lines}<li class=hint>Sigo buscando…</li></ul>")
        see = f"<a class=\"btn {'p' if filled else 't'}\" href=\"/?carril=decidir\">Ver las que pasan</a>"
        if st.get("unread") and not st.get("read"):  # nothing reached the filter, so changing the profile would not help
            title = "No se completó ninguna lectura" if st.get("waiting") else "Ninguna de tus fuentes respondió"
            done = (f"<h2>{title}</h2>"
                    "<p>Por eso esta búsqueda no trajo vacantes; no es por lo que buscas. "
                    "En «Qué hice en cada fuente» está qué pasó con cada una.</p><div class=acts>"
                    + (see if passing else "") + "<a class=\"btn t\" href=/fuentes>Revisar mis fuentes</a></div>")
        else:
            names = f"{found} {'vacante' if found == 1 else 'vacantes'}"
            failed = failed_clause(st["lines"], st.get("waiting", []))
            done = (f"<h2>Encontré {names}; {passing} {'pasa' if passing == 1 else 'pasan'} tu filtro</h2>"
                    + (f"<p class=warn>Esta búsqueda {_e(failed)}. <a href=/fuentes>Ver fuentes</a></p>" if failed else "")
                    + (f"<div class=acts>{see}</div>" if passing else
                       "<p>Ninguna pasa tu filtro todavía. Puedes ajustar lo que buscas.</p>"
                       "<div class=acts><a class=\"btn t\" href=/perfil>Lo que busco</a></div>"))
        return done + (f"<details><summary>Qué hice en cada fuente</summary><ul>{lines}</ul></details>" if lines else "")

    def _showing_first_search(self):
        st = self.app.search.status
        return bool(st.get("first")) and (st["running"] or (st.get("ended") is not None
                                                            and time.monotonic() - st["ended"] < FIRST_SEARCH_MINUTES * 60))

    @staticmethod
    def _passing(candidates):
        return sum(c["result"]["recommendation"] in ("APPLY", "CONSIDER") for c in candidates)

    def busqueda(self, h):
        """The first search's card as the page's script asks for it: {running, html}, nothing else of the search."""
        running = bool(self.app.search.status["running"])
        html = ""
        if self._showing_first_search():
            candidates, _ = core.queues(h._profiles(), self.app.targets_path, self.app.scores, getattr(h, "pending", None))
            html = self._first_search(len(db_rows("SELECT key FROM opportunities")), self._passing(candidates))
        h._send(200, json.dumps({"running": running, "html": html}), ctype="application/json; charset=utf-8")

    def _last_search(self):
        """The newest search that is over (`Search.last`), or None. A search the boards' report speaks of is left out
        once it is older than the search reminder allows, which then takes its place above the lane."""
        st = self.app.search.last()
        if st and st.get("report"):
            on, today = workflow.date(st["finished_on"]), workflow.date(core._today())
            if not (on and today) or (today - on).days > decision_cards.STALE_DAYS:
                return None
        return st

    def _failed_sources(self):
        """After a search that is over: (its sentence, the notice) naming the sources that failed, with the way to
        Fuentes; ("", "") when none failed."""
        st = self._last_search()
        if not st:
            return "", ""
        failed = failed_clause(st["lines"], st.get("waiting", []))
        if not failed:
            return "", ""
        sentence = f"La búsqueda {decision_cards_html.search_when(st['finished_on'], st['finished'], core._today())} {failed}"
        return sentence, f"<p class=warn role=status>{_e(sentence)}. <a href=/fuentes>Ver fuentes</a></p>"

    def _above(self, h, cards, rows, candidates, filled):
        """At most one card above the lane: the first search, «Empecemos» before a profile, the sources that failed,
        or the reminder to search when no search ran for days. Returns (its title, its HTML), ("", "") for none: the
        title is the line Panorama folds it into."""
        if self._showing_first_search():
            return ("Tu primera búsqueda", f"<article class=\"box dcard\" id=primera-busqueda aria-live=polite{'' if filled else ' data-tint'}>"
                    f"{self._first_search(len(rows), self._passing(candidates), filled)}</article>")
        today, csrf = core._today(), h.sess["csrf"]
        bring = next((c for c in cards if c["kind"] == "bring"), None)
        if bring:
            h.sess["desde"] = "conversacion"  # a cancelled or refused import comes back here (datos_ui)
            return (decision_cards_html.title_of(bring, today),
                    decision_cards_html.card_html(bring, csrf, today, 1, main="p" if filled else "t"))
        failed = self._failed_sources()
        if failed[1]:
            return failed
        search = next((c for c in cards if c["kind"] == "search"), None)
        return (decision_cards_html.title_of(search, today), decision_cards_html.card_html(search, csrf, today, 1)) if search else ("", "")

    @staticmethod
    def _notices(gmail, warning, above, asks, cards):
        """Panorama's folded line: (title, HTML) of each warning and card the other lanes draw above themselves, in
        the same order."""
        n = sum(c["kind"] in MAIL_ASKS for c in cards)
        found = [("Reconecta Gmail", gmail), ("Calificando con el perfil de ejemplo", warning), above,
                 (f"{n} {'pregunta' if n == 1 else 'preguntas'} del correo", asks)]
        return [(title, html) for title, html in found if html]

    @staticmethod
    def _mail_asks(csrf, cards, today):
        """The questions mail raises about a process Hunter has not in motion, above whichever lane is open: the first
        three, and how many wait behind them."""
        asks = [c for c in cards if c["kind"] in MAIL_ASKS]
        shown = "".join(decision_cards_html.card_html(c, csrf, today, 10 + n, main="t")  # the lane below keeps the one filled button
                        for n, c in enumerate(asks[:MAIL_ASKS_SHOWN]))
        more = len(asks) - MAIL_ASKS_SHOWN
        return shown + (f"<p class=hint>Otras {more} preguntas del correo esperan; aparecen cuando contestes estas.</p>" if more > 0 else "")

    def _head(self, rows, hist, today, fresh, foot: bool | str = False):
        """The home's top. With `foot` (Panorama's) the top keeps the date and the lane's name, and the week's sentence
        and rate come back as a closed `<details>` for the page's foot, never both."""
        day = workflow.date(today) or datetime.date.today()
        when = f"{decision_cards_html.WEEKDAYS[day.weekday()]} {day.day} {ui_text.MONTHS[day.month - 1]}"
        eyebrow = f"<p class=screen-eyebrow>Oportunidades · {when}</p>"
        if fresh:  # a first start has no week to tell
            return "" if foot == "week" else f"<div class=home-head>{eyebrow}<h1 class=voice>{_e(WELCOME)}</h1></div>"
        if foot is True:
            return f"<div class=home-head>{eyebrow}<h1 class=voice>Tus oportunidades</h1></div>"
        s = funnel_metrics.summarize(rows, hist)
        rate = (f"<p class=hint>Llegan a primera llamada: <span class=num>{_e(ui_text.rate(s['screened'], s['submitted']))}"
                "</span></p>" if s["submitted"] else "")
        sentence = f"<a href=/embudo>{_e(week_sentence(hist, today))}</a>"
        if foot == "week":
            return (f"<details class=pano-week><summary>Tu semana</summary><p class=voice>{sentence}</p>{rate}</details>")
        return f"<div class=home-head>{eyebrow}<h1 class=voice>{sentence}</h1>{rate}</div>"

    @staticmethod
    def _offer(h, fresh):
        """«Crea tu perfil de valor con IA»: one quiet offer row under the lane while its condition holds."""
        if fresh or all(survey.value_state(h._profiles())):
            return ""
        return ('<div class="box offer-row" data-offer=valor><p><a href=/perfil/encuesta>'
                '<b>Crea tu perfil de valor con IA</b></a> · Habla con Hunter, revisa tus listas y deja que el '
                'modelo lea tus vacantes con ellas.</p></div>')

    # ---- the lanes ----
    @staticmethod
    def _to_decide(candidates, today):
        """Every role that waits for a decision, as the deck deals them: the new ones first, each part in the order
        Nuevas always had."""
        done = applied_companies(today)
        for r in candidates:
            r["same"] = done.get(grouping.company_key(r.get("company")))
        fresh = [r for r in candidates if is_new(r, today)]
        return deck_ui.order(fresh) + deck_ui.order([r for r in candidates if r not in fresh])

    @staticmethod
    def _deck_after(moving, held):
        """The line under the deck's end: how many roles are in motion and when the next paused one comes back."""
        parts = []
        if moving:
            n = len(moving)
            parts.append(f'<a href="/?carril=curso">{n} {"sigue" if n == 1 else "siguen"} en curso</a>')
        if held:
            why = held[0]["why"]
            parts.append(f'<a href="/?carril=despues">la próxima en pausa {_e(why[:1].lower() + why[1:])}</a>')
        return f"<p class=hint>{' · '.join(parts)}.</p>" if parts else ""

    def _decide_lane(self, h, deck, moving, held, profiles):
        # `k` asks for one role's card as the lane deals it now (the deck's re-read after a refusal, «Decidir
        # ahora»); an empty deck means that role is no longer listed.
        k = h.q.get("k")
        roles = [r for r in deck if r["key"] == k] if k else deck
        return deck_ui.deck_html(roles, h.sess["csrf"], "/?carril=decidir", profiles, h.nonce,
                                 after=self._deck_after(moving, held), embedded=h.q.get("desde") == "panorama" and bool(k))

    @staticmethod
    def _row(i, lane, mark):
        """One role in motion as a row of the list: the answer first, then company and title. `mark` is "current" for
        the row the person opened and "default" for the one the case shows on its own."""
        r = i["row"]
        name = i.get("name") or _role_name(r)
        state = {"current": "class=\"item plain\" aria-current=true", "default": "class=\"item plain on\""}.get(mark, "class=\"item plain\"")
        return (f"<a {state} href=\"{_e(lane_href(lane, r['key']))}#caso\" data-row><span class=item-main>"
                f"<span class=item-t><span>{proceso_ui._why(i)}</span></span>"
                f"<span class=item-s><span>{_e(name)}</span></span></span></a>")

    def _list_case(self, h, lane, groups, case_of):
        """Decidir's list and case: rows by group, the chosen one's case beside them (the first row without a
        choice, so the pane is never empty). A group is (title, items) or (title, items, fold): with a fold its rows
        sit in a closed `<details>` that opens on the chosen role. An item with `members` stands for those roles:
        choosing one of them opens its own case."""
        listed = [i for g in groups for i in g[1]]
        chosen = next((i for i in listed + [m for i in listed for m in i.get("members", ())] if i["row"]["key"] == h.q.get("k")), None)
        shown = chosen or listed[0]
        rows = []
        for title, group, *fold in groups:
            marked = [self._row(i, lane, "current" if i is chosen else "default" if i is shown else "") for i in group]
            if fold and fold[0]:
                rows.append(f"<details class=espera{' open' if chosen in group else ''}><summary>{_e(fold[0])}</summary>"
                            + "".join(marked) + "</details>")
            else:
                rows.append(f"<h2 class=cohead>{_e(title)}</h2>" if title else "")
                rows += marked
        case = (f"<a class=case-dim href=\"{_e(lane_href(lane))}\" tabindex=-1 aria-hidden=true></a>"
                f"<section class=case id=caso tabindex=-1 aria-labelledby=caso-t>{case_of(shown, bool(chosen))}</section>")
        return f"<div class=\"decide has-case{' open' if chosen else ''}\"><div class=list>{''.join(rows)}</div>{case}</div>"

    @staticmethod
    def _note(h):
        """The result of a press in the case, taken from the page's top: on a narrow window the case is a sheet over
        the page, which would cover it there."""
        kind, text = h.sess.get("flash") or (None, "")
        if not kind:
            return ""
        h.sess["flash"] = None
        return f"<p class=\"flash{' err' if kind == 'err' else ''}\" role=status>{_e(text)}</p>"

    def _case_head(self, h, i, lane, close, meta, name=None):
        """The role's name (or `name`), its dates and, in a case the person opened, the result of their last press there."""
        r = i["row"]
        back = getattr(h, "pano_back", None) or lane_href(lane)  # a case opened from Panorama closes onto its row
        closer = f"<a class=btn href=\"{_e(back)}\" data-close-case>Cerrar</a>" if close else ""
        return (f"<div class=sheet-head><div><h2 id=caso-t>{_e(_role_name(r) if name is None else name)}</h2>"
                f"<p class=hint>{meta}</p></div>{closer}</div>" + (getattr(h, "pano_strip", "") if close else "")
                + (self._note(h) if close else ""))

    @staticmethod
    def _dates(i, today):
        """The stage as a chip and its dates: the booked interview, since when, the deadline, the dates its mail named."""
        c = i["clock"]
        stage = proceso_ui.STAGE_ONE.get(i["stage"], "")
        chip = ('<span class="chip is-ok">Oferta</span>' if i["stage"] == "oferta" else
                f"<b class=stage>{_e(stage)}</b>" if stage else "")
        parts = [chip] if chip else []
        if c.get("booking"):
            parts.append("Entrevista " + _e(interview_when(c["booking"], today)[0]))
        if c.get("since"):
            parts.append(f"desde el {_e(ui_text.date(c['since']))}")
        if c.get("due") and c.get("state") != "closed" and i["stage"] != "oferta":  # an offer's day is the one confirmed
            parts.append(f"plazo {_e(ui_text.date(c['due']))}")
        parts += [f"del correo: {_e(ui_text.mail_date(d))}" for d in mail_replies.dates_for(i["row"]["key"], today)]
        return " · ".join(parts)

    def _revision(self, h, rows, profiles, events):
        """The end-to-end review of the one role whose case is open ({key: notices}); a failed read draws no notice."""
        row = core.find_row(h.q.get("k", ""), self.app.targets_path) if h.q.get("k") else None  # its folder and drafts
        if row is None or (row.get("status") or "") not in workflow.STAGES:
            return {}
        try:
            result = core.score_row(row, profiles, memo=self.app.scores)[1] if row.get("jd_path") else {}
            sent = next((x for x in envio_auto.registro() if x["key"] == row["key"]), None)
            asked = row["key"] not in (h.sess.get("todavia") or ()) and pregunta_envio.asks(
                row, getattr(getattr(self.preparando, "form", None), "visits", None), h.sid)  # Preparando's own signal, «Todavía no» included
            return {row["key"]: revision.avisos(
                row, result, evaluating=second_reader.enabled(), events=events, cuts=revision.cuts_of(result, profiles), asked=asked,
                gmail=gmail_alerts.shown_state(self.app.gmail_state), today=core._today(),
                click=datetime.date.fromtimestamp(sent["at"]) if sent else None)}
        except (OSError, ValueError, KeyError, state_file.Unreadable) as exc:
            failures.record("Revisión de la vacante", exc)
            return {}

    def _review_html(self, h, cards, today):
        """The review's card after the role's own asks: it holds no filled button and is never the role's next step."""
        return "".join(f"<article class=ask data-card=revision aria-labelledby=revision-{n}><h3 id=revision-{n}>"
                       f"{_e(decision_cards_html.title_of(card, today))}</h3>"
                       f"{decision_cards_html.BODIES['revision']({**card, 'back': '/'}, h.sess['csrf'], today, 't')}</article>"
                       for n, card in enumerate(cards))

    def _answered_offers(self):
        try:
            return set(ofertas.index())
        except state_file.Unreadable:
            return set()

    def _asks_html(self, h, i, asks, back, today):
        """What the role asks for, as the cards of decision_cards.build drew it, in their order; the first holds the
        screen's one filled button. Without one, the role's next step is that button."""
        csrf, r = h.sess["csrf"], i["row"]
        out = []
        for n, card in enumerate(asks):
            body = decision_cards_html.BODIES[card["kind"]]({**card, "back": back}, csrf, today, "p" if n == 0 else "t")
            out.append(f"<article class=ask data-card={card['kind']} aria-labelledby=pide-{n}><h3 id=pide-{n}>"
                       f"{_e(decision_cards_html.title_of(card, today))}</h3>{body}</article>")
        if not out:
            label, href = i["label"], i["href"]
            if not label:
                label, href = next_step(r, i["clock"], workflow.history(), today, outreach.records())
            out.append(f"<div class=acts><a class=\"btn p\" href=\"{_e(href)}\">{_e(label)}</a></div>")
        return "".join(out)

    def _documents(self, h, row):
        try:
            root = documents.role_root(row)
            pdfs = [(documents.current_pdf(root, "cv"), "del CV"), (documents.current_pdf(root, "nota"), "de la nota")]
        except (OSError, ValueError, KeyError):
            pdfs = []
        shown = "".join(pdf_actions(row, entry, h.sess["csrf"], what) for entry, what in pdfs if entry)
        k = urllib.parse.quote(row["key"], safe="")
        return ("<details class=fold><summary>Documentos</summary>"
                + (shown or "<p class=hint>Aún no hay CV ni nota en PDF para esta vacante.</p>")
                + f"<p><a href=\"/documentos?k={k}\">Revisar documentos y copias enviadas</a></p></details>")

    def _why_chosen(self, h, row):
        if not row.get("jd_path"):
            return ""
        try:
            res = core.score_row(row, h._profiles(), memo=self.app.scores)[1]
        except (OSError, ValueError, KeyError):  # the posting is gone since: the case is drawn without its verdict
            return ""
        return (f"<details class=fold><summary>Por qué la elegiste</summary>{verdict_summary_html(res)}"
                f"{verdict_html(res, h._profiles())}</details>")

    @staticmethod
    def _other_steps(csrf, row, back, skip=""):
        """The stage menu: the next stage and closing, through the stage route the role's page posts to. `skip` is a
        stage the case already offers."""
        status = row.get("status") or ""
        nxt = workflow.NEXT.get(status)
        forms = [(nxt, NEXT_LABELS[nxt])] if nxt and nxt != skip else []
        forms.append(("Withdrawn", "Ya no voy a postular" if status in proceso_ui.PREPARING else "Cerrar"))
        buttons = "".join(f"<form method=post action=/etapa>{_hidden(csrf, k=row['key'], etapa=to, actual=status, volver=back)}"
                          f"<button>{_e(label)}</button></form>" for to, label in forms)
        return f"<details class=fold><summary>Otros pasos</summary><div class=acts>{buttons}</div></details>"

    def _prepared(self, h, row, back):
        """The role's finished case, when Hunter prepared one; its own page leads with «Llenar en Hunter»."""
        try:
            result = core.score_row(row, h._profiles(), memo=self.app.scores)[1] if row.get("jd_path") else None
        except (OSError, ValueError, KeyError):
            return ""
        return caso_ui.block(row, result, h.sess["csrf"], h.nonce, back, h.sess.get("via") != "phone") if result else ""

    def _curso_case(self, h, i, close, asks, today):
        r = i["row"]
        full = core.find_row(r["key"], self.app.targets_path) or r  # its folder and posting, for the folds
        back = lane_href("curso", r["key"])
        mine = [c for c in asks if c["row"]["key"] == r["key"] and c["kind"] != "revision"]
        review = [c for c in asks if c["row"]["key"] == r["key"] and c["kind"] == "revision"]
        skip = "Applied" if any(c["kind"] in ("sent", "gone") for c in mine) else ""
        return (self._case_head(h, i, "curso", close, self._dates(i, today))
                + self._asks_html(h, i, mine, back, today) + self._review_html(h, review, today) + self._prepared(h, full, back)
                + agente_tarjeta_ui.box_html(h, full, "curso")
                + self._documents(h, full) + self._why_chosen(h, full) + self._other_steps(h.sess["csrf"], r, back, skip)
                + f"<p><a href=\"/vacante?k={urllib.parse.quote(r['key'], safe='')}\">Abrir la vacante completa</a></p>")

    def _despues_case(self, h, i, close, today):
        r = i["row"]
        k = urllib.parse.quote(r["key"], safe="")
        return (self._case_head(h, i, "despues", close, _e(i["why"]))
                + f"<div class=acts><form method=post action=/decidir/ahora>{_hidden(h.sess['csrf'], k=r['key'])}"
                  "<button class=p>Decidir ahora</button></form>"
                  f"<a class=btn href=\"/vacante?k={k}\">Abrir la vacante</a></div>"
                + agente_tarjeta_ui.box_html(h, r, "despues"))

    def _phone_rows(self, shown):
        """On the phone a lane is Proceso's rows: each opens the role's page, the first one's step is filled."""
        return "<div class=rows>" + "".join(proceso_ui.row_html(i, n == 0) for n, i in enumerate(shown)) + "</div>"

    @staticmethod
    def _phone_groups(groups):
        """En curso on the phone: the same groups as the Mac's list, as Proceso's rows; the first row with a step
        has the filled button, and a folded group is a closed `<details>`."""
        first = next((i for g in groups for i in g["items"] if i["label"]), None)
        out = []
        for g in groups:
            rows = "<div class=rows>" + "".join(proceso_ui.row_html(i, i is first) for i in g["items"]) + "</div>"
            out.append(f"<details class=espera><summary>{_e(g['fold'])}</summary>{rows}</details>" if g["fold"]
                       else f"<h2 class=cohead>{_e(g['title'])}</h2>{rows}")
        return "".join(out)

    def _bundle_case(self, h, i, close):
        """The roles still to prepare as one case: Por enviar prepares them in order; its fold lists them."""
        n = len(i["members"])
        links = "".join(f"<li><a href=\"{_e(lane_href('curso', m['row']['key']))}#caso\">{_e(_role_name(m['row']))}</a></li>"
                        for m in i["members"])
        return (self._case_head(h, i, "curso", close, _e(i["name"]), name=i["why"].split(" · ")[0])
                + "<div class=acts><a class=\"btn p\" href=\"/por-enviar\">Preparar en orden</a></div>"
                + f"<details class=fold><summary>Ver las {n}</summary><ul class=por-preparar>{links}</ul></details>")

    def _only_case(self, h, lane, items, case_of):
        """The case of the role `k` asked for from Panorama, alone and with its own actions, to be drawn in the place of
        Panorama's stage list. None when the visit did not come from Panorama or the role is not among `items`."""
        chosen = next((i for i in items + [m for i in items for m in i.get("members", ())] if i["row"]["key"] == h.q.get("k")), None)
        if chosen is None or h.q.get("desde") != "panorama":
            return None
        return f"<section class=case id=caso tabindex=-1 aria-labelledby=caso-t>{case_of(chosen, True)}</section>"

    @staticmethod
    def _keys_of(item):
        """The keys an item of a lane answers to: its own role and, for the roles still to prepare, each of them."""
        return {item["row"]["key"], *(m["row"]["key"] for m in item.get("members", ()))}

    def _left_the_list(self, h, lane, deck, moving, held):
        """The line a case opened from Panorama shows instead of any role's actions when its key is no longer in the
        lane it names (the role moved on, or the lane is empty); None when the key is there or nothing was asked."""
        key = h.q.get("k")
        if h.q.get("desde") != "panorama" or not key or lane == "panorama":
            return None
        present = {"decidir": {r["key"] for r in deck},
                   "curso": {k for i in moving for k in self._keys_of(i)},
                   "despues": {i["row"]["key"] for i in held}}[lane]
        if key in present:
            return None
        back = panorama_ui.back_url(h.q, focus=False)  # the row is gone, so there is none to focus
        return f"<p class=hint>Esa oportunidad ya salió de esta lista. <a href=\"{_e(back)}\">Volver a Panorama</a></p>"

    def _curso_lane(self, h, moving, asks, today):
        # Interview transcripts that wait for their evaluation lead the lane, folded, only when there are some.
        retro = proceso_ui.retro_notice()
        if not moving:
            return retro + empty_html("/", "Nada en curso", "Lo que decidas postular aparece aquí con su siguiente paso.",
                                      ("/decidir", "Ver todas"))
        groups = proceso_ui.groups(moving, today)
        case_of = lambda i, close: (self._bundle_case(h, i, close) if i.get("members") else self._curso_case(h, i, close, asks, today))  # noqa: E731
        one = self._only_case(h, "curso", [i for g in groups for i in g["items"]], case_of)
        if one is not None:
            return retro + one
        if h.sess.get("via") == "phone":
            return retro + self._phone_groups(groups)
        return retro + self._list_case(h, "curso", [(g["title"], g["items"], g["fold"]) for g in groups], case_of)

    def _despues_lane(self, h, held, today):
        if not held:
            return empty_html("/", "Nada para después",
                              "Lo que dejes para dentro de 7 días o para otra fecha vuelve aquí con su día.")
        case_of = lambda i, close: self._despues_case(h, i, close, today)  # noqa: E731
        one = self._only_case(h, "despues", held, case_of)
        if one is not None:
            return one
        if h.sess.get("via") == "phone":
            return self._phone_rows(held)
        return self._list_case(h, "despues", (("", held),), case_of)

    # ---- the page ----
    def inicio(self, h):
        try:
            self.app.caso_auto.after_scheduled()  # cheap: reads the state and the reports folder's names
        except Exception as exc:  # an unwritable state must not take the home down
            failures.record("Caso listo", exc)
        today, profiles = core._today(), h._profiles()
        rows, hist = db_rows("SELECT * FROM opportunities"), workflow.history()
        candidates, _ = core.queues(profiles, self.app.targets_path, self.app.scores, getattr(h, "pending", None))
        deck = self._to_decide(candidates, today)
        listed = proceso_ui.items(core.in_progress(), hist, today, outreach.records(), interviews.records(),
                                  proceso_ui.offer_days(mail_replies.load_events()))
        moving = [i for i in listed if i["group"] != "pausa"]
        held = [i for i in listed if i["group"] == "pausa"]
        if h.q.get("carril") in dict(LANES):
            lane = h.q["carril"]
        elif vistas.panorama_abre() == "panorama":
            lane = "panorama"
        else:
            lane = "decidir" if deck else "curso"
        profiled = bool(private_profiles())
        sit = self.copilot.situation(h, candidates, rows, hist)
        if not profiled:  # a search before the person's own profile would score with the example one
            sit = {**sit, "search": None}
        events = mail_replies.load_events()
        cards = decision_cards.build(sit, rows, hist, events, outreach.records(),
                                     {"bring": not profiled and h.sess.get("via") != "phone"}, self._answered_offers(),
                                     recruiters=mail_recruiters.load(),
                                     gone={k: c["checked_on"] for k, c in core.posting_checks().items() if c["state"] == "closed"},
                                     revision=self._revision(h, rows, profiles, events))
        fresh = not rows and not profiled
        inside = h.q.get("desde") == "panorama" and bool(h.q.get("k")) and lane != "panorama"  # a case drawn in Panorama's own place
        points = self._panorama_points(deck, moving + held, profiles, today) if lane == "panorama" or inside else []
        kinds = panorama_ui.kinds_of(name for name, _ in profiles)
        strip = panorama_ui.back_strip(h.q, points, kinds)
        h.pano_back = panorama_ui.back_url(h.q) if h.q.get("desde") == "panorama" and h.q.get("k") else None
        h.pano_strip = strip if lane in ("curso", "despues") else ""
        notice = self._said(h) if lane == "panorama" or inside else ""
        left = self._left_the_list(h, lane, deck, moving, held)
        view = "panorama" if inside or lane == "panorama" else lane  # the frame follows what is shown: a case in the funnel is Panorama
        pano = view == "panorama"
        title_above, above = self._above(h, cards, rows, candidates, filled=not ((view == "decidir" and deck) or (inside and left is None)))  # the case in the funnel keeps its own filled button
        # On a first start the «Empecemos» card already offers the profile; the example warning waits for real roles.
        warning = "" if fresh and "data-card=bring" in above else h._example_warning()
        gmail, asks = h._gmail_reconnect(), self._mail_asks(h.sess["csrf"], cards, today)
        top = self._head(rows, hist, today, fresh, foot=pano)
        stage = panorama_ui.stage_of(h.q) if lane == "panorama" else None
        prep = (self.preparando.panel(h, [p["key"] for p in points if p["stage"] == 1])
                if lane == "panorama" and stage == 1 and self.preparando else None)
        if prep is not None and h.q.get("parcial"):  # the groups alone, for the page's own refresh (preparando_ui.SCRIPT)
            if h.q.get("foco") == "1" and h.sess.get("via") != "phone":  # the person's focused window is looking at it
                self.app.avisos.looking()
            return h._send(200, panorama_ui.fragment(points, h.q, h.sess["csrf"], prep), "text/html; charset=utf-8")
        drawn = {"notice": notice, "head": top, "notices": self._notices(gmail, warning, (title_above, above), asks, cards)} if pano else {}
        if left is not None:
            body = left
        elif lane == "panorama":
            body = panorama_ui.lane(points, h.q, h.sess["csrf"], vistas.panorama_ver(), vistas.panorama_cometa(), kinds, prep=prep, **drawn)
        elif lane == "decidir":
            body = self._decide_lane(h, deck, moving, held, profiles)
        elif lane == "curso":
            body = self._curso_lane(h, moving, [c for c in cards if c["kind"] in ASKS + ("revision",)], today)
        else:
            body = self._despues_lane(h, held, today)
        if lane == "decidir":  # also over the line of a role that left Por decidir: it says where the role stands now
            body = strip + body
        if inside:
            body = panorama_ui.lane(points, h.q, h.sess["csrf"], vistas.panorama_ver(), vistas.panorama_cometa(), kinds, case=body, **drawn)
        st = self.app.search.status
        # Panorama draws the top, the notices (folded into one line) and the week (at the foot) itself.
        page = body + self._head(rows, hist, today, fresh, foot="week") if pano else gmail + warning + top + above + asks + body
        h.page(lane_href(view), "Oportunidades", page + self._offer(h, fresh),
               script=(SEARCH_SCRIPT if st["running"] else "") + (panorama_ui.SCRIPT if pano else "")
               + (FILL_SCRIPT + preparando_ui.SCRIPT if prep and prep["rows"] else ""))

    def _said(self, h):
        """Hunter's answer to the decision the address names (`dijo`, a deck send id of this session), said once: the
        receipt Decidir keeps, never a copy the browser carried, so another visit or session never shows it."""
        got = getattr(self.app, "receipt_once", lambda *_: None)(h.sess["csrf"], h.q.get("dijo", ""))
        if not got:
            return ""
        signature, short = got
        return panorama_ui.said_html(short["mensaje"], signature[0], signature[1], short["aviso"])

    def _panorama_points(self, deck, listed, profiles, today):
        """One point per role for Panorama, also when a case opened from it keeps the funnel around it: the deck's roles to
        decide, then every role in motion or paused, each with the group and step `proceso_ui.classify` gave it and the
        triage result `core.score_row` reads for it."""
        recruiters, receipts = mail_recruiters.followed_keys(), outreach.records()
        out = [panorama.point(r, 0, "sin", r["result"], origin_=panorama.origin(r, recruiters), days=None,
                              href=lane_href("decidir", r["key"]), step="Decidir", posting=r.get("posting")) for r in deck]
        rows = ({r["key"]: r for r in core.enriched([i["row"] for i in listed], self.app.targets_path)} if listed else {})
        # One hash of the profiles and one evaluation key for the whole funnel, as `core.queues` does for its rows.
        profiles_key, evaluation_key = (second_reader.profiles_hash(profiles), triage.evaluation_key(profiles)) if listed else (None, None)
        for i in listed:
            row = rows.get(i["row"]["key"]) or i["row"]
            try:
                result = core.score_row(row, profiles, memo=self.app.scores, profiles_key=profiles_key, evaluation_key=evaluation_key)[1] if row.get("jd_path") else None
            except OSError:
                result = None
            row = {**row, "ref_state": outreach.referral_state(receipts, row["key"])}
            lane = "despues" if i["group"] == "pausa" else "curso"
            out.append(panorama.point(row, panorama.stage_index(i), panorama.state_of(i), result,
                                      origin_=panorama.origin(row, recruiters), days=panorama.days_since(i["clock"].get("since"), today),
                                      href=lane_href(lane, row["key"]), step=i["label"], why=i["why"],
                                      posting=row.get("posting")))
        return out

    def panorama_ver(self, h, form):
        """«Guardar» of Panorama's «Ver»: the four choices, kept beside Historial's."""
        try:
            vistas.save_panorama_ver({name: form.get(name, "") for name in vistas.PANORAMA_VER})
            h._flash("ok", "Guardado: Panorama se ve como elegiste.")
        except (ValueError, OSError) as error:
            h._flash("err", str(error))
        h._redirect(lane_href("panorama"))

    def deck_json(self, h):
        """GET /telefono/decidir.json: Por decidir as the iPhone app's native deck reads it, from the same roles, in
        the same order and with the same scores as the home's lane (`_to_decide` over `core.queues`), plus the week's
        sentence and the session's token its decisions carry to /disposicion. `k` asks for one role's card as the
        lane deals it now, which is how the app brings a refused card back; no card means the role is no longer
        listed. Only a paired phone's session opens it."""
        if h.sess.get("via") != "phone":
            return h._send(403, json.dumps({"error": "Esto se abre solo desde la app del teléfono."}, ensure_ascii=False),
                           "application/json; charset=utf-8")
        today, profiles = core._today(), h._profiles()
        candidates, _ = core.queues(profiles, self.app.targets_path, self.app.scores, getattr(h, "pending", None))
        deck = self._to_decide(candidates, today)
        k = h.q.get("k")
        roles = [r for r in deck if r["key"] == k] if k else deck
        data = deck_ui.deck_data(roles, profiles, h.sess["csrf"], week_sentence(workflow.history(), today))
        h._send(200, json.dumps(data, ensure_ascii=False), "application/json; charset=utf-8")

    def ahora(self, h, form):
        """«Decidir ahora»: a paused role back among the ones to decide, dealt on its own."""
        key = form.get("k", "")
        try:
            workflow.resume_hold(key, core._today())
        except ValueError as e:
            h._flash("err", str(e))
            return h._redirect(lane_href("despues"))
        h._flash("ok", "Volvió a Por decidir.")
        h._redirect(lane_href("decidir", key))

    # ---- choices that only mark something as dealt with ----
    def correo(self, h, form):
        """«Ya respondí» and a rejection's «Cerrar»: the mail gets its handled mark; Cerrar also archives a role still open."""
        how = {"respondido": "answered", "cerrar": "closed"}.get(form.get("que", ""))
        try:
            if how is None:
                raise ValueError("No reconozco esa respuesta.")
            with self.app.lock:
                mail = next((e for e in mail_replies.load_events() if e.get("id") == form.get("id") and e.get("key")), None)
                if mail is None:
                    raise ValueError("No encuentro ese correo; recarga la página.")
                if (how == "closed") != (mail.get("kind") == "rejection"):
                    raise ValueError("Esa respuesta no corresponde a este correo.")
                role = db_rows("SELECT status FROM opportunities WHERE key=?", (mail["key"],))
                if how == "closed" and role and (role[0]["status"] or "") in workflow.STAGES:
                    self.move_stage(mail["key"], "Withdrawn", form.get("actual", ""))
                mail_replies.settle(mail["id"], how, core._today())
            h._flash("ok", "Anotado: ya respondiste." if how == "answered" else "Cerrado.")
        except ValueError as e:
            h._flash("err", str(e))
        h._redirect(h._back(form))

    def pendientes(self, h, form):
        """«Ya quedó» on «Lo que falta» (Ajustes): this Mac's import record gets its done day."""
        try:
            with self.app.lock:
                if not datos_zip.finish_setup(self.app.data_root, core._today()):
                    raise ValueError("No hay una importación pendiente en esta Mac.")
            h._flash("ok", "Listo: esta Mac ya tiene lo que faltaba.")
        except (OSError, ValueError) as e:
            h._flash("err", str(e))
        h._redirect("/ajustes")
