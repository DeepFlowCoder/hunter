"""Private profile files: the editable form, the wizard that creates one, and their YAML writes."""
import os
import re
import copy
import shutil
from typing import Any
try:
    import discover
    import geography
    import triage
    import fit_ui
    import state_file
    import ui_text
    from targets_edit import _backup, _csv, _dump_yaml, write_location
    from ui_base import _fmt
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling import discover, geography, triage, fit_ui, state_file, ui_text
    from tooling.targets_edit import _backup, _csv, _dump_yaml, write_location
    from tooling.ui_base import _fmt


def private_profiles():
    """The editable private profile files, in scoring order."""
    files = triage._yaml_files(triage.PROFILES_DIR)
    if files:
        return files
    return [triage.PRIVATE_PROFILE] if os.path.isfile(triage.PRIVATE_PROFILE) else []


def _points_lines(d):
    return "\n".join(f"{k}: {_fmt(v)}" for k, v in (d or {}).items())


def _parse_points(text, field):
    out = {}
    for n, line in enumerate((text or "").splitlines(), 1):
        if not line.strip():
            continue
        phrase, sep, pts = line.rpartition(":")
        try:
            v = float(pts)
        except ValueError:
            v = None
        if not sep or not phrase.strip() or v is None:
            raise fit_ui.FieldError(field, f"Línea {n}: escribe «frase: puntos», por ejemplo «program manager: 25».")
        out[phrase.strip()] = int(v) if v.is_integer() else v
    return out


def _lines(text):
    return [ln.strip() for ln in (text or "").splitlines() if ln.strip()]


def _number(text, field):
    try:
        v = float((text or "0").replace(",", "").strip() or 0)
    except ValueError as e:
        raise fit_ui.FieldError(field, "Escribe solo el número, sin letras ni signos.") from e
    return int(v) if v.is_integer() else v


def _amount(x):
    """A saved salary as its field shows it: every digit and no exponent (1000000, never _fmt's 1e+06, which also
    keeps only six digits), so a form sent back untouched saves the same number."""
    v = float(x)
    return str(int(v)) if v.is_integer() else repr(v)


# Step 3 of Bienvenida asks how much each title matters in three everyday choices; they are stored as the points the
# profile file already uses (a title is worth at most 25), so the file's format does not change.
WEIGHTS = (("mas", "Lo que más busco", 25), ("tambien", "También me sirve", 18), ("solo", "Solo si encaja muy bien", 10))
WEIGHT_POINTS = {key: points for key, _, points in WEIGHTS}


def weight_of(points):
    """The choice nearest to a title's points: what the row shows as picked."""
    return min(WEIGHTS, key=lambda w: abs(w[2] - float(points)))[0]


def title_rows(text):
    """[(phrase, choice)] for the «phrase: points» lines of a titles text."""
    rows = []
    for line in _lines(text):
        try:
            ((phrase, points),) = _parse_points(line, "titles").items()
        except ValueError:  # a refused text comes back to be drawn: its bad lines wait under «Afinar»
            continue
        rows.append((phrase, weight_of(points)))
    return rows


def skill_groups(text, grouped):
    """[(group, [keyword])] from a skills text: «group: word, word» lines, or one group of plain lines."""
    if not grouped:
        return [("", _lines(text))]
    return [(name.strip(), _csv(kws)) for name, _, kws in (ln.partition(":") for ln in _lines(text)) if name.strip()]


def _same(a, b):
    return (a or "").replace("\r\n", "\n").strip() == (b or "").replace("\r\n", "\n").strip()


