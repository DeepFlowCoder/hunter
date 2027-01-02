"""The evaluation in the app: the lists form, the role's breakdown, and /comparar.

The comparison page reads the pipeline read-only and the evaluation cache. Only the
explicit «Leer con el modelo» POST buys readings, for roles already decided in
Decidir, in a background thread through second_reader.Caller: with a key it is read
there, after that confirmation, and the daily money budget applies; with the
person's plan no key is read and the plan's own daily cap applies.
"""
import copy
import datetime
import html
import re
import threading
import unicodedata
import urllib.parse

from tooling import ui_text
from tooling.ui_base import DIM_ES, REC_ES

from tooling import (bank, claude_code, discover, evaluator, failures, fit_compare, pipeline_db, providers,
                     role_fit, second_reader, triage)

from tooling import rutas

PART_ES = {"role": "Rol", "strengths": "Fortalezas", "learning": "Aprendizaje"}
LIST_LABEL = {"do": "Lo que quieres hacer", "avoid": "Lo que quieres evitar", "strengths": "Tus fortalezas",
              "learn": "Lo que quieres aprender"}
FILTER_ES = {"geography": "Ubicación", "salary": "Sueldo mínimo", "disqualifiers": "Descalificadores"}
STATE_ES = {"pass": "pasa", "fail": "no pasa", "unknown": "sin confirmar", "inactive": "sin configurar"}
STATUS_ES = {
    "no_lists": "Este perfil no tiene sus listas de encaje (Lo que busco): cuenta el sistema actual de reglas.",
    "pending": "Sin lectura de encaje todavía: se pide en la próxima búsqueda si hay una clave o tu suscripción y presupuesto. "
               "Mientras, cuenta el sistema actual de reglas.",
    "too_long": "La descripción es demasiado larga y no se envía cortada: cuenta el sistema actual de reglas.",
    "no_evidence": "Ningún criterio de la lectura citó la vacante tal cual: cuenta el sistema actual de reglas.",
    "unreachable": "Ningún perfil pasa los filtros de lugar y sueldo: no hay nada que leer.",
    "off": "La evaluación está apagada (Ajustes → Claude y gastos): cuentan las reglas por palabras clave.",
}
OUTCOME_ES = {"applied": "Postulaste", "skipped": "Descartaste", "hold": "En pausa", "other": "Otra"}
FIELDS = tuple(f"fit_{name}" for name in role_fit.LISTS)
NUMBER_LABEL = {"fit_w_role": "Peso del rol", "fit_w_strengths": "Peso de fortalezas",
                "fit_w_learning": "Peso del aprendizaje", "fit_ideal": "Punto ideal de novedad (%)"}


def e(value):
    return html.escape(str(value if value is not None else ""), quote=True)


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


def lists_nudge(prof):
    """The warning under the lists when «casi todo» of a list is typed and nothing is marked with *."""
    p = role_fit.prefs(prof)
    wide = [LIST_LABEL[name].lower() for name in ("do", "strengths")
            if len(p[name]) > 6 and not any(top for _, top in p[name])]
    return (f"<p class=warn>Marcaste casi todo en {e(' y '.join(wide))} y nada con *: "
            f"{'esas listas separan' if len(wide) > 1 else 'esa lista separa'} poco entre vacantes. Marca con * "
            "tus tres principales.</p>" if wide else "")


LISTS_HINT = ("Una por línea. Se envían tal cual a Claude, que las usa para calificar Rol, Fortalezas y Aprendizaje en "
              "cada vacante; lo que marques con * se envía como «principal» y pesa más.")


