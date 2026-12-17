"""Fit by role in the app: Claude y gastos lists and switch, the role's breakdown, and /comparar.

The comparison page reads the pipeline read-only and the fit cache. Only the
explicit «Leer con Claude» POST buys readings, for roles already decided in
Decidir, in a background thread through second_reader.Caller: the key is read
there, after that confirmation, and the daily money budget applies.
"""
import copy
import datetime
import html
import threading
import unicodedata
import urllib.parse

try:
    import ui_text
    from ui_base import DIM_ES
except ImportError:
    from tooling import ui_text
    from tooling.ui_base import DIM_ES

try:
    import bank
    import claude_code
    import discover
    import evaluator
    import failures
    import fit_compare
    import pipeline_db
    import providers
    import role_fit
    import second_reader
    import triage
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling import (bank, claude_code, discover, evaluator, failures, fit_compare, pipeline_db, providers,
                         role_fit, second_reader, triage)

PART_ES = {"role": "Rol", "strengths": "Fortalezas", "learning": "Aprendizaje"}
LIST_LABEL = {"do": "Lo que quiero hacer", "avoid": "Lo que quiero evitar", "strengths": "Lo que ya domino",
              "learn": "Lo que quiero aprender"}
LIST_SHORT = {"do": "hacer", "avoid": "evitar", "strengths": "fortalezas", "learn": "aprender"}
FILTER_ES = {"geography": "Ubicación", "salary": "Sueldo mínimo", "disqualifiers": "Descalificadores"}
STATE_ES = {"pass": "pasa", "fail": "no pasa", "unknown": "sin confirmar", "inactive": "sin configurar"}
STATUS_ES = {
    "no_lists": "Este perfil no tiene sus listas de encaje (Laboratorio): cuenta el sistema actual de reglas.",
    "pending": "Sin lectura de encaje todavía: se pide en la próxima búsqueda si hay clave y presupuesto. "
               "Mientras, cuenta el sistema actual de reglas.",
    "too_long": "La descripción es demasiado larga y no se envía cortada: cuenta el sistema actual de reglas.",
    "no_evidence": "Ninguna responsabilidad de la lectura citó la vacante tal cual: cuenta el sistema actual "
                   "de reglas.",
    "unreachable": "Ningún perfil pasa los filtros de lugar y sueldo: no hay nada que leer.",
}
OUTCOME_ES = {"applied": "Postulaste", "skipped": "Descartaste", "hold": "En pausa", "other": "Otra"}
REC_ES = {"APPLY": "APLICAR", "CONSIDER": "CONSIDERAR", "SKIP": "NO PASA"}
FIELDS = tuple(f"fit_{name}" for name in role_fit.LISTS)
NUMBER_LABEL = {"fit_w_role": "Peso del rol", "fit_w_strengths": "Peso de fortalezas",
                "fit_w_learning": "Peso del aprendizaje", "fit_ideal": "Punto ideal de novedad (%)"}


def e(value):
    return html.escape(str(value if value is not None else ""), quote=True)


def _pct(x):
    return f"{100 * float(x):.0f}%"


def _num(x):
    return f"{float(x):g}"


# ---------- Claude y gastos: the lists, kept in each private profile under `fit:` ----------
def form_fields(prof):
    p = role_fit.prefs(prof)
    out = {f"fit_{name}": "\n".join(("* " if top else "") + text for text, top in p[name])
           for name in role_fit.LISTS}
    out.update({f"fit_w_{part}": _num(w) for part, w in p["weights"].items()})
    out["fit_ideal"] = _num(p["ideal_new"])
    return out


class FieldError(ValueError):
    """A refused value and the form field it was typed in, so the screen can say why beside that field."""

    def __init__(self, field, message):
        super().__init__(message)
        self.field = field


def _number(text, field, low, high):
    try:
        value = float((text or "").replace(",", ".").strip())
    except ValueError:
        value = None
    if value is None or not low <= value <= high:
        raise FieldError(field, f"Escribe un número entre {low:g} y {high:g}.")
    return int(value) if value.is_integer() else value


