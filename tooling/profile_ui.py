"""Lo que busco: the profile screen and the welcome wizard. `Views` is built and routed in app.make_handler."""
import os
import urllib.parse
try:
    import cv_master
    import filevault
    import cv_profile
    import role_fit
    import salary_text
    import datos_ui
    import fit_ui
    import geography
    import profile_summary_ui as summary
    import triage
    import uploads
    import app_core as core
    from targets_edit import read_location, write_location
    from profile_edit import (BLANK_BASE, WEIGHTS, apply_profile_form, create_profile, cv_skills, example_words, from_plain,
                              private_profiles, profile_form, profile_label, save_profile, skill_groups, strip_placeholders,
                              title_rows, wizard_bases)
    from ui_base import _e, _hidden, field_mark, focus_bar_html, head_html, refused_html, tabs_html
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling import filevault
    from tooling import cv_master, cv_profile, datos_ui, fit_ui, geography, role_fit, salary_text, triage, uploads
    from tooling import profile_summary_ui as summary
    from tooling import app_core as core
    from tooling.targets_edit import read_location, write_location
    from tooling.profile_edit import (BLANK_BASE, WEIGHTS, apply_profile_form, create_profile, cv_skills, example_words,
                                      from_plain, private_profiles, profile_form, profile_label, save_profile, skill_groups,
                                      strip_placeholders, title_rows, wizard_bases)
    from tooling.ui_base import _e, _hidden, field_mark, focus_bar_html, head_html, refused_html, tabs_html


try:
    import rutas
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling import rutas

# Read once at import: the spool ceiling is the product's, not a test's patch of the handler's constant.
SPOOL_CV = uploads.MAX_UPLOAD


CV_TYPES = {".pdf", ".docx", ".md", ".txt"}
TITLES_HINT = "un puesto por línea y, tras dos puntos, qué tanto te importa de 1 a 25: «analista de datos: 25»"
# Each field a save can refuse, by its name on screen, for the note that opens the page after the refusal.
QUESTIONS = {"titles": "Puestos que buscas", "skills": "Tus fortalezas, en palabras clave", "band_min": "Rango que buscas: desde",
             "band_max": "Rango que buscas: hasta", "hard_floor": "Sueldo mínimo que aceptas", "seniority": "Nivel",
             "sector": "Sector", "apply": "Califica Postular desde", "consider": "Califica Considerar desde",
             **fit_ui.NUMBER_LABEL}
# What the minimum does, by the evaluation switch (`role_fit.enabled()`) and by whether Hunter reads the profile's
# currency (salary_text.comparable_amounts: with no range written, a posting counts only if it names that currency with a
# yearly or hourly salary). On, evaluator.apply leaves out only a role Claude read whose verified quote shows pay below
# the minimum; until there is a reading, rules only take pay points away (triage._score_comp), as they do when the
# switch is off. Many postings, in Mexico most, publish no salary and are never judged.
SALARY_HINT = {
    (True, True): "Hunter deja fuera las vacantes que Claude lee con una cita de un sueldo anual menor a este número en {c}; mientras no hay lectura, las reglas solo les quitan puntos. Las que no publican sueldo no se juzgan.",
    (False, True): "Hunter les quita puntos a las vacantes que publican un sueldo anual menor a este número en {c}. Las que no publican sueldo no se juzgan.",
    (True, False): "Hunter solo lee sueldos en {read}; con tu moneda no deja fuera ninguna vacante por sueldo a menos que escribas el rango que buscas, en «Afinar».",
    (False, False): "Hunter guarda este número. Solo entra en la calificación cuando también escribes el rango que buscas, en «Afinar».",
}


def salary_hint(currency):
    return SALARY_HINT[(role_fit.enabled(), currency in salary_text.READ_CURRENCIES)].format(c=currency, read=", ".join(salary_text.READ_CURRENCIES[:-1]) + " o " + salary_text.READ_CURRENCIES[-1])


