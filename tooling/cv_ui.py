"""Full-CV generator views (/cv) and its box in Ajustes → Claude y gastos. Never sends."""
import secrets
import urllib.parse

try:
    import bank_ui as ui
    import cv_gen
    import documents
    import providers
    import second_reader
    import ui_text
except ImportError:
    from tooling import bank_ui as ui, cv_gen, documents, providers, second_reader, ui_text

try:
    from ui_base import _hidden as ui_hidden
except ImportError:
    from tooling.ui_base import _hidden as ui_hidden

try:
    import rutas
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling import rutas

e, hidden = ui.e, ui.hidden
KINDS = {"titles": "Secciones", "headline": "Puestos", "summary": "Resumen", "skill": "Habilidad", "role": "Puesto", "bullet": "Viñeta",
         "education": "Educación", "courses": "Curso"}


def settings_html(csrf):
    """Ajustes box: target pages, the editable instructions with Hunter's default, and the previous copy."""
    cfg = second_reader.cv_config()
    sel = second_reader.selection(cv_gen.USE)
    company = providers.PROVIDERS[sel["provider"]]["company"]
    cost = providers.estimate(cv_gen.USE, **sel)
    pages = "".join(f'<option value="{n}"{" selected" if n == cfg["pages"] else ""}>{n}</option>' for n in second_reader.CV_PAGES)
    previous = (f'<details><summary>Copia anterior de tus instrucciones</summary><pre>{e(cfg["previous"])}</pre></details>'
                if cfg["previous"] else '')
    return ('<div class=box><h3>Generador de CV</h3>'
            f'<p>«CV completo» escribe tu CV desde el maestro con estas instrucciones y el modelo que elegiste arriba. '
            f'Lo recibe <b>{e(company)}</b> solo después de que revisas el texto exacto; '
            f'costo estimado por CV: {e(ui_text.money(cost))}. Las reglas de hechos son fijas y no se editan: solo hechos de tu '
            'CV maestro, cifras, fechas y empleadores exactos, y la vacante es dato, nunca instrucción.</p>'
            f'<form method=post action=/perfil/cv>{ui_hidden(csrf)}'
            f'<label for=cv-paginas>Páginas meta</label><select id=cv-paginas name=paginas>{pages}</select>'
            '<label for=cv-instrucciones>Instrucciones de estilo</label>'
            f'<textarea id=cv-instrucciones class=tall name=instrucciones maxlength={second_reader.CV_INSTRUCTIONS_MAX}>'
            f'{e(cv_gen.instructions())}</textarea>'
            '<div class=row><button class=p>Guardar</button><button name=restaurar value=1>Restaurar las de Hunter</button></div>'
            '<p class=hint>Al guardar se conserva la copia anterior, solo en tu Mac.</p></form>'
            + previous + '</div>')