def apply_form(prof, form):
    """The profile with the form's `fit:` lists; untouched when the form has no fit fields at all."""
    if not any(name in form for name in FIELDS):
        return prof
    lists = {name: [ln.strip() for ln in (form.get(f"fit_{name}") or "").splitlines() if ln.strip()]
             for name in role_fit.LISTS}
    if not any(lists.values()) and "fit" not in prof:
        return prof
    weights = {part: _number(form.get(f"fit_w_{part}"), f"fit_w_{part}", 0, 100) for part in role_fit.PARTS}
    if not sum(weights.values()):
        raise ValueError("Los pesos del encaje no pueden ser todos cero.")
    p = copy.deepcopy(prof)
    p["fit"] = {**lists, "weights": weights, "ideal_new": _number(form.get("fit_ideal"), "fit_ideal", 5, 95)}
    return p


def form_html(prof, f, area, num):
    """The fit section inside Claude y gastos's profile form; `area`/`num` are the page's own field helpers."""
    p = role_fit.prefs(prof)
    wide = [LIST_LABEL[name].lower() for name in ("do", "strengths")
            if len(p[name]) > 6 and not any(top for _, top in p[name])]
    nudge = (f"<p class=warn>Marcaste casi todo en {e(' y '.join(wide))} y nada con *: "
             f"{'esas listas separan' if len(wide) > 1 else 'esa lista separa'} poco entre vacantes. Marca con * "
             "tus tres principales.</p>" if wide else "")
    return ("<h3 style=\"margin:16px 0 0\">Tus listas y pesos</h3>"
            "<p class=hint>Una por línea. Se envían tal cual a Claude, que las usa para calificar Rol, Fortalezas y "
            "Aprendizaje en cada vacante. Marca con * tus principales.</p>" + nudge +
            f"<div class=two><div>{area('fit_do', LIST_LABEL['do'])}</div>"
            f"<div>{area('fit_avoid', LIST_LABEL['avoid'])}</div></div>"
            f"<div class=two><div>{area('fit_strengths', LIST_LABEL['strengths'])}</div>"
            f"<div>{area('fit_learn', LIST_LABEL['learn'])}</div></div>"
            f"<div class=grid3>{num('fit_w_role', NUMBER_LABEL['fit_w_role'])}"
            f"{num('fit_w_strengths', NUMBER_LABEL['fit_w_strengths'])}"
            f"{num('fit_w_learning', NUMBER_LABEL['fit_w_learning'])}</div>"
            f"<div class=grid3>{num('fit_ideal', NUMBER_LABEL['fit_ideal'])}</div>"
            "<p class=hint>Los pesos reparten los 70 puntos de Rol, Fortalezas y Aprendizaje (30, 25 y 15 si los dejas "
            "iguales); Nivel y Sector valen 15 cada uno. Cambiarlos hace que la siguiente búsqueda relea las "
            "vacantes. El punto ideal solo lo usa la comparación con el cálculo anterior.</p>"
            f"<label><input type=checkbox name=fit_todos value=1{' checked' if f.get('fit_todos') else ''} "
            "style=\"width:auto\"> Usar estas listas, pesos y punto ideal en todos mis perfiles</label>")


# ---------- a scored role ----------
def _fit(res):
    return res.get("fit") or {}


WHO = {"anthropic": "por Claude", "claude_plan": "por Claude (tu suscripción)", "deepseek": "por DeepSeek",
       "local": "en tu Mac"}
RULES_REASON = {
    "filtered": "no pasa un filtro",
    "no_lists": "este perfil no tiene listas de encaje",
    "too_long": "la descripción es demasiado larga",
    "no_evidence": "ninguna cita se verificó",
    "off": "la evaluación está apagada",
    "unreachable": "ningún perfil pasa los filtros",
}
NEW_FAR = 0.20  # share of new work this far from the person's ideal is worth saying


def _when(iso):
    try:
        day = datetime.date.fromisoformat(str(iso)[:10])
    except ValueError:
        return ""
    today = datetime.date.today()
    if day == today:
        return "hoy"
    text = ui_text.date(day.isoformat())
    return text.rsplit(" ", 1)[0] if day.year == today.year else text


