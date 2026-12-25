"""Bank views, using the app's existing CSS and authenticated dispatch."""
import html
import os
import re
import secrets
import urllib.parse

try:
    import bank
    import documents
    import interviews
    import ui_text
    import uploads
    from ui_base import empty_html, head_html
except ImportError:
    from tooling import bank, documents, interviews, ui_text, uploads
    from tooling.ui_base import empty_html, head_html


try:
    import rutas
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling import rutas

# Read once at import: the spool ceiling is the product's, not a test's patch of the handler's constant.
SPOOL_SOURCE = uploads.MAX_UPLOAD


def e(value):
    return html.escape(str(value or ''), quote=True)


def hidden(h, **values):
    return ''.join(f'<input type=hidden name="{e(k)}" value="{e(v)}">' for k, v in {'csrf': h.sess['csrf'], **values}.items())


def pdf_actions(row, entry, csrf, what, back='vacante'):
    """Open/download a generated PDF, or say plainly why it is missing or old."""
    k = urllib.parse.quote(row['key'], safe='')
    url = f'/documentos/archivo?k={k}&amp;ruta={urllib.parse.quote(entry["pdf"], safe="")}'
    fit = entry.get('layout') if entry['state'] != 'enviado' else None
    if entry['state'] in ('listo', 'enviado'):
        text, over = documents.fit_note(fit) if fit else ('', False)
        return (f'<a class="btn t" href="{url}&amp;ver=1">Abrir PDF {what}</a> '
                f'<a class=btn href="{url}">Descargar PDF</a> ' +
                (f'<p class={"warn" if over else "hint"}>{e(text)}</p>' if text else ''))
    stale = entry['state'] == 'desactualizado'
    reason = entry['error'] or (
        'Se imprimió con el formato anterior del CV.' if entry.get('style') else
        'Cambiaste el documento después de generar su PDF.' if stale else 'Todavía no tiene PDF.')
    previous = f'<a class=btn href="{url}&amp;ver=1">Abrir el PDF anterior</a>' if stale else ''
    return (f'<p class=warn>PDF {what}: {e(reason)}</p>'
            f'<form method=post action=/documentos/regenerar class=row>'
            f'<input type=hidden name=csrf value="{e(csrf)}"><input type=hidden name=k value="{e(row["key"])}">'
            f'<input type=hidden name=volver value="{e(back)}"><button>Regenerar PDF</button>{previous}</form>')


def field(name, label, value='', area=False):
    element = f'<textarea id="{name}" name="{name}">{e(value)}</textarea>' if area else f'<input id="{name}" name="{name}" value="{e(value)}" required>'
    return f'<label for="{name}">{label}</label>{element}'


KIND_NAMES = {"story": "Historia", "question": "Pregunta", "case": "Caso"}
TEXT_LABELS = {"story": "Situación · Acción · Resultado · Cifras", "question": "Notas", "case": "Desarrollo del caso"}


def theme_label(key: str) -> str:
    return {"ambiguedad": "Ambigüedad", "automatizacion": "Automatización"}.get(key, key.capitalize())


def themes_hint():
    known = [theme_label(k).lower() for k in bank.THEMES]
    return (f'<p class=hint>Se guardan solo los temas que escribas. Para preparar entrevistas, Hunter usa estos: '
            f'{e(", ".join(known[:-1]))} y {e(known[-1])}.</p>')


def entry(record):
    return (f'<details class=box><summary><b>{e(record["title"])}</b> · {e(KIND_NAMES.get(record["kind"], "Material"))}</summary>'
            f'<p class=hint>{e(", ".join(record.get("themes", [])))}</p><pre>{e(record.get("body") or record.get("hint"))}</pre>'
            + ('<p class=warn>Cifras pendientes de verificación. Revisa también cualquier marcador ‹PH›.</p>' if record['kind'] == 'story' and not record.get('numbers_verified') else '')
            + f'<p class=hint>Fuente: {e("Material importado" if record.get("source") else "Creado aquí")}</p></details>')


def counted(record):
    """«contada 2 veces»: how often a story was told, '' when never."""
    uses = len(record.get('uses') or [])
    return f'contada {ui_text.n(uses, "vez", "veces")}' if uses else ''


def figure_chip(record):
    """The state of a story's figure as a chip: none in the text, or one not yet checked; '' for a checked figure."""
    if record['kind'] != 'story':
        return ''
    if not re.search(r'\d', record.get('body') or ''):
        return '<span class="chip is-warn"><span class=visually-hidden>⚠ </span>sin cifra</span>'
    return '' if record.get('numbers_verified') else '<span class="chip is-warn">cifra por verificar</span>'


