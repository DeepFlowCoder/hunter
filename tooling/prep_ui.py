"""Interview mode (Plan, Practicar, Repaso); invoked only by authenticated app dispatch.

Full screen without the general navigation (Handler.focus), one filled button per
screen. Repaso offers itself from prep.REVIEW_MINUTES before the start and is built
only from what is already prepared: it never calls a model.
"""
import datetime as dt
from pathlib import Path
import secrets
import tempfile
import urllib.parse

try:
    import ui_text
except ImportError:
    from tooling import ui_text

try:
    from ui_base import focus_bar_html, segmented_html, tabs_html
except ImportError:
    from tooling.ui_base import focus_bar_html, segmented_html, tabs_html

try:
    import bank
    import bank_ui as ui
    import documents
    import ensayo_ui
    import geography
    import prep
    import prep_llm
    import prep_sources
    import providers
    import recordings
    import second_reader
except ImportError:
    from tooling import (bank, bank_ui as ui, documents, ensayo_ui, geography, prep, prep_llm, prep_sources, providers, recordings,
                         second_reader)

try:
    import rutas
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling import rutas

e, hidden = ui.e, ui.hidden
THEMES = 'liderazgo, conflicto, datos, fracaso, ambigüedad, influencia, cliente y automatización'


VIEWS = {'plan': 'Plan', 'practicar': 'Practicar', 'repaso': 'Repaso'}
FOCUS_CSS = """
.eyebrow{margin:0 0 var(--sp-1)}
.focus h1.when{font:500 var(--t-xl)/1.15 var(--font-ui);letter-spacing:-.02em;margin:0 0 var(--sp-1)}
.focus h2{margin:var(--sp-5) 0 var(--sp-2)}
.plan{display:grid;grid-template-columns:minmax(0,1.2fr) minmax(0,.8fr);gap:var(--sp-5);align-items:start}
.qa{padding:var(--sp-3) 0;border-top:1px solid var(--line)}.qa:first-child{border-top:0}.qa>b{display:block}
.qa .st{margin-top:var(--sp-1)}.qa .ev{font-size:var(--t-sm);margin-top:var(--sp-1)}
.qa.gap{display:flex;justify-content:space-between;align-items:baseline;gap:var(--sp-3)}.qa.gap>b{display:inline}
.st.drop{color:var(--consider)}.st.none{color:var(--muted);font-size:var(--t-sm);white-space:nowrap}.qa.gap .st{margin:0}
.claude-box{margin:var(--sp-4) 0}.claude-box h3{margin:0 0 var(--sp-1)}.claude-box p{margin:0 0 var(--sp-2)}
.wide{display:flex!important;width:100%;min-height:50px!important;align-items:center;justify-content:center;
border-radius:var(--r-3);font-size:var(--t-lg)!important;margin-top:var(--sp-3)}
.steps.calm{display:flex;flex-wrap:wrap;gap:var(--sp-2);align-items:center;margin-top:var(--sp-3)}
.steps.calm>span:empty{display:none}
.steps.calm>a{min-height:0;border-radius:var(--r-2);font-size:var(--t-md)}
.prov{color:var(--muted);font-size:var(--t-sm);margin:var(--sp-4) 0}
.tint{background:var(--chip);border-color:transparent;color:var(--bar)}
.focus h1.ask{font:var(--type-title);letter-spacing:-.02em;margin:0 0 var(--sp-3)}
.count{font:500 var(--t-2xl)/1.1 var(--font-ui);font-variant-numeric:tabular-nums;margin:0 0 var(--sp-2)}
.say{font:var(--type-body);margin:0 0 var(--sp-4)}
.story{display:flex;flex-direction:column;padding:var(--sp-3) 0;border-top:1px solid var(--line)}.story:first-of-type{border-top:0}
.story span{color:var(--muted);font-size:var(--t-sm)}
.steps{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,2fr);gap:var(--sp-2);align-items:end}
.steps>a{display:flex;align-items:center;justify-content:center;min-height:50px;border-radius:var(--r-3);font-size:var(--t-lg)}
.added form+form{margin-top:var(--sp-4)}
@media (max-width:760px){.plan{grid-template-columns:minmax(0,1fr)}}
@media (prefers-reduced-motion:no-preference){.practice{animation:fade .2s}}
"""
SCRIPT = """
function countdown(m) {
  const d = Math.floor(m / 1440), h = Math.floor(m % 1440 / 60), r = m % 60;
  if (m <= 0) return 'Ya empezó';
  if (d) return `En ${d} ${d === 1 ? 'día' : 'días'}` + (h ? ` ${h} h` : '');
  return !h ? `En ${r} min` : `En ${h} h` + (r ? ` ${r} min` : '');
}
const count = document.querySelector('[data-start]');
if (count) setInterval(() => {
  count.textContent = countdown(Math.ceil((Number(count.dataset.start) - Date.now()) / 60000));
}, 30000);
document.querySelectorAll('[data-sheet]').forEach(link => link.addEventListener('click', event => {
  const sheet = document.getElementById(link.dataset.sheet);
  if (sheet && sheet.showModal) { event.preventDefault(); sheet.showModal(); }
}));
// Practicar's silent timer: it only counts down from 2:00, never grades, and without scripts it is not there.
const timer = document.querySelector('[data-timer]');
let toggle = () => {};
if (timer) {
  timer.hidden = false;
  const clock = timer.querySelector('[data-clock]'), button = timer.querySelector('[data-go]');
  const TOTAL = 120;
  let left = TOTAL, end = 0, ticking = null;
  const show = () => { clock.textContent = Math.floor(left / 60) + ':' + String(left % 60).padStart(2, '0'); };
  const stop = () => { clearInterval(ticking); ticking = null; };
  toggle = () => {
    if (ticking) { stop(); button.textContent = 'Seguir'; return; }
    if (left <= 0) { left = TOTAL; show(); }
    end = Date.now() + left * 1000;
    button.textContent = 'Parar';
    ticking = setInterval(() => {
      left = Math.max(0, Math.ceil((end - Date.now()) / 1000));
      show();
      if (left <= 0) { stop(); button.textContent = 'Otra vez'; }
    }, 250);
  };
  button.addEventListener('click', toggle);
}
document.addEventListener('keydown', event => {
  if (event.key === 'Escape') document.querySelectorAll('details.menu[open]').forEach(menu => { menu.open = false; });
  if (event.defaultPrevented || event.metaKey || event.ctrlKey || event.altKey) return;
  // Keys never take what a field or a focused control already does with them.
  const typing = event.target.closest('input,textarea,select,[contenteditable]');
  const control = event.target.closest('a,button,summary');
  const go = name => { const link = document.querySelector('[data-' + name + ']'); if (link && !typing) { event.preventDefault(); link.click(); } };
  if (event.key === 'ArrowRight') go('next');
  else if (event.key === 'ArrowLeft') go('prev');
  else if (event.key === 'Enter' && !control) go('next');
  else if (event.key === ' ' && timer && !typing && !control) { event.preventDefault(); toggle(); }
});
""" + ui.REOPEN_JS


