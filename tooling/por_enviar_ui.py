"""Por enviar: the roles past the gate, their drafts, forms and known people, and the batch that prepares their case.

One review shows the exact text that leaves, the receiving company, the estimated cost and what each role reserves
of the daily budget. On confirm each role runs through tooling/caso.py in its own job, one after another: the
tailored CV, the note and, when the extension recorded open questions, their answers, each with its own gate;
the Keychain is read at most once per provider for the whole batch, after the first role's budget is reserved.
Approval stays one role at a time on /borrador and /cv. Contact names are used only in this page's own HTML and
never reach a request.

A batch (`?elegir=1`) applies to several roles at once through decision.decide, the one gate every door
uses, and then prepares only those roles. Sending stays the person's: the page opens one company form at a
time in Hunter's window, presses its Submit only under the person's permit for that role (envio_ui), and moves on only when the person says it was sent.
While the person works on one, «Adelantar sin ti hasta Revisión» has a second window take the walk's next Workday roles, one
at a time, up to Review (tooling/adelanto.py); Submit stays the person's there too.
"""
import datetime
import re
import secrets
import urllib.parse

from tooling import ui_text
from tooling.cards_html import score_html
from tooling.ui_base import _fmt, fill_here_html, head_html

from tooling import (adelanto, app_core as core, applications, bank_ui as ui, caso, cv_gen, datos, decision, drafting, evaluator,
                     failures, grouping, linkedin_connections, outreach, paso_workday, prefill, providers, referrals, second_reader)

from tooling import rutas

e, hidden = ui.e, ui.hidden
PAIR_HINT = ' · empareja la extensión en Prellenado para llenarlo.'
OPEN_HINT = ' · ábrelo con la extensión para llenarlo.'
SYSTEMS = {"greenhouse": "Greenhouse", "lever": "Lever", "ashby": "Ashby"}
AHEAD_SCRIPT = "(() => { const w = window.webkit && window.webkit.messageHandlers && window.webkit.messageHandlers.llenar; if (w) w.postMessage({adelantar: true}); })();"
COPY_SCRIPT = """
document.querySelectorAll('[data-copy-from]').forEach(button => button.addEventListener('click', async () => {
  const text = document.getElementById(button.dataset.copyFrom);
  try { await navigator.clipboard.writeText(text.value); button.textContent = 'Copiado'; }
  catch (error) { text.focus(); text.select(); button.textContent = 'Copia el texto seleccionado'; }
}));
"""


def _key(row):
    return urllib.parse.quote(row['key'], safe='')


def learning(row):
    """(points, maximum) of the learning criterion when a verified reading counts it, or None: the rules give no
    such points, and points whose quote is not in the posting say nothing about what the role teaches."""
    fit = row['result'].get('fit') or {}
    got = (fit.get('criteria') or {}).get('learning') or {}
    if fit.get('status') != 'ok' or not got.get('counted'):
        return None
    top = (fit.get('maxima') or evaluator.POINTS)['learning']
    return float(got.get('points', 0)), float(top)


def little_learning(row):
    got = learning(row)
    return bool(got and got[1] and got[0] < got[1] / 2)



STEP_NAMES = {'cv': 'CV para la vacante', 'nota': 'nota y cambios a tu variante',
              'respuestas': 'respuestas a preguntas abiertas'}
ON_MASTER = {**STEP_NAMES, 'nota': 'nota y cambios a tu CV maestro'}  # the master stands in for a missing variant
GATE_STOPS = {'cv': 'Claude escribió líneas que tu CV maestro no respalda; no guardé ese CV.',
              'respuestas': 'Una respuesta traía afirmaciones sin respaldo; no guardé las respuestas.'}
# How far a role's window got working ahead, in the words of tooling/adelanto.py.
AHEAD_LINES = {
    'cola': 'En fila: su ventana se abre cuando termine la anterior.',
    'trabajando': 'Hunter la llena ahora en una ventana detrás de la tuya.',
    'sin_noticias': 'Su ventana lleva 15 minutos sin avisar: mírala con «Llenar en Hunter».',
    'revision': 'En Revisión: su ventana te espera para que revises y pulses Submit tú.',
    'entrar': 'Se detuvo en el inicio de sesión: entra tú en su ventana, o guarda ese portal en Mis portales.',
    'preguntas': 'Se detuvo antes de Revisión: {n} por contestar tú en su ventana.',
    'detenida': 'Se detuvo antes de Revisión: sigue tú en su ventana.',
    'tuya': 'La tomaste tú: Hunter ya no avanza en su ventana.',
    'cerrada': 'Su ventana se cerró antes de que la enviaras.',
    'no_abrio': 'Hunter no pudo abrir su página.',
}


