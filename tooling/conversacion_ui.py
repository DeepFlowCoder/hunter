"""Conversación (the home), Proceso and Historial. `Views` is built and routed in app.make_handler.

Hunter opens with one sentence on how the search is going, every decision it asks for comes as a card
(`decision_cards`, three at a time) and what the person chose reads as their own messages; the figures of the
search stand in the panel beside it. A card's buttons post to the route its own
screen uses; the two routes here only mark a mail or the set-up list as dealt with. The composer understands a
few phrases by local rules (`conversacion.interpret`); anything else offers the reviewed copilot question. No
view calls a model and nothing typed is saved: a typed line is answered by rendering the page, never by storing it.
"""
import os
import urllib.parse

try:
    import app_core as core
    import conversacion
    import datos_zip
    import decision_cards
    import funnel_metrics
    import mail_replies
    import outreach
    import pipeline_db
    import role_fit
    import survey
    import ui_text
    import workflow
    from app_core import db_rows
    from decision_cards_html import WEEKDAYS, card_html, title_of
    from flow_html import first_call_figure_html, first_calls_html, interview_card_html, leading_interview, letter_html, week_sentence
    from profile_edit import private_profiles
    from ui_base import LIBRARY, _e, _hidden, tabs_html
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling import (app_core as core, conversacion, datos_zip, decision_cards, funnel_metrics, mail_replies, outreach,
                         pipeline_db, role_fit, survey, ui_text, workflow)
    from tooling.app_core import db_rows
    from tooling.decision_cards_html import WEEKDAYS, card_html, title_of
    from tooling.flow_html import first_call_figure_html, first_calls_html, interview_card_html, leading_interview, letter_html, week_sentence
    from tooling.profile_edit import private_profiles
    from tooling.ui_base import LIBRARY, _e, _hidden, tabs_html

CARDS_AT_A_TIME = 3
PAST_MESSAGES = 5
PANELS = {"proceso": "Proceso", "historial": "Historial", "biblioteca": "Biblioteca"}
HISTORY_PAGE = 40
PANEL_HISTORY = 6
WELCOME = "Hola, soy Hunter. Te ayudo a decidir a qué vacantes postular y a no perder el hilo de ninguna."


def _door(row):
    return "/vacante?k=" + urllib.parse.quote(row["key"], safe="")


def _more(raw, step, cap=200):
    """How many items a link asks for: the query value, bounded, else one step."""
    return min(int(raw), cap) if str(raw or "").isdigit() and int(raw) >= step else step