def _usd(amount):
    return ui_text.money(amount)


class Views:
    def routes(self):
        return [
            rutas.Route("GET", "/preparar", self.show),
            rutas.Route("POST", "/preparar/agenda", self.agenda),
            rutas.Route("POST", "/preparar/guardar", self.save),
            rutas.Route("POST", "/preparar/revisar", self.review),
            rutas.Route("POST", "/preparar/claude", self.create),
            rutas.Route("POST", "/preparar/consejos", self.tips),
            rutas.Route("POST", "/preparar/empresa", self.company_page, lock="own"),
            rutas.Route("POST", "/preparar/pdf", self.study_pdf, lock="own"),
        ]

    def __init__(self, find_row, today, score, likely=lambda row: [], jobs=None, now=None, http=None):
        self.find_row, self.today, self.score, self.likely = find_row, today, score, likely
        self.jobs, self.http = jobs, http
        self.rehearsal = None  # ensayo_ui.Views, set by app.py: spoken practice is Mac-only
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
        seg = tabs_html('Modo entrevista', [(self.url(row, round_name, v), label) for v, label in VIEWS.items()],
                        self.url(row, round_name, view))
        render = {'plan': self.plan, 'practicar': self.practice, 'repaso': self.review_screen}[view]
        body = seg + render(h, row, round_name, p, items, claude, now)
        h.focus(f'{VIEWS[view]} · {p["company"]}', self.bar(h, row, round_name, p, view), body, css=FOCUS_CSS, script=SCRIPT + (ensayo_ui.SCRIPT if self.rehearsal else ''))

    def bar(self, h, row, round_name, p, view):
        """Exit, whose interview this is, and the ⋯ menu for what is not preparing."""
        key = urllib.parse.quote(row['key'], safe='')
        rounds = segmented_html('Ronda', [(self.url(row, r, view), label) for r, label in prep.ROUND_ES.items()],
                               self.url(row, round_name, view))
        menu = [f'<p class=eyebrow>Ronda</p>{rounds}']
        if p['schedule'] or view != 'plan':  # without a date, the Plan asks for it in the page itself
            menu.append(self.agenda_form(h, row, round_name, p, 'menu-'))
        menu.append(f'<form method=post action=/preparar/guardar>{hidden(h, k=row["key"], ronda=round_name)}'
                    '<button>Guardar copia en la carpeta</button>'
                    '<p class=hint>Guarda una copia de esta preparación en la carpeta de la vacante; '
                    'si ya existe, se conserva tu versión.</p></form>')
        menu.append(f'<p class=links><a href="/grabaciones?k={key}">Grabaciones y comentarios</a> · <a href=/banco>Historias</a></p>')
        return focus_bar_html(f'/vacante?k={key}', 'Cerrar', p['company'],
                              f'<details class=menu><summary aria-label="Más opciones">⋯</summary><div>{"".join(menu)}</div></details>')

    @staticmethod
    def zone_options(chosen):
        """The invitation's city by country (geography.TIME_ZONES, those this Mac knows), then UTC and a saved zone
        outside the list, which stays chosen."""
        known = prep.zoneinfo.available_timezones()
        countries = sorted(((geography.COUNTRY_NAMES_ES[code], [z for z, _ in zones if z in known])
                            for code, zones in geography.TIME_ZONES.items()), key=lambda c: geography.fold(c[0]))
        listed = {'UTC'}.union(*(zones for _, zones in countries))
        other = ['UTC'] + ([chosen] if chosen and chosen not in listed else [])

        def option(z):
            return f'<option value="{e(z)}"{" selected" if z == chosen else ""}>{e(geography.zone_name(z))}</option>'
        return ('<option value="">Elige la ciudad de la invitación</option>'
                + ''.join(f'<optgroup label="{e(country)}">{"".join(map(option, zones))}</optgroup>'
                          for country, zones in countries if zones)
                + f'<optgroup label="Otra">{"".join(map(option, other))}</optgroup>')

    def agenda_form(self, h, row, round_name, p, prefix=''):
        entry = p['schedule'] or {}
        options = self.zone_options(entry.get('zone', ''))
        return (f'<form method=post action=/preparar/agenda>{hidden(h, k=row["key"], ronda=round_name)}'
                f'<p class=eyebrow>{"Cambiar fecha" if entry else "¿Cuándo es?"}</p>'
                f'<label for={prefix}fecha>Fecha</label><input id={prefix}fecha type=date name=fecha value="{e(entry.get("date", ""))}" required>'
                f'<label for={prefix}hora>Hora de la invitación</label><input id={prefix}hora type=time name=hora value="{e(entry.get("time", ""))}" required>'
                f'<label for={prefix}zona>Ciudad de la invitación</label><select id={prefix}zona name=zona required>{options}</select>'
                '<p class=hint>Si la ciudad de la invitación no está, elige otra con la misma hora. Se muestra también '
                'en tu hora local.</p><div class=row><button class=tint>Guardar fecha</button></div></form>')

    def agenda_row(self, h, row, round_name):
        """The date asked for in one compact row beside the heading, while the interview has none."""
        return (f'<form class=ag-row method=post action=/preparar/agenda>{hidden(h, k=row["key"], ronda=round_name)}'
                '<b>¿Cuándo es?</b><input type=date name=fecha aria-label="Fecha" required>'
                '<input type=time name=hora aria-label="Hora de la invitación" required>'
                '<select name=zona aria-label="Ciudad de la invitación" required><option value="">Ciudad</option>'
                f'{self.zone_options({})}</select><button class=tint>Guardar</button></form>')

    def heading(self, h, row, round_name, p, now):
        """The interview itself: its round and company as the title, the role above it, and the date under it, or
        the one row that asks for it."""
        title = f'<p class=eyebrow>{e(p["title"])}</p><h1 class=when>{e(p["round_label"])} · {e(p["company"])}</h1>'
        if not p['schedule']:
            return f'<div class=head-line><div>{title}</div>{self.agenda_row(h, row, round_name)}</div>'
        return (f'<div class=head-line><div>{title}<p class=sub>{e(prep.relative(p["schedule"], now))} · '
                f'{e(prep.when(p["schedule"]))}</p></div></div>')

    def notices(self, p, claude):
        c, failure, out = p['claude'], claude['failure'], []
        if c and c['stale']:
            out.append('<p class=warn>Tu banco o la vacante cambiaron desde esta preparación: pide otra versión para incluir lo nuevo.</p>')
        if c and failure:
            out.append(f'<p class=warn>Tu última petición ({e(ui_text.date(failure.get("at")))}) no se completó: '
                       f'{e(failure.get("message"))} Se muestra la anterior.</p>')
        return ''.join(out)

    def provenance(self, h, row, round_name, p, claude):
        """Who chooses the questions, as one box beside the themes: what it reads, what it never reads, who receives it."""
        c, failure = p['claude'], claude['failure']
        company = providers.PROVIDERS[second_reader.selection(prep_llm.USE)['provider']]['company']
        who = second_reader.credit(prep_llm.USE)
        if c:
            day = c['created'][:10]
            try:
                day = f'{int(day[8:])} {prep.MONTHS[int(day[5:7]) - 1]}'
            except (ValueError, IndexError):
                pass
            out = [f'<p>✓ Elegidas por {e(c["by"] or c["company"])} con tu banco el {e(day)}; '
                   'la app verificó cada cita contra el texto de donde viene y tu banco.'
                   + (f' {ui_text.n(c["dropped"], "pregunta descartada", "preguntas descartadas")}: su cita no aparece en ese texto.' if c['dropped'] else '') + '</p>']
        else:
            reason = (failure.get('message') if failure else
                      f'Ninguna pregunta de {who} pasó la verificación de citas.' if claude['result'] else
                      f'Todavía no pediste las preguntas a {who} para esta ronda.')
            out = [f'<p class={"warn" if failure else "hint"}>Esta página usa la selección por temas fijos ({THEMES}). {e(reason)}</p>']
        facts = (f'<p>Lee tu banco completo y esta vacante. Nunca tu CV, notas ni grabaciones. Lo recibe {e(company)}.</p>')
        if row.get('jd_path'):
            out.append(f'<form method=post action=/preparar/revisar class=row>{hidden(h, k=row["key"], ronda=round_name)}'
                       f'<button class=tint>{"Pedir otra versión" if c else "Revisar lo que se enviará"}</button>'
                       f'<span class=hint>Primero verás exactamente lo que saldrá a {e(company)}.</span></form>')
        else:
            out.append(f'<p class=hint>Pega la descripción de la vacante para pedirlas a {who}.</p>')
        return f'<section class="box claude-box"><h3>Que {who} elija las preguntas y tus historias</h3>{facts}{"".join(out)}</section>'

    def added(self, h, row, round_name):
        """What the person adds for the next request: the tips they paste and one page of the company's site."""
        try:
            tips, page = prep_sources.tips(row), prep_sources.page(row)
        except (OSError, ValueError):
            return '<p class=warn>No pude leer lo que agregaste para esta vacante; no lo sobrescribo.</p>'
        keep = hidden(h, k=row['key'], ronda=round_name)
        read = ''
        if page:
            read = (f'<p class=hint>Leída el {e(ui_text.date(page["read"]))}: <a href="{e(page["url"])}" rel=noreferrer '
                    f'target=_blank>{e(page["url"])}</a> · {ui_text.n(len(page["text"].split()), "palabra", "palabras")}.</p>'
                    '<button name=olvidar value=1>Quitar la página</button>')
        return ('<h2>Lo que leíste de la empresa</h2><div class="box added">'
                f'<form method=post action=/preparar/consejos>{keep}<label for=consejos>Pega lo que leíste</label>'
                '<p class=hint>Glassdoor y sitios parecidos no permiten que un programa los lea. Ábrelos tú y pega aquí '
                f'lo que te sirva: preguntas que hicieron, cómo fue el proceso. Hasta {prep_sources.MAX_TIPS // 1000} mil caracteres.</p>'
                f'<textarea id=consejos class=tall name=consejos>{e(tips)}</textarea>'
                '<div class=row><button class=tint>Guardar</button>' + ('<button name=borrar value=1>Borrar</button>' if tips else '')
                + '</div></form>'
                f'<form method=post action=/preparar/empresa>{keep}<label for=pagina>Página de la empresa</label>'
                f'<p class=hint>Hunter lee una página del sitio de {e(row.get("company") or "la empresa")} si sus reglas '
                'para programas (robots.txt) lo permiten; nunca LinkedIn ni sitios de opiniones.</p>'
                f'<input id=pagina type=url name=url placeholder="https://www.empresa.com/valores" value="{e(page.get("url", ""))}">'
                f'<div class=row><button class=tint>Leer la página</button></div>{read}</form>'
                '<p class=hint>Las dos cosas se guardan solo en la carpeta de esta vacante y entran en la próxima petición, '
                'después de que revises lo que se enviará.</p></div>')

    @staticmethod
    def cited(x):
        """Where a question's line comes from, when it is not the posting."""
        if x['source'] == 'consejos':
            return 'De lo que pegaste: '
        if x['source'] == 'empresa':
            # Not a link: every link is a 44 px touch target, taller than this line. The address is linked once,
            # under «Lo que leíste de la empresa».
            return 'De la página de la empresa: '
        return ''

    def answer(self, x):
        if x['status'] == 'ok':
            kind = ' <span class=hint>(caso)</span>' if (x['story'] or {}).get('kind') == 'case' else ''
            told = f' <span class=hint>· ya la contaste aquí el {e(x["told"])}</span>' if x['told'] else ''
            return f'<div class=st>→ {e(x["title"])}{kind}{told}</div>'
        if x['status'] == 'none':
            return '<span class="st none">sin historia</span>'
        return f'<div class="st drop">{e(x["problem"])}</div>'

    def plan(self, h, row, round_name, p, items, claude, now):
        """The day before: one list question -> story, what to prepare, what to ask them."""
        c = p['claude']
        back = self.url(row, round_name, 'plan')
        out = [self.heading(h, row, round_name, p, now),
               ui.sheet('hoja-historia', 'Preparar una historia', ui.add_form(h, back=back), h.q.get('hoja') == 'historia'),
               '<div class=plan><div>', self.notices(p, claude)]
        out.append(f'<h2>Preguntas probables · {e(p["round_label"])}</h2><p class=hint>De la más a la menos probable, '
                   'cada una con la línea que la motiva y la historia que la responde.</p>' if c else
                   f'<h2>Lo que van a evaluar · {e(p["round_label"])}</h2><p class=hint>Sacado del texto de la vacante, '
                   'con las preguntas de tu banco; cada uno con la historia que lo cubre.</p>')
        left = sum(x['status'] == 'none' for x in items)
        if left:
            out.append(f'<p class=hint>{left} tema{" todavía no tiene" if left == 1 else "s todavía no tienen"} historia · '
                       '<a href=/banco>Agregar una en Historias</a></p>')
        out.append('<div class=box>')
        for x in items:
            bank_note = x['bank'] and ('Está en tu banco' if bank.norm(x['bank']) == bank.norm(x['ask']) else f'De tu banco: {e(x["bank"])}')
            notes = ' · '.join(filter(None, (bank_note,
                                             x['asked_here'] and 'Ya te la hicieron en esta empresa')))
            gap = ' gap' if x['status'] == 'none' else ''
            out.append(f'<div class="qa{gap}"><b>{e(x["ask"])}</b>' + (f'<span class=hint>{notes}</span>' if notes else '')
                       + self.answer(x) + (f'<div class=ev>{self.cited(x)}«{e(x["quote"])}»</div>' if x['quote'] else '') + '</div>')
        if not items:
            out.append('<p>Tu banco aún no tiene preguntas ni historias para esta vacante. Agrégalas en <a href=/banco>Historias</a>.</p>')
        out.append('</div>')
        missing = {x['ask'] for x in items if x['status'] == 'none'}  # each gap is said once, in the list
        out.append(self.provenance(h, row, round_name, p, claude))
        if missing or p['gaps']:
            out.append(f'<p><a class="btn t" href="{e(back)}&amp;hoja=historia" data-sheet=hoja-historia>Preparar una historia</a></p>')
        if c and p['rehearse']:
            out.append('<h2>Ya te las hicieron en esta empresa</h2><div class=box>'
                       + ''.join(f'<div class=qa>{e(q["title"])}</div>' for q in p['rehearse']) + '</div>')
        if not c and p['cases']:
            out.append('<h2>Casos preparados</h2><div class=box>' + ''.join(ui.entry(x) for x in p['cases']) + '</div>')
        if row.get('jd_path'):
            out.append(self.added(h, row, round_name))
        out.append('</div><div><section class="box letter"><h3>Prepara esto</h3>')
        todo = []
        if p['weak']:
            w = p['weak']
            todo.append(f'Tu puntaje marcó {e(w["label"])} ({w["value"]:g}/{w["max"]:g}): la vacante lo pide; lleva un ejemplo concreto.')
        todo += [f'Falta una historia de {e(gap)}.' for gap in p['gaps'] if gap not in missing]
        if p['previous']:
            last = p['previous'][-1]
            todo.append(f'De tu {e(last["stage"].lower())} · {e(last["date"])}: {e(last["lesson"])}')
        todo += [e(point) for point in p['lessons']]
        out += [f'<p>{x}</p>' for x in todo] or ['<p>Ensaya cada historia en dos minutos, con tu acción y un resultado verificable.</p>']
        out.append('</section><section class=box><h3>Para preguntarles</h3><ul>'
                   + ''.join(f'<li>{e(q)}</li>' for q in p['ask']) + '</ul></section>')
        if len(p['previous']) > 1:
            out.append('<details class=box><summary>Rondas anteriores</summary>'
                       + ''.join(f'<p><b>{e(x["stage"])} · {e(x["date"])}</b><br>{e(x["mood"])}<br>Preguntaron: {e(x["question"])}'
                                 f'<br>{e(x["lesson"])}</p>' for x in p['previous']) + '</details>')
        out.append(f'<form method=post action=/preparar/pdf>{hidden(h, k=row["key"], ronda=round_name)}'
                   '<button class=tint>Exportar PDF para estudiar</button></form>'
                   '<p class=hint>Las preguntas, tus historias y lo que puedes preguntarles, para leerlo sin la app.</p>')
        if items:
            out.append(f'<p><a class="btn p" href="{e(self.url(row, round_name, "practicar", 1))}">Practicar una por una</a></p>')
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
        recording = bool(self.rehearsal and self.rehearsal.can_record(h))  # there the recording's clock is the only one
        out = ['<div class=practice>',
               f'<p class=eyebrow>Practicar: {n} de {len(items)}. {"Van a evaluar" if x["theme"] else "Te pueden preguntar"}'
               + (f' · {e(x["ask"])}' if x['theme'] else '') + '</p>',
               f'<h1 class=ask>{e(x["say"])}</h1>',
               *([] if recording else ['<div class=timer data-timer hidden><p class=count role=timer aria-live=off data-clock>2:00</p>'
                                       '<button type=button class=tint data-go>Empezar</button>'
                                       '<span class=hint>Solo cuenta; no califica. La barra espaciadora empieza y para.</span></div>'])]
        if x['quote']:
            where = {'consejos': 'lo que pegaste', 'empresa': 'la página de la empresa'}.get(x['source'], 'la vacante')
            out.append(f'<p class=ev>Porque {where} dice: «{e(x["quote"])}»</p>')
        if x['asked_here']:
            out.append('<p class=hint>Ya te la hicieron en esta empresa.</p>')
        story = x['story'] or {}
        if x['status'] == 'ok':
            line = prep.figure(story)
            out.append('<p class=hint>Cuéntala en voz alta, unos 2 minutos: la situación, lo que hiciste tú y la cifra. '
                       'Mira tu historia después de intentarlo.</p>'
                       '<details class=gate><summary>Ver mi historia</summary><section class=box><p class=eyebrow>Tu historia</p>'
                       f'<p><b>{e(x["title"])}</b>' + (f'<br>{e(line)}' if line else '') + '</p>'
                       + (f'<p class=ev>«{e(x["story_quote"])}»</p>' if x['story_quote'] else '')
                       + (f'<details><summary>Ver la historia completa</summary><pre>{e(story["body"])}</pre></details>'
                          if story.get('body') else '')
                       + ('<p class=hint>Cifras por verificar antes de decirlas.</p>' if story and not story.get('numbers_verified') else '')
                       + '</section></details>')
        else:
            if x['status'] == 'dropped':
                out.append(f'<section class=box><p class=warn>{e(x["problem"])}</p><p>Piensa una en voz alta: la situación, lo que '
                           'hiciste tú y una cifra. Después guárdala en <a href=/banco>Historias</a>.</p></section>')
            else:
                out.append('<p class=hint>Sin historia para este tema: piensa una en voz alta (la situación, lo que hiciste tú y una '
                           'cifra) y después guárdala en <a href=/banco>Historias</a>.</p>')
        back = (f'<a class=btn href="{e(self.url(row, round_name, "practicar", n - 1))}" data-prev>‹ Anterior</a>' if n > 1 else '<span></span>')
        grade = 'btn' if recording else 'btn p wide'  # with a recorder, its button is the screen's one filled button
        nxt = (f'<a class="{grade}" href="{e(self.url(row, round_name, "practicar", n + 1))}" data-next>Siguiente pregunta</a>'
               if n < len(items) else f'<a class="{grade}" href="{e(self.url(row, round_name, "repaso"))}" data-next>Terminar y ver el repaso</a>')
        if self.rehearsal:
            if n == 1:
                out.insert(0, self.rehearsal.focus_html(self.rehearsal.rows(), self.rehearsal.debriefs()))
            out.append(self.rehearsal.block(h, row, round_name, n))
        out.append(f'<div class="steps{" calm" if recording else ""}">{back}{nxt}</div></div>')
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
        if r['stories']:  # with no story chosen there is nothing prepared to reassure about
            out.append('<p class=say>Ya lo preparaste. Esto es solo un repaso.</p>')
        out.append('<section class=box><p class=eyebrow>Abre con esto (30 s)</p>'
                   + (f'<p class=say>{e(r["opening"])}</p>' if r['opening'] else
                      '<p class=say>Quién eres, qué problema resuelves y una cifra que lo pruebe, en tres frases.</p>'
                      '<p class=hint>Cuando tu CV maestro tiene un párrafo de resumen, aparece aquí.</p>') + '</section>')
        mine = "Tu historia" if len(r['stories']) == 1 else f"Tus {len(r['stories'])} historias"
        out.append(f'<section class=box><p class=eyebrow>{mine}</p>' if r['stories'] else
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
        provider, n, added = providers.PROVIDERS[snapshot['provider']], snapshot['counts'], snapshot['added']
        extra = ''.join(filter(None, (
            added['consejos'] and f' También va lo que pegaste ({ui_text.n(added["consejos"], "carácter", "caracteres")}), como texto tuyo.',
            added['empresa'] and f' También va la página de la empresa que leíste ({e(added["empresa"])}).')))
        budget = second_reader.shown_usage()
        if budget.get("unreadable"):
            cost = 'No pude leer tu archivo de presupuesto; hasta que se pueda leer no se hará ninguna llamada.'
        elif snapshot['estimate'] is None:
            cost = 'El modelo elegido no tiene precio conocido: elige otro en Claude y gastos antes de enviar.'
        else:
            cost = (f'Cuesta como máximo {ui_text.money(snapshot["estimate"])}. Hoy te quedan '
                    f'{ui_text.money(max(0, budget["limit_usd"] - budget["usd"] - budget["reserved_usd"]))}.')
        body = (f'<h1>Revisar antes de preparar</h1><p class=sub>{e(row.get("company"))} · {e(row.get("title"))} · '
                f'{e(prep.ROUND_ES[round_name])}</p>'
                f'<div class=box><p>Solo este texto saldrá a {e(provider["company"])} con tu clave del Llavero: la vacante y '
                f'tu banco completo ({ui_text.n(n["story"], "historia", "historias")}, {ui_text.n(n["question"], "pregunta", "preguntas")} y {ui_text.n(n["case"], "caso", "casos")}). No se envían '
                'las empresas donde contaste cada historia, rutas, notas, resúmenes de cinco toques, grabaciones ni tu CV.'
                f'{extra}</p>'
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

    def tips(self, h, form):
        row = self.find_row(form.get('k', ''))
        if row is None:
            return h._plain(404, 'No encuentro esa vacante.')
        round_name = prep.round_for(row, form.get('ronda', ''))
        try:
            prep_sources.save_tips(row, '' if form.get('borrar') else form.get('consejos', ''), self.today())
            h._flash('ok', 'Borré lo que pegaste.' if form.get('borrar') or not form.get('consejos', '').strip() else
                     'Guardé lo que pegaste; entra en la próxima petición, después de que la revises.')
        except (ValueError, OSError) as exc:
            h._flash('err', str(exc))
        h._redirect(self.url(row, round_name))

    def company_page(self, h, form):
        """Unlocked route: the page is read with no lock held, and only its storing takes the app lock."""
        lock = self.jobs.lock
        with lock:
            row = self.find_row(form.get('k', ''))
        if row is None:
            return h._plain(404, 'No encuentro esa vacante.')
        round_name = prep.round_for(row, form.get('ronda', ''))
        try:
            if form.get('olvidar'):
                with lock:
                    prep_sources.forget_page(row)
                h._flash('ok', 'Quité la página de la empresa.')
            else:
                entry = prep_sources.read_page(row, form.get('url', ''), self.today(), self.http(), lock=lock)
                h._flash('ok', f'Leí la página: {ui_text.n(len(entry["text"].split()), "palabra", "palabras")}. '
                         'Entra en la próxima petición, después de que la revises.')
        except (ValueError, OSError) as exc:
            h._flash('err', str(exc))
        h._redirect(self.url(row, round_name))

    def study_pdf(self, h, form):
        """Unlocked route: the plan is read under the app lock, and the printer runs with no lock held."""
        with self.jobs.lock:
            row = self.find_row(form.get('k', ''))
            if row is None:
                return h._plain(404, 'No encuentro esa vacante.')
            round_name = prep.round_for(row, form.get('ronda', ''))
            try:
                p = self.assemble(row, round_name)
            except (ValueError, OSError) as exc:
                h._flash('err', str(exc))
                return h._redirect(self.url(row, round_name))
        name = f'Preparacion {p["company"]} {p["round_label"]}.pdf'
        try:
            with tempfile.TemporaryDirectory() as folder:
                data = documents.render_pdf(prep.markdown(p), Path(folder) / 'estudio.pdf').read_bytes()
        except (ValueError, OSError) as exc:
            h._flash('err', f'No pude generar el PDF: {exc}')
            return h._redirect(self.url(row, round_name))
        h._send(200, data, 'application/pdf',
                [('Content-Disposition', "attachment; filename*=UTF-8''" + urllib.parse.quote(name, safe=''))])