def _pending_reason(key):
    reason = second_reader.pending_reason(key) if key else None
    if reason == "budget":
        return "sin presupuesto del día"
    if reason == "unpriced":
        return "el modelo no tiene precio en la app"
    if reason == "plan_cap":
        return "llegaste al tope diario de lecturas con tu suscripción"
    if reason == "plan_blocked" or (second_reader.selection("calificacion")["provider"] == "claude_plan" and claude_code.QUOTA_BLOCK):
        return "tu suscripción no puede usarse todavía: Hunter no puede comprobar tu uso adicional"
    if reason == "plan_unavailable":
        return "tu suscripción de Claude no pudo leerla (ver Claude y gastos)"
    sel = second_reader.selection("calificacion")
    if second_reader.key_missing(sel["provider"]):
        return "sin clave"
    return "se pedirá en la próxima búsqueda"


def adjustment(res):
    """The second reader's bounded adjustment that is part of this score, as (points, when), or None."""
    delta = next((d for d in res.get("deltas") or [] if d["name"] == "second_reader"), None)
    if delta is None:
        return None
    reading = res.get("second_reader") or {}
    return delta["points"], _when(reading.get("created")), providers.credit(reading.get("provider"))


def source_text(res, key=None):
    """Where the score came from: «Leída por Claude · 3 dic», «Reglas + ajuste de DeepSeek +7 · 3 dic» or
    «Solo reglas · <why>»."""
    fit = _fit(res)
    status = fit.get("status")
    adjusted = adjustment(res) if status != "ok" else None
    if adjusted:
        points, when, who = adjusted
        return f"Reglas + ajuste de {who} {points:+g}" + (f" · {when}" if when else "")
    if status == "filtered" and fit.get("source") == "evaluator":  # Claude read it and a quoted «no» left it at 0
        met = fit.get("met")
        why = f"descartada por «{met[0]['name']}»" if met else "no pasa tu lugar o tu sueldo"
        return f"Leída {WHO.get((res.get('fit_reading') or {}).get('provider'), 'por el modelo')} · {why}"
    if status == "ok":
        reading = res.get("fit_reading") or {}
        who = WHO.get(reading.get("provider"), f"por {reading.get('provider') or 'el modelo'}")
        when = _when(reading.get("created"))
        return f"Leída {who}" + (f" · {when}" if when else "")
    if not status:
        return "Reglas · sin lectura · no se pidió una"
    return "Reglas · sin lectura · " + (_pending_reason(key) if status == "pending" else RULES_REASON.get(status, "sin lectura"))


def chip(res, key=None):
    return source_text(res, key)


def source_short(res):
    """The score's source in a few words, for the line under a verdict: «por reglas», «reglas y ajuste de Claude»
    or «leída por Claude»."""
    if _fit(res).get("status") == "ok":
        reading = res.get("fit_reading") or {}
        return "leída " + WHO.get(reading.get("provider"), f"por {reading.get('provider') or 'el modelo'}")
    adjusted = adjustment(res)
    return f"reglas y ajuste de {adjusted[2]}" if adjusted else "por reglas"


def _failed(fit):
    return [c for c in fit.get("filters") or [] if c["state"] == "fail"]


def why(res):
    """What a fit verdict adds under its criteria: the filters it fails, or how much of the work is new. None
    for a score by the rules."""
    fit = _fit(res)
    if fit.get("status") == "filtered":
        return "".join(f"<p class=warn>No pasa el filtro de {e(FILTER_ES[c['name']])}: {e(c['detail'])}.</p>"
                       for c in _failed(fit))
    if fit.get("status") != "ok":
        return None
    if fit.get("source") == "evaluator":
        return "<p class=hint>Confirma las frases citadas antes de postular.</p>"
    return (f"<p class=hint>{e(_pct(fit['new']))} del trabajo es nuevo para ti (tu punto ideal: "
            f"{e(_num(fit['ideal_new']))}%). Confirma las frases citadas antes de postular.</p>")


UNKNOWN_ES = {"geography": "la vacante no da un lugar que esté entre los tuyos",
              "salary": "la vacante no publica sueldo", "disqualifiers": "sin confirmar"}
FAILED_ES = {"geography": "el lugar de la vacante no está entre los tuyos",
             "salary": "el sueldo publicado queda bajo tu mínimo"}


