"""Lo que busco: the profile screen and the welcome wizard. `Views` is built and routed in app.make_handler."""
import os
import urllib.parse
try:
    import geography
    import triage
    from targets_edit import read_location, write_location
    from profile_edit import apply_profile_form, create_profile, private_profiles, profile_form, profile_label, save_profile, strip_placeholders, wizard_bases
    from ui_base import _e, _hidden
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling import geography, triage
    from tooling.targets_edit import read_location, write_location
    from tooling.profile_edit import apply_profile_form, create_profile, private_profiles, profile_form, profile_label, save_profile, strip_placeholders, wizard_bases
    from tooling.ui_base import _e, _hidden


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


class Views:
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
        f = profile_form(prof)
        tabs = "".join(f'<a class=btn{' aria-current=page' if n == sel else ''} href="/perfil?p={_e(urllib.parse.quote(n))}">'
                       f'{_e(profile_label(triage.load_profile(p), i))}</a>' for i, (n, p) in enumerate(zip(names, files))) + '<a class=btn href=/bienvenida>Agregar perfil</a>'

        def area(name, label, hint="", cls=""):
            return (f"<label>{_e(label)} <span class=hint>{_e(hint)}</span></label>"
                    f"<textarea name={name} class=\"{cls}\">{_e(f[name])}</textarea>")

        def num(name, label):
            return f"<div><label>{_e(label)}</label><input name={name} value=\"{_e(f[name])}\" inputmode=decimal></div>"

        skills_hint = ("una línea por grupo: «grupo: palabra, palabra»" if f["skills_grouped"]
                       else "una palabra clave por línea")
        body = (f"<h1>Lo que busco</h1><p class=sub>Lo que buscas, sin tocar archivos. Cada vacante se califica "
                f"con todos tus perfiles y gana el que mejor encaja.</p><div class=tabs>{tabs}</div>"
                f"<p><a class=btn href=/perfil/encuesta>Armar mis listas con preguntas</a></p>"
                f"<form method=post action=/perfil/ubicacion class=box>{_hidden(h.sess['csrf'], p=sel)}"
                f"<h3>Dónde buscas</h3>{_where_fields(read_location(self.app.targets_path))}"
                f"<div class=row><button>Guardar dónde busco</button></div></form>"
                f"<form method=post action=/perfil class=box>{_hidden(h.sess['csrf'], p=sel)}"
                f"<div class=two><div>{area('titles', 'Títulos', 'frase: puntos (máximo 25)')}</div>"
                f"<div>{area('skills', 'Habilidades', skills_hint)}</div></div>"
                f"<div class=grid3><div>{area('tier1', 'Geografía principal', 'una por línea')}</div>"
                f"</div>"
                f"<div class=grid3>{num('band_min', 'Banda mínima')}{num('band_max', 'Banda máxima')}"
                f"{num('hard_floor', 'Piso (debajo, 0 puntos)')}</div>"
                f"<p class=hint>Banda 0 / 0 = el sueldo cuenta como «no publicado».</p>"
                f"<details><summary>Afinar la calificación</summary>{area('tier2', 'Otras ubicaciones')}{area('relocation', 'Me puedo mudar a')}<div class=two><div>{area('seniority', 'Nivel', 'frase: puntos (máx. 10)')}</div>"
                f"<div>{area('sector', 'Sector', 'frase: puntos (máx. 15)')}</div></div>"
                f"<div class=two><div>{area('disqualifiers', 'Descalificadores', 'si aparece, puntaje 0')}</div>"
                f"<div>{area('brands', 'Marcas con bono', 'una por línea')}</div></div>"
                f"<div class=grid3>{num('apply', 'APLICAR desde')}{num('consider', 'CONSIDERAR desde')}</div>"
                f"</details><div class=row><button class=p>Guardar</button>"
                f"<span class=hint>Se conserva una copia de la versión anterior.</span></div></form>")
        body += self.fit_views.section(h, prof, sel, f, area, num)
        h.page("/perfil", "Lo que busco", body)

    def bienvenida(self, h):
        bases = wizard_bases()
        sel = h.q.get("base") if h.q.get("base") in bases else next(iter(bases), "")
        prof = strip_placeholders(triage.load_profile(bases[sel])) if sel else {}
        f = profile_form(prof)
        opts = "".join(f'<a class=btn{' aria-current=page' if b == sel else ''} href="/bienvenida?base={_e(b)}">'
                       f'{_e(profile_label(triage.load_profile(path), i))}</a>' for i, (b, path) in enumerate(bases.items()))
        first = not private_profiles()
        skills_hint = ("una línea por grupo: «grupo: palabra, palabra»" if f["skills_grouped"]
                       else "una palabra clave por línea")
        has_targets = os.path.isfile(self.app.targets_path)
        home = read_location(self.app.targets_path)

        def area(name, label, hint=""):
            return (f"<label>{_e(label)} <span class=hint>{_e(hint)}</span></label>"
                    f"<textarea name={name}>{_e(f[name])}</textarea>")

        def num(name, label):
            return f"<div><label>{_e(label)}</label><input name={name} value=\"{_e(f[name])}\" inputmode=decimal></div>"

        body = (f"<h1>{'Bienvenida' if first else 'Agregar un perfil'}</h1>"
                f"<p class=sub>{'Antes de empezar: dime qué buscas. ' if first else ''}Un perfil es un tipo de "
                f"puesto; puedes tener varios y cada vacante se califica con el que mejor encaje. "
                f"Todo queda en tu Mac, en tu carpeta privada.</p>"
                f"<div class=box><h3>1. Empieza de un ejemplo</h3><div class=tabs>{opts}</div>"
                f"<p class=hint>Trae carriles, nivel y sectores razonables; abajo pones lo tuyo.</p></div>"
                f"<form method=post action=/bienvenida class=box>{_hidden(h.sess['csrf'], base=sel)}"
                f"<h3>2. Dónde buscas</h3>"
                f"{_where_fields(home)}"
                f"<h3>3. Lo que buscas</h3>"
                f"<label>Nombre del perfil <span class=hint>por ejemplo «operaciones» o «datos»</span></label>"
                f"<input name=name required value=\"{_e(prof.get('name') or '')}\">"
                f"<div class=two><div>{area('titles', 'Títulos que buscas', 'frase: puntos (máx. 25)')}</div>"
                f"<div>{area('skills', 'Tus habilidades', skills_hint)}</div></div>"
                f"<div class=grid3><div>{area('tier1', 'Dónde (principal)', 'una por línea; si lo dejas vacío uso tus ciudades')}</div>"
                f"<div>{area('tier2', 'Dónde (también)')}</div><div>{area('relocation', 'Me reubico a')}</div></div>"
                f"<div class=grid3>{num('band_min', 'Sueldo: banda mínima')}{num('band_max', 'Banda máxima')}"
                f"{num('hard_floor', 'Piso')}</div><p class=hint>Anual, en tu moneda. 0 / 0 = no juzgar el sueldo.</p>"
                f"{area('disqualifiers', 'Descalificadores', 'si aparece en la vacante, puntaje 0')}"
                + ("" if has_targets else
                   "<label><input type=checkbox name=ejemplo_empresas value=1 checked style=\"width:auto\"> "
                   "Empezar con la lista de empresas de ejemplo (la cambias en Fuentes)</label>")
                + "<p class=hint><b>Opcional: una llave de IA.</b> Hunter califica con reglas sin ninguna llave. "
                  "Si quieres que Claude o DeepSeek lean las vacantes, cada persona usa su propia llave, que se guarda "
                  "en su Llavero y nunca se pide aquí. Gasta como máximo US$1 al día mientras no lo cambies. "
                  "Cuando quieras: <a href=/ajustes/claude>Ajustes → Claude y gastos</a>.</p>"
                + "<div class=row><button class=p>Crear perfil</button><span class=hint>Después: conecta "
                  "Gmail en Fuentes para que tus alertas de LinkedIn entren solas.</span></div></form>")
        h.page("/perfil", "Bienvenida", body)

    def crear_perfil(self, h, form):
        try:
            with self.app.lock:
                path = create_profile(form, self.app.targets_path)
        except ValueError as e:
            h._flash("err", str(e))
            return h._redirect("/bienvenida?base=" + urllib.parse.quote(form.get("base") or ""))
        h._flash("ok", f"Perfil creado. Pulsa «Buscar ahora» "
                          f"para la primera búsqueda; tus empresas y Gmail están en Fuentes.")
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
        try:
            with self.app.lock:
                saved = apply_profile_form(triage.load_profile(path), {k: v for k, v in form.items() if not k.startswith("fit_")})
                save_profile(path, saved)
            h._flash("ok", "Perfil guardado. Hoy ya califica con él.")
        except ValueError as e:
            h._flash("err", str(e))
        h._redirect("/perfil?p=" + urllib.parse.quote(sel))