def from_plain(form, grouped):
    """The `titles` and `skills` texts that a plain step 3 stands for.

    The rows and chips are the answer unless the person edited the same text under «Afinar» (`titles` differs from
    `titles_base`, the text it was drawn with): then their text wins, as it always did."""
    out = {}
    if _same(form.get("titles"), form.get("titles_base")):
        lines = []
        for i in range(int(form.get("n_puestos") or 0)):
            phrase, pick = " ".join((form.get(f"puesto_{i}") or "").split()), form.get(f"peso_{i}")
            if phrase and pick in WEIGHT_POINTS:
                lines.append(f"{phrase}: {WEIGHT_POINTS[pick]}")
        extra = " ".join((form.get("nuevo_puesto") or "").replace(":", " ").split())
        if extra:
            lines.append(f"{extra}: {WEIGHT_POINTS.get(form.get('nuevo_peso'), WEIGHT_POINTS['tambien'])}")
        out["titles"] = "\n".join(lines)
    if _same(form.get("skills"), form.get("skills_base")):
        groups = []
        for g in range(int(form.get("n_grupos") or 0)):
            # A chip is a checkbox of its own: a form keeps one value per name, and an unticked one is not sent.
            kept = [kw for j in range(int(form.get(f"n_hab_{g}") or 0)) if (kw := (form.get(f"hab_{g}_{j}") or "").strip())]
            groups.append([(form.get(f"grupo_{g}") or "").strip(), kept])
        extra = _csv((form.get("nueva_habilidad") or "").replace("\n", ","))
        if extra and groups:
            groups[0][1] += [kw for kw in extra if kw not in groups[0][1]]
        elif extra:
            groups.append(["", extra])
        out["skills"] = ("\n".join(f"{name}: {', '.join(kws)}" for name, kws in groups if name and kws) if grouped
                         else "\n".join(kw for _, kws in groups for kw in kws))
    return out


def profile_label(prof, index=0):
    """A profile's name on screen: the words the person typed, else a shipped example's Spanish name or its file name."""
    lane = (prof.get("lane") or prof.get("name") or "")
    if prof.get("label"):
        return ui_text.own_label(prof)
    return {"program-ops": "Gestión de programas", "ai-adjacent": "Tecnología aplicada",
            "strategy-ops": "Estrategia y operaciones", "ai-fde": "Inteligencia artificial aplicada",
            "program-strategy-ops": "Programas y operaciones"}.get(
                lane, ui_text.own_label(prof, prof.get("name")) or f"Tipo de puesto {index + 1}")


def profile_form(prof):
    g, c = prof.get("geography") or {}, prof.get("comp") or {}
    sk = prof.get("skills") or {}
    th = (prof.get("rubric") or {}).get("thresholds") or {}
    groups = sk.get("groups")
    return {
        "titles": _points_lines((prof.get("aim") or {}).get("title_points")),
        "seniority": _points_lines((prof.get("seniority") or {}).get("points")),
        "tier1": "\n".join(g.get("tier1") or []), "tier2": "\n".join(g.get("tier2") or []),
        "relocation": "\n".join(g.get("relocation_ok") or []),
        "band_min": _amount(c.get("band_min") or 0), "band_max": _amount(c.get("band_max") or 0),
        "hard_floor": _amount(c.get("hard_floor") or 0),
        "skills": ("\n".join(f"{k}: {', '.join(v or [])}" for k, v in groups.items()) if groups
                   else "\n".join(sk.get("keywords") or [])),
        "skills_grouped": bool(groups),
        "sector": _points_lines((prof.get("sector") or {}).get("points")),
        "disqualifiers": "\n".join(prof.get("disqualifiers") or []),
        "brands": "\n".join((prof.get("deltas") or {}).get("brands") or []),
        "apply": _fmt(th.get("apply", 75)), "consider": _fmt(th.get("consider_floor", 60)),
        **fit_ui.form_fields(prof),
    }