def _filter_items(fit):
    out = []
    for c in fit.get("filters") or []:
        name = FILTER_ES[c["name"]]
        if c["state"] == "fail":
            why = FAILED_ES.get(c["name"]) or c["detail"]
            out.append({"rank": 5, "text": f"No pasa el filtro de {name}" + (f": {why}" if why else ""),
                        "brief": f"no pasa el filtro de {name.lower()}", "quote": ""})
        elif c["state"] == "unknown":
            out.append({"rank": 1, "text": f"{name}: sin confirmar ({UNKNOWN_ES[c['name']]})",
                        "brief": f"{name.lower()} sin confirmar", "quote": ""})
    return out


def _reading_items(fit):
    out = []
    for r in fit["responsibilities"]:
        central = r["weight"] == "central"
        if r["avoid"]:
            out.append({"rank": 4 if central else 3, "quote": r["quote"],
                        "text": f"{r['why']}: está en lo que evitas ({', '.join(r['avoid'])})",
                        "brief": f"toca lo que evitas ({', '.join(r['avoid'])})", "avoid": list(r["avoid"])})
        elif central and not r["strengths"]:
            out.append({"rank": 2, "quote": r["quote"],
                        "text": f"{r['why']}: es central y no usa ninguna de tus fortalezas",
                        "brief": "una responsabilidad central no usa tus fortalezas"})
    if abs(fit["new"] - fit["ideal_new"] / 100) >= NEW_FAR:
        out.append({"rank": 2, "quote": "",
                    "text": f"{_pct(fit['new'])} del trabajo es nuevo para ti; tu punto ideal es {_num(fit['ideal_new'])}%",
                    "brief": f"{_pct(fit['new'])} del trabajo es nuevo (tu ideal {_num(fit['ideal_new'])}%)"})
    return out


def _weakest_rule(res):
    fr, mx = res.get("fractions") or {}, res.get("dim_max") or {}
    dims = [k for k in DIM_ES if mx.get(k)]
    if not dims:
        return []
    weak = min(dims, key=lambda k: fr.get(k, 0) / mx[k])
    share = f"{100 * fr.get(weak, 0) / mx[weak]:.0f}%"
    return [{"rank": 0, "quote": "", "text": f"Lo más flojo según las reglas: {DIM_ES[weak].lower()} ({share} de lo posible)",
             "brief": f"lo más flojo según las reglas es {DIM_ES[weak].lower()}"}]


def _criterion_items(fit):
    """What counts against the role in an evaluation: low levels with their quote, and claims that did not verify."""
    out = []
    for name, c in fit["criteria"].items():
        if c["counted"] and c["level"] == "bajo":
            rank = 3 if name == "role" else 2
            out.append({"rank": rank, "quote": c["quote"], "text": f"{evaluator.CRITERION_ES[name]} bajo: {c['why']}",
                        "brief": f"{evaluator.CRITERION_ES[name].lower()} bajo: {c['why'].rstrip('.')}"})
    for d in fit.get("dropped") or []:
        out.append({"rank": 1, "quote": "", "text": f"{evaluator.CRITERION_ES[d['criterion']]}: el modelo la calificó "
                                                    f"{d['level']} pero {d['problem']}; cuenta 0",
                    "brief": f"{evaluator.CRITERION_ES[d['criterion']].lower()} sin cita verificada"})
    if fit.get("confidence") == "baja":
        out.append({"rank": 1, "quote": "", "text": "El modelo dijo que la vacante era poco clara; revisa la descripción",
                    "brief": "lectura poco segura"})
    return out


def against(res):
    """What counts against the role, strongest first, built by code from the verified reading.

    -> {"reading": bool, "adjusted": bool, "items": [{"text", "brief", "quote"}]}. Without a reading the
    items come from the rules (their weakest dimension), and `reading` is False so the page says so;
    `adjusted` tells that the score also carries the second reader's adjustment.
    """
    fit = _fit(res)
    if fit.get("status") == "ok":
        items = (_criterion_items(fit) if fit.get("source") == "evaluator" else _reading_items(fit)) + _filter_items(fit)
        reading = True
    else:
        items = _filter_items(fit) + _weakest_rule(res)
        reading = False
    return {"reading": reading, "adjusted": not reading and adjustment(res) is not None,
            "items": sorted(items, key=lambda i: -i["rank"])}


