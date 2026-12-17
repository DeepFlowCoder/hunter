"""Private profile files: the editable form, the wizard that creates one, and their YAML writes."""
import os
import re
import copy
import shutil
try:
    import discover
    import geography
    import triage
    import fit_ui
    from targets_edit import _backup, _csv, _dump_yaml, write_location
    from ui_base import _fmt
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling import discover, geography, triage, fit_ui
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


def profile_label(prof, index=0):
    lane = (prof.get("lane") or prof.get("name") or "")
    return {"program-ops": "Gestión de programas", "ai-adjacent": "Tecnología aplicada",
            "strategy-ops": "Estrategia y operaciones", "ai-fde": "Inteligencia artificial aplicada",
            "program-strategy-ops": "Programas y operaciones"}.get(lane, f"Tipo de puesto {index + 1}")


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
        "band_min": _fmt(c.get("band_min") or 0), "band_max": _fmt(c.get("band_max") or 0),
        "hard_floor": _fmt(c.get("hard_floor") or 0),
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
        raise fit_ui.FieldError("consider", "No puede ser mayor que el umbral de APLICAR.")
    return fit_ui.apply_form(p, form)


def save_profile(path, prof):
    import yaml
    text = _dump_yaml(prof)
    if yaml.safe_load(text) != prof:  # pragma: no cover - safe_dump round-trips plain data
        raise ValueError("no pude guardar el perfil sin cambiar su contenido")
    _backup(path)
    discover._write_atomic(path, text)


# ---------- first run ----------
def wizard_bases():
    """Tracked example profiles a new profile can start from: {label: path}."""
    out = {}
    for path in triage._yaml_files(triage.EXAMPLE_PROFILES_DIR) + [triage.EXAMPLE_PROFILE]:
        if os.path.isfile(path):
            out[os.path.basename(path).replace(".example", "").rsplit(".", 1)[0]] = path
    return out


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
    new = apply_profile_form(prof, {**profile_form(prof), **form})
    currency = geography.CURRENCY.get(home.get("country", ""))
    if currency:
        new.setdefault("comp", {})["currency"] = currency
    new = {"name": name, **{k: v for k, v in new.items() if k != "name"}}
    os.makedirs(triage.PROFILES_DIR, exist_ok=True)
    save_profile(path, new)
    if form.get("ejemplo_empresas") and not os.path.isfile(targets_path):
        shutil.copyfile(os.path.join(discover.ROOT, "templates", "targets.example.yaml"), targets_path)
    write_location(targets_path, home)
    return path


# ---------- "Buscar ahora" ----------