AFINAR = ("titles", "skills", "band_min", "band_max")  # the fields of step 3 that live under «Afinar»
# What «Afinar la calificación» holds on Lo que busco: the keywords, the range, the words that rule a role out, the
# fine criteria and, below them, the weights and the ideal share of new work.
FINE_TUNE = ("skills", "band_min", "band_max", "disqualifiers", "tier1", "tier2", "relocation", "seniority", "sector",
             "brands", "apply", "consider", *summary.WEIGHT_FIELDS)


def _salary_note(prof, fit_on):
    """What Lo que busco's range and minimum do for this profile: triage._score_comp takes pay points away and, with
    the evaluation on, evaluator.apply leaves out only a role Claude read whose verified quote shows pay below the
    minimum. Both compare a lone minimum only in salary_text.minimum_currency."""
    currency = salary_text.minimum_currency(prof)
    below = ("queda fuera si la lectura de Claude cita un sueldo anual menor; mientras no hay lectura, las reglas solo le "
             "quitan puntos" if fit_on else "no suma puntos")
    lone = (f"Con el rango en 0 y 0, Hunter compara tu mínimo solo con vacantes que publican un sueldo anual o por hora "
            f"en {currency}. Con todo en 0, no juzga el sueldo." if currency else "Con el rango en 0 y 0, Hunter no juzga el sueldo.")
    return f"Sueldo anual, en {currency or 'tu moneda'}. Debajo de tu mínimo, la vacante {below}. {lone}"


def _choice(name, current):
    """The three everyday weights of a title as pills; the one `current` names is picked."""
    return "".join(f'<label><input type=radio name={name} value={key}{" checked" if key == current else ""}>'
                   f"<span>{_e(text)}</span></label>" for key, text, _ in WEIGHTS)


def _plain_titles(rows):
    """One row per title with its three choices, then a field for one more title."""
    out = [f"<h3 class=sec>Puestos que buscas</h3><p class=hint>Elige cuánto te importa cada uno.</p>"
           f"<input type=hidden name=n_puestos value={len(rows)}>"]
    for i, (phrase, pick) in enumerate(rows):
        out.append(f"<fieldset class=trow><legend>{_e(phrase)}</legend><input type=hidden name=puesto_{i} value=\"{_e(phrase)}\">"
                   f"<div class=choices>{_choice(f'peso_{i}', pick)}</div></fieldset>")
    out.append("<label for=nuevo_puesto>Otro puesto <span class=hint>opcional</span></label>"
               "<input id=nuevo_puesto name=nuevo_puesto autocomplete=off>"
               f"<div class=choices>{_choice('nuevo_peso', 'tambien')}</div>")
    return "".join(out)


def _group_legend(name):
    """A skill group's name as words: a file key's underscores become spaces and the first letter is raised, but no
    letter is lowered, so «Del CV» and «SQL y BI» keep the capitals they were written with."""
    words = name.replace("_", " ")
    return words[:1].upper() + words[1:] or "Habilidades"


def _plain_skills(groups):
    """Each skill is a pill the person keeps or drops; the group names are shown as words, never as file keys."""
    out = ["<h3 class=sec>Tus habilidades</h3><p class=hint>Quita las que no te describen. Están en inglés porque así "
           f"aparecen en las vacantes.</p><input type=hidden name=n_grupos value={len(groups)}>"]
    for g, (name, kws) in enumerate(groups):
        out.append(f"<fieldset><legend>{_e(_group_legend(name))}</legend>"
                   f"<input type=hidden name=grupo_{g} value=\"{_e(name)}\"><input type=hidden name=n_hab_{g} value={len(kws)}>"
                   "<div class=choices>" + "".join(
                       f'<label><input type=checkbox name=hab_{g}_{j} value="{_e(kw)}" checked><span>{_e(kw)}</span></label>'
                       for j, kw in enumerate(kws)) + "</div></fieldset>")
    out.append("<label for=nueva_habilidad>Otra habilidad <span class=hint>separa varias con comas</span></label>"
               "<input id=nueva_habilidad name=nueva_habilidad autocomplete=off>")
    return "".join(out)