def against_html(res):
    found = against(res)
    if found["items"]:
        body = "<ul>" + "".join(
            f"<li>{e(i['text'])}" + (f"<br><span class=hint>Cita de la vacante: «{e(i['quote'])}»</span>"
                                     if i["quote"] else "") + "</li>" for i in found["items"]) + "</ul>"
    else:
        body = "<p>La lectura no encontró nada en contra.</p>"
    note = "" if found["reading"] else (
        "<p class=hint>Sin lectura del modelo por encaje: esto sale de las reglas por palabras clave"
        + (f" y el ajuste de {adjustment(res)[2]}" if found["adjusted"] else "") + ".</p>")
    return f"<section class=box><h2>Por qué no encaja del todo</h2>{body}{note}</section>"


def _fold(text):
    """bank.norm's folding of `text` plus, per folded character, the index it came from."""
    ascii_chars = []
    for i, ch in enumerate(text):
        ascii_chars += [(c, i) for c in unicodedata.normalize("NFKD", ch).encode("ascii", "ignore").decode().lower()]
    out, space = [], True
    for c, i in ascii_chars:
        if c.isalnum():
            out.append((c, i))
            space = False
        elif not space:
            out.append((" ", i))
            space = True
    return out


def mark_quotes(text, quotes):
    """`text` as escaped HTML with each quote the reading used wrapped in <mark>.

    Quotes are found the way claims.quoted verifies them (accents, case and punctuation aside), so
    a quote that passed verification is the one that is marked.
    """
    folded = _fold(text)
    flat = "".join(c for c, _ in folded)
    spans = []
    for quote in quotes:
        needle = bank.norm(quote)
        start = flat.find(needle) if needle else -1
        if start >= 0:
            spans.append((folded[start][1], folded[start + len(needle) - 1][1] + 1))
    out, at = [], 0
    for lo, hi in sorted(spans):
        lo = max(lo, at)
        if hi <= lo:
            continue
        out += [e(text[at:lo]), "<mark>", e(text[lo:hi]), "</mark>"]
        at = hi
    return "".join(out) + e(text[at:])


def evaluation_html(res):
    """«Cómo leyó la vacante»: each criterion's level, its points and the quote that supports it, then what did not count."""
    fit = _fit(res)
    rows = []
    for name in evaluator.POINTS:
        most, c = f"{(fit.get('maxima') or evaluator.POINTS)[name]:g}", fit["criteria"].get(name)
        if c is None:
            rows.append(f"<li><b>{e(evaluator.CRITERION_ES[name])}</b> · sin calificar · 0 de {most}</li>")
            continue
        quote = (f"<br><span class=hint>Cita de la vacante: «{e(c['quote'])}»</span>" if c["quote"] else "")
        rows.append(f"<li><b>{e(evaluator.CRITERION_ES[name])}</b> · {e(c['level'])} · "
                    f"{e(_num(c['points']))} de {most}: {e(c['why'])}{quote}</li>")
    nudge = ("<p class=warn>Tu perfil no tiene listas todavía: Rol, Fortalezas y Aprendizaje se calificaron sin ellas. "
             "Escríbelas en Lo que busco.</p>" if fit.get("no_lists") else "")
    out = [f"<section class=box><h2>Cómo leyó la vacante</h2>{nudge}<ul>{''.join(rows)}</ul>"
           f"<p class=hint>Seguridad de la lectura: {e(fit.get('confidence', ''))}.</p></section>"]
    if fit.get("dropped"):
        out.append("<p class=warn>Descartadas, no cuentan:</p><ul>" + "".join(
            f"<li>{e(evaluator.CRITERION_ES[d['criterion']])} {e(d['level'])} · «{e(d['quote'])}» · {e(d['problem'])}</li>"
            for d in fit["dropped"]) + "</ul>")
    return "".join(out)