def row(record):
    """A saved item as one row: its title, theme chips, figure state and use; its text opens under it."""
    kind = '' if record['kind'] == 'story' else f'<span class=chip>{e(KIND_NAMES.get(record["kind"], "Material"))}</span>'
    themes = ''.join(f'<span class=chip>{e(theme_label(t))}</span>' for t in record.get('themes', []))
    used = counted(record)
    edit = f'<p class=row><a class="btn t" href="/banco/editar?id={urllib.parse.quote(record["id"], safe="")}">Editar o borrar</a></p>'
    return (f'<details class=sr><summary><span class=sr-main><b>{e(record["title"])}</b>'
            f'<span class=sr-meta>{kind}{themes}{figure_chip(record)}{f"<span>{e(used)}</span>" if used else ""}</span></span></summary>'
            f'<div class=sr-body><pre>{e(record.get("body") or record.get("hint"))}</pre>'
            + ('<p class=warn>Cifras pendientes de verificación. Revisa también cualquier marcador ‹PH›.</p>'
               if record['kind'] == 'story' and not record.get('numbers_verified') else '')
            + f'<p class=hint>Fuente: {e("Material importado" if record.get("source") else "Creado aquí")}</p>{edit}</div></details>')


def sheet(name, title, body, opened=False):
    """A form on a sheet over the page. Without scripts it stands open in the page, and its Cerrar still closes it."""
    return (f'<dialog id={name} class=sheet aria-labelledby={name}-t{" open" if opened else ""}>'
            f'<div class=sheet-head><h2 id={name}-t>{e(title)}</h2><form method=dialog><button>Cerrar</button></form></div>{body}</dialog>')


def add_form(h, back='', theme=''):
    """The form of /banco/agregar. `back` is the interview-mode address to return to after saving; `theme` is a
    theme key already written in its themes field."""
    return (f'<form method=post action=/banco/agregar>{hidden(h, **({"volver": back} if back else {}))}'
            '<label for=tipo>Tipo</label><select id=tipo name=tipo><option value=story>Historia STAR</option>'
            '<option value=question>Pregunta</option><option value=case>Caso preparado</option></select>'
            + field('titulo', 'Título o pregunta') + field('texto', 'Situación · Acción · Resultado · Cifras / desarrollo del caso', area=True)
            + field('temas', 'Temas (separados por coma)', theme_label(theme) if theme in bank.THEMES else '') + themes_hint()
            + '<p class=hint>Las cifras se guardan como pendientes; compruébalas contra tu evidencia antes de usarlas.</p>'
            '<button class=p>Guardar material</button></form>')


# A sheet left open in the page (no scripts) is opened as a modal when scripts run.
REOPEN_JS = "document.querySelectorAll('dialog.sheet[open]').forEach(d => { if (d.showModal) { d.close(); d.showModal(); } });"


def back_to(h, form):
    """Where a saved item returns: the interview mode's own page when it asked, else Historias. Only /preparar."""
    target = h._back(form, '/banco')
    return target if target.startswith('/preparar?k=') and '\n' not in target else '/banco'


def written(kind, title, body, temas):
    """The themes typed for a new or edited item, refusing what the bank cannot use."""
    if not title or (kind != 'question' and not body):
        raise ValueError('Completa el título y el desarrollo de la historia o caso.')
    tags = bank.named_themes(temas)
    if not tags:
        raise ValueError('Escribe al menos un tema, separados por coma.')
    return tags