def _step3_fields(f, area, num, currency, sent):
    """Bienvenida's step 3 in everyday words. The text form of the profile file stays under «Afinar»; if the person
    edits it there, their text wins over the rows and pills (`profile_edit.from_plain`)."""
    groups = skill_groups(f["skills"], f["skills_grouped"])
    # A refused send comes back with the bases it was drawn from, so text edited under «Afinar» still wins on the next send.
    edited = f["titles"] != f.get("titles_base", f["titles"]) or f["skills"] != f.get("skills_base", f["skills"])
    return (f"<input type=hidden name=plain value=1><input type=hidden name=titles_base value=\"{_e(f.get('titles_base', f['titles']))}\">"
            f"<input type=hidden name=skills_base value=\"{_e(f.get('skills_base', f['skills']))}\">"
            + _plain_titles(title_rows(f["titles"])) + _plain_skills(groups)
            + "<h3 class=sec>Sueldo</h3>"
            + num("hard_floor", f"Sueldo mínimo al año{f' ({currency})' if currency else ''}")
            + f"<p class=hint>{_e(salary_hint(currency))}</p>"
            + area("disqualifiers", "Palabras que descartan una vacante", "una por línea; si aparece en la vacante, no te la propongo")
            + f"<details{' open' if edited or (sent and sent['field'] in AFINAR) else ''}><summary>Afinar</summary><p class=hint>El mismo perfil como texto, para quien prefiere escribirlo. "
              "Si cambias algo aquí, vale este texto en lugar de las opciones de arriba.</p>"
            + area("titles", QUESTIONS["titles"], TITLES_HINT)
            + area("skills", QUESTIONS["skills"], "una línea por grupo: «grupo: palabra, palabra»" if f["skills_grouped"] else "una palabra clave por línea")
            + f"<div class=two>{num('band_min', QUESTIONS['band_min'])}{num('band_max', 'hasta')}</div></details>")


def _where_fields(home):
    """The country select and the cities box; nothing is preselected for someone with no saved place."""
    picked = (home or {}).get("country", "")
    countries = sorted(geography.COUNTRY_NAMES_ES.items(), key=lambda kv: geography.fold(kv[1]))
    options = ('<option value="">Elige tu país</option>' + "".join(
        f'<option value="{code}"{" selected" if code == picked else ""}>{_e(name)}</option>' for code, name in countries))
    return (f"<div class=two><div><label for=pais>País</label><select id=pais name=pais required>{options}</select></div>"
            f"<div><label for=ciudades>Ciudades <span class=hint>una por línea; vacío: solo remoto</span></label>"
            f"<textarea id=ciudades name=ciudades>{_e(chr(10).join((home or {}).get('cities') or []))}</textarea></div></div>"
            f"<p class=hint>Hunter busca en estas ciudades y en vacantes remotas de tu país. "
            f"Cada empresa puede acotarlas en Fuentes.</p>")


def _base_label(base, path, index):
    return "Plantilla en blanco" if base == BLANK_BASE else profile_label(triage.load_profile(path), index)


def _base_note(bases, sel, draft, query):
    """Step 3's sentence on the example a CV's draft starts from, with a link to each other one. The example brings
    the levels and sectors that score, which step 3 does not show; a link keeps the draft and the step 2 answers in
    `query`. A CV that shares no particular words with any example starts from the blank template (`draft["base"]` is
    then "")."""
    labels = {b: _base_label(b, path, i) for i, (b, path) in enumerate(bases.items())}
    picked = sel != (draft.get("base") or BLANK_BASE)  # the person followed a link to another one
    if sel == BLANK_BASE:
        said = ("Empezaste de la plantilla en blanco" if picked else
                "Empecé de la plantilla en blanco porque ningún ejemplo se parece a tu CV") + ": no trae niveles ni sectores de muestra."
    else:
        said = (f"Empezaste del ejemplo «{labels.get(sel, sel)}»" if picked else
                f"Empecé del ejemplo «{labels.get(sel, sel)}», el que más se parece a tu CV") + ": de él vienen los niveles y sectores que suman puntos."
    others = " · ".join(f'<a href="/bienvenida?{_e(urllib.parse.urlencode({**query, "paso": "3", "base": b}))}">{_e(label)}</a>'
                        for b, label in labels.items() if b != sel)
    return f"<p class=hint>{_e(said)}" + (f" Empezar de otro: {others}." if others else "") + "</p>"


