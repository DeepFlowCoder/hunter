"""Por enviar: the roles past the gate, their drafts, forms and known people, and the batch draft.

One review shows the exact text that leaves, the receiving company and the estimated cost. On confirm
the Keychain is read once and the drafts run one after another under a RunCap, each through
drafting.draft: one failure records its cause and the others still save. Approval stays one role at a
time on /borrador. Contact names are used only in this page's own HTML and never reach a request.

A batch (`?elegir=1`) applies to several roles at once through decision.decide, the one gate every door
uses, and then drafts only those roles. Sending stays the person's: the page opens one company form at a
time in Hunter's window, never presses its Submit, and moves on only when the person says it was sent.
"""
import datetime
import re
import secrets
import urllib.parse

try:
    import ui_text
    from ui_base import _fmt, fill_here_html
except ImportError:
    from tooling import ui_text
    from tooling.ui_base import _fmt, fill_here_html

try:
    import app_core as core
    import bank_ui as ui
    import datos
    import decision
    import drafting
    import drafting_ui
    import evaluator
    import failures
    import grouping
    import linkedin_connections
    import outreach
    import prefill
    import providers
    import referrals
    import second_reader
except ImportError:
    from tooling import (app_core as core, bank_ui as ui, datos, decision, drafting, drafting_ui, evaluator, failures,
                         grouping, linkedin_connections, outreach, prefill, providers, referrals, second_reader)

e, hidden = ui.e, ui.hidden
SYSTEMS = {"greenhouse": "Greenhouse", "lever": "Lever", "ashby": "Ashby"}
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


def job_id(key, kind):
    """Application jobs keep the role key; answers jobs add a suffix so one role can have both."""
    return key if kind == 'application' else f'{key}#{kind}'