def weights_html(prof, f, num):
    """The weights and the ideal share of new work, the fine part of the evaluation: they live under «Afinar la
    calificación»; `num` is the page's own field helper."""
    top = evaluator.maxima(prof)
    return (f"<h3 style=\"margin:16px 0 0\">Pesos y punto ideal</h3>"
            f"<div class=grid3>{num('fit_w_role', NUMBER_LABEL['fit_w_role'])}"
            f"{num('fit_w_strengths', NUMBER_LABEL['fit_w_strengths'])}"
            f"{num('fit_w_learning', NUMBER_LABEL['fit_w_learning'])}</div>"
            f"<div class=grid3>{num('fit_ideal', NUMBER_LABEL['fit_ideal'])}</div>"
            "<p class=hint>Los pesos reparten los 70 puntos de Rol, Fortalezas y Aprendizaje; Nivel y Sector valen 15 "
            f"cada uno. Con los pesos que guardaste, el máximo de Rol es {top['role']:g}, el de Fortalezas "
            f"{top['strengths']:g} y el de Aprendizaje {top['learning']:g}. Cambiarlos hace que la siguiente búsqueda "
            "relea las vacantes. El punto ideal es el porcentaje de trabajo nuevo que quieres: Claude lo usa para calificar Aprendizaje.</p>"
            f"<label><input type=checkbox name=fit_todos value=1{' checked' if f.get('fit_todos') else ''} "
            "style=\"width:auto\"> Usar estas listas, pesos y punto ideal en todos mis perfiles</label>")


# ---------- a scored role ----------
def _fit(res):
    return res.get("fit") or {}


WHO = {"anthropic": "por Claude", "claude_plan": "por Claude (tu suscripción)", "deepseek": "por DeepSeek",
       "local": "en tu Mac"}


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


def source_text(res, key=None):
    """Where the score came from: «Leída por Claude · 3 dic» or the quiet «Puntaje por reglas»."""
    fit = _fit(res)
    status = fit.get("status")
    if status == "filtered" and fit.get("source") == "evaluator":  # Claude read it and a quoted «no» left it at 0
        met = fit.get("met")
        why = f"descartada por «{met[0]['name']}»" if met else "no pasa tu lugar o tu sueldo"
        return f"Leída {WHO.get((res.get('fit_reading') or {}).get('provider') or '', 'por el modelo')} · {why}"
    if status == "ok":
        reading = res.get("fit_reading") or {}
        who = WHO.get(reading.get("provider") or "", f"por {reading.get('provider') or 'el modelo'}")
        when = _when(reading.get("created"))
        return f"Leída {who}" + (f" · {when}" if when else "")
    if not status:
        return "Puntaje por reglas"
    return "Puntaje por reglas"


def chip(res, key=None):
    return source_text(res, key)


def source_short(res):
    """The score's source in a few words, for the line under a verdict: «por reglas» or «leída por Claude»."""
    fit = _fit(res)
    if fit.get("status") == "ok" or (fit.get("status") == "filtered" and fit.get("source") == "evaluator"):
        reading = res.get("fit_reading") or {}
        return "leída " + WHO.get(reading.get("provider") or "", f"por {reading.get('provider') or 'el modelo'}")
    return "por reglas"


def _failed(fit):
    return [c for c in fit.get("filters") or [] if c["state"] == "fail"]


def why(res):
    """What a fit verdict adds under its criteria: the filters it fails, or how much of the work is new. None
    for a score by the rules."""
    fit = _fit(res)
    if fit.get("status") == "filtered":
        return "".join(f"<p class=warn>No pasa el filtro de {e(FILTER_ES[c['name']])}: {e(say_detail(c['detail']))}.</p>"
                       for c in _failed(fit))
    if fit.get("status") != "ok":
        return None
    return "<p class=hint>Confirma las frases citadas antes de postular.</p>"


