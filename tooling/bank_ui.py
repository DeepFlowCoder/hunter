"""Bank views, using the app's existing CSS and authenticated dispatch."""
import html
import os
import secrets
import urllib.parse

try:
    import bank
    import documents
    import interviews
    import uploads
    from ui_base import empty_html, head_html
except ImportError:
    from tooling import bank, documents, interviews, uploads
    from tooling.ui_base import empty_html, head_html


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


def entry(record):
    return (f'<details class=box><summary><b>{e(record["title"])}</b> · {e({"story": "Historia", "question": "Pregunta", "case": "Caso"}.get(record["kind"], "Material"))}</summary>'
            f'<p class=hint>{e(", ".join(record.get("themes", [])))}</p><pre>{e(record.get("body") or record.get("hint"))}</pre>'
            + ('<p class=warn>Cifras pendientes de verificación. Revisa también cualquier marcador ‹PH›.</p>' if record['kind'] == 'story' and not record.get('numbers_verified') else '')
            + f'<p class=hint>Fuente: {e("Material importado" if record.get("source") else "Creado aquí")}</p></details>')


class Views:
    def __init__(self, find_row, today):
        self.find_row, self.today = find_row, today

    def show(self, h):
        records = bank.library()
        counts = {k: sum(r['kind'] == k for r in records) for k in bank.KINDS}
        sub = (f"{counts['story']} historias, {counts['question']} preguntas y {counts['case']} casos. Privado en este Mac."
               if records else "Tu material privado para preparar entrevistas.")
        out = [head_html("Historias", sub)]
        if not records:
            out.append(empty_html("/banco", "Aún no hay historias",
                                  "Aquí guardas las historias, preguntas y casos de tu trabajo.",
                                  ("#agregar", "Agrega tu primera historia")))
        else:
            out += ['<div class=box><h3>Cobertura por tema</h3><table class=review-table><thead><tr><th>Tema</th><th>Historias</th><th>Preguntas</th><th>Casos</th></tr></thead><tbody>']
            for theme, count in bank.coverage(records).items():
                out.append(f'<tr><td data-label="Tema">{e({"ambiguedad": "Ambigüedad", "automatizacion": "Automatización"}.get(theme, theme.capitalize()))}</td><td data-label="Historias">{count["story"] or "Prepara una"}</td><td data-label="Preguntas">{count["question"]}</td><td data-label="Casos">{count["case"]}</td></tr>')
            out.append('</tbody></table></div>')
        out += ['<div class=two><section class=box id=agregar><h3>Agregar material</h3>',
                f'<form method=post action=/banco/agregar>{hidden(h)}<label for=tipo>Tipo</label><select id=tipo name=tipo><option value=story>Historia STAR</option><option value=question>Pregunta</option><option value=case>Caso preparado</option></select>',
                field('titulo', 'Título o pregunta'), field('texto', 'Situación · Acción · Resultado · Cifras / desarrollo del caso', area=True),
                field('temas', 'Temas (separados por coma)', 'datos'),
                '<p class=hint>Las cifras se guardan como pendientes; compruébalas contra tu evidencia antes de usarlas.</p><button>Guardar material</button></form></section>',
                '<section class=box><h3>Importar tu material</h3><p>una página HTML con tus preguntas de práctica, exportación CSV/Markdown de Notion, PDF STAR, DOCX o texto.</p>',
                uploads.zone(h.sess['csrf'], '/banco/subir', 'Elegir archivo…', 'o arrástralo aquí. Un archivo a la vez.',
                             '.html,.htm,.md,.txt,.csv,.pdf,.docx,.json',
                             extra_html='<label for=import-tipo>Contenido</label><select id=import-tipo name=tipo data-extra><option value=auto>Detectar</option><option value=story>Historias</option><option value=case>Casos</option><option value=question>Preguntas</option></select>'),
                '<p class=hint>Primero revisas los cortes. Tu archivo no se mueve ni se modifica, y Hunter no lo guarda: solo lo que aceptes.</p></section></div>']
        if records:
            out += ['<h2>Tu material</h2><form method=get action=/banco><label for=q>Buscar título, tema o texto</label><input id=q name=q><button>Buscar</button></form>']
            query = bank.norm(h.q.get('q', ''))
            out.extend(entry(r) for r in records if not query or query in bank.norm(str(r)))
        h.page('/banco', 'Historias', ''.join(out))

    def add(self, h, form):
        try:
            kind, title = form.get('tipo'), form.get('titulo', '').strip()
            body = form.get('texto', '').strip()
            if kind not in bank.KINDS or not title or (kind != 'question' and not body):
                raise ValueError('Completa el título y el desarrollo de la historia o caso.')
            tags = [bank.norm(x) for x in form.get('temas', '').split(',') if bank.norm(x)]
            r = bank.candidate(kind, title, body, tags=tags)
            n = bank.accept([r], {r['id']})
            h._flash('ok', 'Material guardado.' if n else 'Ese material ya está en tu banco.')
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
            h._flash('ok', f'{n} elementos guardados; originales intactos.')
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
