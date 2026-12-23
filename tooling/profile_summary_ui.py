"""Lo que busco, as a readable card: one row per thing the person told Hunter (titles, what they want to do, their
strengths, what they avoid and want to learn, where, the minimum pay), each with its own small «Editar» form.

The profile file does not change: every small form posts to the routes the page always had (`/perfil`,
`/perfil/encaje/listas`, `/perfil/ubicacion`), carrying the fields it does not show as hidden ones so a partial edit
saves the whole profile as it was. `profile_ui.Views.perfil` draws it.
"""
try:
    import fit_ui
    import geography
    import salary_text
    from profile_edit import WEIGHTS
    from ui_base import _e, _hidden
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling import fit_ui, geography, salary_text
    from tooling.profile_edit import WEIGHTS
    from tooling.ui_base import _e, _hidden

MAIN = ("titles", "skills", "band_min", "band_max", "hard_floor", "disqualifiers", "seniority", "sector", "tier1", "tier2",
        "relocation", "brands", "apply", "consider")
LISTS = fit_ui.FIELDS
WEIGHT_FIELDS = ("fit_w_role", "fit_w_strengths", "fit_w_learning", "fit_ideal")
ROW_FIELDS = {"titles": ("titles",), "fit_do": ("fit_do",), "fit_strengths": ("fit_strengths",), "fit_avoid": ("fit_avoid",),
              "fit_learn": ("fit_learn",), "hard_floor": ("hard_floor",)}


def carry(f, names):
    """The fields a small form does not show, as hidden ones with the values the page was drawn from."""
    return "".join(f'<input type=hidden name={n} value="{_e(f[n])}">' for n in names)


def small_form(csrf, sel, f, action, shown, visible, all_names):
    """One «Editar» form: `visible` is the HTML of the fields of `shown`; the rest of `all_names` travels hidden."""
    return (f"<form method=post action={action}>{_hidden(csrf, p=sel)}"
            + carry(f, [n for n in all_names if n not in shown]) + visible
            + "<div class=row><button class=t>Guardar</button><span class=hint>Se conserva una copia de la versión anterior.</span></div></form>")


def _items(text):
    """A list as its lines; a leading «*» is the person's mark for a main one and becomes the chip."""
    out = []
    for line in str(text).splitlines():
        line = line.strip()
        if line:
            out.append(f"<li>{_e(line.lstrip('*').strip())}" + (" <span class=chip>principal</span>" if line.startswith("*") else "") + "</li>")
    return "<ul class=plain>" + "".join(out) + "</ul>" if out else "<span class=hint>Sin escribir todavía</span>"


def _titles(rows):
    text = dict((key, words) for key, words, _ in WEIGHTS)
    items = "".join(f"<li>{_e(phrase)} <span class=hint>{_e(text[pick].lower())}</span></li>" for phrase, pick in rows)
    return f"<ul class=plain>{items}</ul>" if items else "<span class=hint>Sin escribir todavía</span>"


def _where(home):
    home = home or {}
    country = geography.COUNTRY_NAMES_ES.get(home.get("country", ""), "")
    if not country:
        return "<span class=hint>Sin elegir todavía</span>"
    cities = ", ".join(home.get("cities") or []) or "solo vacantes remotas"
    return f"{_e(country)} · <span class=hint>{_e(cities)}</span>"


def _pay(f, prof):
    try:
        floor = float(f["hard_floor"].replace(",", "") or 0)
    except ValueError:
        floor = 0
    if not floor:
        return "<span class=hint>Sin mínimo</span>"
    return f"{_e(f['hard_floor'])} {_e(salary_text.minimum_currency(prof) or '')} <span class=hint>al año</span>"


def _row(label, value, body, opened=False, anchor=""):
    return (f"<div class=prof-row{' id=' + anchor if anchor else ''}><div class=prof-h><h3>{_e(label)}</h3><div class=prof-v>{value}</div></div>"
            f"<details class=prof-e{' open' if opened else ''}><summary>Editar</summary>{body}</details></div>")


def card(csrf, sel, f, prof, home, sent, area, num, titles_rows, where_form, salary_note):
    """The summary card. `area`/`num` are the page's own field helpers (they mark a refused field); `where_form` is
    the place form's inner HTML and `salary_note` the explanation of what the minimum does."""
    bad = (sent or {}).get("field")
    allfit = LISTS + WEIGHT_FIELDS

    def edit_list(name, label):
        shown = (name,)
        return _row(fit_ui.LIST_LABEL[name[4:]], _items(f[name]),
                    small_form(csrf, sel, f, "/perfil/encaje/listas", shown, area(name, label, fit_ui.LISTS_HINT), allfit),
                    bad == name, anchor="encaje" if name == "fit_do" else "")

    rows = [
        _row("Puestos", _titles(titles_rows),
             small_form(csrf, sel, f, "/perfil", ("titles",), area("titles", "Puestos que buscas", "un puesto por línea y, tras dos puntos, qué tanto te importa de 1 a 25: «analista de datos: 25»"), MAIN),
             bad == "titles"),
        edit_list("fit_do", "Lo que quieres hacer"),
        edit_list("fit_strengths", "Tus fortalezas"),
        edit_list("fit_avoid", "Lo que quieres evitar"),
        edit_list("fit_learn", "Lo que quieres aprender"),
        _row("Dónde", _where(home), f"<form method=post action=/perfil/ubicacion>{_hidden(csrf, p=sel)}{where_form}"
             "<div class=row><button class=t>Guardar dónde busco</button></div></form>"),
        _row("Sueldo mínimo", _pay(f, prof),
             small_form(csrf, sel, f, "/perfil", ("hard_floor",), num("hard_floor", "Sueldo mínimo que aceptas")
                        + f"<p class=hint>{_e(salary_note)}</p>", MAIN), bad == "hard_floor"),
    ]
    return f"<section class=\"box resumen\" aria-label=\"Lo que buscas\">{''.join(rows)}</section>"