class Views:
    def __init__(self, app, copilot, move_stage):
        """`move_stage(key, to, expected)` is the role screen's own stage change (vacante_ui): closing a rejection uses it."""
        self.app, self.copilot, self.move_stage = app, copilot, move_stage

    # ---- data ----
    def _rows(self):
        return db_rows("SELECT * FROM opportunities")

    def _names(self, rows):
        return {r["key"]: r for r in rows}

    def _records(self, h):
        """What the person already dealt with, read once per page: (mail states, message receipts, this Mac's import)."""
        mac = h.sess.get("via") != "phone"
        return mail_replies.load_events(), outreach.records(), datos_zip.import_record(self.app.data_root) if mac else {}

    # ---- the conversation ----
    def _opening(self, rows, hist, today, hero, fresh=False):
        """How the search goes, in one sentence. `hero`: the interview that leads the page, when one does."""
        day = workflow.date(today)
        who = f"<p class=eyebrow>Hunter · {WEEKDAYS[day.weekday()]} {day.day} {ui_text.MONTHS[day.month - 1]}</p>"
        if fresh:  # a first start has no week to tell
            return f"<div class=say-hunter>{who}<p class=voice>{_e(WELCOME)}</p></div>"
        parts = [f"<div class=say-hunter>{who}<p class=voice>{_e(week_sentence(hist, today))}</p></div>"]
        if hero:
            parts.append(interview_card_html(hero))
        if day.weekday() == 6:  # on Sunday the letter comes to the conversation
            decisions = db_rows("SELECT * FROM app_decisions") if os.path.isfile(pipeline_db.DB) else []
            parts.append(letter_html(funnel_metrics.weekly(rows, hist, outreach.records(), decisions, today)))
        return "".join(parts)

    def _past(self, rows, hist, records):
        names = self._names(rows)
        decisions = db_rows("SELECT key, day, choice, reason FROM app_decisions ORDER BY id")
        out = []
        for m in conversacion.messages(decisions, hist, *records, limit=PAST_MESSAGES):
            row = names.get(m["key"])
            if m["key"] and not row:
                continue
            link = (f"<a href=\"{_e(_door(row))}\">{_e(row.get('company') or row.get('title') or 'la vacante')}</a>" if row else "")
            out.append(f'<div class="say me"><p>{_e(m["before"])}{link}{_e(m["after"])}</p></div>')
        return f"<div class=mine>{''.join(out)}</div>" if out else ""

    def _waiting(self, h, sit, rows, hist, records):
        mails, receipts, imported = records
        profiled = bool(private_profiles())
        if not profiled:  # a search before the person's own profile would score with the example one
            sit = {**sit, "search": None}
        return decision_cards.build(sit, rows, hist, mails, receipts,
                                    {"bring": not profiled and h.sess.get("via") != "phone", "record": imported})

    def _cards(self, h, cards, shown, today, filled):
        """The waiting cards. `filled`: the first one's main button is the screen's filled one."""
        profiles = h._profiles()
        out = [card_html(c, h.sess["csrf"], today, n, profiles, "p" if filled and n == 1 else "t")
               for n, c in enumerate(cards[:shown], 1)]
        if any(c["kind"] == "bring" for c in cards[:shown]):
            h.sess["desde"] = "conversacion"  # a cancelled or refused import comes back here (datos_ui)
        if not cards:
            out.append("<div class=say-hunter><p class=who>Hunter</p><p class=say>Nada pide tu atención ahora: sin vacantes sobre el umbral, "
                       "sin correos por responder, sin plazos vencidos ni entrevistas cerca.</p></div>")
        more = (f"<p><a class=btn href=\"/?cartas={shown + CARDS_AT_A_TIME}\">Muéstrame más</a></p>"
                if len(cards) > shown else "")
        return "".join(out) + more

    def _composer(self, h, panel):
        """The field and its four shortcuts. Two send their phrase as it is; the other two start a line the person
        finishes. They are a form of their own, so Enter in the field never sends a shortcut."""
        hidden = _hidden(h.sess["csrf"], panel=panel)
        return ("<div class=composer>"
                f"<form class=sug method=post action=/conversacion aria-label=Atajos>{hidden}"
                "<button name=texto value=\"¿Cómo voy?\">¿Cómo voy?</button>"
                "<button name=texto value=\"¿Qué sigue?\">¿Qué sigue?</button>"
                "<button type=button data-fill=\"buscar \">Buscar una empresa</button>"
                "<button type=button data-fill=\"abrir \">Abrir una vacante</button></form>"
                f"<form method=post action=/conversacion>{hidden}"
                "<label for=escribe class=visually-hidden>Escríbele a Hunter</label>"
                f"<div class=row><input id=escribe name=texto maxlength={conversacion.MAX_TYPED} autocomplete=off "
                "placeholder=\"Escríbele a Hunter\"><button>Enviar</button></div>"
                "<p class=hint>Hunter entiende estas frases en tu Mac, sin modelo. Esta conversación no se guarda.</p>"
                "</form></div>")

    @staticmethod
    def _found(found, total):
        items = "".join(f"<li><a href=\"{_e(_door(r))}\">{_e(r.get('company'))} · {_e(r.get('title'))}</a></li>" for r in found)
        return f"<p>Encontré estas:</p><ul>{items}</ul>" + (
            "<p class=hint>Hay más; escribe más palabras para afinar.</p>" if total > len(found) else "")

    def _answer(self, h, said, rows, hist, today, cards):
        """Hunter's reply to one typed line, drawn once: (html, route to leave for, if it is a plain jump)."""
        text = said["text"]
        me = f'<div class="say me"><p>{_e(text)}</p></div>'
        kind = said["kind"]
        if kind == "how":
            m = funnel_metrics.summarize(rows, hist)
            line = week_sentence(hist, today)
            if m["submitted"]:
                line += f" {m['screened']} de {m['submitted']} postulaciones llegaron a primera llamada."
            reply = f"<p>{_e(line)}</p><p><a href=/proceso>Ver el Proceso</a></p>"
        elif kind == "next":
            if cards:
                reply = (f"<p>Lo primero: {_e(title_of(cards[0], today))}</p>"
                         "<p><a class=\"btn t\" href=#carta-1>Ir a esa tarjeta</a></p>")
            else:
                reply = "<p>Nada pide tu atención ahora.</p>"
        elif kind == "search":
            found, total = conversacion.find_roles(rows, said["what"])
            if found:
                reply = self._found(found, total)
            else:
                reply = f"<p>No encuentro «{_e(said['what'])}» entre tus vacantes. Prueba con otra palabra de la empresa o del puesto.</p>"
        elif kind == "open":
            reply = f"<p>Abro {_e(said['label'])}.</p><p><a class=\"btn t\" href=\"{_e(self._open_href(said))}\">Ir a {_e(said['label'])}</a></p>"
        else:
            found, total = conversacion.find_roles(rows, said["what"]) if said.get("what") else ((), 0)
            if found:  # «abrir» something that is no view: the roles it names
                reply = self._found(found, total)
            else:
                reply = ("<p>Eso no lo entiendo con mis frases locales. Puedo contestar «cómo voy», «qué sigue», «buscar» una empresa "
                         "o puesto, o «abrir» una vista o una vacante.</p>"
                         f"<form method=post action=/copiloto/revisar>{_hidden(h.sess['csrf'], pregunta=text)}"
                         "<button class=t>¿Pregunto al copiloto?</button> "
                         "<span class=hint>Antes de enviar ves el texto exacto.</span></form>")
        return f'{me}<div class=say-hunter><p class=who>Hunter</p><div class=reply tabindex=-1 autofocus>{reply}</div></div>'

    @staticmethod
    def _open_href(said):
        return f"/?panel={said['route'].strip('/')}" if said["panel"] else said["route"]

    def _panel(self, h, name, rows, hist, today, summary, records):
        body = {"proceso": lambda: self.panel_proceso_html(rows, hist, today, summary),
                "historial": lambda: self.historial_html(h, rows, hist, PANEL_HISTORY, "/historial", records),
                "biblioteca": lambda: self.biblioteca_html()}[name]()
        seg = tabs_html("Vista junto a la conversación", [(f"/?panel={k}", label) for k, label in PANELS.items()],
                        f"/?panel={name}")
        return f"<aside class=panel aria-label=\"Vista\">{seg}{body}</aside>"

    def _page(self, h, exchange="", panel=None):
        today = core._today()
        rows, hist = self._rows(), workflow.history()
        candidates, _ = core.queues(h._profiles(), self.app.targets_path, self.app.scores, getattr(h, "pending", None))
        name = panel if panel in PANELS else "proceso"
        shown = _more(h.q.get("cartas"), CARDS_AT_A_TIME) if h.q.get("cartas") else CARDS_AT_A_TIME
        summary = funnel_metrics.summarize(rows, hist)
        sit = self.copilot.situation(h, candidates, rows, hist)
        records = self._records(h)
        cards = self._waiting(h, sit, rows, hist, records)
        carded = {c["row"]["key"] for c in cards[:shown] if c["kind"] == "interview"}
        fresh = not rows and not private_profiles()
        # The interview leads the page unless its card is already among the ones shown.
        hero = None if fresh else leading_interview(rows, hist, today)
        if hero and hero[3] and hero[0]["key"] in carded:
            hero = None
        extra = exchange(rows, hist, today, cards) if callable(exchange) else exchange
        st = self.app.search.status
        running = ""
        if st["running"] or st["finished"]:
            running = (f"<p class=hint>{'Buscando…' if st['running'] else 'Búsqueda de las ' + st['finished']}. "
                       "<a href=/fuentes>Ver fuentes</a></p>")
        fr = self.app.fit_review.status
        if fr["running"]:
            running += (f"<p class=hint>Revisando vacantes con el modelo… {fr['done']} de {fr['total']}. "
                        "<a href=/perfil>Ver en Lo que busco</a></p>")
        if not fresh and not all(survey.value_state(h._profiles())):
            running += ("<p class=hint><a href=/perfil/encuesta><b>Crea tu perfil de valor con IA</b></a> · Responde siete "
                        "preguntas, revisa tus listas y deja que el modelo lea tus vacantes con ellas.</p>")
        # One filled button on the screen: the leading interview's, else the first card's.
        chat = ("<section class=chat aria-label=Conversación><h1 class=visually-hidden>Conversación</h1>"
                f"{self._opening(rows, hist, today, hero, fresh)}{running}{self._past(rows, hist, records)}"
                f"{self._cards(h, cards, shown, today, filled=hero is None)}{extra}{self._composer(h, name)}</section>")
        # On a first start the «Trae tus datos» card already offers the profile; the example warning waits for real roles.
        warning = "" if fresh and any(c["kind"] == "bring" for c in cards) else h._example_warning()
        h.page("/", "Conversación", h._gmail_reconnect() + warning
               + f"<div class=conv>{chat}{self._panel(h, name, rows, hist, today, summary, records)}</div>")

    def inicio(self, h):
        self._page(h, panel=h.q.get("panel"))

    def escribir(self, h, form):
        said = conversacion.interpret(form.get("texto", ""))
        if said["kind"] == "empty":
            return h._redirect("/")
        if said["kind"] == "open" and not said["panel"]:
            return h._redirect(said["route"])
        if said["kind"] == "open":
            return h._redirect(self._open_href(said))
        self._page(h, exchange=lambda rows, hist, today, cards: self._answer(h, said, rows, hist, today, cards),
                   panel=form.get("panel"))

    # ---- card-only choices: they mark something as dealt with; every other button posts to its own screen's route ----
    def correo(self, h, form):
        """«Ya respondí» and a rejection's «Cerrar»: the mail gets its handled mark; Cerrar also archives a role still open."""
        how = {"respondido": "answered", "cerrar": "closed"}.get(form.get("que", ""))
        try:
            if how is None:
                raise ValueError("No reconozco esa respuesta.")
            with self.app.lock:
                mail = next((e for e in mail_replies.load_events() if e.get("id") == form.get("id") and e.get("key")), None)
                if mail is None:
                    raise ValueError("No encuentro ese correo; recarga la Conversación.")
                if (how == "closed") != (mail.get("kind") == "rejection"):
                    raise ValueError("Esa respuesta no corresponde a este correo.")
                role = db_rows("SELECT status FROM opportunities WHERE key=?", (mail["key"],))
                if how == "closed" and role and (role[0]["status"] or "") in workflow.STAGES:
                    self.move_stage(mail["key"], "Withdrawn", form.get("actual", ""))
                mail_replies.settle(mail["id"], how, core._today())
            h._flash("ok", "Anotado: ya respondiste." if how == "answered" else "Cerrado.")
        except ValueError as e:
            h._flash("err", str(e))
        h._redirect("/")

    def pendientes(self, h, form):
        """«Ya quedó» on «Lo que falta»: this Mac's import record gets its done day."""
        if h.sess.get("via") == "phone":
            return h._plain(403, "Esto se marca solo desde la Mac.")
        try:
            with self.app.lock:
                if not datos_zip.finish_setup(self.app.data_root, core._today()):
                    raise ValueError("No hay una importación pendiente en esta Mac.")
            h._flash("ok", "Listo: esta Mac ya tiene lo que faltaba.")
        except (OSError, ValueError) as e:
            h._flash("err", str(e))
        h._redirect("/")

    # ---- Proceso ----
    @staticmethod
    def _stages_html(s):
        """How many roles stand at each stage, as rows."""
        labels = (("applied", "Aplicadas"), ("interview", "Entrevistas"), ("offer", "Ofertas"), ("closed", "Cerradas"))
        top = max([s["stages"][k] for k, _ in labels] + [1])
        return "<div class=stages>" + "".join(
            f"<div class=stage-row><span>{label}</span><span class=bar><i style=\"width:{100 * s['stages'][k] / top:.0f}%\"></i></span>"
            f"<span class=num>{s['stages'][k]}</span></div>" for k, label in labels) + "</div>"

    @staticmethod
    def _links_html():
        return ('<div class=box><a class=row-link href=/en-curso><b>En curso</b><span class=hint>Cada postulación, su etapa y su plazo.</span></a>'
                '<a class=row-link href="/decidir?vista=todas&amp;agrupar=empresa"><b>Decidir por empresa</b>'
                '<span class=hint>Las vacantes que esperan una decisión, juntas por empresa.</span></a>'
                + ('<a class=row-link href="/decidir?vista=mapa"><b>Mapa</b><span class=hint>Dónde cae cada vacante según su encaje.</span></a>'
                   if role_fit.enabled() else "") +
                '<a class=row-link href=/embudo><b>Tu semana</b><span class=hint>El embudo y la carta del domingo.</span></a></div>')

    def proceso_html(self, s):
        return f"<div class=box>{self._stages_html(s)}</div>{first_calls_html(s)}{self._links_html()}"

    def panel_proceso_html(self, rows, hist, today, s):
        """Proceso beside the conversation: the first-call figure with its weeks, then the count by stage and the
        rate by type of role, as rows."""
        lanes = "".join(
            f"<div class=lane-row><span>{_e(ui_text.lane(k))}</span>"
            f"<span class=num>{scr} de {n} · {100 * scr / n:.0f}\u00a0%</span></div>"
            for k, (n, scr) in sorted(s["by_lane"].items(), key=lambda x: -x[1][0]))
        return ("<h2 class=visually-hidden>Proceso</h2>" + first_call_figure_html(rows, hist, today, s)
                + f"<section class=box><p class=eyebrow>Dónde está cada una</p>{self._stages_html(s)}</section>"
                + "<section class=box><p class=eyebrow>Primera llamada por tipo de puesto</p>"
                + (lanes or "<p class=hint>Aún no hay vacantes aplicadas.</p>") + "</section>" + self._links_html())

    def proceso(self, h):
        rows, hist = self._rows(), workflow.history()
        h.page("/proceso", "Proceso", f"<h1>Proceso</h1><p class=sub>Dónde está cada vacante: lo que decides, lo que sigue en curso "
                                       f"y cómo avanza el embudo.</p>{self.proceso_html(funnel_metrics.summarize(rows, hist))}")

    # ---- Historial ----
    def historial_html(self, h, rows, hist, limit, more_href, records):
        debriefs = db_rows("SELECT key, saved_on FROM interview_debriefs")
        decisions = db_rows("SELECT key, day, choice, reason FROM app_decisions")
        events = conversacion.timeline(decisions, hist, debriefs, rows, *records)
        if not events:
            return "<p class=hint>Aún no hay decisiones ni eventos. Aparecen aquí cuando decides una vacante o cambia su etapa.</p>"
        names = self._names(rows)
        days = {}
        for e in events[:limit]:
            row = names.get(e["key"])
            text = _e(e["text"])
            days.setdefault(e["day"], []).append(
                f"<li class=\"ev-{e['kind']}\">" + (f"<a href=\"{_e(_door(row))}\">{text}</a>" if row else text) + "</li>")
        out = "".join(f"<h3 class=day>{_e(ui_text.date(day))}</h3><ul class=timeline>{''.join(items)}</ul>" for day, items in days.items())
        more = (f"<p><a class=btn href=\"{_e(more_href)}\">Ver más</a></p>" if len(events) > limit else "")
        return f"<div class=box>{out}</div>{more}"

    def historial(self, h):
        limit = _more(h.q.get("n"), HISTORY_PAGE) if h.q.get("n") else HISTORY_PAGE
        rows, hist = self._rows(), workflow.history()
        body = self.historial_html(h, rows, hist, limit, f"/historial?n={limit + HISTORY_PAGE}", self._records(h))
        h.page("/historial", "Historial", "<h1>Historial</h1><p class=sub>Tus decisiones y los cambios de etapa, del más reciente "
                                          f"al más antiguo.</p>{body}")

    @staticmethod
    def biblioteca_html():
        rows = "".join(f'<a class=row-link href={href}><b>{label}</b></a>' for href, label in LIBRARY)
        return f"<h2>Biblioteca</h2><div class=box>{rows}</div>"