def apply_profile_form(prof, form):
    """A new profile dict with the form's fields; every other key is kept as is."""
    p = copy.deepcopy(prof)
    p.setdefault("aim", {})["title_points"] = _parse_points(form.get("titles"), "titles")
    p.setdefault("seniority", {})["points"] = _parse_points(form.get("seniority"), "seniority")
    g = p.setdefault("geography", {})
    g["tier1"], g["tier2"], g["relocation_ok"] = (_lines(form.get("tier1")), _lines(form.get("tier2")),
                                                  _lines(form.get("relocation")))
    c = p.setdefault("comp", {})
    for k in ("band_min", "band_max", "hard_floor"):
        c[k] = _number(form.get(k), k)
    sk = p.setdefault("skills", {})
    if (prof.get("skills") or {}).get("groups"):
        groups = {}
        for n, line in enumerate(_lines(form.get("skills")), 1):
            name, sep, kws = line.partition(":")
            if not sep or not name.strip():
                raise fit_ui.FieldError("skills", f"Línea {n}: escribe «grupo: palabra, palabra».")
            groups[name.strip()] = _csv(kws)
        sk["groups"] = groups
    else:
        sk["keywords"] = _lines(form.get("skills"))
    p.setdefault("sector", {})["points"] = _parse_points(form.get("sector"), "sector")
    p["disqualifiers"] = _lines(form.get("disqualifiers"))
    p.setdefault("deltas", {})["brands"] = _lines(form.get("brands"))
    th = p.setdefault("rubric", {}).setdefault("thresholds", {})
    th["apply"], th["consider_floor"] = _number(form.get("apply"), "apply"), _number(form.get("consider"), "consider")
    if th["consider_floor"] > th["apply"]:
        raise fit_ui.FieldError("consider", "No puede ser mayor que el umbral de Postular.")
    return fit_ui.apply_form(p, form)


def previous_lists(path):
    """The four fit lists of the newest earlier copy of a profile (`.backups/`, written before every save) that had
    any, or {}: what «Restaurar mis listas» offers back when a save left the profile with none."""
    import yaml
    folder = os.path.join(os.path.dirname(os.path.abspath(path)), ".backups")
    prefix = os.path.basename(path) + "."
    try:
        copies = sorted((n for n in os.listdir(folder) if n.startswith(prefix) and n.endswith(".bak")), reverse=True)
    except OSError:
        return {}
    for name in copies:
        try:
            with open(os.path.join(folder, name), encoding="utf-8") as f:
                fit = (yaml.safe_load(f) or {}).get("fit") or {}
        except (OSError, yaml.YAMLError, AttributeError):
            continue
        lists = {k: [str(x) for x in fit.get(k) or []] for k in ("do", "avoid", "strengths", "learn")}
        if any(lists.values()):
            return lists
    return {}


def save_profile(path, prof):
    import yaml
    text = _dump_yaml(prof)
    if yaml.safe_load(text) != prof:  # pragma: no cover - safe_dump round-trips plain data
        raise ValueError("no pude guardar el perfil sin cambiar su contenido")
    _backup(path)
    state_file.write(path, text)


# ---------- first run ----------
def wizard_bases():
    """Tracked example profiles a new profile can start from: {label: path}."""
    out = {}
    for path in triage._yaml_files(triage.EXAMPLE_PROFILES_DIR) + [triage.EXAMPLE_PROFILE]:
        if os.path.isfile(path):
            out[os.path.basename(path).replace(".example", "").rsplit(".", 1)[0]] = path
    return out


BLANK_BASE = "targeting_profile"  # the blank template's key in `wizard_bases`: placeholders only, no sample sectors
# Words a Spanish CV uses for what each shipped example hunts, beside the English phrases of its own file: the
# examples are written in English and many CVs are not. Each word is listed for one example only.
EXAMPLE_WORDS_ES = {
    "ai-fde": ("inteligencia artificial", "ia generativa", "aprendizaje automatico", "machine learning",
               "modelos de lenguaje", "agentes de ia", "ingeniero de soluciones", "ingeniera de soluciones"),
    "program-strategy-ops": ("operaciones", "estrategia", "gestion de programas", "gestion de proyectos",
                             "gerente de proyectos", "mejora continua", "excelencia operacional", "logistica",
                             "cadena de suministro", "planeacion"),
}