# The filters' diagnostics are written in English by triage (they travel in logs and tests); the screens say them in words.
_DETAIL_ES = (
    (re.compile(r"^'(.*)' is not in the profile's places$"), lambda m: f"{m[1]} no está entre los lugares de este perfil"),
    (re.compile(r"^remote \('(.*)'\) without a place from the profile$"),
     lambda m: f"es remota («{m[1]}») y no nombra un lugar de este perfil"),
    (re.compile(r"^the posting publishes no location$"), lambda m: "la vacante no publica un lugar"),
    (re.compile(r"^no places in the profile$"), lambda m: "este perfil no tiene lugares"),
    (re.compile(r"^matched '(.*)'$"), lambda m: f"coincide con {m[1]}"),
    (re.compile(r"^no salary published$"), lambda m: "la vacante no publica sueldo"),
    (re.compile(r"^no minimum salary in the profile$"), lambda m: "este perfil no tiene sueldo mínimo"),
    (re.compile(r"^salary not comparable with the minimum .*$"),
     lambda m: "el sueldo no se puede comparar con tu mínimo: falta la moneda o el periodo"),
    (re.compile(r"^salary \[(.*)\] \(mid (.*)\) below the minimum (.*)$"),
     lambda m: f"el sueldo publicado ({m[1]}, a la mitad {m[2]}) queda bajo tu mínimo de {m[3]}"),
    (re.compile(r"^salary \[(.*)\] \(mid (.*)\) at or above the minimum (.*)$"),
     lambda m: f"el sueldo publicado ({m[1]}, a la mitad {m[2]}) llega a tu mínimo de {m[3]}"),
)


def say_detail(detail):
    """A filter's diagnostic as a sentence: «CDMX no está entre los lugares de este perfil». Text that is not one of
    triage's diagnostics (the person's own disqualifier words) comes back as it was."""
    for pattern, words in _DETAIL_ES:
        found = pattern.match(str(detail))
        if found:
            return words(found)
    return str(detail)


def say_failed(entry):
    """«Ubicación: CDMX no está entre…» for a `fit_compare` failed-filter entry written «name: detail»."""
    name, _, detail = entry.partition(": ")
    return f"{FILTER_ES.get(name, name)}: {say_detail(detail)}" if detail else entry


UNKNOWN_ES = {"geography": "la vacante no da un lugar que esté entre los tuyos",
              "salary": "la vacante no publica sueldo", "disqualifiers": "sin confirmar"}
FAILED_ES = {"geography": "el lugar de la vacante no está entre los tuyos",
             "salary": "el sueldo publicado queda bajo tu mínimo"}


def _filter_items(fit):
    out = []
    for c in fit.get("filters") or []:
        name = FILTER_ES[c["name"]]
        if c["state"] == "fail":
            why = FAILED_ES.get(c["name"]) or say_detail(c["detail"])
            out.append({"rank": 5, "text": f"No pasa el filtro de {name}" + (f": {why}" if why else ""),
                        "brief": f"no pasa el filtro de {name.lower()}", "quote": ""})
        elif c["state"] == "unknown":
            out.append({"rank": 1, "text": f"{name}: sin confirmar ({UNKNOWN_ES[c['name']]})",
                        "brief": f"{name.lower()} sin confirmar", "quote": ""})
    return out


def _weakest_rule(res):
    fr, mx = res.get("fractions") or {}, res.get("dim_max") or {}
    dims = [k for k in DIM_ES if mx.get(k)]
    if not dims:
        return []
    weak = min(dims, key=lambda k: fr.get(k, 0) / mx[k])
    share = f"{100 * fr.get(weak, 0) / mx[weak]:.0f}\u00a0%"
    return [{"rank": 0, "quote": "", "text": f"Lo más flojo según las reglas: {DIM_ES[weak].lower()} ({share} de lo posible)",
             "brief": f"lo más flojo según las reglas es {DIM_ES[weak].lower()}"}]


def _criterion_items(fit):
    """What counts against the role in an evaluation: low levels with their quote, and claims that did not verify."""
    out = []
    for name, c in fit["criteria"].items():
        if c["counted"] and c["level"] == "bajo":
            rank = 3 if name == "role" else 2
            out.append({"rank": rank, "quote": c["quote"], "text": f"{evaluator.CRITERION_ES[name]} bajo: {c['why']}",
                        "brief": f"{evaluator.CRITERION_ES[name].lower()} bajo: {c['why'].rstrip('.')}",
                        "label": f"{evaluator.CRITERION_ES[name].lower()} bajo"})
    for d in fit.get("dropped") or []:
        out.append({"rank": 1, "quote": "", "text": f"{evaluator.CRITERION_ES[d['criterion']]}: el modelo la calificó "
                                                    f"{d['level']} pero {d['problem']}; cuenta 0",
                    "brief": f"{evaluator.CRITERION_ES[d['criterion']].lower()} sin cita verificada",
                    "label": f"{evaluator.CRITERION_ES[d['criterion']].lower()} sin cita verificada"})
    if fit.get("confidence") == "baja":
        out.append({"rank": 1, "quote": "", "text": "El modelo dijo que la vacante era poco clara; revisa la descripción",
                    "brief": "lectura poco segura", "label": "lectura poco segura"})
    return out