def responsibilities_html(res):
    """«Lo que harías, según la vacante»: the verified responsibilities and how many of the person's strengths they use."""
    if _fit(res).get("source") == "evaluator":
        return evaluation_html(res)
    resps = _fit(res)["responsibilities"]
    uses = sum(1 for r in resps if r["strengths"])
    grow = sum(1 for r in resps if r["learn"])
    return (f"<section class=box><h2>Lo que harías, según la vacante</h2>"
            f"<ul>{''.join(_resp_html(r) for r in resps)}</ul>"
            f"<p class=hint>Usa {uses} de {len(resps)} responsabilidades con tus fortalezas · {grow} por aprender</p></section>")


def _filters_html(fit):
    return "<ul>" + "".join(
        f"<li>{e(FILTER_ES[c['name']])}: <b>{e(STATE_ES[c['state']])}</b>"
        + (f" <span class=hint>· {e(c['detail'])}</span>" if c["detail"] else "") + "</li>"
        for c in fit.get("filters") or []) + "</ul>"


def _resp_html(r):
    tags = " · ".join(f"{LIST_SHORT[name]}: {', '.join(r[name])}" for name in role_fit.LISTS if r.get(name))
    return (f"<li><b>{'central' if r['weight'] == 'central' else 'secundaria'}</b> {e(r['why'])}<br>"
            f"<span class=hint>Cita de la vacante: «{e(r['quote'])}»"
            + (f"<br>{e(tags)}" if tags else "<br>no toca ninguna de tus listas") + "</span></li>")


def breakdown_html(res, *, key_missing=False, responsibilities=True):
    """The role page's «Por qué este puntaje» when fit by role is on, or None when it is off."""
    fit = _fit(res)
    status = fit.get("status")
    if not status:
        return None
    head = "<p style=\"margin:8px 0 0\"><b>Filtros</b></p>" + _filters_html(fit)
    if status == "filtered":
        return (head + "".join(f"<p class=warn>No pasa el filtro de {e(FILTER_ES[c['name']])}: puntaje 0, "
                               "sin consultar al modelo.</p>" for c in _failed(fit)))
    if status != "ok":
        message = STATUS_ES.get(status, STATUS_ES["pending"])
        if status == "pending" and key_missing:
            message = ("No hay una clave que la app pueda usar en el Llavero (ver Claude y gastos): cuenta el sistema "
                       "actual de reglas.")
        return head + f"<p class=warn>Evaluación no disponible. {e(message)}</p>"
    if fit.get("source") == "evaluator":
        return head
    reading = res.get("fit_reading") or {}
    weights = fit["weights"]
    total = sum(weights.values()) or 1
    split = " · ".join(f"{PART_ES[k].lower()} {e(_pct(weights[k] / total))}" for k in role_fit.PARTS)
    out = [f"<p><b>Encaje {round(res['final_score'])}</b> <span class=hint>({split} · "
           f"{e(ui_text.date(reading.get('created')))})</span></p>",
           f"<p class=hint>{e(_pct(fit['new']))} del trabajo es nuevo para ti (punto ideal "
           f"{e(_num(fit['ideal_new']))}%); de lo nuevo, {e(_pct(fit['wanted']))} está en lo que quieres "
           "aprender.</p>", head]
    if responsibilities:
        out += ["<p style=\"margin:8px 0 0\"><b>Lo que harías, según la vacante</b></p>",
                "<ul>" + "".join(_resp_html(r) for r in fit["responsibilities"]) + "</ul>"]
    if res.get("deltas"):
        out.append("<p class=hint>Ajustes: " + e(", ".join(f"{d['name']} {d['points']:+g}" for d in res["deltas"]))
                   + "</p>")
    if fit.get("dropped"):
        out.append("<p class=warn>Descartadas, no cuentan:</p><ul>" + "".join(
            f"<li>«{e(r['quote'])}» · {e(r['problem'])}</li>" for r in fit["dropped"]) + "</ul>")
    if fit.get("unknown"):
        out.append(f"<p class=hint>Nombres que no están en tus listas (no cuentan): "
                   f"{e(', '.join(fit['unknown']))}</p>")
    return "".join(out)


