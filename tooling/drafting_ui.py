"""Claude draft views; invoked only by authenticated app dispatch. Never sends."""
import secrets
import urllib.parse

from tooling import ui_text

from tooling import applications, bank_ui as ui, documents, drafting, providers, second_reader

from tooling import rutas

e, hidden = ui.e, ui.hidden
SENT_STAGES = {"To Apply", "Ready to Apply", "Staged"}


def _provider(use):
    """The provider registry entry of one use's current choice, for review screens."""
    return providers.PROVIDERS[second_reader.selection(use)["provider"]]


def checks_html(checked, actions=None):
    """Each traced sentence with its source and each flagged one with its reason; `actions(check)` adds the controls
    that clear a flag under it."""
    out = []
    for c in checked:
        if c["status"] == "ok":
            out.append(f'<p>✓ {e(c["text"])}<br><span class=hint>{e(c["source"])}: «{e(c["quote"])}»</span></p>')
        elif c["status"] == "flag":
            body = f'<span class=visually-hidden>⚠ </span>{e(c["text"])}<br><span class=hint>{e(c["reason"])}</span>'
            out.append(f'<div class=warn>{body}{actions(c)}</div>' if actions else f'<p class=warn>{body}</p>')
    return ''.join(out)


def unbacked_actions(h, base):
    """The two ways out of a flagged note sentence: drop it, or take it to the master CV's editor, where the person
    decides it is true and saves it; the note then traces it like any other line of the master."""
    return lambda c: ('<div class=row>'
                      f'<form method=post action=/borrador/quitar>{hidden(h, **base, frase=c["text"])}<button>Quitar esta frase</button></form>'
                      f'<form method=post action=/borrador/maestro>{hidden(h, **base, frase=c["text"])}'
                      '<button>Es cierta: agregarla a mi CV maestro</button></form></div>')


def _flags_left(state, part):
    if part.startswith('answer:'):
        checks = next((x['checks'] for x in state['answers'] if x['id'] == part.removeprefix('answer:')), [])
    else:
        checks = state['note' if part == 'note' else 'message']
    return sum(c['status'] == 'flag' for c in checks)


def summary(checked):
    traced, total = drafting.counts(checked)
    if traced == total:
        return f'<p>✓ {traced} de {total} afirmaciones salen de tu CV maestro o tu banco.</p>'
    return (f'<p class=warn><span class=visually-hidden>⚠ </span>{total - traced} de {total} afirmaciones sin respaldo en tu CV maestro o tu banco. '
            'No se pueden guardar ni copiar así: corrígelas o quítalas.</p>')