def _master_offer(draft, values):
    """Step 3's offer to keep the text of the CV just read as the master, while there is none. Checked until the person
    unticks it; a refused send redraws their choice."""
    text = draft.get("maestro")
    if not text or cv_master.exists():
        return ""
    keep = not values.get("plain") or bool(values.get("guardar_maestro"))
    return ("<h3 class=sec>Tu CV maestro</h3>"
            f"<label><input type=checkbox name=guardar_maestro value=1{' checked' if keep else ''} style=\"width:auto\"> "
            "Guardar el texto de mi CV como mi CV maestro</label>"
            "<p class=hint>Los borradores, las cartas y el CV completo solo usan hechos de tu CV maestro. "
            "Queda en tu Mac y lo corriges cuando quieras en Biblioteca → Documentos → Maestro.</p>"
            f"<details><summary>Ver el texto</summary><pre>{_e(text)}</pre></details>")


class Views:
    def routes(self):
        return [
            rutas.Route("GET", "/perfil", self.perfil),
            rutas.Route("GET", "/bienvenida", self.bienvenida),
            rutas.Route("POST", "/perfil", self.guardar_perfil),
            rutas.Route("POST", "/bienvenida", self.crear_perfil),
            rutas.Route("POST", "/bienvenida/cv/subir", self.cv_subir, upload=SPOOL_CV),
            rutas.Route("POST", "/perfil/ubicacion", self.guardar_ubicacion),
        ]

    def __init__(self, app, fit_views):
        self.app, self.fit_views = app, fit_views

    def perfil(self, h):
        files = private_profiles()
        if not files:
            return h.page("/perfil", "Lo que busco", '<h1>Lo que busco</h1><p class=sub>Todavía no tienes un perfil propio.</p><a class="btn p" href=/bienvenida>Crear perfil</a>')
        names = [os.path.basename(p) for p in files]
        sel = h.q.get("p") if h.q.get("p") in names else names[0]
        path = files[names.index(sel)]
        prof = triage.load_profile(path)
        sent = h.sess.pop("perfil_sent", None)
        if sent and sent["p"] != sel:
            sent = None
        f = {**profile_form(prof), **(sent["form"] if sent else {})}
        tabs = tabs_html("Perfil", [(f"/perfil?p={urllib.parse.quote(n)}", profile_label(triage.load_profile(p), i))
                                    for i, (n, p) in enumerate(zip(names, files))],
                         f"/perfil?p={urllib.parse.quote(sel)}")

        def area(name, label, hint="", cls=""):
            attrs, note = field_mark(sent, name)
            return (f"<label>{_e(label)} <span class=hint>{_e(hint)}</span></label>"
                    f"<textarea name={name} class=\"{cls}\"{attrs}>{_e(f[name])}</textarea>{note}")

        def num(name, label):
            attrs, note = field_mark(sent, name)
            return (f"<div><label>{_e(label)}</label><input name={name} value=\"{_e(f[name])}\" inputmode=decimal{attrs}>"
                    f"{note}</div>")

        skills_hint = ("una línea por grupo: «grupo: palabra, palabra»" if f["skills_grouped"]
                       else "una palabra clave por línea")
        csrf = h.sess["csrf"]
        home = read_location(self.app.targets_path)
        fine = (f"<details{' open' if sent and sent['field'] in FINE_TUNE else ''}><summary>Afinar la calificación</summary>"
                "<p class=hint>Palabras clave, rango de sueldo y pesos finos de la calificación; lo de arriba basta para empezar.</p>"
                + summary.small_form(
                    csrf, sel, f, "/perfil", [n for n in summary.MAIN if n not in ("titles", "hard_floor")],
                    f"{area('skills', QUESTIONS['skills'], skills_hint)}"
                    f"<div class=grid3>{num('band_min', QUESTIONS['band_min'])}{num('band_max', 'hasta')}</div>"
                    + area("disqualifiers", "Palabras que descartan una vacante", "una por línea; si aparece en la vacante, no te la propongo")
                    + f"{area('tier1', 'Lugares con más peso', 'una por línea')}"
                    f"{area('tier2', 'Otras ubicaciones')}{area('relocation', 'Me puedo mudar a')}<div class=two><div>{area('seniority', QUESTIONS['seniority'], 'frase: puntos (máx. 10)')}</div>"
                    f"<div>{area('sector', QUESTIONS['sector'], 'frase: puntos (máx. 15)')}</div></div>"
                    f"{area('brands', 'Empresas que suman puntos', 'una por línea')}"
                    f"<div class=grid3>{num('apply', QUESTIONS['apply'])}{num('consider', QUESTIONS['consider'])}</div>",
                    summary.MAIN)
                + self.fit_views.weights_form(h, prof, sel, f, num) + "</details>")
        body = (f"{refused_html(sent, QUESTIONS)}"
                + head_html("Lo que busco", "Lo que buscas, en tus palabras. Cada vacante se califica con todos tus perfiles y gana el que mejor encaje.",
                            action="<a href=/bienvenida>＋ Agregar perfil</a>")
                + f"<div class=row>{tabs}</div>"
                + self.fit_views.restore_box(h, prof, sel)
                + summary.card(csrf, sel, f, prof, home, sent, area, num, title_rows(f["titles"]),
                               _where_fields(home), _salary_note(prof, role_fit.enabled()))
                + self.fit_views.box(sel) + fine)
        h.page("/perfil", "Lo que busco", body)

    def bienvenida(self, h, values=None, sent=None):
        """Three short steps: your CV or an example, where you search, and the proposal to review.

        `values` and `sent` ({"error", "field"}) redraw step 3 as a refused «Crear perfil y buscar» sent it."""
        bases = wizard_bases()
        values = values or {}
        if h.q.get("limpiar"):
            h.sess.pop("cv_draft", None)
        draft = h.sess.get("cv_draft") or {}
        base = values.get("base") or h.q.get("base") or (draft.get("base") or BLANK_BASE if draft else "")
        sel = base if base in bases else next(iter(bases), "")
        first = not private_profiles()
        title = "Bienvenida" if first else "Agregar un perfil"
        step = values.get("paso") or h.q.get("paso") or "1"
        step = step if step in ("1", "2", "3") else "1"
        csrf = h.sess["csrf"]
        home = read_location(self.app.targets_path) or {}
        if draft.get("pais"):
            home = {"country": draft["pais"], "cities": [c for c in draft.get("ciudades", "").split("\n") if c]}
        pais = values.get("pais", h.q.get("pais"))
        if pais is not None:
            home = {"country": pais, "cities": [c for c in (values.get("ciudades", h.q.get("ciudades")) or "").split("\n") if c.strip()]}
        step_label = ('Tu CV o un ejemplo', 'Dónde buscas', 'Revisa la propuesta')[int(step) - 1]
        bar = focus_bar_html("/perfil" if not first else "/", "Lo que busco" if not first else "Cerrar",
                             f"Paso {step} de 3 · {step_label}")
        if step == "1":
            examples = "".join(f'<a class=btn href="/bienvenida?paso=2&base={_e(b)}&limpiar=1">{_e(_base_label(b, path, i))}</a>'
                               for i, (b, path) in enumerate(bases.items()))
            body = (f"<h1>{title}</h1><p class=sub>{'Antes de empezar: dime qué buscas. ' if first else ''}"
                    f"Todo queda en tu Mac, en tu carpeta privada.</p>{filevault.notice()}"
                    f"<div class=box><h3>Con tu CV</h3>"
                    + uploads.zone(csrf, "/bienvenida/cv/subir", "Elegir mi CV…",
                                   "o arrástralo aquí. PDF, DOCX, Markdown o TXT.", ".pdf,.docx,.md,.txt")
                    + "<p class=hint>Hunter lo lee solo en tu Mac, sin ninguna IA, y no guarda el archivo: "
                      "propone puestos y habilidades y tú los corriges antes de crear el perfil."
                    + (" En el paso 3 eliges si su texto queda como tu CV maestro." if not cv_master.exists() else "")
                    + "</p>"
                    + ("<p class=ok>Ya leí tu CV. <a class=\"btn t\" href=\"/bienvenida?paso=2&base=" + _e(sel) + "\">Seguir con esa propuesta</a></p>" if draft else "")
                    + f"</div><div class=box><h3>O empieza de un ejemplo</h3><div class=btnrow>{examples}</div>"
                      f"<p class=hint>Trae puestos, niveles y sectores de muestra para corregir en el paso 3.</p></div>"
                      "<details><summary>Sobre una llave de IA (opcional)</summary><p class=hint>Hunter califica con reglas "
                      "sin ninguna llave. Si quieres que Claude o DeepSeek lean las vacantes, cada persona usa su propia "
                      "llave, que se guarda en su Llavero y nunca se pide aquí. Gasta como máximo US$1 al día mientras no "
                      "lo cambies. Cuando quieras: <a href=/ajustes/claude>Ajustes → Claude y gastos</a>.</p></details>")
            if first and h.sess.get("via") != "phone":
                h.sess["desde"] = "bienvenida"
                body += ("<details><summary>¿Ya usabas Hunter? Trae tus datos</summary>"
                         "<p class=hint>Si exportaste tus datos antes, o tienes la carpeta de datos de otra Hunter, no empieces de cero: "
                         "Hunter te muestra qué trae antes de cambiar nada.</p>"
                         f"{datos_ui.section_import(csrf)}</details>")
            return h.focus(title, bar, body, script=uploads.SCRIPT + uploads.CARPETA_SCRIPT)
        if step == "2":
            body = (f"<h1>Dónde buscas</h1><form method=get action=/bienvenida class=box>"
                    f"<input type=hidden name=paso value=3><input type=hidden name=base value=\"{_e(sel)}\">"
                    f"{_where_fields(home)}"
                    + ("" if os.path.isfile(self.app.targets_path) else
                       "<label><input type=checkbox name=ejemplo_empresas value=1 checked style=\"width:auto\"> "
                       "Empezar con la lista de empresas de ejemplo (la cambias en Fuentes)</label>")
                    + f"<div class=row><button class=p>Seguir</button>"
                    f"<a class=btn href=\"/bienvenida?base={_e(sel)}\">Atrás</a></div></form>")
            return h.focus(title, bar, body)
        prof = strip_placeholders(triage.load_profile(bases[sel])) if sel else {}
        f = profile_form(prof)
        if draft.get("titles"):
            f["titles"] = draft["titles"]
        if draft.get("skills"):
            f["skills"] = cv_skills(draft["skills"], f["skills_grouped"])
        f.update({k: v for k, v in values.items() if k in f and isinstance(v, str)})
        name = values.get("name") if "name" in values else draft.get("name") or ""
        if values.get("plain"):  # a refused send: draw again what its rows and pills stood for
            f.update({k: v for k, v in values.items() if k in ("titles_base", "skills_base")})
            rebuilt = from_plain(values, f["skills_grouped"])  # only what the person did not edit under «Afinar»
            f.update(rebuilt)
            f.update({f"{k}_base": v for k, v in rebuilt.items()})

        def area(nm, label, hint=""):
            attrs, note = field_mark(sent, nm)
            return (f"<label>{_e(label)} <span class=hint>{_e(hint)}</span></label>"
                    f"<textarea name={nm}{attrs}>{_e(f[nm])}</textarea>{note}")

        def num(nm, label):
            attrs, note = field_mark(sent, nm)
            return f"<div><label>{_e(label)}</label><input name={nm} value=\"{_e(f[nm])}\" inputmode=decimal{attrs}>{note}</div>"

        examples_too = values.get("ejemplo_empresas") or h.q.get("ejemplo_empresas")
        query = {"pais": home.get("country", ""), "ciudades": "\n".join(home.get("cities") or []),
                 **({"ejemplo_empresas": "1"} if examples_too else {})}
        body = (f"{refused_html(sent, QUESTIONS)}<h1>Revisa la propuesta</h1>"
                + (f"<p class=sub>Armé un borrador con tu CV: corrígelo.</p>{_base_note(bases, sel, draft, query)}" if draft else "")
                + f"<form method=post action=/bienvenida class=box>{_hidden(csrf, base=sel, pais=home.get('country', ''), ciudades=chr(10).join(home.get('cities') or []))}"
                  f"<label>Nombre del perfil <span class=hint>por ejemplo «operaciones» o «datos»</span></label>"
                  f"<input name=name required value=\"{_e(name)}\">"
                  f"{_step3_fields(f, area, num, geography.CURRENCY.get(home.get('country', ''), ''), sent)}"
                + _master_offer(draft, values)
                + ('<input type=hidden name=ejemplo_empresas value=1>' if examples_too else "")
                + f"<div class=row><button class=p>Crear perfil y buscar</button>"
                  f"<a class=btn href=\"/bienvenida?paso=2&base={_e(sel)}\">Atrás</a>"
                  f"<span class=hint>Corre la primera búsqueda y te lleva a Oportunidades.</span></div></form>")
        h.focus(title, bar, body)

    def cv_subir(self, h):
        """The CV picked or dropped in the browser: read from a scratch file that is gone before the reply."""
        def work(h):
            data = uploads.read_body(h)
            with uploads.scratch(data, h.q.get("nombre", ""), CV_TYPES) as cv:
                draft = cv_profile.draft(cv, examples=example_words(wizard_bases()))
                if not cv_master.exists():
                    draft["maestro"] = cv_master.from_file(cv)
            h.sess["cv_draft"] = draft
            return "/bienvenida?paso=2&base=" + urllib.parse.quote(draft["base"] or BLANK_BASE)
        uploads.answer(h, work)

    def crear_perfil(self, h, form):
        first = not private_profiles()  # adding a second profile is not a first search
        try:
            with self.app.lock:
                create_profile(form, self.app.targets_path)
        except ValueError as e:
            field = getattr(e, "field", None)
            error = str(e) if field else str(e)[:1].upper() + str(e)[1:] + "."
            return self.bienvenida(h, {**form, "paso": "3"}, {"error": error, "field": field})
        master = (h.sess.pop("cv_draft", None) or {}).get("maestro")
        kind, note = "ok", ""
        if master and form.get("guardar_maestro") and not cv_master.exists():
            try:
                cv_master.save(master, core._today())
                note = " Guardé tu CV maestro; lo corriges en Biblioteca → Documentos → Maestro."
            except (ValueError, OSError) as e:
                kind, note = "err", f" No pude guardar tu CV maestro ({e}); créalo en Biblioteca → Documentos → Maestro."
        started = self.app.search.start(first=first)
        h._flash(kind, ("Perfil creado. Estoy haciendo tu primera búsqueda; tus empresas y Gmail están en Fuentes."
                        if started else "Perfil creado. Ya hay una búsqueda en curso; tus empresas y Gmail están en Fuentes.")
                 + note)
        h._redirect("/")

    def guardar_ubicacion(self, h, form):
        try:
            with self.app.lock:
                write_location(self.app.targets_path, geography.parse_location(form.get("pais"), form.get("ciudades")))
            h._flash("ok", "Guardado. La próxima búsqueda usa tu país y tus ciudades.")
        except ValueError as e:
            h._flash("err", str(e)[:1].upper() + str(e)[1:] + ".")
        h._redirect("/perfil?p=" + urllib.parse.quote(form.get("p") or "") if form.get("p") else "/perfil")

    def guardar_perfil(self, h, form):
        files = private_profiles()
        names = [os.path.basename(p) for p in files]
        sel = form.get("p")
        if sel not in names:
            h._flash("err", "No encontré ese perfil.")
            return h._redirect("/perfil")
        path = files[names.index(sel)]
        typed = {k: v for k, v in form.items() if k not in ("csrf", "p") and not k.startswith("fit_")}
        try:
            with self.app.lock:
                save_profile(path, apply_profile_form(triage.load_profile(path), typed))
            h._flash("ok", "Perfil guardado. Hoy ya califica con él.")
        except (ValueError, OSError) as e:
            h.sess["perfil_sent"] = {"p": sel, "form": typed, "error": str(e), "field": getattr(e, "field", None)}
        h._redirect("/perfil?p=" + urllib.parse.quote(sel))