def against(res):
    """What counts against the role, strongest first, built by code from the verified reading.

    -> {"reading": bool, "items": [{"text", "brief", "quote"}]}. Without a reading the items come from the rules
    (their weakest dimension), and `reading` is False so the page says so.
    """
    fit = _fit(res)
    if fit.get("status") == "ok":
        items = _criterion_items(fit) + _filter_items(fit)
        reading = True
    else:
        items = _filter_items(fit) + _weakest_rule(res)
        reading = False
    return {"reading": reading, "items": sorted(items, key=lambda i: -i["rank"])}


def against_html(res):
    found = against(res)
    if found["items"]:
        body = "<ul>" + "".join(
            f"<li>{e(i['text'])}" + (f"<br><span class=hint>Cita de la vacante: «{e(i['quote'])}»</span>"
                                     if i["quote"] else "") + "</li>" for i in found["items"]) + "</ul>"
    else:
        body = "<p>La lectura no encontró nada en contra.</p>"
    note = ("" if found["reading"] else
            "<p class=hint>Sin lectura del modelo por encaje: esto sale de las reglas por palabras clave.</p>")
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
    nudge = ("<p class=warn>Tu perfil no tiene listas todavía: Rol, Fortalezas y Aprendizaje se calificaron con los puestos, habilidades y sectores de tu perfil. "
             "Escríbelas en Lo que busco.</p>" if fit.get("no_lists") else "")
    out = [f"<section class=box><h2>Cómo leyó la vacante</h2>{nudge}<ul>{''.join(rows)}</ul>"
           f"<p class=hint>Seguridad de la lectura: {e(fit.get('confidence', ''))}.</p></section>"]
    if fit.get("dropped"):
        out.append("<p class=warn>Descartadas, no cuentan:</p><ul>" + "".join(
            f"<li>{e(evaluator.CRITERION_ES[d['criterion']])} {e(d['level'])} · «{e(d['quote'])}» · {e(d['problem'])}</li>"
            for d in fit["dropped"]) + "</ul>")
    return "".join(out)


def quotes(res):
    """The posting lines a verified reading counted, to mark in the description."""
    fit = _fit(res)
    return [c["quote"] for c in fit["criteria"].values() if c["counted"] and c["quote"]] if fit.get("status") == "ok" else []


def _filters_html(fit):
    return "<ul>" + "".join(
        f"<li>{e(FILTER_ES[c['name']])}: <b>{e(STATE_ES[c['state']])}</b>"
        + (f" <span class=hint>· {e(say_detail(c['detail']))}</span>" if c["detail"] else "") + "</li>"
        for c in fit.get("filters") or []) + "</ul>"


def breakdown_html(res, *, unavailable=""):
    """The role page's «Por qué este puntaje» when a score has an evaluation, or None when it has none.
    `unavailable` is second_reader.unavailable's sentence: why no model can read the role now."""
    fit = _fit(res)
    status = fit.get("status")
    if not status:
        return None
    if status == "off":
        return f"<p class=warn>{e(STATUS_ES['off'])}</p>"
    head = "<p style=\"margin:8px 0 0\"><b>Filtros</b></p>" + _filters_html(fit)
    if status == "filtered":
        return (head + "".join(f"<p class=warn>No pasa el filtro de {e(FILTER_ES[c['name']])}: puntaje 0, "
                               "Claude leyó la vacante y su cita lo confirma.</p>" for c in _failed(fit)))
    if status != "ok":
        message = STATUS_ES.get(status, STATUS_ES["pending"])
        if status == "pending" and unavailable:
            message = f"{unavailable} Mientras, cuenta el sistema actual de reglas (ver Claude y gastos)."
        return head + f"<p class=warn>Evaluación no disponible. {e(message)}</p>"
    return head