class Views:
    def __init__(self, app, keys, find_row, today, score, history, jobs, targets_path):
        self.app, self.keys, self.find_row, self.today = app, keys, find_row, today
        self.score, self.history, self.jobs, self.targets_path = score, history, jobs, targets_path

    def roles(self):
        rows = [self.find_row(k) for k in self.keys()]
        rows = [r for r in rows if r and r.get('status') in prefill.PREPARING]
        return sorted(rows, key=lambda r: ((r.get('company') or '').casefold(), r.get('title') or ''))

    # ---------- one row's three columns ----------
    def drafts_state(self, h, row):
        """(label, kind): none, drafting, failed, review, approved."""
        lote = h.sess.get('lote') or {}
        result = (lote.get('results') or {}).get(row['key'])
        if lote.get('running') and row['key'] in lote.get('order', []) and result is None:
            return 'Redactando…', 'drafting'
        if result and result.get('error'):
            return 'No pude redactar: ' + result['error'], 'failed'
        saved = drafting.drafts(row, 'application')
        if not saved:
            return 'Sin borrador', 'none'
        try:
            state = drafting.review(row, self.score(row), saved[-1])
        except (ValueError, OSError):
            return 'Por revisar', 'review'
        approved = saved[-1]['approved']
        if approved.get('cv') and approved.get('note'):
            return 'Aprobado: CV y nota', 'approved'
        untraced = (sum(not c['ok'] for c in state['changes']) + sum(c['status'] == 'flag' for c in state['note'])
                    + sum(not q['ok'] for q in state['questions']))
        label = 'Por revisar' + (f' · {ui_text.n(untraced, "afirmación sin respaldo", "afirmaciones sin respaldo")}'
                                 if untraced else '')
        return (label + ('' if not approved else ' · falta ' + ('el CV' if approved.get('note') else 'la nota')), 'review')

    def answers_needed(self, row):
        """Open questions no answers draft covers yet; none when the role has no JD or nothing is pending."""
        try:
            questions = drafting.open_questions(row)
            have = {q['pid'] for d in drafting.drafts(row, drafting.ANSWERS) for q in d['questions'].values()}
        except (ValueError, OSError):
            return []
        return questions if row.get('jd_path') and any(q['pid'] not in have for q in questions) else []

    def answers_state(self, h, row):
        """(label, kind) of the open-questions line, or None when the role has none."""
        lote = h.sess.get('lote') or {}
        jid = job_id(row['key'], drafting.ANSWERS)
        if lote.get('running') and jid in lote.get('order', []) and jid not in (lote.get('results') or {}):
            return 'Redactando…', 'drafting'
        result = (lote.get('results') or {}).get(jid)
        if result and result.get('error'):
            return 'No pude redactar: ' + result['error'], 'failed'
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

    def form_state(self, row):
        try:
            systems = sorted({found[0] for found in prefill.identities(row, deep=True)})
        except (ValueError, OSError):
            systems = []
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
            return (f'{name} · lleno {len(last.get("filled") or [])} campos'
                    + (f', te faltan {left}' if left else ', nada pendiente') + '. Lo envías tú.')
        if end is not None:
            return (f'{name} · abierto en Hunter: se llena solo al cargar (pase hasta las '
                    f'{datetime.datetime.fromtimestamp(end):%H:%M}). Lo envías tú.')
        if not prefill.paired():
            return f'{name} · empareja la extensión en Prellenado para llenarlo.'
        return f'{name} · ábrelo con la extensión para llenarlo.'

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
        out = ['<h1>Por enviar</h1><p class=sub>Vacantes que ya pasaron tu puntaje mínimo (o con una referencia confirmada). '
               'Aquí preparas todo; el envío es siempre tuyo.</p>']
        open_batch = h.sess.get('tanda')
        out.append(self.batch_html(h, mac) if open_batch else
                   '<p><a class="btn t" href="/por-enviar?elegir=1">Preparar varias en tanda</a></p>')
        lote = h.sess.get('lote')
        if lote and not lote.get('running'):
            failed = [v for v in (lote.get('results') or {}).values() if v.get('error')]
            out.append(f'<p class="{"warn" if failed else ""}">Lote terminado: '
                       f'{len(lote["results"]) - len(failed)} borradores guardados'
                       + (f' y {len(failed)} con error (la causa está en su fila)' if failed else '')
                       + f'. Gastaste {ui_text.usd(lote["cap"].spent)} de {ui_text.usd(lote["cap"].limit)}.</p>')
        if not rows:
            out.append('<div class=box>Cuando elijas Postular en una vacante, aparecerá aquí.</div>')
        pending = self.pending(h, rows)
        for row in rows:
            label, kind = self.drafts_state(h, row)
            asked = self.answers_state(h, row)
            people = self.known(row, connections, manual, records)
            out.append(f'<div class=box><h3><a href="/vacante?k={_key(row)}">{e(row.get("company"))} · {e(row.get("title"))}</a></h3>'
                       f'<p><b>Borradores:</b> {e(label)}'
                       + (f' · <a href="/borrador?k={_key(row)}">Abrir</a>' if kind in ('review', 'approved') else '') + '</p>'
                       + (f'<p><b>Preguntas abiertas:</b> {e(asked[0])}'
                          + (f' · <a href="/borrador?k={_key(row)}#respuestas">Abrir</a>' if asked[1] in ('review', 'approved') else '') + '</p>'
                          if asked else '') +
                       f'<p><b>Formulario:</b> {e(self.form_state(row))}</p>'
                       + (fill_here_html(row['key'], h.nonce) if mac and prefill.apply_url(row) else '') +
                       f'<p><b>Conocidos:</b> {ui_text.n(len(people), "persona", "personas")}'
                       + (f' · <a href="/por-enviar/conocidos?k={_key(row)}">Ver mensajes</a>' if people else '') + '</p></div>')
        if pending and not (open_batch and self.batch(h)):  # an open batch drafts only its own roles
            out.append(self.draft_form(h, pending))
        h.page('/en-curso', 'Por enviar', ''.join(out) + f'<script nonce="{h.nonce}">{COPY_SCRIPT}</script>')

    def pending(self, h, rows):
        """How many drafts the rows still need: an application without one, open questions without answers."""
        count = 0
        for row in rows:
            if self.drafts_state(h, row)[1] in ('none', 'failed') and row.get('jd_path'):
                count += 1
            asked = self.answers_state(h, row)
            if asked and asked[1] in ('none', 'failed') and self.answers_needed(row):
                count += 1
        return count

    def draft_form(self, h, pending, batch=False):
        """«Redactar las N», or the one notice that the master CV is missing: every draft is checked against it."""
        if not drafting.master_path().is_file():
            return f'<p class=warn>{e(drafting.NO_MASTER)} <a href="/documentos?seccion=maestro">Ir a Maestro</a></p>'
        return (f'<form class=box method=post action=/por-enviar/revisar>{hidden(h, **({"tanda": "1"} if batch else {}))}'
                f'<h3>Redactar las {pending}{" de la tanda" if batch else ""}</h3><p>Primero verás exactamente lo que saldrá, '
                'a quién y cuánto cuesta. Nada se aprueba solo: cada borrador lo revisas tú.</p>'
                f'<button class=p>Revisar lo que se enviará a {e(drafting_ui._provider("borradores")["company"])}</button></form>')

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
               'Hunter las prepara y redacta sus borradores; cada borrador lo apruebas tú y cada formulario lo envías tú.</p>'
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
            states = [(row, self.drafts_state(h, row)[1]) for row in rows]
            pending = self.pending(h, rows)
            if pending:
                out.append(self.draft_form(h, pending, batch=True))
            review = [row for row, kind in states if kind == 'review']
            if review:
                out.append(f'<p>{ui_text.n(len(review), "borrador por revisar", "borradores por revisar")}, uno por uno. '
                           f'<a href="/borrador?k={_key(review[0])}">Revisar {e(review[0].get("company"))}</a></p>')
            ready = next((row for row, kind in states if kind == 'approved'), None)
            if ready:
                out.append(self.next_form_html(h, ready, mac))
        out.append(f'<form method=post action=/por-enviar/cerrar-tanda>{hidden(h)}<button>Cerrar la tanda</button>'
                   ' <span class=hint>Las vacantes siguen en Por enviar; solo deja de agruparlas.</span></form></section>')
        return ''.join(out)

    def next_form_html(self, h, row, mac):
        """Step 5, one role at a time: its form opens in Hunter's window on the Mac (one pass per role) and the screen
        moves on only when the person says they sent it. On the phone, the copy panel of its Borrador."""
        opens = fill_here_html(row['key'], h.nonce) if mac and prefill.apply_url(row) else ''
        return (f'<div class=box><h3>Siguiente formulario: {e(row.get("company"))} · {e(row.get("title"))}</h3>'
                '<p>CV y nota aprobados. Revisa la página de la empresa y presiona Enviar tú; Hunter nunca la envía.</p>'
                f'{opens}<p><a href="/borrador?k={_key(row)}">Abrir su borrador para copiar la nota</a></p>'
                f'<form method=post action=/etapa class=row>{hidden(h, k=row["key"], etapa="Applied", actual=row["status"], volver="/por-enviar")}'
                '<b>¿Ya la enviaste?</b> <button class=t>Sí, la envié</button></form></div>')

    # ---------- review and confirm ----------
    def review(self, h, form):
        sel = second_reader.selection('borradores')
        each = providers.estimate('borradores', sel['provider'], sel['model'])
        if each is None:
            h._flash('err', 'La app no tiene precio para este modelo y no gasta en él. Elige otro en Claude y gastos.')
            return h._redirect('/por-enviar')
        if not drafting.master_path().is_file():  # the page says so once, in place of the form
            return h._redirect('/por-enviar')
        snapshots, shown, skipped = {}, [], []
        for row in self.batch(h) if form.get('tanda') == '1' else self.roles():
            kinds = [k for k, wanted in (('application', not drafting.drafts(row, 'application')),
                                         (drafting.ANSWERS, bool(self.answers_needed(row)))) if wanted and row.get('jd_path')]
            if not kinds:
                continue
            try:
                result = self.score(row)
                for kind in kinds:
                    snapshots[job_id(row['key'], kind)] = drafting.preview(row, result, kind)
                shown.append((row, drafting.material(row, result), kinds))
            except (ValueError, OSError) as exc:
                skipped.append(f'{row.get("company")} · {row.get("title")}: {exc}')
                for kind in kinds:
                    snapshots.pop(job_id(row['key'], kind), None)
        if not snapshots:
            h._flash('err', 'No hay vacantes listas para redactar.' + (' ' + ' '.join(skipped) if skipped else ''))
            return h._redirect('/por-enviar')
        token, total = secrets.token_urlsafe(18), each * len(snapshots)
        h.sess['lote_preview'] = (token, {'snapshots': snapshots, 'each': each, 'total': total})
        data = datos.current()
        first = shown[0][1]
        stories = {s['id']: s for _, m, _ in shown for s in m['stories']}
        provider = providers.PROVIDERS[sel['provider']]
        out = [f'<h1>Revisar antes de redactar {len(snapshots)}</h1>',
               f'<div class=box><p>Solo este texto saldrá a <b>{e(provider["company"])}</b> con tu clave del Llavero, '
               f'una vez por vacante. Costo estimado: <b>{ui_text.usd(total)}</b> '
               f'({ui_text.usd(each)} × {len(snapshots)}); el gasto se detiene en ese tope.</p>'
               '<p class=hint>No se envían nombres de contactos, rutas, notas ni grabaciones. La clave se lee solo al confirmar. '
               'El proveedor se elige en Claude y gastos.</p></div>',
               f'<div class=box><h3>Tu CV maestro (una vez; cada petición lo lleva)</h3><pre>{e(datos.mask(first["master"], data))}</pre></div>',
               f'<div class=box><h3>Historias de tu banco ({len(stories)})</h3><p class=hint>Cada vacante lleva las más afines.</p>'
               + ''.join(f'<details><summary>{e(s["title"])}</summary><pre>{e(s["body"])}</pre></details>' for s in stories.values())
               + '</div>']
        names = {'application': 'postulación', drafting.ANSWERS: 'respuestas a preguntas abiertas'}
        for row, m, kinds in shown:
            asked = [q['question'] for q in drafting.open_questions(row)] if drafting.ANSWERS in kinds else []
            out.append(f'<div class=box><h3>{e(row.get("company"))} · {e(row.get("title"))}</h3>'
                       f'<details><summary>Descripción de la vacante</summary><pre>{e(m["jd"])}</pre></details>'
                       f'<details><summary>Variante {e(m["variant_name"])}</summary><pre>{e(datos.mask(m["variant"], data))}</pre></details>'
                       + (f'<p>Preguntas abiertas que saldrán: {ui_text.n(len(asked), "pregunta", "preguntas")}. '
                          'Nunca salen las de elegibilidad, visa, sueldo, demográficas, consentimientos ni uso de IA.</p><ul>'
                          + ''.join(f'<li>{e(q)}</li>' for q in asked) + '</ul>' if asked else '')
                       + ''.join(f'<details><summary>Petición completa · {names[kind]}</summary>'
                                 f'<pre>{e(snapshots[job_id(row["key"], kind)]["text"])}</pre></details>' for kind in kinds)
                       + '</div>')
        if skipped:
            out.append('<p class=warn>No entran: ' + e(' · '.join(skipped)) + '</p>')
        out.append(f'<form class=box method=post action=/por-enviar/redactar>{hidden(h, revision=token)}'
                   '<label><input style="width:auto" type=checkbox name=confirmo value=si required> Revisé lo que se enviará.</label>'
                   f'<button class=p>Enviar a {e(provider["label"])} y redactar {len(snapshots)}</button>'
                   '<p class=hint>Son borradores. Nada se envía a nadie y nada se aprueba solo.</p></form>')
        h.page('/en-curso', 'Revisar antes de redactar', ''.join(out))

    def create(self, h, form):
        try:
            preview = h.sess.get('lote_preview')
            if not preview or preview[0] != form.get('revision'):
                raise ValueError('La revisión venció; vuelve a revisar lo que se enviará.')
            if form.get('confirmo') != 'si':
                raise ValueError('Confirma que revisaste lo que se enviará.')
            plan, today, hist = preview[1], self.today(), self.history()
            for snapshot in plan['snapshots'].values():
                row = self.find_row(snapshot['key'])
                if row is None:
                    raise ValueError('Una vacante ya no existe; revisa de nuevo.')
                drafting.validate_preview(row, self.score(row), snapshot['kind'], snapshot, True)
            sel = second_reader.strict_selection('borradores')
            # The key is read in the first worker, never in this request thread: the Keychain can
            # wait on a system dialog and this POST runs under the app lock.
            lote = {'order': list(plan['snapshots']), 'results': {}, 'running': True, 'key': None,
                    'provider': sel['provider'], 'each': plan['each'],
                    'cap': second_reader.RunCap(plan['total']), 'model': sel['model'], 'source': failures.route(h)}
            self.start_one(h, lote, plan['snapshots'], 0, today, hist)
            h.sess['lote'] = lote
            h.sess.pop('lote_preview', None)
        except (ValueError, OSError) as exc:
            h._flash('err', str(exc))
            return h._redirect('/por-enviar')
        h._redirect('/claude')

    def start_one(self, h, lote, snapshots, index, today, hist):
        jid = lote['order'][index]
        key, kind = snapshots[jid]['key'], snapshots[jid]['kind']
        last = index == len(lote['order']) - 1
        row = self.find_row(key)
        source = lote['source']  # the batch's own POST: later drafts start from a finished worker, not a request

        def work():
            cap, each, model = lote['cap'], lote['each'], lote['model']
            settled, reserved = [], []

            def api(text, secret, *, usage, **kw):
                try:
                    return (providers.call)(text, secret, usage=usage, **kw)
                finally:
                    cap.settle(each, usage, model)
                    settled.append(True)
            try:
                if lote['key'] is None and 'key_error' not in lote:  # one read per batch, also when it fails
                    try:
                        lote['key'] = providers.api_key(lote['provider'])
                    except Exception as exc:
                        lote['key_error'] = exc
                if 'key_error' in lote:
                    raise lote['key_error']
                if not cap.reserve(each):
                    raise ValueError('Se alcanzó el tope de gasto de este lote; esta vacante quedó sin redactar.')
                reserved.append(True)
                current = self.find_row(key)
                drafting.draft(current, self.score(current), kind, snapshots[jid], True, today,
                               hist=hist, lock=self.jobs.lock, key=lote['key'], api=api)
                lote['results'][jid] = {'ok': True}
            except (ValueError, OSError) as exc:
                lote['results'][jid] = {'error': str(exc)}
            except Exception as exc:
                failures.record(source, exc)
                lote['results'][jid] = {'error': 'No pude completar este borrador. Intenta de nuevo.'}
            finally:
                if reserved and not settled:  # failed before the model was called: free the reservation
                    cap.settle(each, {}, model)
                if last:
                    lote['running'], lote['key'] = False, None
            return '/por-enviar'

        label = f'Redactando {index + 1} de {len(lote["order"])} · {row.get("company") if row else key}…'
        after = None if last else (lambda: self.start_one(h, lote, snapshots, index + 1, today, hist))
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