def example_words(bases):
    """{base: phrases} that tie a CV to each `wizard_bases` example: its titles, lane keywords, skills and sectors, plus
    `EXAMPLE_WORDS_ES`. The blank template's are all placeholders, so it has none and a CV never picks it."""
    def part(d, *keys) -> Any:  # a YAML value: a mapping or a list, {} when missing
        for key in keys:
            d = d.get(key) if isinstance(d, dict) else None
        return d or {}

    out = {}
    for base, path in bases.items():
        prof = strip_placeholders(triage.load_profile(path))
        out[base] = [*part(prof, "aim", "title_points"),
                     *(kw for lane in part(prof, "lanes", "definitions").values() for kw in part(lane, "keywords")),
                     *(kw for kws in part(prof, "skills", "groups").values() for kw in kws or []),
                     *part(prof, "skills", "keywords"), *part(prof, "sector", "points"),
                     *EXAMPLE_WORDS_ES.get(base, ())]
    return out


def cv_skills(text, grouped):
    """A CV draft's skills (one per line) as a base's skills text: one «Del CV» group for an example that groups its
    skills, one line each otherwise."""
    kws = _lines(text)
    return "Del CV: " + ", ".join(kws) if grouped and kws else "\n".join(kws)


def strip_placeholders(obj):
    """Drop the examples' "<your city>"-style placeholders, which would otherwise be scored."""
    if isinstance(obj, dict):
        return {k: strip_placeholders(v) for k, v in obj.items()
                if not str(k).startswith("<") and not (isinstance(v, str) and v.startswith("<"))}
    if isinstance(obj, list):
        return [strip_placeholders(v) for v in obj if not (isinstance(v, str) and v.startswith("<"))]
    return obj


def create_profile(form, targets_path):
    """The wizard: a new private profile from an example base plus the form. -> its path."""
    bases = wizard_bases()
    base = bases.get(form.get("base")) or next(iter(bases.values()), None)
    prof = strip_placeholders(triage.load_profile(base)) if base else {}
    name = re.sub(r"[^a-z0-9]+", "-", discover._fold(form.get("name") or "")).strip("-")[:40]
    if not name:
        raise ValueError("ponle un nombre al perfil (por ejemplo «program-ops»)")
    path = os.path.join(triage.PROFILES_DIR, f"{name}.yaml")
    if os.path.exists(path):
        raise ValueError(f"ya existe un perfil llamado {name}")
    if not _parse_points(form.get("titles"), "titles"):
        raise ValueError("escribe al menos un título que buscas")
    home = geography.parse_location(form.get("pais"), form.get("ciudades"))
    form = {**form, "tier1": form.get("tier1") if (form.get("tier1") or "").strip() else "\n".join(geography.home_geos(home))}
    skills = prof.get("skills") if isinstance(prof, dict) else None
    if form.get("plain"):  # step 3 asked in rows and pills; the file still gets the text it has always read
        form = {**form, **from_plain(form, bool(isinstance(skills, dict) and skills.get("groups")))}
    new = apply_profile_form(prof, {**profile_form(prof), **form})
    currency = geography.CURRENCY.get(home.get("country", ""))
    if currency:
        new.setdefault("comp", {})["currency"] = currency
    typed = " ".join((form.get("name") or "").split())[:60]
    new = {"name": name, "label": typed, **{k: v for k, v in new.items() if k not in ("name", "label")}}
    os.makedirs(triage.PROFILES_DIR, exist_ok=True)
    save_profile(path, new)
    if form.get("ejemplo_empresas") and not os.path.isfile(targets_path):
        shutil.copyfile(os.path.join(discover.ROOT, "templates", "targets.example.yaml"), targets_path)
    write_location(targets_path, home)
    return path


# ---------- "Buscar ahora" ----------
