"""Edits to the private targets file (Fuentes): read, add, update and remove, with a backup before each write."""
import os
import shutil
import datetime
try:
    import discover
    import geography
    import yaml_cache
    import sources
    from ui_base import _e
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling import discover, geography, yaml_cache, sources
    from tooling.ui_base import _e


def _backup(path):
    """Copy a file about to be rewritten to <dir>/.backups/<name>.<stamp>.bak."""
    if not os.path.isfile(path):
        return ""
    d = os.path.join(os.path.dirname(os.path.abspath(path)), ".backups")
    os.makedirs(d, exist_ok=True)
    dst = os.path.join(d, f"{os.path.basename(path)}.{datetime.datetime.now():%Y%m%d-%H%M%S-%f}.bak")
    shutil.copy2(path, dst)
    return dst


def _dump_yaml(data):
    import yaml
    return yaml.safe_dump(data, sort_keys=False, allow_unicode=True, default_flow_style=False, width=100)


# ---------- targets ----------
def read_targets(path):
    if not os.path.isfile(path):
        return []
    data = yaml_cache.safe_load_file(path)
    return list((data.get("targets") if isinstance(data, dict) else data) or [])


def _write_targets(path, mutate):
    """Load, mutate the targets list, validate with discover.load_targets, back up, replace."""
    import yaml
    data = None
    if os.path.isfile(path):
        with open(path, encoding="utf-8") as f:
            data = yaml.safe_load(f)
    if isinstance(data, dict):
        data["targets"] = mutate(list(data.get("targets") or []))
    else:
        data = mutate(list(data or []))
    text = _dump_yaml(data)
    tmp = path + ".check"
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(text)
    try:
        discover.load_targets(tmp)
    except SystemExit as e:
        raise ValueError(str(e).replace(tmp, "la empresa nueva")) from e
    finally:
        os.remove(tmp)
    _backup(path)
    discover._write_atomic(path, text)


def _csv(s):
    return [x.strip() for x in (s or "").split(",") if x.strip()]


def target_defaults(path):
    data = yaml_cache.safe_load_file(path) if os.path.isfile(path) else None
    return (data.get("defaults") or {}) if isinstance(data, dict) else {}


def add_target(path, entry):
    """Append one source; the same company or the same board is never added twice."""
    company = str(entry.get("company") or "").strip()
    if not company:
        raise ValueError("Falta el nombre de la empresa.")
    same = {k: entry.get(k) for k in ("ats", "token", "url")}

    def mutate(items):
        for t in items:
            if not isinstance(t, dict):
                continue
            if str(t.get("company", "")).strip().lower() == company.lower():
                raise ValueError(f"{company} ya está en tu lista.")
            if same["token"] and all(t.get(k) == v for k, v in same.items()):
                raise ValueError(f"Esa página ya está en tu lista como {t.get('company')}.")
        return items + [entry]
    _write_targets(path, mutate)


def read_location(path):
    """The person's own `location:` (country code and cities) from the targets file, or None."""
    data = yaml_cache.safe_load_file(path) if os.path.isfile(path) else None
    home = data.get("location") if isinstance(data, dict) else None
    return home if isinstance(home, dict) and geography.home_country(home) else None


def write_location(path, home):
    """Set `location:` in the targets file, keeping its other keys; a bare list becomes the mapping form."""
    import yaml
    data = None
    if os.path.isfile(path):
        with open(path, encoding="utf-8") as f:
            data = yaml.safe_load(f)
    data = {**data, "location": home} if isinstance(data, dict) else {"location": home, "targets": list(data or [])}
    _backup(path)
    discover._write_atomic(path, _dump_yaml(data))


def source_filters(form, own_site, choices):
    """Per-company filters from the form; an empty field removes its key."""
    cities = [value for i, (value, _) in enumerate(choices) if form.get(f"ciudad{i}")]
    out = {"cities": cities, "title_include": _csv(form.get("puestos")),
           "title_exclude": _csv(form.get("sin_puestos")), "aliases": _csv(form.get("aliases"))}
    if own_site:
        out["geos"] = []  # cities replaces the older own-site geos, so the screen tells the truth
    return out


def apply_filters(entry, filters):
    entry = dict(entry)
    for key, value in filters.items():
        if value:
            entry[key] = value
        else:
            entry.pop(key, None)
    return entry


def update_target(path, company, filters):
    def mutate(items):
        for i, t in enumerate(items):
            if isinstance(t, dict) and str(t.get("company", "")) == company:
                items[i] = apply_filters(t, filters)
                return items
        raise ValueError(f"{company} no está en tu lista.")
    _write_targets(path, mutate)


def _checked_cities(entry, home, choices):
    """The choices an entry's current geography covers (cities, else own-site geos)."""
    own = str(entry.get("ats") or "").lower() == "own-site"
    try:
        current = set(discover.geo_rules(entry.get("cities") or (entry.get("geos") if own else None), home)) \
            if entry.get("cities") or (own and entry.get("geos")) else set()
    except discover.FetchError:
        return set()
    return {value for value, _ in choices if set(discover.geo_rules([value], home)) <= current}


def filters_html(entry, defaults, home=None):
    own = str(entry.get("ats") or "").lower() in ("own-site", "getonboard")
    choices = sources.city_choices(home, entry)
    checked = _checked_cities(entry, home, choices)
    boxes = "".join(f'<label><input type=checkbox name=ciudad{i} value=1{" checked" if value in checked else ""}>'
                    f'<span>{_e(label)}</span></label>' for i, (value, label) in enumerate(choices))
    mine = ", ".join(label for _, label in sources.city_choices(home))
    none = ((f"Si no eliges ninguna: {mine}." if mine else "Elige tu país y tus ciudades en Lo que busco para buscar aquí.")
            if own else "Si no eliges ninguna, entran vacantes de cualquier lugar.")
    general = discover._as_list(defaults.get("title_include"))
    words_hint = (f"Vacío: se usan tus palabras generales ({', '.join(general)})." if general
                  else "Vacío: entran todos los puestos.")
    return (f"<fieldset><legend>Ciudades</legend><div class=choices>{boxes}</div>"
            f"<p class=hint>{_e(none)}</p></fieldset>"
            f"<label for=puestos>Puestos que te interesan <span class=hint>palabras del título, separadas por comas</span></label>"
            f"<input id=puestos name=puestos value=\"{_e(', '.join(discover._as_list(entry.get('title_include'))))}\" "
            f"placeholder=\"operaciones, program manager\"><p class=hint>{_e(words_hint)}</p>"
            f"<label for=sin_puestos>Puestos que no <span class=hint>separados por comas</span></label>"
            f"<input id=sin_puestos name=sin_puestos value=\"{_e(', '.join(discover._as_list(entry.get('title_exclude'))))}\" "
            f"placeholder=\"becario, ingeniero\">"
            f"<label for=aliases>También se llama <span class=hint>en LinkedIn; separa con comas</span></label>"
            f"<input id=aliases name=aliases value=\"{_e(', '.join(discover._as_list(entry.get('aliases'))))}\">")


def remove_target(path, company):
    def mutate(items):
        kept = [t for t in items if not (isinstance(t, dict) and str(t.get("company", "")) == company)]
        if len(kept) == len(items):
            raise ValueError(f"{company} no está en tu lista")
        return kept
    _write_targets(path, mutate)


# ---------- profiles ----------