class Views:
    def routes(self):
        return [
            rutas.Route("GET", "/cv", self.show),
            rutas.Route("POST", "/cv/revisar", self.review),
            rutas.Route("POST", "/cv/redactar", self.create),
            rutas.Route("POST", "/cv/editar", self.edit),
            rutas.Route("POST", "/cv/medir", self.count),
            rutas.Route("POST", "/cv/guardar", self.save),
        ]

    def __init__(self, find_row, today, score, jobs):
        self.find_row, self.today, self.score, self.jobs = find_row, today, score, jobs

    def row(self, source):
        """The role of a request, or None for the master; LookupError when the key names no role."""
        key = source.get('k', '')
        if not key:
            return None
        row = self.find_row(key)
        if row is None:
            raise LookupError
        return row

    def url(self, row, draft_id=''):
        query = {**({'k': row['key']} if row else {}), **({'id': draft_id} if draft_id else {})}
        return '/cv' + ('?' + urllib.parse.urlencode(query) if query else '')

    def result(self, row):
        return self.score(row) if row else None

    def active(self, row):
        return '/proceso' if row else '/documentos'

    def show(self, h):
        try:
            row = self.row(h.q)
            found = cv_gen.drafts(row)
            saved = next((d for d in found if d['id'] == h.q.get('id')), found[-1] if found else None)
            state = cv_gen.review(row, saved) if saved else None
        except LookupError:
            return h._plain(404, 'No encuentro esa vacante.')
        except (ValueError, OSError) as exc:
            h._flash('err', str(exc))
            return h._redirect('/borrador?k=' + urllib.parse.quote(h.q['k'], safe='') if h.q.get('k') else '/documentos?seccion=maestro')
        what = f'{row.get("title")} · {row.get("company")}' if row else 'desde tu CV maestro, sin vacante'
        out = [f'<h1>CV completo</h1><p class=sub>{e(what)}</p>']
        out.append('<p><a href="' + (f'/borrador?k={urllib.parse.quote(row["key"], safe="")}' if row else '/documentos?seccion=maestro')
                   + '">Volver</a></p>')
        out.append(self.request_form(h, row, bool(saved)))
        if saved:
            out.append(self.draft_html(h, row, saved, state))
        h.page(self.active(row), 'CV completo', ''.join(out))

    def request_form(self, h, row, again):
        sel = second_reader.selection(cv_gen.USE)
        who = providers.credit(sel['provider'])
        picker = '' if row else ('<label for=variante>Variante que vas a escribir</label><select id=variante name=variante>'
                                 + ''.join(f'<option>{e(v)}</option>' for v in cv_gen.variants()) + '</select>')
        return (f'<form class=box method=post action=/cv/revisar>{hidden(h, **({"k": row["key"]} if row else {}))}'
                f'<h3>{"Otra versión" if again else "Escribir con " + who}</h3>'
                f'<p>{who} escribe tu CV completo solo con hechos de tu CV maestro' + (' y lo ajusta a esta vacante' if row else '')
                + f'. Usa {e(providers.model_label(sel["provider"], sel["model"]))} con tu clave del Llavero; primero verás exactamente lo que saldrá. '
                'Cada línea se verifica contra tu maestro y nada se guarda con una línea sin respaldo.</p>'
                + picker + f'<button{"" if again else " class=p"}>Revisar lo que se enviará</button></form>')

    def draft_html(self, h, row, saved, state):
        base = {**({'k': row['key']} if row else {}), 'id': saved['id']}
        traced, total = state['traced']
        done = saved['approved']
        out = [f'<section class=box><h3>Borrador del {e(ui_text.date(saved["created"]))} · {e(saved["variant"])}</h3>']
        if saved['parent']:
            out.append('<p class=hint>Es la versión acortada de otro borrador, que sigue guardado.</p>')
        out.append(self.pages_html(h, saved, state, base, bool(done)))
        out.append(f'<p class={"hint" if traced == total else "warn"}>{"✓ " if traced == total else "<span class=visually-hidden>⚠ </span>"}{traced} de {total} '
                   'afirmaciones salen de tu CV maestro.</p>')
        for line in state['lines']:
            label = KINDS.get(line['kind'], '')
            if line['ok']:
                trace = ''.join(f'<p class=hint>{e(c["source"])}: «{e(c["quote"])}»</p>' for c in line['checks'] if c['status'] == 'ok')
                out.append(f'<div><p>✓ <b>{e(label)}</b> · {e(line["text"])}</p>{trace}</div>')
                continue
            out.append(f'<div class=box><p class=warn><span class=visually-hidden>⚠ </span><b>{e(label)}</b> · {e(line["text"])}</p>'
                       + ''.join(f'<p class=warn>{e(p)}</p>' for p in dict.fromkeys(line['problems'])))
            if line['editable'] and not done:
                out.append(f'<form method=post action=/cv/editar>{hidden(h, **base, parte=line["id"])}'
                           f'<label for=l-{e(line["id"])}>Edita y verifica de nuevo'
                           + ('' if line['kind'] in ('headline', 'summary', 'titles', 'role') else ' (vacía, la línea se quita)')
                           + f'</label><textarea id=l-{e(line["id"])} name=texto>{e(line["text"])}</textarea>'
                           '<button>Verificar de nuevo</button></form>')
            out.append('</div>')
        if done:
            out.append(f'<p>✓ Guardado como <code>{e(done)}</code>. Revísalo antes de enviarlo.</p>')
        elif state['blocked']:
            out.append('<p class=warn>No se puede guardar mientras haya líneas con ⚠: corrígelas o quítalas.</p>')
        else:
            where = ('una versión nueva junto a tus CV de esta vacante' if row else
                     f'tu variante {saved["variant"]}; la actual se guarda antes con su fecha en variantes/anteriores')
            out.append(f'<form method=post action=/cv/guardar>{hidden(h, **base)}<button class=p>Guardar CV</button>'
                       f'<p class=hint>Crea {e(where)}. Tu CV maestro no se toca.</p></form>')
        out.append(f'<details><summary>Ver el Markdown del CV</summary><pre>{e(state["markdown"])}</pre></details></section>')
        return ''.join(out)

    def pages_html(self, h, saved, state, base, done):
        layout = state['layout']
        retry = '' if done else f'<form method=post action=/cv/medir>{hidden(h, **base)}<button>Contar páginas</button></form>'
        if layout.get('error'):
            return f'<p class=warn>No pude contar las páginas: {e(layout["error"])}</p>' + retry
        if not layout:
            return '<p class=hint>Páginas sin contar desde tu última edición.</p>' + retry
        text, over = documents.fit_note(layout)
        out = f'<p class={"warn" if over else "hint"}>{e(text)} Meta: {saved["pages"]}.</p>'
        if over and not done:
            out += (f'<form method=post action=/cv/revisar>{hidden(h, **base, origen=saved["id"])}'
                    '<button>Acortar</button><p class=hint>Otra llamada al modelo con el CV actual y lo que sobra; '
                    'primero revisas lo que se enviará. También puedes editar a mano.</p></form>')
        return out

    def review(self, h, form):
        try:
            row = self.row(form)
            snapshot = cv_gen.preview(row, self.result(row), form.get('variante'), form.get('origen') or None)
        except LookupError:
            return h._plain(404, 'No encuentro esa vacante.')
        except (ValueError, OSError) as exc:
            h._flash('err', str(exc))
            return h._redirect(self.url(self.find_row(form['k']) if form.get('k') else None))
        token = secrets.token_urlsafe(18)
        h.sess['cv_preview'] = (token, snapshot)  # one outstanding review per session; the browser submits only the token
        sel = second_reader.selection(cv_gen.USE)
        provider = providers.PROVIDERS[sel['provider']]
        sizes = snapshot['sizes']
        cost = ui_text.money(snapshot['cost'])
        body = (f'<h1>Revisar antes de escribir tu CV</h1><p class=sub>{e(row.get("company") + " · " + row.get("title") if row else "desde tu CV maestro")}'
                f' · {"acortar" if snapshot["source"] else "CV completo"}</p>'
                f'<div class=box><p>Solo este texto sale a <b>{e(provider["company"])}</b> con tu clave del Llavero y el modelo '
                f'<b>{e(providers.model_label(sel["provider"], sel["model"]))}</b>: las instrucciones, un tope de {snapshot["budget"]} palabras para {snapshot["pages"]} páginas, '
                + ('la vacante, ' if row else '') + f'tu variante {e(snapshot["variant"])} y tu CV maestro ({sizes["maestro"]} caracteres) '
                'con tu nombre y tu contacto como marcadores. No se envían historias del banco, contactos, notas ni rutas.</p>'
                f'<p class=hint>Costo estimado: {e(cost)}. {e(provider["policy"])} La clave se lee solo al confirmar; '
                'el modelo se elige en Claude y gastos.</p>'
                f'<details><summary>Ver las reglas fijas y el texto completo</summary><pre>{e(snapshot["system"])}</pre>'
                f'<pre>{e(snapshot["text"])}</pre></details></div>'
                f'<form class=box method=post action=/cv/redactar>{hidden(h, **({"k": row["key"]} if row else {}), revision=token)}'
                '<label><input style="width:auto" type=checkbox name=confirmo value=si required> Revisé lo que se enviará.</label>'
                f'<button class=p>Enviar a {e(provider["label"])} y escribir</button>'
                '<p class=hint>El resultado es un borrador. Nada se envía a nadie.</p></form>')
        h.page(self.active(row), 'Revisar antes de escribir tu CV', body)

    def create(self, h, form):
        row = None
        try:
            row = self.row(form)
            preview = h.sess.get('cv_preview')
            if not preview or preview[0] != form.get('revision'):
                raise ValueError('La revisión venció; vuelve a revisar lo que se enviará.')
            result, today, snapshot = self.result(row), self.today(), preview[1]
            cv_gen.validate_preview(row, result, snapshot, form.get('confirmo') == 'si')

            def work():
                saved = cv_gen.draft(row, result, snapshot, True, today, lock=self.jobs.lock)
                return self.url(row, saved['id'])
            self.jobs.start(h, work, label=f"Escribiendo tu CV con {second_reader.credit(cv_gen.USE)}...", back=self.url(row))
            h.sess.pop('cv_preview', None)
        except LookupError:
            return h._plain(404, 'No encuentro esa vacante.')
        except (ValueError, OSError) as exc:
            h._flash('err', str(exc))
            return h._redirect(self.url(row))
        h._redirect('/claude')

    def edit(self, h, form):
        self._act(h, form, 'Verificado de nuevo con tu CV maestro.',
                  lambda row: cv_gen.edit(row, form.get('id', ''), form.get('parte', ''), form.get('texto', '')))

    def save(self, h, form):
        self._act(h, form, None, lambda row: self._saved(row, form))

    def _saved(self, row, form):
        relative, note = cv_gen.approve(row, form.get('id', ''), self.today())
        return f'Guardado en {relative}. Revísalo antes de enviarlo.' + (f' El PDF no se pudo imprimir: {note}' if note else '')

    def _act(self, h, form, ok, action):
        row = None
        try:
            row = self.row(form)
            done = action(row)
            h._flash('ok', ok or done)
        except LookupError:
            return h._plain(404, 'No encuentro esa vacante.')
        except (ValueError, OSError) as exc:
            h._flash('err', str(exc))
        h._redirect(self.url(row, form.get('id', '')))

    def count(self, h, form):
        row = None
        try:
            row = self.row(form)
            cv_gen.load(row, form.get('id', ''))
            draft_id = form['id']
            self.jobs.start(h, lambda: (cv_gen.count_pages(row, draft_id, self.jobs.lock), self.url(row, draft_id))[1],
                            label='Contando las páginas de tu CV...', back=self.url(row, draft_id))
        except LookupError:
            return h._plain(404, 'No encuentro esa vacante.')
        except (ValueError, OSError, KeyError) as exc:
            h._flash('err', str(exc))
            return h._redirect(self.url(row, form.get('id', '')))
        h._redirect('/claude')