# ---------- /comparar ----------
class Run:
    """One background reading of the decided roles at a time; status lives in memory for the page."""

    def __init__(self):
        self.thread = None
        self.status = {"running": False, "done": 0, "total": 0, "finished": "", "summary": None, "error": ""}

    def start(self, rows, profiles, caller, sel=None):
        if self.thread and self.thread.is_alive():
            return False
        self.status = {"running": True, "done": 0, "total": len(rows), "finished": "", "summary": None, "error": ""}
        self.thread = threading.Thread(target=self._run, args=(rows, profiles, caller, sel), daemon=True)
        self.thread.start()
        return True

    def _run(self, rows, profiles, caller, sel=None):
        try:
            for row in rows:
                fit_compare.score_role(row, profiles, caller, sel=sel)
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
    def routes(self):
        return [
            rutas.Route("GET", "/comparar", self.show),
            rutas.Route("POST", "/comparar/leer", self.read),
            rutas.Route("POST", "/comparar/retador", self.read_challenger),
        ]

    def __init__(self, lock, hidden, run):
        self.lock, self.hidden, self.run = lock, hidden, run

    def show(self, h):
        if not second_reader.laboratory():
            return h._redirect("/ajustes")
        profiles = triage.load_profiles()
        sel = second_reader.selection("calificacion")
        chal = second_reader.challenger()
        report = fit_compare.evaluate(_decided(), profiles, models=[sel] + ([chal] if chal != sel else []))
        out_models = report["models"]
        company = providers.PROVIDERS[sel["provider"]]["company"]
        missing = sum(1 for r in report["roles"] if r["status"] == "pending")
        each = providers.estimate("calificacion", sel["provider"], sel["model"])
        cost = ui_text.money(each * missing if each is not None else None)
        out = ["<h1>Comparar con mis decisiones</h1><p class=sub>Cómo califica cada sistema las vacantes que ya "
               "decidiste en Decidir: lo que postulaste contra lo que descartaste. Mide la evaluación de Claude con tus "
               "decisiones y no cambia ninguna calificación.</p>"
               "<p class=hint>Tus listas están en <a href=/perfil#encaje>Lo que busco › Encaje por rol</a> y el interruptor de "
               "la evaluación en <a href=/ajustes/claude>Claude y gastos</a>.</p>"]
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
        if missing and not st["running"]:
            sent = ("la descripción de cada una y, de tus perfiles, los puestos, niveles, habilidades, sectores, listas "
                    "(lo que marcas con * va como «principal»), punto ideal de trabajo nuevo, "
                    "descalificadores y los puntos máximos de cada criterio (nunca tu lugar ni tu sueldo mínimo)")
            if sel["provider"] == "claude_plan" and claude_code.QUOTA_BLOCK:
                how = None
            elif sel["provider"] == "claude_plan":
                how = (f"la app pide cada lectura a tu propio Claude con tu suscripción, y <b>{e(company)}</b> la recibe: no lee "
                       f"ninguna clave, no gasta de tu presupuesto diario y cuenta para tu límite diario de lecturas del plan. "
                       f"Le envía {sent}")
            else:
                how = (f"la app lee tu clave del Llavero y envía a <b>{e(company)}</b> {sent} ({e(cost)} en total, "
                       "dentro de tu presupuesto diario)")
            count = ui_text.n(missing, 'vacante decidida sin lectura', 'vacantes decididas sin lectura')
            if how is None:  # no button to a dead end: the program is refused until the account can be verified
                out.append(f"<div class=box><p>{count}.</p><p class=warn>{e(claude_code.QUOTA_BLOCK)}</p></div>")
            else:
                out.append(f"<form method=post action=/comparar/leer class=box>{self.hidden(h.sess['csrf'])}"
                           f"<p>{count}. Al pulsar, {how}. No se envía tu CV, contactos, notas ni grabaciones.</p>"
                           "<button class=p>Leer con el modelo</button></form>")
        if len(out_models) > 1:
            out.append(self._challenger_box(h, sel, out_models[1]))
        sep = [("Sistema actual", report["current"]), ("Evaluación de Claude", report["new"])]
        sep += [(f"{providers.CATALOG.get(m['model'], {}).get('name', m['model'])} "
                 f"({'elegido' if i == 0 else 'retador'})", m["metrics"]) for i, m in enumerate(out_models)]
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
            note = "; ".join(say_failed(x) for x in r["failed"]) or ("" if r["new"] else STATUS_ES.get(r["status"], r["status"]))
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

    def _challenger_box(self, h, sel, entry):
        """The second button: reads the decided roles with the challenger, with the person's key and daily budget."""
        model = entry["model"]
        name = providers.CATALOG.get(model, {}).get("name", model)
        options = "".join(
            f"<option value={e(m)}{' selected' if m == model else ''}>{e(providers.CATALOG.get(m, {}).get('name', m))}</option>"
            for m in providers.PROVIDERS["anthropic"]["models"]
            if providers.offers("anthropic", m, "calificacion") and m != sel["model"])
        pending = entry["pending"]
        head = ("<h2>Leer con otro modelo</h2><p class=hint>Mide si otro modelo califica mejor tus decisiones. Sus lecturas "
                "se guardan aparte y nunca cuentan para el puntaje de una vacante: las pantallas siguen leyendo solo el "
                "modelo que elegiste para calificar.</p>")
        if not pending:
            return f"<div class=box>{head}<p>{e(name)} ya leyó todas las vacantes decididas con descripción.</p></div>"
        each = providers.estimate("calificacion", "anthropic", model)
        cost = ui_text.money(each * pending if each is not None else None)
        sent = ("la descripción de cada una y, de tus perfiles, los puestos, niveles, habilidades, sectores, listas, punto "
                "ideal de trabajo nuevo, descalificadores y los puntos máximos de cada criterio (nunca tu lugar ni tu "
                "sueldo mínimo)")
        count = ui_text.n(pending, 'vacante decidida sin lectura', 'vacantes decididas sin lectura')
        return (f"<form method=post action=/comparar/retador class=box>{self.hidden(h.sess['csrf'])}{head}"
                f"<label>Modelo retador <select name=retador>{options}</select></label>"
                f"<p>{count} con ese modelo. Al pulsar, la app lee tu clave del Llavero y envía a "
                f"<b>{e(providers.PROVIDERS['anthropic']['company'])}</b> {sent} ({e(cost)} en total, dentro de tu "
                "presupuesto diario). Una lectura por vacante; las ya guardadas no se piden otra vez. No se envía tu CV, "
                "contactos, notas ni grabaciones.</p><button class=p>Leer con el retador</button></form>")

    def read_challenger(self, h, form):
        if not second_reader.laboratory():
            return h._redirect("/ajustes")
        try:
            second_reader.set_challenger(form.get("retador", ""))
        except ValueError as error:
            h._flash("err", str(error))
            return h._redirect("/comparar")
        chal, rows = second_reader.challenger(), _decided()
        if chal == second_reader.selection("calificacion"):
            h._flash("err", "Elige un modelo distinto del que califica hoy.")
        elif not rows:
            h._flash("err", "No hay vacantes decididas con descripción que leer.")
        else:
            caller = second_reader.Caller(lock=self.lock)
            caller.provider, caller.model = chal["provider"], chal["model"]
            if self.run.start(rows, triage.load_profiles(), caller, sel=chal):
                h._flash("ok", f"Leyendo {ui_text.n(len(rows), 'vacante decidida', 'vacantes decididas')} con el retador; las que ya "
                               "tienen lectura no se vuelven a pedir.")
            else:
                h._flash("err", "Ya hay una lectura en curso.")
        h._redirect("/comparar")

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
