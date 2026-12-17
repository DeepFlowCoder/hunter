"""Lo que busco, encuesta y borrador: seven questions kept in the private folder and a draft built from them.

Everything here is local code: nothing is sent to a model (survey_ai does that, only on the person's confirmation). The draft is the four fit lists
(`fit:` in each private profile) plus proposed changes to the places, minimum salary and level filters;
nothing touches a profile until `save` is called with the person's picks.
"""
import copy
import json
import os

try:
    import discover
    import fit_ui
    import profile_edit
    import role_fit
    import triage
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling import discover, fit_ui, profile_edit, role_fit, triage

PATH = os.environ.get("SURVEY_PATH") or os.path.join(discover.ROOT, "data", "encuesta.json")
CURRENCIES = ("MXN", "USD")
MODES = ("remoto", "hibrido", "presencial")
TEXT_FIELDS = ("do", "avoid", "strengths", "learn", "level", "places")
LEVEL_POINTS = 10  # the seniority dimension's maximum (dimensions_max in the rubric)
CHANGES = ("places", "salary", "level")
CHANGE_ES = {"places": "Lugar principal", "salary": "Sueldo mínimo", "level": "Nivel"}


def _lines(text):
    out, seen = [], set()
    for raw in (text or "").splitlines():
        line = raw.strip()
        key = line.lstrip("*").strip().lower()
        if key and key not in seen:
            seen.add(key)
            out.append(line)
    return out


def _salary(text):
    try:
        value = float(str(text or "0").replace(",", "").replace("$", "").strip() or 0)
    except ValueError:
        raise fit_ui.FieldError("q_salary", "Escribe un número, por ejemplo 480000.") from None
    if value < 0:
        raise fit_ui.FieldError("q_salary", "No puede ser negativo.")
    return int(value) if value.is_integer() else value


def _percent(text, field):
    """How much of a role should be new, 5 to 95 as role_fit reads it; the survey and the draft share the rule."""
    try:
        value = float(text.replace(",", ".").strip())
    except ValueError:
        value = None
    if value is None or not 5 <= value <= 95:
        raise fit_ui.FieldError(field, "Escribe un porcentaje entre 5 y 95.")
    return int(value) if value.is_integer() else value


def clean(form):
    """The seven answers from a submitted form, validated. Raises ValueError with a message for the person,
    a fit_ui.FieldError when one answer is at fault."""
    out = {name: "\n".join(_lines(form.get(f"q_{name}"))) for name in TEXT_FIELDS}
    new = (form.get("q_new") or "").strip()
    out["new"] = _percent(new, "q_new") if new else None
    out["salary"] = _salary(form.get("q_salary"))
    out["currency"] = form.get("q_currency") if form.get("q_currency") in CURRENCIES else CURRENCIES[0]
    out["mode"] = form.get("q_mode") if form.get("q_mode") in MODES else ""
    if not any(out[k] for k in TEXT_FIELDS) and not out["salary"] and out["new"] is None and not out["mode"]:
        raise ValueError("Responde al menos una pregunta antes de guardar.")
    return out


def load():
    try:
        with open(PATH, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def write_private(path, data):
    """Write JSON atomically, readable only by the person (the answers hold salary and places)."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def save_answers(answers):
    write_private(PATH, answers)


def lists_text(answers):
    """The draft's four lists as the textarea text: one item per line, `*` marks a top item."""
    return {name: answers.get(name) or "" for name in ("do", "avoid", "strengths", "learn")}


def profile_lists(profiles):
    """{list: textarea text} for each fit list some profile fills: the draft starts from it when the answers bring
    that list empty. None where two profiles fill it differently, since showing one would write it over the other."""
    out = {}
    for name in role_fit.LISTS:
        texts = {fit_ui.form_fields(prof)[f"fit_{name}"] for prof in profiles} - {""}
        if texts:
            out[name] = texts.pop() if len(texts) == 1 else None
    return out


def proposals(answers, prof):
    """{change: (current, proposed) as display text} for each filter the answers would change in `prof`."""
    g, c = prof.get("geography") or {}, prof.get("comp") or {}
    current = {"places": list(g.get("tier1") or []), "salary": c.get("hard_floor") or 0,
               "level": dict((prof.get("seniority") or {}).get("points") or {})}
    wanted = {"places": _lines(answers.get("places")), "salary": answers.get("salary") or 0,
              "level": {line: LEVEL_POINTS for line in _lines(answers.get("level"))}}
    return {name: (current[name], wanted[name]) for name in CHANGES if wanted[name] and wanted[name] != current[name]}


def _apply_changes(prof, answers, picked):
    p = copy.deepcopy(prof)
    wanted = proposals(answers, prof)
    if "places" in picked and "places" in wanted:
        p.setdefault("geography", {})["tier1"] = wanted["places"][1]
    if "salary" in picked and "salary" in wanted:
        comp = p.setdefault("comp", {})
        comp["hard_floor"], comp["currency"] = wanted["salary"][1], answers.get("currency") or CURRENCIES[0]
    if "level" in picked and "level" in wanted:
        p.setdefault("seniority", {})["points"] = wanted["level"][1]
    return p


def save(paths_by_name, picked_profiles, lists, ideal, answers, picked_changes, cleared=frozenset()):
    """Write the draft into each picked profile, keeping the previous file in `.backups`.

    An empty list keeps each profile's own, unless it is in `cleared`: the person emptied a list that showed the
    profile's own. Every profile is built and validated before the first write, so a bad list leaves all of them
    untouched. -> the names saved.
    """
    names = [n for n in paths_by_name if n in picked_profiles]
    if not names:
        raise ValueError("Marca al menos un perfil donde guardar.")
    if ideal:
        _percent(ideal, "fit_ideal")
    built = {}
    for name in names:
        prof = triage.load_profile(paths_by_name[name])
        form = {**fit_ui.form_fields(prof),
                **{f"fit_{k}": v for k, v in lists.items() if (v or "").strip() or k in cleared}}
        if ideal:
            form["fit_ideal"] = ideal
        built[name] = _apply_changes(fit_ui.apply_form(prof, form), answers, picked_changes)
    for name in names:
        profile_edit.save_profile(paths_by_name[name], built[name])
    return names


def value_state(profiles):
    """(encaje on, some profile has the lists a reading needs) for [(name, profile)]: the «Crea tu perfil de
    valor con IA» path is offered until both hold."""
    return role_fit.enabled(), any(role_fit.ready(role_fit.prefs(p)) for _, p in profiles)


def ideal_default(prof):
    return role_fit.prefs(prof)["ideal_new"]