class Views:
    def routes(self):
        return [
            rutas.Route("GET", "/borrador", self.show),
            rutas.Route("POST", "/borrador/revisar", self.review),
            rutas.Route("POST", "/borrador/redactar", self.create),
            rutas.Route("POST", "/borrador/editar", self.edit),
            rutas.Route("POST", "/borrador/quitar", self.drop),
            rutas.Route("POST", "/borrador/maestro", self.to_master),
            rutas.Route("POST", "/borrador/cv", self.save_cv),
            rutas.Route("POST", "/borrador/nota", self.save_note),
            rutas.Route("POST", "/borrador/respuestas", self.save_answers),
        ]

    def __init__(self, find_row, today, score, history, jobs):
        self.find_row, self.today, self.score, self.history = find_row, today, score, history
        self.jobs = jobs

    def row(self, source):
        row = self.find_row(source.get('k', ''))
        if row is None:
            raise LookupError
        return row

    def url(self, row):
        return '/borrador?k=' + urllib.parse.quote(row['key'], safe='')

    def pdf(self, h, row, relative, what):
        """The approved document's PDF actions; nothing when its folder is unreadable."""
        try:
            entry = next((x for x in documents.role_pdfs(documents.role_root(row)) if x['source'] == relative), None)
        except (OSError, ValueError):
            entry = None
        return f'<div class=row>{ui.pdf_actions(row, entry, h.sess["csrf"], what, "borrador")}</div>' if entry else ''

    def message_url(self, row, kind, draft_id=''):
        return '/mensaje?' + urllib.parse.urlencode({'k': row['key'], 'tipo': kind, **({'borrador': draft_id} if draft_id else {})})

    def show(self, h):
        try:
            row = self.row(h.q)
            result = self.score(row)
            saved = drafting.drafts(row, 'application')
            state = drafting.review(row, result, saved[-1]) if saved else None
        except LookupError:
            return h._plain(404, 'No encuentro esa vacante.')
        except (ValueError, OSError) as exc:
            h._flash('err', str(exc))
            return h._redirect('/vacante?k=' + urllib.parse.quote(h.q.get('k', ''), safe=''))
        applications.variant(row, result)  # raises for an invalid CV variant before anything renders
        k = urllib.parse.quote(row["key"], safe="")
        out = [f'<h1>Postulación · {e(row.get("title"))}</h1><p class=sub>{e(row.get("company"))} · '
               f'{e(ui_text.lane(result.get("lane")))}</p>',
               f'<p><a href="/documentos?k={k}">Documentos</a>'
               + (f' · <a href="/por-enviar/siguiente?k={k}">Siguiente vacante</a>' if row.get('status') in SENT_STAGES else '') + '</p>']
        who, cv_who, firm = (second_reader.credit('borradores'), second_reader.credit('cv'),
                             _provider('borradores')['short'])
        selected = second_reader.selection('borradores')
        out.append(f'<section class=box><h2>{"Otra versión con" if state else "Redactar con"} {who}</h2>'
                   f'<p>{who} propone cambios a tu CV, una nota y preguntas probables; nada se guarda sin respaldo en tu CV maestro.</p>'
                   f'<form method=post action=/borrador/revisar>{hidden(h, k=row["key"], tipo="application")}'
                   f'<button{"" if state else " class=p"}>Revisar lo que se enviará</button></form>'
                   f'<p class=hint>Primero ves el texto exacto que sale a {firm}. Modelo: '
                   f'{e(providers.model_label(selected["provider"], selected["model"]))}.</p></section>')
        if state is not None:
            out.append(self.application(h, row, saved[-1], state))
        out.append(self.answers(h, row))
        out.append(f'<section class=box><h3>CV completo</h3><p>{cv_who} escribe tu CV completo desde el maestro, ajustado a esta vacante y a las '
                   'páginas que elegiste en Ajustes. Es aparte de los cambios puntuales a tu CV.</p>'
                   f'<a class="btn t" href="/cv?k={k}">CV completo con {cv_who}</a></section>')
        h.page('/proceso', 'Postulación', ''.join(out), parent=(f'/vacante?k={k}', 'Postulación'))

    def application(self, h, row, saved, state):
        base = dict(k=row['key'], id=saved['id'])
        on_master = saved.get('base') == drafting.MASTER_BASE
        out = [f'<p class=hint>Borrador del {e(ui_text.date(saved["created"]))}</p>',
               f'<form class=box method=post action=/borrador/cv>{hidden(h, **base)}<h3>Qué cambió · {len(state["changes"])}</h3>'
               + (f'<p class=hint>Cambios a tu CV maestro, porque aún no tienes la variante {e(saved["variant"])}. Tu maestro '
                  'no cambia: al guardar se crea una versión nueva para esta vacante.</p>' if on_master else '')]
        all_checks = [c for change in state['changes'] for c in change['checks']]
        out.append(summary(all_checks))
        for i, c in enumerate(state['changes']):
            locked = not c['ok'] or saved['approved'].get('cv')
            out.append('<div class=box>'
                       f'<label><input style="width:auto" type=checkbox name="cambio_{i}" value=si {"disabled" if locked else "checked"}> '
                       f'{"Incluir" if c["ok"] else "No se puede incluir"}</label>'
                       f'<p><s>{e(c["before"])}</s><br>→ <b>{e(c["after"] or "(quitar la línea)")}</b>{" · sube al inicio" if c["move_up"] else ""}</p>'
                       f'<p class=ev>← «{e(c["jd_quote"])}»</p><p class=hint>{e(c["why"])}</p>'
                       + ''.join(f'<p class=warn><span class=visually-hidden>⚠ </span>{e(p)}</p>' for p in dict.fromkeys(c['problems']))
                       + checks_html([x for x in c['checks'] if x['status'] == 'ok']) + '</div>')
        if saved['approved'].get('cv'):
            out.append(f'<p>✓ CV ajustado guardado en la carpeta de la vacante. {"Tu CV maestro" if on_master else "Tu variante"} '
                       'y tus archivos anteriores siguen intactos.</p></form>'
                       + self.pdf(h, row, saved['approved']['cv'], 'del CV'))
        elif any(c['ok'] for c in state['changes']):
            out.append('<button class=p>Guardar CV ajustado</button><p class=hint>Crea una versión nueva junto a tu CV editable y guarda un registro de los cambios en tu carpeta de CV.</p></form>')
        else:
            out.append('<p>Ningún cambio está rastreado; pide otra versión.</p></form>')
        approved = saved['approved'].get('note')
        out.append('<section class=box><h3>Nota de presentación</h3>' + summary(state['note'])
                   + checks_html(state['note'], None if approved else unbacked_actions(h, base)))
        if approved:
            href = applications.official_url(row)
            out.append(f'<p>✓ Guardada como <code>{e(saved["approved"]["note"])}</code>.</p>'
                       + self.pdf(h, row, saved['approved']['note'], 'de la nota') +
                       f'<label for=borrador>Nota</label><textarea id=borrador readonly>{e(state["note_text"])}</textarea>')
            if href:
                out.append(f'<p><button type=button data-copy-open="{e(href)}">Copiar la nota y abrir la página oficial ↗</button></p>'
                           '<p id=copy-status class=hint role=status>Tú envías la postulación: el permiso de la ventana de Hunter por ahora solo la deja lista.</p>')
            else:
                out.append('<p class=hint id=copy-status>Falta una página oficial resuelta: copia la nota y ábrela tú. No se adivina la URL.</p>')
            if row.get('status') in SENT_STAGES:
                out.append(f'<form method=post action=/etapa class=row>{hidden(h, k=row["key"], actual=row["status"])}'
                           '<b>Al volver: ¿la enviaste?</b><button class=p name=etapa value=Applied>Sí, hoy</button>'
                           f'<a class=btn href="{e(self.url(row))}">Todavía no</a></form>')
        else:
            out.append(f'<form method=post action=/borrador/editar>{hidden(h, **base, parte="note")}'
                       f'<label for=nota>Edita y verifica de nuevo</label><textarea id=nota class=tall name=texto>{e(state["note_text"])}</textarea>'
                       '<button>Verificar de nuevo</button></form>')
            if not any(c['status'] == 'flag' for c in state['note']):
                out.append(f'<form method=post action=/borrador/nota>{hidden(h, **base)}<button class=p>Guardar nota</button></form>')
        out.append('</section><section class=box><h3>Preguntas probables</h3>')
        for q in state['questions']:
            out.append(f'<p>{"✓" if q["ok"] else "⚠"} {e(q["question"])}<br><span class=ev>«{e(q["jd_quote"])}»</span>'
                       + (f'<br><span class=hint>Historia: {e(q["story_title"])}</span>' if q['story_title'] else '') + '</p>'
                       + ''.join(f'<p class=warn>{e(p)}</p>' for p in q['problems']))
        out.append(f'<p><a href="/preparar?k={urllib.parse.quote(row["key"], safe="")}">Las rastreadas aparecen en tu preparación de entrevista</a></p></section>')
        return ''.join(out)

    def answers(self, h, row):
        """Open form questions: the pending ones, and the newest answers draft with its checks."""
        try:
            pending = drafting.open_questions(row)
            saved = (drafting.drafts(row, drafting.ANSWERS) or [None])[-1]
            state = drafting.review(row, self.score(row), saved) if saved else None
        except (ValueError, OSError) as exc:
            return f'<section class=box id=respuestas><h3>Preguntas abiertas del formulario</h3><p class=warn>{e(exc)}</p></section>'
        if not pending and not state:
            return ''
        out = ['<section class=box id=respuestas><h3>Preguntas abiertas del formulario</h3>']
        if state:
            base = dict(k=row['key'], id=saved['id'])
            out.append(f'<p class=hint>Borrador del {e(ui_text.date(saved["created"]))}. Se guardan solo para esta vacante y la '
                       'extensión las llena la próxima vez que pulses Llenar.</p>')
            out.append(f'<form method=post action=/borrador/respuestas>{hidden(h, **base)}')
            for x in state['answers']:
                out.append(f'<div class=box><p><b>{e(x["question"])}</b></p>'
                           + (summary(x['checks']) + checks_html(x['checks']) if x['checks'] else '')
                           + ''.join(f'<p class=warn><span class=visually-hidden>⚠ </span>{e(p)}</p>' for p in x['problems']))
                if x['approved']:
                    out.append(f'<p>✓ Guardada para esta vacante.</p><textarea readonly>{e(x["text"])}</textarea></div>')
                    continue
                out.append(f'<label><input style="width:auto" type=checkbox name="resp_{e(x["id"])}" value=si '
                           f'{"checked" if x["ok"] else "disabled"}> {"Guardar esta respuesta" if x["ok"] else "No se puede guardar sin respaldo"}</label>'
                           f'<label for=resp-{e(x["id"])}>Edita y verifica de nuevo</label>'
                           f'<textarea id=resp-{e(x["id"])} name="texto_{e(x["id"])}" maxlength=2500>{e(x["text"])}</textarea>'
                           f'<button formaction=/borrador/editar name=parte value="answer:{e(x["id"])}" '
                           f'formmethod=post>Verificar de nuevo</button></div>')
            if any(x['ok'] and not x['approved'] for x in state['answers']):
                out.append('<button class=p>Guardar las marcadas</button>')
            out.append('</form>')
        if pending:
            out.append(f'<form method=post action=/borrador/revisar>{hidden(h, k=row["key"], tipo=drafting.ANSWERS)}'
                       f'<p>{ui_text.n(len(pending), "pregunta abierta pendiente", "preguntas abiertas pendientes")} que la extensión dejó en blanco. '
                       'Nunca se envían preguntas de elegibilidad, visa, sueldo, demográficas, consentimientos ni sobre uso de IA.</p>'
                       '<button>Revisar lo que se enviará</button></form>')
        out.append('</section>')
        return ''.join(out)

    def save_answers(self, h, form):
        try:
            row = self.row(form)
            selected = {k[5:] for k, v in form.items() if k.startswith('resp_') and v == 'si'}
            count = drafting.approve_answers(row, self.score(row), form.get('id', ''), selected)
            h._flash('ok', f'{ui_text.n(count, "respuesta guardada", "respuestas guardadas")} para esta vacante. Se llenan al pulsar Llenar.')
        except LookupError:
            return h._plain(404, 'No encuentro esa vacante.')
        except (ValueError, OSError) as exc:
            h._flash('err', str(exc))
        h._redirect('/borrador?k=' + urllib.parse.quote(form.get('k', ''), safe='') + '#respuestas')

    def review(self, h, form):
        try:
            row = self.row(form)
            kind = form.get('tipo', '')
            snapshot = drafting.preview(row, self.score(row), kind)
        except LookupError:
            return h._plain(404, 'No encuentro esa vacante.')
        except (ValueError, OSError) as exc:
            h._flash('err', str(exc))
            # A message's box names its own page as `volver`, so a refused review leaves the person on the message.
            return h._redirect(h._back(form, '/vacante?k=' + urllib.parse.quote(form.get('k', ''), safe='')))
        token = secrets.token_urlsafe(18)
        # One outstanding review per session; the browser submits only the token.
        h.sess['draft_preview'] = (token, snapshot)
        sizes = snapshot['sizes']
        label = {'application': 'postulación', drafting.ANSWERS: 'respuestas a preguntas abiertas'}.get(kind) or drafting.NUDGES[kind].lower()
        provider = _provider("borradores")
        cvs = (f'tu variante para este puesto, tu CV maestro ({sizes["maestro"]} caracteres)' if snapshot['base'] == drafting.VARIANT_BASE
               else f'tu CV maestro ({sizes["maestro"]} caracteres), que hace de variante porque aún no tienes la variante '
                    f'{e(snapshot["variant"])},')
        body = (f'<h1>Revisar antes de redactar</h1><p class=sub>{e(row.get("company"))} · {e(row.get("title"))} · {e(label)}</p>'
                f'<div class=box><p>Solo este texto saldrá a {e(provider["company"])} con tu clave del Llavero: la vacante, {cvs} '
                f'y {snapshot["stories"]} historias de tu banco'
                + (', más las preguntas abiertas del formulario (sin las de elegibilidad, visa, sueldo, demográficas, consentimientos ni uso de IA)' if kind == drafting.ANSWERS else '')
                + '. No se envían nombres de contactos, rutas, notas ni grabaciones.</p>'
                '<p class=hint>Revisa que no haya datos de terceros que no quieras compartir. La clave se lee solo al confirmar. '
                'El proveedor se elige en Claude y gastos.</p>'
                f'<details><summary>Ver el texto completo</summary><pre>{e(snapshot["text"])}</pre></details></div>'
                f'<form class=box method=post action=/borrador/redactar>{hidden(h, k=row["key"], tipo=kind, revision=token)}'
                '<label><input style="width:auto" type=checkbox name=confirmo value=si required> Revisé lo que se enviará.</label>'
                f'<button class=p>Enviar a {e(provider["label"])} y redactar</button><p class=hint>El resultado es un borrador. Nada se envía a nadie.</p></form>')
        h.page('/proceso', 'Revisar antes de redactar', body)

    def create(self, h, form):
        kind = form.get('tipo', '')
        try:
            row = self.row(form)
            preview = h.sess.get('draft_preview')
            if not preview or preview[0] != form.get('revision'):
                raise ValueError('La revisión venció; vuelve a revisar lo que se enviará.')
            result, today, hist = self.score(row), self.today(), self.history()
            snapshot = preview[1]
            drafting.validate_preview(row, result, kind, snapshot, form.get('confirmo') == 'si')
            def work():
                saved = drafting.draft(row, result, kind, snapshot, True, today,
                                       hist=hist, lock=self.jobs.lock)
                return self.url(row) if kind in ('application', drafting.ANSWERS) else self.message_url(row, kind, saved['id'])
            self.jobs.start(h, work, label=f"Redactando con {second_reader.credit('borradores')}...",
                            back=self.url(row) if kind in ('application', drafting.ANSWERS) else self.message_url(row, kind))
            h.sess.pop('draft_preview', None)
        except LookupError:
            return h._plain(404, 'No encuentro esa vacante.')
        except (ValueError, OSError) as exc:
            h._flash('err', str(exc))
            row = self.find_row(form.get('k', ''))
            if row is None:
                return h._redirect('/')
            return h._redirect(self.url(row) if kind in ('application', drafting.ANSWERS) else self.message_url(row, kind))
        h._redirect('/claude')

    def edit(self, h, form):
        try:
            row = self.row(form)
            saved = drafting.load(row, form.get('id', ''))
            part = form.get('parte', '')
            state = drafting.edit(row, self.score(row), saved['id'], part, form.get('texto') or form.get('texto_' + part.removeprefix('answer:'), ''))
            left = _flags_left(state, part)
            # Checking the same text again finds the same marks: say so, never a green «verificado» over them.
            if left:
                h._flash('err', f'{ui_text.n(left, "frase sigue", "frases siguen")} sin respaldo en tu CV maestro o tu banco. '
                                'Quita cada una o, si es cierta, agrégala a tu CV maestro.')
            else:
                h._flash('ok', 'Verificado de nuevo con tu CV maestro y tu banco.')
        except LookupError:
            return h._plain(404, 'No encuentro esa vacante.')
        except (ValueError, OSError) as exc:
            h._flash('err', str(exc))
            row = self.find_row(form.get('k', ''))
            return h._redirect(self.url(row) if row else '/')
        h._redirect(self.url(row) + ('#respuestas' if saved['kind'] == drafting.ANSWERS else '') if saved['kind'] in ('application', drafting.ANSWERS)
                    else self.message_url(row, saved['kind'], saved['id']))

    def drop(self, h, form):
        try:
            row = self.row(form)
            drafting.drop_sentence(row, self.score(row), form.get('id', ''), form.get('frase', ''))
            h._flash('ok', 'Quité la frase y verifiqué la nota de nuevo.')
        except LookupError:
            return h._plain(404, 'No encuentro esa vacante.')
        except (ValueError, OSError) as exc:
            h._flash('err', str(exc))
        h._redirect('/borrador?k=' + urllib.parse.quote(form.get('k', ''), safe=''))

    def to_master(self, h, form):
        """A flagged sentence the person says is true goes to the master CV's editor (documents_ui.maestro), which
        shows it added at the end and saves nothing until «Guardar CV maestro»; saving brings the person back here."""
        try:
            row = self.row(form)
            line = drafting.unbacked(row, self.score(row), form.get('id', ''), form.get('frase', ''))
        except LookupError:
            return h._plain(404, 'No encuentro esa vacante.')
        except (ValueError, OSError) as exc:
            h._flash('err', str(exc))
            return h._redirect('/borrador?k=' + urllib.parse.quote(form.get('k', ''), safe=''))
        h.sess['maestro_agregar'] = {'line': line, 'volver': self.url(row)}
        h._redirect('/documentos/maestro')

    def save_cv(self, h, form):
        self._approve(h, form, lambda row, result: drafting.approve_cv(
            row, result, form.get('id', ''), {k[7:] for k, v in form.items() if k.startswith('cambio_') and v == 'si'}, self.today()))

    def save_note(self, h, form):
        self._approve(h, form, lambda row, result: drafting.approve_note(row, result, form.get('id', ''), self.today()))

    def _approve(self, h, form, action):
        try:
            row = self.row(form)
            relative = action(row, self.score(row))
            h._flash('ok', f'Guardado en {relative}. Revísalo antes de enviarlo.')
        except LookupError:
            return h._plain(404, 'No encuentro esa vacante.')
        except (ValueError, OSError) as exc:
            h._flash('err', str(exc))
        h._redirect('/borrador?k=' + urllib.parse.quote(form.get('k', ''), safe=''))

    def nudge_box(self, h, row, kind):
        """The message's «Redactar con» box: its review button, or what a draft still needs and no button."""
        who = second_reader.credit("borradores")
        try:
            drafting.material(row, self.score(row))
        except (ValueError, OSError) as exc:
            fix = ' <a href="/documentos?seccion=maestro">Ir a Maestro</a>' if not drafting.master_path().is_file() else ''
            return (f'<section class=box><h3>Redactar con {who}</h3>'
                    f'<p class=warn><span class=visually-hidden>⚠ </span>{e(exc)}{fix}</p></section>')
        here = '/mensaje?' + urllib.parse.urlencode(h.q, quote_via=urllib.parse.quote)
        return (f'<form class=box method=post action=/borrador/revisar>{hidden(h, k=row["key"], tipo=kind, volver=here)}'
                f'<h3>Redactar con {who}</h3><p class=hint>Usa tu clave del Llavero y hechos de tu CV maestro y tu banco. '
                'Primero revisas lo que se enviará; nada se envía a nadie.</p><button>Revisar lo que se enviará</button></form>')

    def nudge(self, h, row, kind, draft_id):
        """(clean text or None, html) for the message screen. Flagged text is never offered for copying."""
        if kind not in drafting.NUDGES:
            return None, ''
        form = self.nudge_box(h, row, kind)
        if not draft_id:
            return None, form
        try:
            saved = drafting.load(row, draft_id)
            if saved['kind'] != kind:
                raise ValueError('Ese borrador es de otro tipo de mensaje.')
            state = drafting.review(row, self.score(row), saved)
        except (ValueError, OSError) as exc:
            return None, f'<p class=warn>{e(exc)}</p>' + form
        out = [f'<section class=box><h3>Borrador de {providers.credit(saved.get("provider"))}</h3>', summary(state['message']) if drafting.counts(state['message'])[1] else
               '<p>✓ Sin afirmaciones sobre tu experiencia que rastrear.</p>', checks_html(state['message'])]
        clean = not any(c['status'] == 'flag' for c in state['message'])
        out.append(f'<form method=post action=/borrador/editar>{hidden(h, k=row["key"], id=saved["id"], parte="message")}'
                   f'<label for=mensaje-claude>Edita y verifica de nuevo</label><textarea id=mensaje-claude name=texto>{e(state["message_text"])}</textarea>'
                   '<button>Verificar de nuevo</button></form></section>')
        return (drafting.greeting_message(row, kind, state['message_text']) if clean else None), ''.join(out) + form