class Views:
    def routes(self):
        return [
            rutas.Route("GET", "/banco", self.show),
            rutas.Route("GET", "/banco/revisar", self.revisar),
            rutas.Route("GET", "/banco/editar", self.editar),
            rutas.Route("POST", "/banco/agregar", self.add),
            rutas.Route("POST", "/banco/subir", self.subir, upload=SPOOL_SOURCE),
            rutas.Route("POST", "/banco/aceptar", self.accept),
            rutas.Route("POST", "/banco/uso", self.use),
            rutas.Route("POST", "/banco/editar", self.save),
            rutas.Route("POST", "/banco/borrar", self.remove),
        ]

    def __init__(self, find_row, today):
        self.find_row, self.today = find_row, today

    def show(self, h):
        records = bank.library()
        counts = {k: sum(r['kind'] == k for r in records) for k in bank.KINDS}
        sub = (f"{ui_text.n(counts['story'], 'historia', 'historias')}, {ui_text.n(counts['question'], 'pregunta', 'preguntas')} "
               f"y {ui_text.n(counts['case'], 'caso', 'casos')}. Privado en este Mac."
               if records else "Tu material privado para preparar entrevistas.")
        opened = h.q.get('hoja', '')
        theme = h.q.get('tema', '')
        acts = ('<div class=btnrow><a class="btn p" href="/banco?hoja=agregar" data-sheet=agregar>Agregar historia</a>'
                '<a class=btn href="/banco?hoja=importar" data-sheet=importar>Importar</a></div>')
        out = [head_html("Historias", sub, action=acts),
               sheet('agregar', 'Agregar historia', add_form(h, theme=theme), opened == 'agregar'),
               sheet('importar', 'Importar tu material',
                     '<p>Una página HTML con tus preguntas de práctica, exportación CSV/Markdown de Notion, PDF STAR, DOCX o texto.</p>'
                     + uploads.zone(h.sess['csrf'], '/banco/subir', 'Elegir archivo…', 'o arrástralo aquí. Un archivo a la vez.',
                                    '.html,.htm,.md,.txt,.csv,.pdf,.docx,.json',
                                    extra_html='<label for=import-tipo>Contenido</label><select id=import-tipo name=tipo data-extra><option value=auto>Detectar</option><option value=story>Historias</option><option value=case>Casos</option><option value=question>Preguntas</option></select>')
                     + '<p class=hint>Primero revisas los cortes. Tu archivo no se mueve ni se modifica, y Hunter no lo guarda: solo lo que aceptes.</p>',
                     opened == 'importar')]
        if not records:
            out.append(empty_html("/banco", "Aún no hay historias",
                                  "Aquí guardas las historias, preguntas y casos de tu trabajo.",
                                  ("/banco?hoja=agregar", "Agrega tu primera historia")))
        else:
            query = bank.norm(h.q.get('q', ''))
            out.append('<form method=get action=/banco><label for=q>Buscar título, tema o texto</label>'
                       f'<div class=row><input id=q name=q value="{e(h.q.get("q", ""))}"><button>Buscar</button></div></form>')
            chips = []
            for key, count in bank.coverage(records).items():
                label = theme_label(key)
                chips.append(f'<li><span class=chip>{e(label)} <b>{count["story"]}</b></span></li>' if count['story'] else
                             f'<li><a class="chip dim" href="/banco?hoja=agregar&amp;tema={key}" '
                             f'aria-label="Agregar una historia de {e(label)}">{e(label)} —</a></li>')
            out.append(f'<ul class=cover aria-label="Historias por tema">{"".join(chips)}</ul>')
            shown = [r for r in records if not query or query in bank.norm(str(r))]
            out.extend(row(r) for r in shown)
            if query and not shown:
                out.append('<p class=hint>Nada coincide con esa búsqueda.</p>')
        h.page('/banco', 'Historias', ''.join(out), script=REOPEN_JS)

    def add(self, h, form):
        try:
            kind, title = form.get('tipo'), form.get('titulo', '').strip()
            body = form.get('texto', '').strip()
            if kind not in bank.KINDS:
                raise ValueError('Completa el título y el desarrollo de la historia o caso.')
            tags = written(kind, title, body, form.get('temas', ''))
            r = bank.candidate(kind, title, body, tags=tags, detect=False)
            n = bank.accept([r], {r['id']})
            h._flash('ok', 'Material guardado.' if n else 'Ese material ya está en tu banco.')
        except (ValueError, OSError) as exc:
            h._flash('err', str(exc))
        h._redirect(back_to(h, form))

    def editar(self, h):
        record = bank.find(h.q.get('id', ''))
        if record is None:
            h._flash('err', 'No encuentro ese material; quizá ya lo borraste.')
            return h._redirect('/banco')
        self._edit_page(h, record)

    def _edit_page(self, h, record, form=None, error=''):
        """The saved item's form, holding `form` (what the person just sent) when it was refused."""
        kind, form = record['kind'], form or {}
        def value(name, saved):
            return form.get(name, saved)
        noun = KIND_NAMES[kind].lower()
        hint = (field('pista', 'Pista', value('pista', record['hint']), area=True)
                if record.get('hint') else '')
        out = [head_html(f'Editar {noun}', record['title'])]
        if error:
            out.append(f'<p class="flash err">{e(error)}</p>')
        out += [f'<form method=post action=/banco/editar class=box>{hidden(h, id=record["id"])}',
                field('titulo', 'Pregunta' if kind == 'question' else 'Título', value('titulo', record['title'])),
                field('texto', TEXT_LABELS[kind], value('texto', record.get('body')), area=True), hint,
                field('temas', 'Temas (separados por coma)', value('temas', ', '.join(record.get('themes', [])))),
                themes_hint(), '<div class=row><button class=p>Guardar cambios</button></div></form>',
                f'<details class=box><summary>Borrar {noun}</summary>'
                '<p class=hint>Se borra de tu banco en este Mac y no se puede deshacer.</p>'
                f'<form method=post action=/banco/borrar>{hidden(h, id=record["id"])}'
                f'<button>Sí, borrar «{e(record["title"])}»</button></form></details>']
        h.page('/banco', f'Editar {noun}', ''.join(out), parent=('/banco', 'Historias'))

    def save(self, h, form):
        record = bank.find(form.get('id', ''))
        if record is None:
            h._flash('err', 'No encuentro ese material; quizá ya lo borraste.')
            return h._redirect('/banco')
        title, body = form.get('titulo', '').strip(), form.get('texto', '').strip()
        try:
            tags = written(record['kind'], title, body, form.get('temas', ''))
            bank.update(record['id'], title, body, tags, form.get('pista') if record.get('hint') else None)
        except (ValueError, OSError) as exc:
            return self._edit_page(h, record, form, str(exc))
        h._flash('ok', 'Cambios guardados.')
        h._redirect('/banco')

    def remove(self, h, form):
        try:
            gone = bank.remove(form.get('id', ''))
            h._flash('ok', f'Borrado: «{gone["title"]}».')
        except (ValueError, OSError) as exc:
            h._flash('err', str(exc))
        h._redirect('/banco')

    def subir(self, h):
        """An imported file picked in the browser: preview its cuts, keeping only the file's own name."""
        def work(h):
            data = uploads.read_body(h)
            name = h.q.get('nombre', '')
            with uploads.scratch(data, name, {'.html', '.htm', '.md', '.txt', '.csv', '.pdf', '.docx', '.json'}) as path:
                records, errors = bank.preview(path, h.q.get('tipo', 'auto'))
            scratch_name = 'archivo' + os.path.splitext(name)[1].lower()
            for r in records:
                r['source'] = name
            errors = [(name + err[len(scratch_name):]) if err.startswith(scratch_name) else err for err in errors]
            # One outstanding preview per session; the browser submits only IDs.
            h.sess['bank_import'] = (secrets.token_urlsafe(18), records, errors)
            return '/banco/revisar'
        uploads.answer(h, work)

    def revisar(self, h):
        preview = h.sess.get('bank_import')
        if not preview:
            h._flash('err', 'Elige primero el material que quieres importar.')
            return h._redirect('/banco')
        token, records, errors = preview
        out = [head_html('Revisar importación', 'Solo se guardará lo que marques. Tu archivo original sigue intacto.')]
        out.extend(f'<p class=warn>{e(error)}</p>' for error in errors)
        out.append(f'<form method=post action=/banco/aceptar>{hidden(h, revision=token)}')
        for r in records:
            out.append(f'<label><input style="width:auto" type=checkbox name="item_{r["id"]}" value=si {"disabled" if r["duplicate"] else "checked"}> '
                       f'{"Duplicado · " if r["duplicate"] else ""}{e(r["title"])}</label>' + entry(r))
        out.append('<button>Aceptar seleccionados sin duplicados</button> <a href=/banco>Volver sin importar</a></form>')
        h.page('/banco', 'Revisar importación', ''.join(out))

    def accept(self, h, form):
        preview = h.sess.get('bank_import')
        if not preview or preview[0] != form.get('revision'):
            return h._plain(400, 'La revisión venció. Vuelve a elegir el material.')
        try:
            n = bank.accept(preview[1], {k[5:] for k, v in form.items() if k.startswith('item_') and v == 'si'})
            h.sess.pop('bank_import', None)
            h._flash('ok', f'{ui_text.n(n, "elemento guardado", "elementos guardados")}; originales intactos.')
        except (ValueError, OSError) as exc:
            h._flash('err', str(exc))
        h._redirect('/banco')

    def use(self, h, form):
        row = self.find_row(form.get('k', ''))
        if row is None:
            return h._plain(404, 'No encuentro esa vacante.')
        try:
            if form.get('resultado') not in interviews.MOODS:
                raise ValueError('Elige cómo funcionó la historia.')
            bank.record_use(form.get('historia'), row['company'], self.today(), form['resultado'])
            h._flash('ok', 'Uso registrado para la próxima preparación.')
        except (ValueError, OSError) as exc:
            h._flash('err', str(exc))
        h._redirect('/preparar?k=' + urllib.parse.quote(row['key'], safe=''))