class Views:
    def routes(self):
        return [
            rutas.Route("GET", "/por-enviar", self.show),
            rutas.Route("GET", "/por-enviar/conocidos", self.conocidos),
            rutas.Route("GET", "/por-enviar/siguiente", self.next_role),
            rutas.Route("GET", "/por-enviar/recorrido", self.walk),
            rutas.Route("POST", "/por-enviar/saltar", self.skip),
            rutas.Route("POST", "/por-enviar/adelantar", self.ahead, mac_only="Solo desde la Mac."),
            rutas.Route("POST", "/por-enviar/revisar", self.review),
            rutas.Route("POST", "/por-enviar/elegidas", self.choose_in_panorama),
            rutas.Route("POST", "/por-enviar/redactar", self.create),
            rutas.Route("POST", "/por-enviar/postular", self.apply_chosen),
            rutas.Route("POST", "/por-enviar/cerrar-tanda", self.close_batch),
            rutas.Route("POST", "/por-enviar/enviado", self.sent),
        ]

    def __init__(self, app, keys, find_row, today, score, history, jobs, targets_path):
        self.app, self.keys, self.find_row, self.today = app, keys, find_row, today
        self.score, self.history, self.jobs, self.targets_path = score, history, jobs, targets_path

    def roles(self):
        rows = [self.find_row(k) for k in self.keys()]
        rows = [r for r in rows if r and r.get('status') in prefill.PREPARING]
        return sorted(rows, key=lambda r: ((r.get('company') or '').casefold(), r.get('title') or ''))

    # ---------- one row's columns ----------
    def run_state(self, h, row, step):
        """(label, 'drafting'|'failed') while or after this session's batch touched `step` of the role, else None:
        a saved draft speaks for itself through its own state."""
        lote = h.sess.get('lote') or {}
        if step not in (lote.get('snapshots') or {}).get(row['key'], {}):
            return None
        result = (lote.get('results') or {}).get(row['key'])
        if result is None:
            return ('Preparando…', 'drafting') if lote.get('running') else None
        if result.get('error'):
            return 'No pude preparar esta vacante: ' + result['error'], 'failed'
        done = result['steps'].get(step) or {}
        if done.get('outcome') == 'gate':
            return GATE_STOPS[step] + ' El detalle está en la vacante.', 'failed'
        if done.get('outcome') in ('error', 'budget', 'refused'):
            return 'No pude redactar: ' + done.get('error', ''), 'failed'
        return None

    def cv_state(self, h, row):
        """(label, kind) of the role's tailored CV: none, drafting, failed, review, approved."""
        running = self.run_state(h, row, 'cv')
        if running:
            return running
        try:
            saved = cv_gen.drafts(row)
            state = cv_gen.review(row, saved[-1]) if saved else None
        except (ValueError, OSError):
            return 'Por revisar', 'review'
        if not saved or state is None:
            return 'Sin CV', 'none'
        if saved[-1]['approved']:
            return 'Guardado', 'approved'
        flagged = sum(not line['ok'] for line in state['lines'])
        return 'Por revisar' + (f' · {ui_text.n(flagged, "línea sin respaldo", "líneas sin respaldo")}' if flagged else ''), 'review'

    def drafts_state(self, h, row):
        """(label, kind): none, drafting, failed, review, approved."""
        running = self.run_state(h, row, 'nota')
        if running:
            return running
        saved = drafting.drafts(row, 'application')
        if not saved:
            return 'Sin borrador', 'none'
        try:
            state = drafting.review(row, self.score(row), saved[-1])
        except (ValueError, OSError):
            return 'Por revisar', 'review'
        approved = saved[-1]['approved']
        edited = drafting.BASE_NAMES[saved[-1].get('base', drafting.VARIANT_BASE)]
        if approved.get('cv') and approved.get('note'):
            return f'Aprobado: nota y cambios a {edited}', 'approved'
        untraced = (sum(not c['ok'] for c in state['changes']) + sum(c['status'] == 'flag' for c in state['note'])
                    + sum(not q['ok'] for q in state['questions']))
        label = 'Por revisar' + (f' · {ui_text.n(untraced, "afirmación sin respaldo", "afirmaciones sin respaldo")}'
                                 if untraced else '')
        return (label + ('' if not approved else ' · falta aprobar '
                         + (f'los cambios a {edited}' if approved.get('note') else 'la nota')), 'review')

    def answers_state(self, h, row):
        """(label, kind) of the open-questions line, or None when the role has none."""
        running = self.run_state(h, row, 'respuestas')
        if running:
            return running
        try:
            saved = drafting.drafts(row, drafting.ANSWERS)
            pending = drafting.open_questions(row)
            state = drafting.review(row, self.score(row), saved[-1]) if saved else None
        except (ValueError, OSError):
            return None
        if state:
            left = [x for x in state['answers'] if not x['approved']]
            if left:
                return f'Por revisar · {ui_text.n(len(left), "respuesta", "respuestas")}', 'review'
        if pending:
            return f'{ui_text.n(len(pending), "pregunta sin responder", "preguntas sin responder")}', 'none'
        return ('Respuestas guardadas para esta vacante', 'approved') if state else None

    @staticmethod
    def form_systems(row):
        """The form systems Hunter can fill for the role, or [] when the form is the person's by hand."""
        try:
            return sorted({found[0] for found in prefill.identities(row, deep=True)})
        except (ValueError, OSError):
            return []

    def form_state(self, row):
        systems = self.form_systems(row)
        end = self.app.passes.expires(row['key'])
        if not systems:
            if end is not None:
                return (f'Abierto en Hunter: se llenan solo tu identidad, enlaces y CV (pase hasta las '
                        f'{datetime.datetime.fromtimestamp(end):%H:%M}). Lo demás y el envío, tú.')
            if prefill.apply_url(row):
                return 'Sistema no compatible: Hunter llena solo tu identidad, enlaces y CV; lo demás lo llenas tú.'
            return 'Sistema no compatible: lo llenas tú.'
        name = SYSTEMS.get(systems[0], systems[0])
        try:
            last = (prefill.receipts(row) or [None])[-1]
        except (ValueError, OSError):
            last = None
        if last:
            left = len(last.get('left') or [])
            # `rules` are what the person's saved answers proposed: only the window's panel says which of them were written.
            proposed = len(last.get('rules') or [])
            pending = ([f'te faltan {left}'] if left else []) + (
                [ui_text.n(proposed, 'respuesta fija propuesta por comprobar en la ventana',
                           'respuestas fijas propuestas por comprobar en la ventana')] if proposed else [])
            return (f'{name} · lleno {len(last.get("filled") or [])} campos'
                    + (', ' + ', '.join(pending) if pending else ', nada pendiente') + '. Lo envías tú.')
        if end is not None:
            return (f'{name} · abierto en Hunter: se llena solo al cargar (pase hasta las '
                    f'{datetime.datetime.fromtimestamp(end):%H:%M}). Lo envías tú.')
        if not prefill.paired():
            return f'{name}{PAIR_HINT}'
        return f'{name}{OPEN_HINT}'

    def form_html(self, row):
        """form_state with the sentence about the Chrome extension shown only outside Hunter's window, which fills itself."""
        state = self.form_state(row)
        for hint in (PAIR_HINT, OPEN_HINT):
            if state.endswith(hint):
                return (e(state[:-len(hint)]) + f'<span data-solo-navegador>{e(hint)}</span>'
                        '<span data-solo-ventana> · ábrelo con «Llenar en Hunter».</span>')
        return e(state)

    def upload_cv(self, row):
        """Name of the PDF «Llenar en Hunter» and the extension would upload for this role, or None."""
        try:
            saved = applications.packet(row)
            variant = saved[1]['variant'] if saved else applications.variant(row, self.score(row))
            pdf, _ = prefill.choose_pdf(row, variant)
        except (ValueError, OSError, KeyError):
            return None
        return pdf.name if pdf else None

    def known(self, row, connections, manual, records):
        entry = referrals.company_map([{'key': row['key'], 'company': row.get('company'), 'title': row.get('title'),
                                        'status': row.get('status'), 'score': row.get('score')}],
                                      connections, records, manual, self.today())
        return entry[0]['contacts'] if entry else []

    # ---------- the list ----------
    def show(self, h):
        if h.q.get('elegir'):
            return self.choose(h)
        rows = self.roles()
        connections = linkedin_connections.load(targets_path=self.targets_path())
        manual, records = referrals.load_manual(), outreach.records()
        mac = h.sess.get('via') != 'phone'
        open_batch = h.sess.get('tanda')
        pending = self.pending(h, rows)
        action, notice = '', ''
        if pending and not (open_batch and self.batch(h)):  # an open batch prepares only its own roles
            if drafting.master_path().is_file():
                action = self.draft_button(h, pending)
            else:
                notice = self.draft_form(h, pending)
        out = [head_html('Por enviar', 'Vacantes que ya pasaron tu puntaje mínimo (o con una referencia confirmada). '
                         'Aquí preparas todo; el envío es siempre tuyo.', action=action), notice]
        if action:
            out.append('<p class=hint>Para cada una: el CV ajustado, la nota y, si el formulario dejó preguntas abiertas, sus '
                       'respuestas. Primero verás exactamente lo que saldrá, a quién y cuánto cuesta; nada se aprueba solo.</p>')
        if mac and rows:
            out.append('<p data-solo-ventana><a class="btn t" href="/por-enviar/recorrido">Llenar las que elegí</a> '
                       '<span class=hint>Una tras otra, en la ventana de Hunter; el envío es tuyo.</span></p>')
        out.append(self.batch_html(h, mac) if open_batch else
                   '<p><a class="btn t" href="/por-enviar?elegir=1">Preparar varias en tanda</a></p>')
        lote = h.sess.get('lote')
        if lote and not lote.get('running'):
            steps = [x for r in (lote.get('results') or {}).values() for x in (r.get('steps') or {}).values()]
            saved = sum(x.get('outcome') in caso.SAVED for x in steps)
            marked = sum(x.get('outcome') == 'marked' for x in steps)
            stopped = sum(bool(r.get('error')) for r in lote['results'].values()) + len(steps) - saved
            out.append(f'<p class="{"warn" if stopped or marked else ""}">Lote terminado: '
                       f'{ui_text.n(saved, "borrador guardado", "borradores guardados")}'
                       + (f' ({ui_text.n(marked, "nota", "notas")} con afirmaciones sin respaldo que corregir antes de aprobar)'
                          if marked else '')
                       + (f' y {stopped} sin guardar (la causa está en su fila)' if stopped else '')
                       + f'. Gastaste {ui_text.usd(lote.get("spent", 0.0))}; lo reservado de tu presupuesto diario ya se liberó.</p>')
        if not rows:
            out.append('<div class=box>Cuando elijas Postular en una vacante, aparecerá aquí.</div>')
        for row in rows:
            out.append(self.row_html(h, row, connections, manual, records, mac))
        h.page('/en-curso', 'Por enviar', ''.join(out) + f'<script nonce="{h.nonce}">{COPY_SCRIPT}</script>')

    def row_html(self, h, row, connections, manual, records, mac):
        """One role as a row of Decidir's pattern: its score square, its title and a quiet line of what is missing,
        and one quiet button for the next step. The state of each step, with its links, folds under the row."""
        label, kind = self.drafts_state(h, row)
        made, made_kind = self.cv_state(h, row)
        if made_kind == 'none' and (upload := self.upload_cv(row)):
            made = f'Sin CV hecho para esta vacante · se subirá {upload}'
        asked = self.answers_state(h, row)
        people = self.known(row, connections, manual, records)
        lacking = []
        if made_kind in ('none', 'failed', 'drafting'):
            lacking.append('CV')
        elif made_kind == 'review':
            lacking.append('revisar el CV')
        if kind in ('none', 'failed', 'drafting'):
            lacking.append('borrador')
        elif kind == 'review':
            lacking.append('revisar el borrador')
        if asked and asked[1] != 'approved':
            lacking.append('respuestas')
        if not self.form_systems(row):
            lacking.append('formulario a mano')
        if people:
            lacking.append(ui_text.n(len(people), 'conocido', 'conocidos'))
        key = _key(row)
        try:
            square = score_html(self.score(row))
        except (ValueError, OSError, KeyError):
            square = '<span></span>'
        if made_kind not in ('approved', 'review'):
            step = f'<a class="btn t" href="/cv?k={key}">Preparar CV</a>'
        elif people and not outreach.asked_contacts(row['key'], records):
            step = f'<a class="btn t" href="/por-enviar/conocidos?k={key}">Escribir a un conocido</a>'
        else:
            step = f'<a class="btn t" href="/vacante?k={key}">Abrir y llenar</a>'
        detail = (f'<p><b>CV para la vacante:</b> {e(made)}'
                  + (f' · <a href="/cv?k={key}">Abrir</a>' if made_kind in ('review', 'approved') else '') + '</p>'
                  f'<p><b>Borradores:</b> {e(label)}'
                  + (f' · <a href="/borrador?k={key}">Abrir</a>' if kind in ('review', 'approved') else '') + '</p>'
                  + (f'<p><b>Preguntas abiertas:</b> {e(asked[0])}'
                     + (f' · <a href="/borrador?k={key}#respuestas">Abrir</a>' if asked[1] in ('review', 'approved') else '') + '</p>'
                     if asked else '') +
                  f'<p><b>Formulario:</b> {self.form_html(row)}</p>'
                  + (fill_here_html(row['key'], h.nonce) if mac and prefill.apply_url(row) else '') +
                  f'<p><b>Conocidos:</b> {ui_text.n(len(people), "persona", "personas")}'
                  + (f' · <a href="/por-enviar/conocidos?k={key}">Ver mensajes</a>' if people else '') + '</p>')
        return (f'<div class=po-row>{square}'
                f'<div class=po-main><a href="/vacante?k={key}">{e(row.get("company"))} · {e(row.get("title"))}</a>'
                f'<p>{e("Falta: " + " · ".join(lacking)) if lacking else "Todo listo; solo falta tu envío"}</p></div>'
                f'<div class=po-go>{step}</div></div>'
                f'<details class="tap po-more"><summary>Ver el estado de cada paso</summary>{detail}</details>')

    def pending(self, h, rows):
        """How many of the rows still lack a step of their case (tailored CV, note, answers to open questions)."""
        return sum(bool(caso.needed(row)) for row in rows)

    def draft_button(self, h, pending):
        """The batch action in the head: one button, whose review names the company before anything leaves."""
        return (f'<form method=post action=/por-enviar/revisar>{hidden(h)}'
                f'<button class=p>Preparar borradores con Claude ({pending})</button></form>')

    def draft_form(self, h, pending, batch=False):
        """«Preparar N vacantes», or the one notice that the master CV is missing: every draft is checked against it."""
        if not drafting.master_path().is_file():
            return f'<p class=warn>{e(drafting.NO_MASTER)} <a href="/documentos?seccion=maestro">Ir a Maestro</a></p>'
        return (f'<form class=box method=post action=/por-enviar/revisar>{hidden(h, **({"tanda": "1"} if batch else {}))}'
                f'<h3>Preparar {ui_text.n(pending, "vacante", "vacantes")}{" de la tanda" if batch else ""}</h3>'
                '<p>Para cada una: el CV ajustado, la nota y, si el formulario dejó preguntas abiertas, sus respuestas. '
                'Primero verás exactamente lo que saldrá, a quién y cuánto cuesta. Nada se aprueba solo: cada borrador '
                f'lo revisas tú.</p><button class=p>Revisar lo que se enviará a {e(self.companies())}</button></form>')

    # ---------- a batch: choose, apply, draft, approve, send ----------
    def candidates(self, h):
        """The undecided roles the score sends to Postular, posting saved, in Decidir's order. CONSIDER needs its own
        reason and a confirmed referral, and SKIP never goes, so neither joins a batch."""
        rows, _ = core.queues(h._profiles(), self.app.targets_path, self.app.scores, getattr(h, 'pending', None))
        rows = [r for r in rows if r['result']['recommendation'] == 'APPLY' and r.get('jd_path')]
        done = decision.applied_companies(self.today())
        for r in rows:
            r['same'] = done.get(grouping.company_key(r.get('company')))
        return rows

    def choose(self, h):
        """Step 1. Nothing comes ticked; «Marcar las de poco aprendizaje» ticks the roles whose verified reading
        gives learning under half its maximum, so the ones worth doing by hand stay for the person."""
        rows = self.candidates(h)
        tick = h.q.get('marcar') == 'poco'
        out = ['<h1>Preparar varias en tanda</h1><p class=sub>Elige las vacantes a las que quieres postular de una vez. '
               'Hunter las prepara y redacta sus borradores; cada borrador lo apruebas tú y cada formulario lo envías tú: el permiso de la ventana de Hunter por ahora solo deja la página lista.</p>'
               '<p><a href="/por-enviar">Volver a Por enviar</a></p>']
        if not rows:
            out.append('<div class=box>No hay vacantes por decidir que pasen tu puntaje mínimo y tengan su descripción.</div>')
            return h.page('/en-curso', 'Preparar en tanda', ''.join(out))
        if any(learning(r) for r in rows):
            out.append('<p><a class="btn t" href="/por-enviar?elegir=1&amp;marcar=poco">Marcar las de poco aprendizaje</a> '
                       '<span class=hint>Buen fit pero sin crecimiento: las que más te enseñan quedan para hacerlas a mano.</span></p>')
        items = []
        for i, r in enumerate(rows):
            got = learning(r)
            facts = [f'Puntaje {_fmt(round(r["result"]["final_score"]))}']
            if got:
                facts.append(f'Aprendizaje {_fmt(got[0])} de {_fmt(got[1])}')
            same = ''
            if r.get('same'):
                same = (f'<p class=warn>{e(grouping.warning(r["same"]))}</p>'
                        f'<label class=confirm><input type=checkbox name=misma{i} value=1> Sí, postular también a esta</label>')
            ticked = ' checked' if tick and little_learning(r) else ''
            items.append(f'<label><input type=checkbox name=k{i} value="{e(r["key"])}"{ticked}> '
                         f'<span><b>{e(r.get("company"))} · {e(r.get("title"))}</b> '
                         f'<span class=hint>{e(" · ".join(facts))}</span></span></label>{same}')
        out.append(f'<form class=box method=post action=/por-enviar/postular>{hidden(h)}'
                   f'{"".join(items)}'
                   '<button class=p>Postular a las que marqué</button>'
                   '<p class=hint>Cada una pasa por la misma revisión que Postular en Decidir. Nada se envía a ninguna empresa.</p></form>')
        h.page('/en-curso', 'Preparar en tanda', ''.join(out))

    def apply_chosen(self, h, form):
        """Step 2: each ticked role meets decision.decide, the gate every door uses, in the order listed, so a refusal
        names its own reason and the others still go in. The roles that went in are this session's batch."""
        picked = sorted((int(m[1]), value) for name, value in form.items()
                        if (m := re.fullmatch(r'k(\d{1,4})', name)) and value)
        if not picked:
            h._flash('err', 'Marca al menos una vacante.')
            return h._redirect('/por-enviar?elegir=1')
        profiles, results, keys = h._profiles(), [], []
        for i, key in picked:
            ok, text, row, saved_with_problem = decision.decide(
                self.app, profiles, {'k': key, 'd': 'aplicar', 'misma_empresa': form.get(f'misma{i}', '')},
                source=failures.route(h))
            name = f'{row.get("company")} · {row.get("title")}' if row else 'Una vacante'
            results.append({'ok': ok, 'text': (f'Entró: {name}.' + (f' {text}' if saved_with_problem else '')) if ok
                            else f'No entró: {name}. {text}'})
            if ok and row:
                keys.append(row['key'])
        h.sess['tanda'] = {'keys': keys, 'results': results}
        h._redirect('/por-enviar')

    def close_batch(self, h, form):
        h.sess.pop('tanda', None)
        h._redirect('/por-enviar')

    def batch(self, h):
        """The open batch's roles still being prepared, in the order they were chosen."""
        rows = [self.find_row(k) for k in (h.sess.get('tanda') or {}).get('keys') or []]
        return [r for r in rows if r and r.get('status') in prefill.PREPARING]

    def batch_html(self, h, mac):
        """The batch's steps and where each stands: what went in, its drafts, approval one by one, and the next form."""
        tanda, rows = h.sess['tanda'], self.batch(h)
        went = ''.join(f'<li>{e(r["text"])}</li>' for r in tanda['results'])
        out = [f'<section class=box><h2>Tu tanda</h2><ul>{went}</ul>']
        if not rows:
            out.append('<p>Ya no queda ninguna de la tanda por enviar.</p>')
        else:
            states = [(row, self.drafts_state(h, row)[1], self.cv_state(h, row)[1]) for row in rows]
            pending = self.pending(h, rows)
            if pending:
                out.append(self.draft_form(h, pending, batch=True))
            review = [row for row, kind, _ in states if kind == 'review']
            if review:
                out.append(f'<p>{ui_text.n(len(review), "borrador por revisar", "borradores por revisar")}, uno por uno. '
                           f'<a href="/borrador?k={_key(review[0])}">Revisar {e(review[0].get("company"))}</a></p>')
            cvs = [row for row, _, made in states if made == 'review']
            if cvs:
                out.append(f'<p>{ui_text.n(len(cvs), "CV para la vacante por revisar", "CV para sus vacantes por revisar")}, '
                           f'uno por uno. <a href="/cv?k={_key(cvs[0])}">Revisar el CV de {e(cvs[0].get("company"))}</a></p>')
            ready = next((row for row, kind, _ in states if kind == 'approved'), None)
            if ready:
                out.append(self.next_form_html(h, ready, mac))
        out.append(f'<form method=post action=/por-enviar/cerrar-tanda>{hidden(h)}<button>Cerrar la tanda</button>'
                   ' <span class=hint>Las vacantes siguen en Por enviar; solo deja de agruparlas.</span></form></section>')
        return ''.join(out)

    def next_form_html(self, h, row, mac, walk=False, ahead='', back=None, scoped=False):
        """Step 5, one role at a time: its form opens in Hunter's window on the Mac (one pass per role) and the screen
        moves on only when the person says they sent it (or, in the walk, skips it). On the phone, the copy panel of
        its Borrador."""
        opens = fill_here_html(row['key'], h.nonce) if mac and prefill.apply_url(row) else ''
        waiting = (f' Su CV para la vacante sigue por revisar: <a href="/cv?k={_key(row)}">Revisar el CV</a>.'
                   if self.cv_state(h, row)[1] == 'review' else '')
        saved = drafting.drafts(row, 'application')
        edited = drafting.BASE_NAMES[saved[-1].get('base', drafting.VARIANT_BASE) if saved else drafting.VARIANT_BASE]
        where = back or ('/por-enviar/recorrido' if walk else '/por-enviar')
        skip = (f'<form method=post action=/por-enviar/saltar class=row>{hidden(h, k=row["key"], **({"volver": back} if back else {}), **({"elegidas": "1"} if scoped else {}))}'
                '<button class=t>Saltar esta</button> <span class=hint>La dejas en Por enviar y pasa la siguiente.</span></form>'
                if walk else '')
        return (f'<div class=box><h3>Siguiente formulario: {e(row.get("company"))} · {e(row.get("title"))}</h3>'
                f'<p>Nota y cambios a {edited} aprobados.{waiting} Revisa la página de la empresa y presiona Enviar tú; '
                'Hunter nunca la envía.</p>'
                + (f'<p><b>{e(ahead or self.walk_line(row))}</b></p>' if walk else '')
                + f'{opens}<p><a href="/borrador?k={_key(row)}">Abrir su borrador para copiar la nota</a></p>'
                f'<form method=post action=/etapa class=row>{hidden(h, k=row["key"], etapa="Applied", actual=row["status"], volver=where)}'
                f'<b>¿Ya la enviaste?</b> <button class=t>Sí, la envié</button></form>{skip}</div>')

    # ---------- the walk: «Llenar las que elegí» ----------
    @staticmethod
    def walk_line(row):
        """Where the role stands after its one pass, from the fill's own receipt: ready for the person's Submit, or the
        one line saying what stopped it."""
        try:
            last = (prefill.receipts(row) or [None])[-1]
        except (ValueError, OSError):
            last = None
        if last is None:
            return 'Aún no se abre: «Llenar en Hunter» abre su página con un solo pase y la llena al cargar.'
        left = len(last.get('left') or [])
        if left:
            return (f'Se detuvo: {ui_text.n(left, "campo", "campos")} por llenar tú en la ventana. '
                    'Cuando termines, Submit es tuyo.')
        return 'Lista para tu Submit.'

    def split(self, h, rows):
        """[(row, kind, label)] by Por enviar's own rules, the one reading the walk and Panorama share: 'ready' (note and CV
        changes approved and a verified official page; the label says the system), 'draft' (they still wait for the
        person; the label says why, as `drafts_state` does) or 'nopage' (approved, but no verified official page, which Hunter never guesses nor
        looks up on linkedin.com)."""
        out = []
        for row in rows:
            label, kind = self.drafts_state(h, row)
            if kind != 'approved':
                out.append((row, 'draft', label))
                continue
            try:
                page = prefill.apply_url(row)
            except (ValueError, OSError):
                page = None
            if not page:
                out.append((row, 'nopage', 'Sin página oficial'))
                continue
            systems = self.form_systems(row)
            system = SYSTEMS.get(systems[0], systems[0].capitalize()) if systems else ''
            out.append((row, 'ready', 'Lista · ' + system if system else 'Lista'))
        return out

    @staticmethod
    def scope(h, form=None):
        """The roles the person ticked in Panorama, in list order, when this request asks for them (`elegidas=1`);
        None otherwise, and Por enviar works over all its roles as before."""
        if ((form or {}).get('elegidas') or h.q.get('elegidas')) != '1':
            return None
        return list(h.sess.get('elegidas') or [])

    def panel(self, h, keys):
        """What Panorama's Preparando list needs for the roles `keys` (its points in the stage), computed once per page:
        {'rows': {key: {'kind', 'chip', 'line', 'sent'}}, 'chosen': [keys], 'mac': bool}. A role no longer in Preparando
        gets no entry. `kind` is split's; the chip words are Por enviar's own, plus the work-ahead run's line."""
        rows = [r for r in (self.find_row(k) for k in keys) if r and r.get('status') in prefill.PREPARING]
        chip = {'ready': None, 'draft': 'Falta tu nota y tu CV', 'nopage': 'Sin página oficial'}
        chosen = [k for k in h.sess.get('elegidas') or [] if k in {r['key'] for r in rows}]
        out = {}
        for row, kind, label in self.split(h, rows):
            try:
                opened = bool(prefill.receipts(row))
            except (ValueError, OSError):
                opened = False
            out[row['key']] = {'kind': kind, 'chip': chip[kind] or label, 'line': self.ahead_line(row) if kind == 'ready' else '',
                               'sent': opened and row['key'] in chosen, 'status': row['status']}
        return {'rows': out, 'chosen': chosen, 'mac': h.sess.get('via') != 'phone'}

    def walk_split(self, h, rows, scope=None):
        """(ready, to_approve, no_page): the roles the walk opens, in Por enviar's order (the chosen order under `scope`);
        the ones whose note or CV changes still wait for the person, with why; and the approved ones with no verified
        official page."""
        skipped = set((h.sess.get('recorrido') or {}).get('saltadas') or [])
        if scope is not None:
            rows = [r for k in scope for r in rows if r['key'] == k]
        ready, to_approve, no_page = [], [], []
        for row, kind, label in self.split(h, rows):
            if kind == 'draft':
                to_approve.append((row, label))
            elif kind == 'nopage':
                no_page.append(row)
            elif row['key'] not in skipped:
                ready.append(row)
        return ready, to_approve, no_page

    def choose_in_panorama(self, h, form):
        """Panorama's Preparando list: keep the ticked roles still in Preparando, in the list's order, as the session's
        `elegidas`. «Abrir y llenar» then shows the walk over them in Panorama; «Preparar con Claude» shows the review."""
        ticked = {v for n, v in form.items() if re.fullmatch(r'k\d{1,4}', n) and v}
        chosen = [r['key'] for r in self.roles() if r['key'] in ticked]
        back = h._back(form, '/?carril=panorama&etapa=1')
        h.sess['elegidas'] = chosen
        if not chosen:
            h._flash('err', 'Marca al menos una vacante.')
            return h._redirect(back)
        if form.get('accion') == 'preparar':
            return self.review(h, {'elegidas': '1'})
        if h.sess.get('via') == 'phone':
            h._flash('err', 'Los formularios se abren en la ventana de Hunter en la Mac.')
            return h._redirect(back)
        h.sess.pop('recorrido', None)
        h._redirect('/?carril=panorama&etapa=1&llenar=1')

    def walk(self, h):
        h.page('/en-curso', 'Llenar las que elegí', ''.join(self.walk_parts(h, self.scope(h))))

    def walk_parts(self, h, scope=None, back=None):
        """The walk's page body as parts. Under `scope` (Panorama's choice) it takes the chosen roles only and every form
        returns to `back`, Panorama's own address, where its column draws it."""
        rows = self.roles()
        mac = h.sess.get('via') != 'phone'
        ready, to_approve, no_page = self.walk_split(h, rows, scope)
        skipped = len((h.sess.get('recorrido') or {}).get('saltadas') or [])
        out = [head_html('Llenar las que elegí', 'Hunter abre la página de cada vacante que elegiste, una tras otra, la llena '
                         'y se detiene en «Lista para tu Submit». Submit lo presionas tú; la siguiente se abre solo cuando '
                         'dices «Sí, la envié» o «Saltar esta».')]
        if ready:
            out.append(f'<p class=hint>Quedan {len(ready)}{f" · saltadas: {skipped}" if skipped else ""}.</p>'
                       + self.next_form_html(h, ready[0], mac, walk=True, ahead=self.ahead_line(ready[0]), back=back, scoped=scope is not None))
            if mac:
                out.append(self.ahead_html(h, ready, back=back, scoped=scope is not None))
        else:
            out.append('<div class=box>No queda ninguna lista para abrir.</div>')
        if to_approve:
            items = ''.join(f'<li><a href="/borrador?k={_key(r)}">{e(r.get("company"))} · {e(r.get("title"))}</a>: {e(why)}</li>'
                            for r, why in to_approve)
            out.append(f'<section class=box><h3>Por aprobar primero</h3><ul>{items}</ul></section>')
        if no_page:
            items = ''.join(f'<li>{e(r.get("company"))} · {e(r.get("title"))}</li>' for r in no_page)
            out.append('<section class=box><h3>Sin página oficial verificada</h3><p>Hunter no adivina direcciones ni abre '
                       f'linkedin.com: estas las abres tú.</p><ul>{items}</ul></section>')
        out.append(f'<p><a href="{e(back) if back else "/por-enviar"}">{"Volver a Panorama" if back else "Volver a Por enviar"}</a></p>')
        if mac and self.app.adelanto.waiting():  # Hunter's window opens the next one; it asks its server which, and the page names none
            out.append(f'<script nonce="{h.nonce}">{AHEAD_SCRIPT}</script>')
        return out

    # ---------- working ahead: «Adelantar sin ti hasta Revisión» ----------
    def ahead_line(self, row):
        state = self.app.adelanto.state(row['key'])
        return AHEAD_LINES[state[0]].format(n=ui_text.n(state[1], 'pregunta', 'preguntas')) if state else ''

    @staticmethod
    def ahead_rows(ready):
        """The walk's next Workday roles after the one on screen, as many as one run takes: the only system that keeps an
        application's steps in the person's account, so a window can leave it on Review for later."""
        return [r for r in ready[1:] if paso_workday.first_step(r)][:adelanto.MAX]

    def ahead_html(self, h, ready, back=None, scoped=False):
        """Inside Hunter's window only: the roles a second window can take to Review while the person works on this one,
        how far each got, and the press that sends the ones no window holds."""
        rows = self.ahead_rows(ready)
        if not rows:
            return ''
        items, free = [], 0
        for row in rows:
            state = self.app.adelanto.state(row['key'])
            free += state is None or state[0] in adelanto.GONE
            line = self.ahead_line(row)
            items.append(f'<li>{e(row.get("company"))} · {e(row.get("title"))}{f": {e(line)}" if line else ""}</li>')
        press = (f'<form method=post action=/por-enviar/adelantar class=row>{hidden(h, **({"volver": back} if back else {}), **({"elegidas": "1"} if scoped else {}))}'
                 f'<button class=t>Adelantar {ui_text.n(free, "vacante", "vacantes")}</button></form>' if free else '')
        return ('<section class=box data-solo-ventana><h3>Adelantar sin ti hasta Revisión</h3>'
                '<p class=hint>Workday guarda tu avance entre pasos, así que Hunter abre estas una a la vez en una ventana detrás '
                'de esta, entra con Touch ID si guardaste el portal en Mis portales y pulsa «Save and Continue» hasta Revisión. '
                'Submit lo pulsas tú.</p>'
                f'<ul>{"".join(items)}</ul>{press}</section>')

    def ahead(self, h, form):
        rows = self.ahead_rows(self.walk_split(h, self.roles(), self.scope(h, form))[0])
        self.app.adelanto.start([r['key'] for r in rows], h.sid)
        h._redirect(h._back(form, '/por-enviar/recorrido'))

    def skip(self, h, form):
        key = form.get('k', '')
        if self.find_row(key) is not None:
            walked = h.sess.setdefault('recorrido', {'saltadas': []})
            if key not in walked['saltadas']:
                walked['saltadas'].append(key)
        h._redirect(h._back(form, '/por-enviar/recorrido'))

    # ---------- review and confirm ----------
    def companies(self):
        """Who receives the batch's text: the companies of the CV's and the drafts' chosen providers."""
        names = [providers.PROVIDERS[second_reader.selection(use)['provider']]['company'] for use in ('cv', 'borradores')]
        return ' y '.join(dict.fromkeys(names))

    def review(self, h, form):
        if not drafting.master_path().is_file():  # the page says so once, in place of the form
            return h._redirect('/por-enviar')
        plans, shown, skipped = {}, [], []
        scope = self.scope(h, form)
        wanted = self.batch(h) if form.get('tanda') == '1' else self.roles()
        for row in wanted if scope is None else [r for r in wanted if r['key'] in scope]:
            steps = caso.needed(row)
            if not steps:
                continue
            try:
                result = self.score(row)
                plan = caso.plan(row, result, steps)
                bound = caso.worst_case(plan)
                if bound is None:
                    raise ValueError('La app no tiene precio para un modelo elegido y no gasta en él. Elige otro en '
                                     'Claude y gastos.')
                typical = sum(providers.estimate(caso.USE[step], **second_reader.strict_selection(caso.USE[step])) or 0.0
                              for step in plan)
                plans[row['key']] = plan
                shown.append((row, drafting.material(row, result), plan, bound, typical))
            except (ValueError, OSError) as exc:
                skipped.append(f'{row.get("company")} · {row.get("title")}: {exc}')
                plans.pop(row['key'], None)
        if not plans:
            h._flash('err', 'No hay vacantes listas para preparar.' + (' ' + ' '.join(skipped) if skipped else ''))
            return h._redirect('/por-enviar')
        token = secrets.token_urlsafe(18)
        h.sess['lote_preview'] = (token, {'plans': plans})
        data = datos.current()
        first = shown[0][1]
        stories = {s['id']: s for _, m, *_ in shown for s in m['stories']}
        budget = second_reader.shown_usage()
        left = max(0.0, budget['limit_usd'] - budget['usd'] - budget['reserved_usd'])
        biggest = max(bound for *_, bound, _ in shown)
        out = [f'<h1>Revisar antes de preparar {ui_text.n(len(plans), "vacante", "vacantes")}</h1>',
               f'<div class=box><p>Solo este texto saldrá a <b>{e(self.companies())}</b> con tu clave del Llavero: '
               'por vacante, una petición para el CV, otra para la nota y, si hay preguntas abiertas, otra para sus '
               f'respuestas. Costo estimado: <b>{ui_text.usd(sum(x[-1] for x in shown))}</b>.</p>'
               '<p>Antes de leer la clave, cada vacante aparta de tu presupuesto diario lo máximo que podría costar '
               f'(hasta {ui_text.usd(biggest)}) y lo libera al terminar. Hoy te quedan '
               f'{ui_text.usd(left)} de {ui_text.usd(budget["limit_usd"])}; una vacante que no quepa queda sin preparar '
               'y lo dice.</p>'
               + ('<p class=warn>Con lo que queda hoy no cabe ninguna vacante; sube el presupuesto en Claude y gastos.</p>'
                  if biggest > left else '')
               + '<p class=hint>No se envían nombres de contactos, rutas, notas ni grabaciones. La clave se lee solo al '
               'confirmar. El proveedor se elige en Claude y gastos.</p></div>',
               f'<div class=box><h3>Tu CV maestro (una vez; cada petición lo lleva)</h3><pre>{e(datos.scrub(first["master"], data))}</pre></div>',
               f'<div class=box><h3>Historias de tu banco ({len(stories)})</h3><p class=hint>Van con la nota y las respuestas; '
               'el CV nunca las lleva.</p>'
               + ''.join(f'<details><summary>{e(datos.scrub(s["title"], data))}</summary><pre>{e(datos.scrub(s["body"], data))}</pre></details>' for s in stories.values())
               + '</div>']
        for row, m, plan, bound, _ in shown:
            asked = [q['question'] for q in drafting.open_questions(row)] if 'respuestas' in plan else []
            out.append(f'<div class=box><h3>{e(row.get("company"))} · {e(row.get("title"))}</h3>'
                       f'<p class=hint>Aparta hasta {ui_text.usd(bound)} de tu presupuesto diario.</p>'
                       f'<details><summary>Descripción de la vacante</summary><pre>{e(datos.scrub(m["jd"], data))}</pre></details>'
                       + (f'<details><summary>Variante {e(m["variant_name"])}</summary><pre>{e(datos.scrub(m["variant"], data))}</pre></details>'
                          if m['base'] == drafting.VARIANT_BASE else
                          f'<p class=hint>Aún no tienes la variante {e(m["variant_name"])}: tu CV maestro hace de variante.</p>')
                       + (f'<p>Preguntas abiertas que saldrán: {ui_text.n(len(asked), "pregunta", "preguntas")}. '
                          'Nunca salen las de elegibilidad, visa, sueldo, demográficas, consentimientos ni uso de IA.</p><ul>'
                          + ''.join(f'<li>{e(q)}</li>' for q in asked) + '</ul>' if asked else '')
                       + ''.join(f'<details><summary>Petición completa · '
                                 f'{(ON_MASTER if m["base"] == drafting.MASTER_BASE else STEP_NAMES)[step]}</summary>'
                                 f'<pre>{e(snapshot["text"])}</pre></details>' for step, snapshot in plan.items())
                       + '</div>')
        if skipped:
            out.append('<p class=warn>No entran: ' + e(' · '.join(skipped)) + '</p>')
        out.append(f'<form class=box method=post action=/por-enviar/redactar>{hidden(h, revision=token)}'
                   '<label><input style="width:auto" type=checkbox name=confirmo value=si required> Revisé lo que se enviará.</label>'
                   f'<button class=p>Enviar a {e(self.companies())} y preparar {ui_text.n(len(plans), "vacante", "vacantes")}</button>'
                   '<p class=hint>Son borradores. Nada se envía a nadie y nada se aprueba solo.</p></form>')
        h.page('/en-curso', 'Revisar antes de preparar', ''.join(out))

    def create(self, h, form):
        try:
            preview = h.sess.get('lote_preview')
            if not preview or preview[0] != form.get('revision'):
                raise ValueError('La revisión venció; vuelve a revisar lo que se enviará.')
            if form.get('confirmo') != 'si':
                raise ValueError('Confirma que revisaste lo que se enviará.')
            plans, today, hist = preview[1]['plans'], self.today(), self.history()
            for key, plan in plans.items():
                row = self.find_row(key)
                if row is None:
                    raise ValueError('Una vacante ya no existe; revisa de nuevo.')
                result = self.score(row)
                for step, snapshot in plan.items():
                    if step == 'cv':
                        cv_gen.validate_preview(row, result, snapshot, True)
                    else:
                        drafting.validate_preview(row, result, caso.KIND[step], snapshot, True)
            # The keys are read in the first worker, never in this request thread: the Keychain can wait on a
            # system dialog and this POST runs under the app lock.
            lote = {'order': list(plans), 'snapshots': plans, 'results': {}, 'running': True, 'keys': caso.Keys(),
                    'spent': 0.0, 'source': failures.route(h)}
            self.start_one(h, lote, 0, today, hist)
            h.sess['lote'] = lote
            h.sess.pop('lote_preview', None)
        except (ValueError, OSError) as exc:
            h._flash('err', str(exc))
            return h._redirect('/por-enviar')
        h._redirect('/claude')

    def start_one(self, h, lote, index, today, hist):
        key = lote['order'][index]
        last = index == len(lote['order']) - 1
        row = self.find_row(key)
        source = lote['source']  # the batch's own POST: later roles start from a finished worker, not a request

        def work():
            try:
                current = self.find_row(key)
                if current is None:
                    raise ValueError('Esa vacante ya no existe.')
                trajectory = caso.run(current, self.score(current), lote['snapshots'][key], today, keys=lote['keys'],
                                      lock=self.jobs.lock, hist=hist)
                lote['spent'] += trajectory['spent_usd']
                lote['results'][key] = {'steps': {x['step']: {'outcome': x['outcome'], 'error': x.get('error', '')}
                                                  for x in trajectory['steps'] if x['step'] in caso.STEPS}}
            except (ValueError, OSError) as exc:
                lote['results'][key] = {'error': str(exc)}
            except Exception as exc:
                failures.record(source, exc)
                lote['results'][key] = {'error': 'No pude completar esta vacante. Intenta de nuevo.'}
            finally:
                if last:
                    lote['running'] = False
                    lote['keys'].forget()
            return '/por-enviar'

        label = f'Preparando {index + 1} de {len(lote["order"])} · {row.get("company") if row else key}…'
        after = None if last else (lambda: self.start_one(h, lote, index + 1, today, hist))
        self.jobs.start(h, work, label=label, back='/por-enviar', after=after, source=source)

    def next_role(self, h):
        """The next role (after ?k) whose draft still needs a human, else back to the list."""
        rows, current = self.roles(), h.q.get('k', '')
        keys = [r['key'] for r in rows]
        start = keys.index(current) + 1 if current in keys else 0
        for row in rows[start:] + rows[:start]:
            if row['key'] != current and self.drafts_state(h, row)[1] == 'review':
                return h._redirect('/borrador?k=' + _key(row))
        h._flash('ok', 'No quedan más borradores por revisar.')
        h._redirect('/por-enviar')

    # ---------- known people ----------
    def referral_body(self, row):
        """A traced Claude referral body when one exists, else the template; never a name."""
        for saved in reversed(drafting.drafts(row, 'referral')):
            try:
                state = drafting.review(row, self.score(row), saved)
            except (ValueError, OSError):
                continue
            if not any(c['status'] == 'flag' for c in state['message']):
                return state['message_text']
        return outreach.draft({**row, 'contacts': []}, 'referral').removeprefix('Hola, ')

    def conocidos(self, h):
        row = self.find_row(h.q.get('k', ''))
        if row is None or row.get('status') not in prefill.PREPARING:
            return h._plain(404, 'No encuentro esa vacante.')
        connections = linkedin_connections.load(targets_path=self.targets_path())
        people = self.known(row, connections, referrals.load_manual(), outreach.records())
        asked = outreach.asked_contacts(row['key'])
        body = self.referral_body(row)
        out = [f'<h1>Conocidos · {e(row.get("company"))}</h1><p class=sub>{e(row.get("title"))}</p>'
               f'<p><a href="/por-enviar">Por enviar</a> · <a href="/vacante?k={_key(row)}">Vacante</a></p>'
               '<p class=hint>Cada mensaje lleva el nombre de la persona, agregado aquí en tu Mac. Copia y envíalo tú; '
               'la app no abre LinkedIn. Solo se guarda una huella irreversible, nunca el nombre.</p>']
        if not people:
            out.append('<div class=box>Sin contactos en tu Connections.csv ni en tu lista manual para esta empresa.</div>')
        for i, person in enumerate(people):
            first = person['name'].split()[0] if person['name'].split() else person['name']
            sent = asked.get(person['fp'])
            out.append(f'<div class=box><h3>{e(person["name"])}</h3><p class=hint>{e(person["position"] or "puesto no indicado")}</p>'
                       f'<label for=msg-{i}>Mensaje</label><textarea id=msg-{i} readonly>{e(f"Hola {first}, {body}")}</textarea>'
                       f'<div class=row><button type=button data-copy-from=msg-{i}>Copiar</button>'
                       + (f'<span>✓ Enviado el {e(ui_text.date(sent))}</span>' if sent else
                          f'<form method=post action=/por-enviar/enviado>{hidden(h, k=row["key"], huella=person["fp"])}'
                          '<b>¿Lo enviaste?</b> <button class=p>Sí, lo envié</button></form>')
                       + '</div></div>')
        h.page('/en-curso', 'Conocidos', ''.join(out) + f'<script nonce="{h.nonce}">{COPY_SCRIPT}</script>')

    def sent(self, h, form):
        back = '/por-enviar/conocidos?k=' + urllib.parse.quote(form.get('k', ''), safe='')
        try:
            row = self.find_row(form.get('k', ''))
            if row is None:
                raise ValueError('No encuentro esa vacante.')
            connections = linkedin_connections.load(targets_path=self.targets_path())
            fp = form.get('huella', '')
            if fp not in {p['fp'] for p in self.known(row, connections, referrals.load_manual(), outreach.records())}:
                raise ValueError('Esa persona ya no está en tu lista de esta empresa.')
            changed = outreach.confirm(row['key'], 'referral', '', '', 'sent', self.today(), fp=fp)
            h._flash('ok', 'Confirmación guardada.' if changed else 'Ya estaba guardada.')
        except ValueError as exc:
            h._flash('err', str(exc))
        h._redirect(back)
