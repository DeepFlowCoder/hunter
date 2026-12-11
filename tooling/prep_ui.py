"""Interview mode (Plan, Practicar, Repaso); invoked only by authenticated app dispatch.

Full screen without the general navigation (Handler.focus), one filled button per
screen. Repaso offers itself from prep.REVIEW_MINUTES before the start and is built
only from what is already prepared: it never calls a model.
"""
import datetime as dt
from pathlib import Path
import secrets
import urllib.parse

try:
    import ui_text
except ImportError:
    from tooling import ui_text

try:
    import bank
    import bank_ui as ui
    import documents
    import prep
    import prep_llm
    import providers
    import recordings
    import second_reader
except ImportError:
    from tooling import bank, bank_ui as ui, documents, prep, prep_llm, providers, recordings, second_reader

e, hidden = ui.e, ui.hidden
THEMES = 'liderazgo, conflicto, datos, fracaso, ambigüedad, influencia, cliente y automatización'


VIEWS = {'plan': 'Plan', 'practicar': 'Practicar', 'repaso': 'Repaso'}
FOCUS_CSS = """
.focus main{max-width:1100px;margin:0 auto;padding:0 22px 40px;font-size:1rem}
.fbar{position:sticky;top:0;z-index:5;display:flex;align-items:center;justify-content:space-between;gap:8px;
min-height:52px;margin:0 -22px 16px;padding:4px 14px;background:var(--card);border-bottom:1px solid var(--line)}
.fbar>b{font-size:1rem;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.fbar>a,.menu>summary{min-height:44px;min-width:44px;display:flex;align-items:center;justify-content:center;padding:0 8px;
font-size:1.0625rem;color:var(--bar);text-decoration:none;cursor:pointer}
.menu{position:relative}.menu>summary{list-style:none;font-weight:700}.menu>summary::-webkit-details-marker{display:none}
.menu>div{position:absolute;right:0;top:100%;width:min(340px,calc(100vw - 32px));background:var(--card);border:1px solid var(--line);
border-radius:12px;padding:6px 14px 12px;box-shadow:0 8px 24px rgba(0,0,0,.18)}
.menu form,.menu .links{border-top:1px solid var(--line);padding-top:10px;margin-top:10px}
.menu .tabs a[aria-current]{background:var(--chip);border-color:var(--bar);color:var(--bar)}
.seg{display:flex;background:var(--track);border-radius:10px;padding:2px;margin:0 0 18px;max-width:420px}
.seg a{flex:1;min-height:44px;display:flex;align-items:center;justify-content:center;border-radius:8px;font-weight:600;
color:var(--muted);text-decoration:none}
.seg a[aria-current]{background:var(--card);color:var(--fg);box-shadow:0 1px 2px rgba(0,0,0,.14)}
.eyebrow{font-size:.8125rem;font-weight:600;letter-spacing:.04em;text-transform:uppercase;color:var(--muted);margin:0 0 4px}
.focus h1.when{font:600 2.125rem/1.15 var(--font-ui);margin:0 0 4px}
.focus h2{font-size:1.0625rem;margin:20px 0 8px}
.plan{display:grid;grid-template-columns:minmax(0,1.2fr) minmax(0,.8fr);gap:24px;align-items:start}
.qa{padding:12px 0;border-top:1px solid var(--line)}.qa:first-child{border-top:0}.qa>b{display:block}
.qa .st{margin-top:4px}.st.none{color:var(--consider)}.qa .ev{font-size:.9375rem;margin-top:4px}
.prov{color:var(--muted);font-size:.9375rem;margin:14px 0}
.focus .btn,.focus button{min-height:44px;font-size:.9375rem}
.wide{display:flex!important;width:100%;min-height:50px!important;align-items:center;justify-content:center;
border-radius:14px;font-size:1.0625rem!important;margin-top:12px}
.tint{background:var(--chip);border-color:transparent;color:var(--bar)}
.focus h1.ask{font:600 1.5rem/1.3 var(--font-ui);margin:0 0 12px}
.count{font:700 2.75rem/1.1 var(--font-mono);margin:0 0 6px}
.say{font:1.125rem/1.45 var(--font-ui);margin:0 0 14px}
.story{display:flex;flex-direction:column;padding:10px 0;border-top:1px solid var(--line)}.story:first-of-type{border-top:0}
.story span{color:var(--muted);font-size:.9375rem}
.steps{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,2fr);gap:8px;align-items:end}
.steps>a{display:flex;align-items:center;justify-content:center;min-height:50px;border-radius:14px;font-size:1.0625rem}
@media (max-width:760px){.focus main{padding:0 16px 32px}.fbar{margin:0 -16px 14px;padding:4px 6px}
.plan{grid-template-columns:minmax(0,1fr)}.focus h1.when{font-size:1.875rem}}
"""
SCRIPT = """
const count = document.querySelector('[data-start]');
if (count) setInterval(() => {
  const m = Math.ceil((Number(count.dataset.start) - Date.now()) / 60000), h = Math.floor(m / 60), r = m % 60;
  count.textContent = m <= 0 ? 'Ya empezó' : !h ? `En ${r} min` : `En ${h} h` + (r ? ` ${r} min` : '');
}, 30000);
document.addEventListener('keydown', event => {
  if (event.key === 'Escape') document.querySelectorAll('details.menu[open]').forEach(menu => { menu.open = false; });
});
"""