# ---------- /comparar ----------
class Run:
    """One background reading of the decided roles at a time; status lives in memory for the page."""

    def __init__(self):
        self.thread = None
        self.status = {"running": False, "done": 0, "total": 0, "finished": "", "summary": None, "error": ""}

    def start(self, rows, profiles, caller):
        if self.thread and self.thread.is_alive():
            return False
        self.status = {"running": True, "done": 0, "total": len(rows), "finished": "", "summary": None, "error": ""}
        self.thread = threading.Thread(target=self._run, args=(rows, profiles, caller), daemon=True)
        self.thread.start()
        return True

    def _run(self, rows, profiles, caller):
        try:
            for row in rows:
                fit_compare.score_role(row, profiles, caller)
                self.status["done"] += 1
        except Exception as error:  # the page must say it failed, never hang on "leyendo"
            failures.record("worker fit comparison", error)
            self.status["error"] = f"{type(error).__name__}: {error}"
        finally:
            self.status["summary"] = caller.summary()
            self.status["running"] = False
            self.status["finished"] = datetime.datetime.now().strftime("%H:%M")


def _decided():
    return [r for r in fit_compare.decided(pipeline_db.DB, discover.OPPS_DIR, pipeline_db.load_fmap())
            if r["jd"] is not None]


def _metrics_row(label, m):
    def num(value):
        return "Sin datos" if value is None else str(round(value))
    values = [("Sistema", label), ("Separación", "Sin datos" if m["auc"] is None else f"{round(100 * m['auc'])} de 100"),
              ("Postuladas", num(m["mean_applied"])), ("Descartadas", num(m["mean_skipped"])),
              ("Pasan", f"{m['applied_pass']} de {m['applied']} postuladas"),
              ("Se detienen", f"{m['skipped_stopped']} de {m['skipped']} descartadas")]
    return '<tr>' + ''.join(f'<td data-label="{e(k)}">{e(v)}</td>' for k, v in values) + '</tr>'


def _cell(verdict, label):
    text = "Sin lectura" if not verdict else f"{round(verdict['score'])} · {REC_ES.get(verdict['rec'], '')}"
    return f'<td data-label="{e(label)}">{e(text)}</td>'