def _usd(amount):
    return ui_text.money(amount)


class Views:
    def __init__(self, find_row, today, score, likely=lambda row: [], jobs=None, now=None):
        self.find_row, self.today, self.score, self.likely = find_row, today, score, likely
        self.jobs = jobs
        self.now = now or (lambda: dt.datetime.now().astimezone())

    def url(self, row, round_name, view='', n=None):
        query = {'k': row['key'], 'ronda': round_name, **({'vista': view} if view else {}), **({'n': n} if n else {})}
        return '/preparar?' + urllib.parse.urlencode(query)

    def assemble(self, row, round_name, claude=None):
        jd = Path(row['jd_path']).read_text(encoding='utf-8') if row.get('jd_path') else ''
        try:
            result = self.score(row) if jd else None
        except (OSError, ValueError, KeyError):
            result = None
        claude = prep_llm.review(row, round_name) if claude is None else claude
        return prep.build(row, round_name, jd, result, lessons=recordings.next_lessons(row),
                          schedule=prep.agenda(row).get(round_name), likely=self.likely(row), claude=claude)

    def show(self, h):
        row = self.find_row(h.q.get('k', ''))
        if row is None:
            return h._plain(404, 'No encuentro esa vacante.')
        round_name = prep.round_for(row, h.q.get('ronda', ''))
        claude = prep_llm.review(row, round_name)
        p = self.assemble(row, round_name, claude)
        items, now = prep.plan(p), self.now()
        view = h.q.get('vista', '')
        if view not in VIEWS:
            view = 'repaso' if prep.review_due(p['schedule'], now) else 'plan'
        seg = ''.join(f'<a href="{e(self.url(row, round_name, v))}"{" aria-current=page" if v == view else ""}>{label}</a>'
                      for v, label in VIEWS.items())
        render = {'plan': self.plan, 'practicar': self.practice, 'repaso': self.review_screen}[view]
        body = f'<nav class=seg aria-label="Modo entrevista">{seg}</nav>' + render(h, row, round_name, p, items, claude, now)
        h.focus(f'{VIEWS[view]} · {p["company"]}', self.bar(h, row, round_name, p, view), body, css=FOCUS_CSS, script=SCRIPT)

    def bar(self, h, row, round_name, p, view):
        """Exit, whose interview this is, and the ⋯ menu for what is not preparing."""
        key = urllib.parse.quote(row['key'], safe='')
        rounds = ' '.join(f'<a class=btn href="{e(self.url(row, r, view))}"{" aria-current=page" if r == round_name else ""}>{label}</a>'
                          for r, label in prep.ROUND_ES.items())
        menu = [f'<p class=eyebrow>Ronda</p><div class=tabs>{rounds}</div>']
        if p['schedule'] or view != 'plan':  # without a date, the Plan asks for it in the page itself
            menu.append(self.agenda_form(h, row, round_name, p, 'menu-'))
        menu.append(f'<form method=post action=/preparar/guardar>{hidden(h, k=row["key"], ronda=round_name)}'
                    '<button>Guardar copia en la carpeta</button>'
                    '<p class=hint>Guarda una copia de esta preparación en la carpeta de la vacante; '
                    'si ya existe, se conserva tu versión.</p></form>')
        menu.append(f'<p class=links><a href="/grabaciones?k={key}">Grabaciones y comentarios</a> · <a href=/banco>Historias</a></p>')
        return (f'<header class=fbar><a href="/vacante?k={key}">Cerrar</a><b>{e(p["company"])}</b>'
                f'<details class=menu><summary aria-label="Más opciones">⋯</summary><div>{"".join(menu)}</div></details></header>')

    def agenda_form(self, h, row, round_name, p, prefix=''):
        entry = p['schedule'] or {}
        zones = {z for z in prep.zoneinfo.available_timezones() if '/' in z and not z.startswith(('Etc/', 'SystemV/', 'US/', 'Canada/'))} | {'UTC'}
        if entry.get('zone'):
            zones.add(entry['zone'])
        options = '<option value="">Elige la ciudad de la invitación</option>' + ''.join(
            f'<option value="{e(z)}"{" selected" if z == entry.get("zone") else ""}>{e(ui_text.zone(z))}</option>'
            for z in sorted(zones, key=ui_text.zone))
        return (f'<form method=post action=/preparar/agenda>{hidden(h, k=row["key"], ronda=round_name)}'
                f'<p class=eyebrow>{"Cambiar fecha" if entry else "¿Cuándo es?"}</p>'
                f'<label for={prefix}fecha>Fecha</label><input id={prefix}fecha type=date name=fecha value="{e(entry.get("date", ""))}" required>'
                f'<label for={prefix}hora>Hora de la invitación</label><input id={prefix}hora type=time name=hora value="{e(entry.get("time", ""))}" required>'
                f'<label for={prefix}zona>Ciudad de la invitación</label><select id={prefix}zona name=zona required>{options}</select>'
                '<p class=hint>Se muestra también en tu hora local.</p><div class=row><button class=tint>Guardar fecha</button></div></form>')

    def heading(self, p, now):
        """The relative date on top ('Mañana · 10:00'); the invitation's own zone underneath."""
        if not p['schedule']:
            return f'<p class=eyebrow>{e(p["title"])} · {e(p["round_label"])}</p><h1 class=when>Sin fecha todavía</h1>'
        return (f'<p class=eyebrow>{e(p["title"])} · {e(p["round_label"])}</p>'
                f'<h1 class=when>{e(prep.relative(p["schedule"], now))}</h1><p class=sub>{e(prep.when(p["schedule"]))}</p>')

    def notices(self, p, claude):
        c, failure, out = p['claude'], claude['failure'], []
        if c and c['stale']:
            out.append('<p class=warn>Tu banco o la vacante cambiaron desde esta preparación: pide otra versión para incluir lo nuevo.</p>')
        if c and failure:
            out.append(f'<p class=warn>Tu última petición ({e(ui_text.date(failure.get("at")))}) no se completó: '
                       f'{e(failure.get("message"))} Se muestra la anterior.</p>')
        return ''.join(out)

    def provenance(self, h, row, round_name, p, claude):
        """Who chose the questions, at the foot: the content leads, the machinery follows."""
        c, failure = p['claude'], claude['failure']
        company = providers.PROVIDERS[second_reader.selection(prep_llm.USE)['provider']]['company']
        who = second_reader.credit(prep_llm.USE)
        if c:
            day = c['created'][:10]
            try:
                day = f'{int(day[8:])} {prep.MONTHS[int(day[5:7]) - 1]}'
            except (ValueError, IndexError):
                pass
            out = [f'<p class=prov>✓ Elegidas por {e(c["by"] or c["company"])} con tu banco el {e(day)}; '
                   'la app verificó cada cita contra la vacante y tu banco.'
                   + (f' {ui_text.n(c["dropped"], "pregunta descartada", "preguntas descartadas")}: su cita no aparece en la vacante.' if c['dropped'] else '') + '</p>']
        else:
            reason = (failure.get('message') if failure else
                      f'Ninguna pregunta de {who} pasó la verificación de citas.' if claude['result'] else
                      f'Todavía no pediste las preguntas a {who} para esta ronda.')
            out = [f'<p class={"warn" if failure else "prov"}>Esta página usa la selección por temas fijos ({THEMES}). {e(reason)}</p>'
                   f'<p class=prov>{who} puede leer tu banco completo y la vacante, proponer las preguntas más probables de esta '
                   'ronda y elegir para cada una la historia que mejor la responde, o decirte que ninguna encaja.</p>']
        if row.get('jd_path'):
            out.append(f'<form method=post action=/preparar/revisar class=row>{hidden(h, k=row["key"], ronda=round_name)}'
                       f'<button class=tint>{"Pedir otra versión" if c else "Revisar lo que se enviará"}</button>'
                       f'<span class=hint>Primero verás exactamente lo que saldrá a {e(company)}.</span></form>')
        else:
            out.append(f'<p class=hint>Pega la descripción de la vacante para pedirlas a {who}.</p>')
        return ''.join(out)

    def answer(self, x):
        if x['status'] == 'ok':
            kind = ' <span class=hint>(caso)</span>' if (x['story'] or {}).get('kind') == 'case' else ''
            told = f' <span class=hint>· ya la contaste aquí el {e(x["told"])}</span>' if x['told'] else ''
            return f'<div class=st>→ {e(x["title"])}{kind}{told}</div>'
        if x['status'] == 'none':
            return '<div class="st none">Sin historia que encaje: considera preparar una en <a href=/banco>Historias</a>.</div>'
        return f'<div class="st none">{e(x["problem"])}</div>'

    def plan(self, h, row, round_name, p, items, claude, now):
        """The day before: one list question -> story, what to prepare, what to ask them."""
        c = p['claude']
        out = ['<div class=plan><div>', self.heading(p, now)]
        if not p['schedule']:
            out.append('<div class=box>' + self.agenda_form(h, row, round_name, p) + '</div>')
        out.append(self.notices(p, claude))
        out.append(f'<h2>Preguntas probables · {e(p["round_label"])}</h2><p class=hint>De la más a la menos probable, '
                   'cada una con la línea de la vacante que la motiva y la historia que la responde.</p>' if c else
                   f'<h2>Lo que van a evaluar · {e(p["round_label"])}</h2><p class=hint>Sacado del texto de la vacante, '
                   'con las preguntas de tu banco; cada uno con la historia que lo cubre.</p>')
        out.append('<div class=box>')
        for x in items:
            bank_note = x['bank'] and ('Está en tu banco' if bank.norm(x['bank']) == bank.norm(x['ask']) else f'De tu banco: {e(x["bank"])}')
            notes = ' · '.join(filter(None, (bank_note,
                                             x['asked_here'] and 'Ya te la hicieron en esta empresa')))
            out.append(f'<div class=qa><b>{e(x["ask"])}</b>' + (f'<span class=hint>{notes}</span>' if notes else '')
                       + self.answer(x) + (f'<div class=ev>«{e(x["quote"])}»</div>' if x['quote'] else '') + '</div>')
        if not items:
            out.append('<p>Tu banco aún no tiene preguntas ni historias para esta vacante. Agrégalas en <a href=/banco>Historias</a>.</p>')
        out.append('</div>')
        if c and p['rehearse']:
            out.append('<h2>Ya te las hicieron en esta empresa</h2><div class=box>'
                       + ''.join(f'<div class=qa>{e(q["title"])}</div>' for q in p['rehearse']) + '</div>')
        if not c and p['cases']:
            out.append('<h2>Casos preparados</h2><div class=box>' + ''.join(ui.entry(x) for x in p['cases']) + '</div>')
        out.append(self.provenance(h, row, round_name, p, claude))
        out.append('</div><div><section class="box letter"><h3>Prepara esto</h3>')
        todo = []
        if p['weak']:
            w = p['weak']
            todo.append(f'Tu puntaje marcó {e(w["label"])} ({w["value"]:g}/{w["max"]:g}): la vacante lo pide; lleva un ejemplo concreto.')
        todo += [f'Falta una historia de {e(gap)}. Prepara una en <a href=/banco>Historias</a>.' for gap in p['gaps']]
        if p['previous']:
            last = p['previous'][-1]
            todo.append(f'De tu {e(last["stage"].lower())} · {e(last["date"])}: {e(last["lesson"])}')
        todo += [e(point) for point in p['lessons']]
        out += [f'<p>{x}</p>' for x in todo] or ['<p>Ensaya cada historia en dos minutos, con tu acción y un resultado verificable.</p>']
        out.append('</section><section class=box><h3>Para preguntarles</h3><ul>'
                   + ''.join(f'<li>{e(q)}</li>' for q in p['ask']) + '</ul></section>')
        if len(p['previous']) > 1:
            out.append('<details class=box><summary>Rondas anteriores</summary>'
                       + ''.join(f'<p><b>{e(x["stage"])} · {e(x["date"])}</b> · {e(x["mood"])}<br>Preguntaron: {e(x["question"])}'
                                 f'<br>{e(x["lesson"])}</p>' for x in p['previous']) + '</details>')
        if items:
            out.append(f'<a class="btn p wide" href="{e(self.url(row, round_name, "practicar", 1))}">Practicar una por una</a>')
        out.append('</div></div>')
        return ''.join(out)

    def practice(self, h, row, round_name, p, items, claude, now):
        """One question per screen with its suggested story, like the five-tap debrief."""
        if not items:
            return ('<h1 class=ask>Todavía no hay preguntas para practicar.</h1>'
                    '<p>Agrega preguntas e historias en <a href=/banco>Historias</a> y vuelve aquí.</p>')
        try:
            n = min(max(int(h.q.get('n', 1)), 1), len(items))
        except ValueError:
            n = 1
        x = items[n - 1]
        out = [f'<p class=eyebrow>Practicar · {n} de {len(items)} · {"Van a evaluar" if x["theme"] else "Te pueden preguntar"}</p>',
               f'<h1 class=ask>{e(x["ask"])}</h1>']
        if x['quote']:
            out.append(f'<p class=ev>Porque la vacante dice: «{e(x["quote"])}»</p>')
        if x['asked_here']:
            out.append('<p class=hint>Ya te la hicieron en esta empresa.</p>')
        story = x['story'] or {}
        if x['status'] == 'ok':
            line = prep.figure(story)
            out.append('<section class=box><p class=eyebrow>Tu historia</p>'
                       f'<p><b>{e(x["title"])}</b>' + (f'<br>{e(line)}' if line else '') + '</p>'
                       + (f'<p class=ev>«{e(x["story_quote"])}»</p>' if x['story_quote'] else '')
                       + (f'<details><summary>Ver la historia completa</summary><pre>{e(story["body"])}</pre></details>'
                          if story.get('body') else '')
                       + ('<p class=hint>Cifras por verificar antes de decirlas.</p>' if story and not story.get('numbers_verified') else '')
                       + '</section><p class=hint>Cuéntala en voz alta, unos 2 minutos: la situación, lo que hiciste tú y la cifra.</p>')
        else:
            out.append('<section class=box><p class=warn>' + (e(x['problem']) if x['status'] == 'dropped' else 'Sin historia que encaje.')
                       + '</p><p>Piensa una en voz alta: la situación, lo que hiciste tú y una cifra. '
                       'Después guárdala en <a href=/banco>Historias</a>.</p></section>')
        back = (f'<a class=btn href="{e(self.url(row, round_name, "practicar", n - 1))}">‹ Anterior</a>' if n > 1 else '<span></span>')
        nxt = (f'<a class="btn p wide" href="{e(self.url(row, round_name, "practicar", n + 1))}">Siguiente pregunta</a>'
               if n < len(items) else f'<a class="btn p wide" href="{e(self.url(row, round_name, "repaso"))}">Terminar y ver el repaso</a>')
        out.append(f'<div class=steps>{back}{nxt}</div>')
        return ''.join(out)

    def review_screen(self, h, row, round_name, p, items, claude, now):
        """One hour before: countdown, a 30-second opening, three stories with their figure, the lesson."""
        r = prep.review(p, items, prep.master_opening())
        out = [f'<p class=eyebrow>{e(p["company"])} · {e(p["round_label"])}</p>']
        if p['schedule']:
            start = int(prep.starts(p['schedule']).timestamp() * 1000)
            out.append(f'<p class=count data-start="{start}" role=timer aria-live=off>'
                       f'{e(prep.countdown(prep.minutes_until(p["schedule"], now)))}</p>'
                       f'<p class=sub>{e(prep.relative(p["schedule"], now))}</p>')
        out.append('<p class=say>Ya lo preparaste. Esto es solo un repaso.</p>')
        out.append('<section class=box><p class=eyebrow>Abre con esto (30 s)</p>'
                   + (f'<p class=say>{e(r["opening"])}</p>' if r['opening'] else
                      '<p class=say>Quién eres, qué problema resuelves y una cifra que lo pruebe, en tres frases.</p>'
                      '<p class=hint>Cuando tu CV maestro tiene un párrafo de resumen, aparece aquí.</p>') + '</section>')
        out.append(f'<section class=box><p class=eyebrow>Tus {len(r["stories"])} historias</p>' if r['stories'] else
                   '<section class=box><p class=eyebrow>Tus historias</p><p>Todavía no hay historias elegidas para esta ronda.</p>')
        out += [f'<div class=story><b>{e(s["title"])}</b><span>{e(s["figure"] or "Sin cifra: ciérrala con un resultado concreto.")}'
                + (' · cifra por verificar' if s['figure'] and not s['verified'] else '') + '</span></div>' for s in r['stories']]
        out.append('</section>')
        if r['lesson']:
            out.append(f'<section class=box><p class=eyebrow>{"La lección de tu última ronda" if r["lesson_from"] == "previous" else "Lo que te dejó tu última grabación"}</p>'
                       f'<p class=say>{e(r["lesson"])}</p></section>')
        out.append('<section class=box><p class=eyebrow>Para preguntarles</p><ul>'
                   + ''.join(f'<li>{e(q)}</li>' for q in r['ask']) + '</ul></section>')
        return ''.join(out)

    def told_stories(self, row, round_name):
        """The round's planned stories (not cases) that the debrief can mark as told; {} if the plan cannot be built."""
        seen = {}
        try:
            items = prep.plan(self.assemble(row, round_name))
        except (OSError, ValueError):
            return seen  # the debrief itself must never fail on the optional stories
        for x in items:
            story = x['story'] or {}
            if x['status'] == 'ok' and story.get('kind') == 'story' and story.get('id'):
                seen.setdefault(story['id'], story['title'])
        return seen

    def told(self, row):
        """'¿Qué historias contaste?' inside the five-tap debrief form; '' without planned stories."""
        stories = self.told_stories(row, prep.round_for(row))
        if not stories:
            return ''
        return ('<div class=box role=group aria-labelledby=contaste><h3 id=contaste>¿Qué historias contaste?</h3>'
                '<p class=hint>Opcional; márcalas antes del último toque. Se guardan con tu respuesta a «¿Cómo te fue?» '
                'para elegir mejor la próxima vez.</p>'
                + ''.join(f'<label><input style="width:auto" type=checkbox name="conte_{e(sid)}" value=si> {e(title)}</label>'
                          for sid, title in stories.items()) + '</div>')

    def record_told(self, form, today):
        """After a saved debrief: one bank use per story marked as told, with the debrief's mood. -> count."""
        row = self.find_row(form.get('k', ''))
        if row is None:
            return 0
        planned = self.told_stories(row, prep.round_for(row, form.get('actual', '')))
        chosen = [sid for sid in planned if form.get('conte_' + sid) == 'si']
        for sid in chosen:
            bank.record_use(sid, row['company'], today, form.get('mood', ''))
        return len(chosen)

    def review(self, h, form):
        row = self.find_row(form.get('k', ''))
        if row is None:
            return h._plain(404, 'No encuentro esa vacante.')
        round_name = prep.round_for(row, form.get('ronda', ''))
        try:
            snapshot = prep_llm.preview(row, round_name)
        except (ValueError, OSError) as exc:
            h._flash('err', str(exc))
            return h._redirect(self.url(row, round_name))
        token = secrets.token_urlsafe(18)
        # One outstanding review per session; the browser submits only the token.
        h.sess['prep_preview'] = (token, snapshot)
        provider, n = providers.PROVIDERS[snapshot['provider']], snapshot['counts']
        budget = second_reader.daily_usage()
        if snapshot['estimate'] is None:
            cost = 'El modelo elegido no tiene precio conocido: elige otro en Claude y gastos antes de enviar.'
        else:
            cost = (f'Cuesta como máximo {ui_text.money(snapshot["estimate"])}. Hoy te quedan '
                    f'{ui_text.money(max(0, budget["limit_usd"] - budget["usd"] - budget["reserved_usd"]))}.')
        body = (f'<h1>Revisar antes de preparar</h1><p class=sub>{e(row.get("company"))} · {e(row.get("title"))} · '
                f'{e(prep.ROUND_ES[round_name])}</p>'
                f'<div class=box><p>Solo este texto saldrá a {e(provider["company"])} con tu clave del Llavero: la vacante y '
                f'tu banco completo ({n["story"]} historias, {n["question"]} preguntas y {n["case"]} casos). No se envían '
                'las empresas donde contaste cada historia, rutas, notas, resúmenes de cinco toques, grabaciones ni tu CV.</p>'
                f'<p>{e(cost)}</p>'
                '<p class=hint>Revisa que no haya datos de terceros que no quieras compartir. La clave se lee solo al confirmar. '
                'El proveedor y el modelo se eligen en Claude y gastos.</p>'
                f'<details><summary>Ver el texto completo</summary><pre>{e(snapshot["text"])}</pre></details></div>'
                f'<form class=box method=post action=/preparar/claude>{hidden(h, k=row["key"], ronda=round_name, revision=token)}'
                '<label><input style="width:auto" type=checkbox name=confirmo value=si required> Revisé lo que se enviará.</label>'
                f'<button class=p>Enviar a {e(provider["label"])} y preparar</button>'
                '<p class=hint>Sin clave, sin presupuesto o si la consulta falla, la página sigue con la selección por temas '
                'fijos y te dice por qué.</p></form>')
        h.page('/en-curso', 'Revisar antes de preparar', body)

    def create(self, h, form):
        row = self.find_row(form.get('k', ''))
        if row is None:
            return h._plain(404, 'No encuentro esa vacante.')
        round_name = prep.round_for(row, form.get('ronda', ''))
        try:
            preview = h.sess.get('prep_preview')
            if not preview or preview[0] != form.get('revision'):
                raise ValueError('La revisión venció; vuelve a revisar lo que se enviará.')
            snapshot, today = preview[1], self.today()
            prep_llm.validate_preview(row, round_name, snapshot, form.get('confirmo') == 'si')

            def work():
                try:
                    prep_llm.prepare(row, round_name, snapshot, True, today, lock=self.jobs.lock)
                except prep_llm.Fallback:
                    pass  # recorded: the page keeps the fixed themes and says why
                return self.url(row, round_name)
            self.jobs.start(h, work, label=f"Preparando la entrevista con {second_reader.credit(prep_llm.USE)}...", back=self.url(row, round_name))
            h.sess.pop('prep_preview', None)
        except (ValueError, OSError) as exc:
            h._flash('err', str(exc))
            return h._redirect(self.url(row, round_name))
        h._redirect('/claude')

    def agenda(self, h, form):
        row = self.find_row(form.get('k', ''))
        if row is None:
            return h._plain(404, 'No encuentro esa vacante.')
        round_name = prep.round_for(row, form.get('ronda', ''))
        try:
            prep.set_agenda(row, round_name, form.get('fecha', ''), form.get('hora', ''), form.get('zona', '').strip())
            h._flash('ok', 'Fecha guardada.')
        except (ValueError, OSError) as exc:
            h._flash('err', str(exc))
        h._redirect(self.url(row, round_name))

    def save(self, h, form):
        row = self.find_row(form.get('k', ''))
        if row is None:
            return h._plain(404, 'No encuentro esa vacante.')
        round_name = prep.round_for(row, form.get('ronda', ''))
        try:
            relative, created = prep.save(row, self.assemble(row, round_name), self.today())
            entry = next((x for x in documents.role_pdfs(documents.role_root(row)) if x['source'] == relative), {})
            pdf = (' Su PDF está en Documentos.' if entry.get('state') == 'listo' else
                   f' No se pudo generar su PDF: {entry["error"]}' if entry.get('error') else '')
            h._flash('ok', ('Copia guardada en la carpeta de la vacante.' if created else
                            'Ya había una copia; se conservó tu versión.') + pdf)
        except (ValueError, OSError) as exc:
            h._flash('err', str(exc))
        h._redirect(self.url(row, round_name))