class Views:
    def __init__(self, lock, hidden, run):
        self.lock, self.hidden, self.run = lock, hidden, run

    def show(self, h):
        if not second_reader.laboratory():
            return h._redirect("/ajustes")
        profiles = triage.load_profiles()
        ready = [name for name, prof in profiles if role_fit.ready(role_fit.prefs(prof))]
        report = fit_compare.evaluate(_decided(), profiles)
        sel = second_reader.selection("calificacion")
        company = providers.PROVIDERS[sel["provider"]]["company"]
        missing = sum(1 for r in report["roles"] if r["status"] == "pending")
        each = providers.estimate("calificacion", sel["provider"], sel["model"])
        cost = ui_text.money(each * missing if each is not None else None)
        out = ["<h1>Comparar con mis decisiones</h1><p class=sub>Cómo califica cada sistema las vacantes que ya "
               "decidiste en Decidir: lo que postulaste contra lo que descartaste. Mide la evaluación de Claude con tus "
               "decisiones y no cambia ninguna calificación.</p>"]
        if not ready:
            out.append("<div class=box><p class=warn>Ningún perfil tiene todavía sus listas de encaje. Escríbelas en "
                       "<a href=/ajustes/laboratorio>Laboratorio</a> (al menos lo que quieres hacer y tus fortalezas).</p></div>")
        st = self.run.status
        if st["running"]:
            out.append(f"<div class=box><p>Leyendo con el modelo… {st['done']} de {ui_text.n(st['total'], 'vacante', 'vacantes')}. "
                       "Recarga la página para ver el avance.</p></div>")
        elif st["finished"]:
            s = st["summary"] or {}
            out.append(f"<div class=box><p>Lectura terminada a las {e(st['finished'])}: {ui_text.n(s.get('calls', 0), 'consulta', 'consultas')}, "
                       f"{ui_text.n(s.get('failed', 0), 'fallida', 'fallidas')}.</p>"
                       + (f"<p class=warn>{e(st['error'])}</p>" if st["error"] else "")
                       + ("<p class=warn>No hay una clave que la app pueda usar en el Llavero (ver Claude y gastos).</p>"
                          if s.get("key") in ("missing", "error") else "") + "</div>")
        if ready and missing and not st["running"]:
            out.append(f"<form method=post action=/comparar/leer class=box>{self.hidden(h.sess['csrf'])}"
                       f"<p>{ui_text.n(missing, 'vacante decidida sin lectura', 'vacantes decididas sin lectura')} de encaje. Al pulsar, la app lee tu clave del "
                       f"Llavero y envía a <b>{e(company)}</b> la descripción de cada una y tus cuatro listas "
                       f"({e(cost)} en total, dentro de tu presupuesto diario). No se envía tu CV, "
                       "contactos, notas ni grabaciones.</p><button class=p>Leer con el modelo</button></form>")
        sep = [("Sistema actual", report["current"]), ("Evaluación de Claude", report["new"])]
        out.append("<div class=box><h2>Qué tan bien separa cada sistema</h2>"
                   "<p class=hint>100 de 100 significa que todo lo que postulaste quedó por encima de lo que descartaste. "
                   "50 de 100 equivale al azar. Compara también el puntaje promedio de ambos grupos y cuántas decisiones respeta cada sistema.</p>"
                   "<table class=review-table><caption>Comparación de sistemas</caption><thead><tr><th>Sistema</th><th>Separación</th><th>Postuladas</th><th>Descartadas</th>"
                   "<th>Pasan</th><th>Se detienen</th></tr></thead><tbody>"
                   + "".join(_metrics_row(label, m) for label, m in sep) + "</tbody></table></div>")
        rows = []
        per_page = 12
        pages = max(1, (len(report["roles"]) + per_page - 1) // per_page)
        try:
            page = max(1, min(pages, int(h.q.get("pagina", "1"))))
        except ValueError:
            page = 1
        for r in report["roles"][(page - 1) * per_page:page * per_page]:
            k = urllib.parse.quote(r["key"], safe="")
            note = "; ".join(r["failed"]) or ("" if r["new"] else STATUS_ES.get(r["status"], r["status"]))
            rows.append(f'<tr><td data-label="Decisión">{e(OUTCOME_ES[r["outcome"]])}</td>'
                        f'<td data-label="Vacante"><a href="/vacante?k={k}">{e(r["title"] or "Sin título")}</a>'
                        f'<br><span class=hint>{e(r["company"] or "")}</span></td>'
                        f'{_cell(r["current"], "Actual")}{_cell(r["new"], "Evaluación")}'
                        f'<td data-label="Observaciones">{e(note)}</td></tr>')
        out.append('<div class=box><h2>Vacante por vacante</h2><table class=review-table><caption>Tus decisiones y los puntajes</caption><thead><tr><th>Decisión</th><th>Vacante</th>'
                   '<th>Actual</th><th>Evaluación</th><th>Observaciones</th></tr></thead><tbody>' + ''.join(rows)
                   + '</tbody></table>' + f'<p>Página {page} de {pages} · {len(report["roles"])} vacantes</p>'
                   + (f'<a class=btn href="/comparar?pagina={page - 1}">Anterior</a> ' if page > 1 else '')
                   + (f'<a class=btn href="/comparar?pagina={page + 1}">Siguiente</a>' if page < pages else '') + '</div>')
        out.append("<div class=box><h3>Limitaciones</h3><ul>"
                   + "".join(f"<li>{e(x)}</li>" for x in report["limitations"]) + "</ul></div>")
        h.page("/comparar", "Comparar con mis decisiones", "".join(out))

    def read(self, h, form):
        if not second_reader.laboratory():
            return h._redirect("/ajustes")
        rows = _decided()
        if not rows:
            h._flash("err", "No hay vacantes decididas con descripción que leer.")
        elif self.run.start(rows, triage.load_profiles(), second_reader.Caller(lock=self.lock)):
            h._flash("ok", f"Leyendo {ui_text.n(len(rows), 'vacante decidida', 'vacantes decididas')}; las que ya tienen lectura no se vuelven a "
                           "pedir.")
        else:
            h._flash("err", "Ya hay una lectura en curso.")
        h._redirect("/comparar")
