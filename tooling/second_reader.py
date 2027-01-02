"""Shared model settings, spend controls, transport and caches. Writers need the shared lock.

The evaluator owns vacancy scoring; this module owns the services it shares with drafting, coaching, interview
preparation and Hunter's voice. Transport and keys stay in the providers layer. Every budgeted call is reserved before
the network and its tokens go to an append-only log. Only a Caller may spend; page views read caches. A truncated,
refused or malformed answer saves no reading.
"""
import datetime as dt
import contextlib
import hashlib
import json
import math
import secrets
import os
import random
import time
from pathlib import Path

from tooling import claude_code, discover, failures, interview_coach as coach, providers, state_file
from tooling.process_lock import ProcessLock

DIR = Path(os.environ.get("SECOND_READER_DIR") or os.path.join(discover.ROOT, "data", "segundo_lector"))
FACTORY_MODEL = "claude-haiku-5-5"  # what ships; the environment variable only overrides it locally
MODEL = os.environ.get("SECOND_READER_MODEL", FACTORY_MODEL)
MAX_JD = 20_000
MIN_QUOTE_WORDS = 3
KEEP = 10  # cached answers kept per role
DEFAULT_DAILY_USD = 1.0
MAX_OUTPUT_TOKENS = 8000
# Calls that spend the daily money budget. The two retired reading labels stay so their earlier spend still counts.
BUDGET_VIAS = ("segundo_lector", "preparacion", "encaje", "evaluador", "extraer", "asistente",
               "caso_cv", "caso_nota", "caso_respuestas",  # the three caso_*: tooling/caso.py's steps
               "negociacion", "correo", "formulario")
# The person's own Claude plan costs no money, so its evaluations are held back by a count a day instead: one reading
# takes about 16 s of the plan's included limit, which Hunter cannot read.
PLAN_DAILY_READINGS = 40
_budget_locks = {}
# The price table, with its verification sources and dates, lives in providers.
# Review it whenever changing a model; unknown prices block new budgeted calls.
PRICES = providers.PRICES

def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


# ---------- switch and key status (estado.json) ----------
def _state():
    return state_file.read(DIR / "estado.json", {})


def _state_for_write():
    """The state for a writer: a file that fails to parse is moved aside and a fresh one starts."""
    return state_file.read_for_write(DIR / "estado.json", {})


def _shown_state():
    """The state for a read-only view: an unreadable file shows as empty, and no page writes it."""
    try:
        return _state()
    except state_file.Unreadable:
        return {}


def _save_state(**changes):
    state_file.update(DIR / "estado.json", changes, ensure_ascii=False, indent=2, sort_keys=True)


def laboratory():
    """UI visibility only; never enables the experimental scoring system."""
    return _shown_state().get("laboratory") is True


def set_laboratory(on):
    _save_state(laboratory=bool(on))


def enabled(state=None):
    """On unless the person turned it off in Mi perfil; calling still needs a key."""
    state = _shown_state() if state is None else state
    # «Encaje por rol» was a second switch: someone who had it on keeps the evaluation on after the update
    return state.get("enabled") is not False or state.get("encaje") is True


def set_enabled(on):
    _save_state(enabled=bool(on), encaje=False)


def confirmed_account():
    """The identity of the Claude account the person confirmed has extra usage off ('' when none). The state key is still
    «copiloto», where the retired tab kept it, so nobody confirms again after the update; its other keys are ignored."""
    return (_shown_state().get("copiloto") or {}).get("account", "")


def set_confirmed_account(account):
    """Ajustes → Claude y gastos, «Tu plan de Claude»: the one confirmation every Claude-plan send needs ('' forgets it)."""
    _save_state(copiloto={"account": account, "extra_off": bool(account), "at": dt.datetime.now().isoformat(timespec="seconds")})


def key_status(provider="anthropic"):
    """("ok" | "missing" | "error" | None, when) from the last time a Caller needed the key."""
    state = _shown_state()
    if provider == "anthropic":
        return state.get("key"), state.get("key_checked_at", "")
    return state.get(f"key_{provider}"), state.get(f"key_{provider}_checked_at", "")


def key_missing(provider):
    """The last use found no usable key and none was saved from the app since."""
    state, checked = key_status(provider)
    saved = key_saved_at(provider)
    return state in ("missing", "error") and not (saved and saved >= checked)


PLAN_PAUSED = "Tu plan de Claude está en pausa: Hunter no puede comprobar que use solo el límite incluido de tu plan."


def _no_key(provider, state):
    short = providers.PROVIDERS[provider]["short"]
    return (f"Falta tu clave de {short} en el Llavero." if state == "missing"
            else f"No pude leer tu clave de {short} del Llavero.")


def unavailable(use="calificacion"):
    """Why the model chosen for `use` cannot read right now, as one sentence for the person, or "" when nothing the
    app knows stops it. Taken from what is recorded, never from the Keychain: a key no call has looked for yet stops
    nothing, because the next call looks for it."""
    provider = selection(use)["provider"]
    if not providers.uses_key(provider):
        return PLAN_PAUSED if claude_code.QUOTA_BLOCK else ""
    return _no_key(provider, key_status(provider)[0]) if key_missing(provider) else ""


def key_saved(provider, at=None):
    """Record that a key was saved from the app (or cleared); the key itself stays in the Keychain."""
    _save_state(**{f"key_{provider}_saved_at": at if at is not None
                   else dt.datetime.now().isoformat(timespec="seconds")})


def key_saved_at(provider):
    return _shown_state().get(f"key_{provider}_saved_at") or ""


# ---------- model selection per use (Mi perfil) ----------
_FIXED = {"perfil": "claude-haiku-5-5", "asistente": "claude-haiku-5-5", "cv": "claude-opus-5-5", "negociacion": "claude-sonnet-5-5",
          "correo": "claude-haiku-5-5", "formulario": "claude-haiku-5-5"}


def default_model(use):
    """The Anthropic model a use runs with until the person picks another (the environment override included)."""
    return _FIXED.get(use) or (MODEL if use == "calificacion" else coach.rec.MODEL)


def factory_model(use):
    """The model Hunter ships for a use, ignoring any environment override; the picker marks this one «De fábrica»."""
    return _FIXED.get(use) or (FACTORY_MODEL if use == "calificacion" else coach.rec.FACTORY_MODEL)


def selection(use, state=None):
    """Effective {"provider", "model"} for one use: the Mi perfil choice, else the env/default model."""
    fallback = {"provider": "anthropic", "model": default_model(use)}
    saved = ((_shown_state() if state is None else state).get("modelos") or {}).get(use) or {}
    if providers.known(saved.get("provider"), saved.get("model")) and providers.offers(saved["provider"], saved["model"], use):
        # The effort a measured choice was saved with travels in the selection, so the draft's call sends it.
        return {"provider": saved["provider"], "model": saved["model"],
                **({"effort": saved["effort"]} if saved.get("effort") in providers.EFFORT_CHOICES else {})}
    return fallback


def challenger():
    """The model /comparar reads the decided roles with besides the chosen one: the person's pick, else Opus 5.6.
    Its readings are cached under its own id and never count for a score."""
    saved = _shown_state().get("retador")
    if providers.known("anthropic", saved) and providers.offers("anthropic", saved, "calificacion"):
        return {"provider": "anthropic", "model": saved}
    return {"provider": "anthropic", "model": "claude-opus-5-6"}


def set_challenger(model):
    if not providers.known("anthropic", model) or not providers.offers("anthropic", model, "calificacion"):
        raise ValueError("Ese modelo no está en el catálogo; elige uno de la lista.")
    _state_for_write()
    _save_state(retador=model)


def strict_selection(use):
    """Selection for a path that may send text: an unreadable estado.json refuses instead of defaulting."""
    return selection(use, state=_state())


def saved_choice(use):
    """True when estado.json holds a model choice for `use`; an unreadable file shows none."""
    return bool((_shown_state().get("modelos") or {}).get(use))


def credit(use):
    """Who reads or receives the text of `use` right now: «Claude» or «DeepSeek»."""
    return providers.credit(selection(use)["provider"])


def recipient(use):
    """The company that receives the text of `use` right now, as «Anthropic» or «DeepSeek»."""
    return providers.PROVIDERS[selection(use)["provider"]]["short"]


def set_selection(use, provider, model, effort=None):
    """Save the model chosen for `use`; `effort` (one of providers.EFFORT_CHOICES) is kept only by a choice the
    model comparison measured with it. Any other save, the picker's included, clears it."""
    if use not in providers.USES:
        raise ValueError("Ese uso no tiene selector de modelo.")
    if not providers.known(provider, model):
        raise ValueError("Ese modelo no está en el catálogo; elige uno de la lista.")
    if not providers.offers(provider, model, use):
        raise ValueError("Esa opción todavía no sirve para este uso; elige otra.")
    state = _state_for_write()
    modelos = dict(state.get("modelos") or {})
    if effort is not None and effort not in providers.EFFORT_CHOICES:
        raise ValueError("Ese esfuerzo no está disponible.")
    modelos[use] = {"provider": provider, "model": model, **({"effort": effort} if effort else {})}
    _save_state(modelos=modelos)


# ---------- CV generator settings (Ajustes → Claude y gastos) ----------
CV_PAGES = (1, 2, 3)
CV_INSTRUCTIONS_MAX = 4000


def _cv_settings(saved):
    saved = saved or {}
    pages = saved.get("pages")
    text = lambda key: saved[key] if isinstance(saved.get(key), str) and saved[key].strip() else None
    return {"pages": pages if pages in CV_PAGES else 2, "instructions": text("instructions"),
            "previous": text("previous")}


def cv_config():
    """{"pages", "instructions", "previous"}: instructions is None while Hunter's default stands."""
    return _cv_settings(_shown_state().get("cv"))


def set_cv_config(pages, instructions, default):
    """Save the target pages and the instructions; None or Hunter's `default` text restores the default.

    The effective text being replaced is kept once as `previous`, so a bad edit is never lost.
    """
    try:
        pages = int(pages)
    except (TypeError, ValueError):
        pages = 0
    if pages not in CV_PAGES:
        raise ValueError("Las páginas meta van de 1 a 3.")
    text = None if instructions is None else instructions.strip()
    if text is not None and (not text or len(text) > CV_INSTRUCTIONS_MAX):
        raise ValueError(f"Escribe instrucciones de hasta {CV_INSTRUCTIONS_MAX} caracteres, o restaura las de Hunter.")
    if text == default.strip():
        text = None
    current = _cv_settings(_state_for_write().get("cv"))
    previous = current["previous"]
    if (text or default.strip()) != (current["instructions"] or default.strip()):
        previous = current["instructions"] or default.strip()
    _save_state(cv={"pages": pages, "instructions": text, "previous": previous})


# ---------- spend (uso.jsonl: one line per call, never rewritten) ----------
def _log_usage(usage, model, ok, error=None, *, via, elapsed_ms=0, budget_day=None,
               provider=None):
    line = {"at": dt.datetime.now().isoformat(timespec="seconds"), "model": model, "ok": ok,
            "via": via, "elapsed_ms": elapsed_ms,
            "input_tokens": int(usage.get("input_tokens") or 0),
            "output_tokens": int(usage.get("output_tokens") or 0)}
    for name in providers.CACHE_FIELDS:  # only on calls that wrote or read Anthropic's prompt cache
        if int(usage.get(name) or 0):
            line[name] = int(usage[name])
    if provider:
        line["provider"] = provider
    if error:
        line["error"] = error
    if budget_day:
        line["budget_day"] = budget_day
    DIR.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd = os.open(DIR / "uso.jsonl", os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
    with os.fdopen(fd, "a", encoding="utf-8") as f:
        f.write(json.dumps(line, sort_keys=True) + "\n")


PLAN_TIMEOUT = claude_code.TIMEOUT


def code_failure(via, exc):
    """`exc` left a transport or the plan program as neither of the errors they say a failed send with (the APIError a
    transport makes of whatever the provider sends, the claude_code.Failed of the program's runner), so it is Hunter's
    own code failing before any answer existed, such as an argument the callee requires and the caller does not send.
    Its traceback goes to the private failure log; the APIError returned lets the caller fall back as after any failed
    send, never as after an answer it rejected."""
    failures.record(f"model call {via}", exc)
    return coach.APIError("internal", "La falla quedó anotada en el registro de Hunter.")


def ask_plan(text, system, schema, model, *, via, timeout):
    """One send through the person's own Claude plan with no lookups -> the program's answer text, still unchecked.
    Raises claude_code.Failed when the program could not answer and code_failure's APIError for any other exception."""
    try:
        return claude_code.ask_plain(text, system, schema, model, account=confirmed_account(), timeout=timeout)
    except claude_code.Failed:
        raise
    except Exception as exc:
        raise code_failure(via, exc) from None


def plan_readings_today():
    """Sends through the person's plan today, whatever their use and failed ones included: each used some of their
    limit. A launch Hunter itself refused (plan_blocked) never reached the program and counts for nothing."""
    day = dt.date.today().isoformat()
    return sum(1 for e in _usage_entries() if e.get("provider") == "claude_plan" and e.get("budget_day") == day
               and (e.get("error") or {}).get("kind") != "plan_blocked")


def _budget_lock():
    return _budget_locks.setdefault(str(DIR), ProcessLock(str(DIR / "cupo.lock")))


def _budget_state():
    return state_file.read(DIR / "cupo.json", {})


def _save_budget(saved):
    state_file.write(DIR / "cupo.json", json.dumps(saved, sort_keys=True))


def set_daily_budget(value):
    try:
        limit = float(value)
        if not math.isfinite(limit) or limit < 0 or round(limit, 2) != limit:
            raise ValueError
    except (ValueError, TypeError, OverflowError):
        raise ValueError("Escribe un presupuesto en USD de cero o más, con hasta dos decimales.") from None
    with _budget_lock():
        state_file.update(DIR / "cupo.json", {"limit_usd": limit}, sort_keys=True)


def _usage_entries():
    try:
        lines = (DIR / "uso.jsonl").read_text(encoding="utf-8").splitlines()
    except OSError:
        return
    for raw in lines:
        try:
            entry = json.loads(raw)
            if isinstance(entry, dict):
                yield entry
        except ValueError:
            continue


def shown_usage():
    """daily_usage for a read-only page: an unreadable budget file shows as empty, never as a free limit."""
    try:
        return daily_usage()
    except state_file.Unreadable:
        return {"day": dt.date.today().isoformat(), "calls": 0, "usd": 0.0, "reserved_usd": 0.0,
                "limit_usd": 0.0, "unpriced": False, "pending": {}, "unreadable": True}


def daily_usage():
    """Today's budgeted token estimate (BUDGET_VIAS), plus conservative in-flight reservations."""
    day, saved = dt.date.today().isoformat(), _budget_state()
    spent, calls, unpriced = 0.0, 0, False
    for entry in _usage_entries():
        # the person's plan spends no money: its sends never price, and never leave the day "unpriced"
        if (entry.get("budget_day", str(entry.get("at", ""))[:10]) != day or entry.get("provider") == "claude_plan"
                or entry.get("via", "segundo_lector") not in BUDGET_VIAS):
            continue
        if not {"input_tokens", "output_tokens"} <= entry.keys():
            continue
        try:
            cost = providers.cost(entry.get("model"), entry)
        except (ValueError, TypeError):
            continue
        calls += 1
        if cost is None:
            unpriced = True
        else:
            spent += cost
    reservations = saved.get("reserved", {}) if saved.get("day") == day else {}
    return {"day": day, "calls": calls, "usd": spent, "reserved_usd": sum(reservations.values()),
            "limit_usd": saved.get("limit_usd", DEFAULT_DAILY_USD), "unpriced": unpriced,
            "pending": saved.get("pending", {})}


def reservation_estimate(text, model=None, *, system, schema, max_output=MAX_OUTPUT_TOKENS, cached=False):
    """Conservative US$ bound of one budgeted call, or None for an unpriced model.

    The byte bound includes system/schema plus framing allowance; one UTF-8
    byte per input token deliberately overestimates, and the output is the
    full max_output ceiling. A `cached` call may write all of its input to
    the prompt cache, so its input is bounded at the cache-write rate.
    """
    model = model or MODEL
    price = PRICES.get(model)
    if not price:
        return None
    rate = max(price[0], providers.CACHE_PRICES.get(model, (2 * price[0],))[0]) if cached else price[0]
    input_bound = len((system + text + json.dumps(schema)).encode("utf-8")) + 4096
    return (input_bound * rate + max_output * price[1]) / 1e6


def _reserve_call(text, model=None, *, system, schema, max_output=MAX_OUTPUT_TOKENS):
    # Reserve before network, settle from reported tokens afterwards.
    # Unpriced models fail closed.
    estimate = reservation_estimate(text, model, system=system, schema=schema, max_output=max_output)
    if estimate is None:
        return None, "unpriced"
    return reserve_usd(estimate)


def reserve_usd(estimate):
    """-> (token, None) once `estimate` US$ is held against today's budget, else (None, "budget"|"unpriced"|
    "unreadable"). The holder releases the token with _release_call after logging what it spent."""
    with _budget_lock():
        try:
            state_file.read(DIR / "estado.json", {})
            budget = daily_usage()
            saved = _budget_state()
        except state_file.Unreadable:
            return None, "unreadable"  # fail closed: no call on a state or budget that cannot be read
        if budget["unpriced"]:
            return None, "unpriced"
        if budget["usd"] + budget["reserved_usd"] + estimate > budget["limit_usd"] + 1e-12:
            return None, "budget"
        reserved = saved.get("reserved", {}) if saved.get("day") == budget["day"] else {}
        token = budget["day"] + ":" + secrets.token_hex(12)
        _save_budget({**saved, "day": budget["day"], "reserved": {**reserved, token: estimate}})
        return token, None


def _release_call(token):
    with _budget_lock():
        try:
            saved = _budget_state()
        except state_file.Unreadable:
            return
        saved.get("reserved", {}).pop(token, None)
        try:
            _save_budget(saved)
        except state_file.Unreadable:
            return


def budget_pending(key, reason):
    """Only digests and reasons, never posting text or personal metadata."""
    with _budget_lock():
        try:
            saved = _budget_state()
        except state_file.Unreadable:
            return
        pending = saved.get("pending", {})
        if reason:
            pending[digest(key)] = reason
        else:
            pending.pop(digest(key), None)
        _save_budget({**saved, "pending": pending})


def pending_reason(key):
    """Why this role's reading is waiting ("budget", "unpriced" or "unreadable"), or None."""
    try:
        _state()
        saved = _budget_state()
    except state_file.Unreadable:
        return "unreadable"
    return saved.get("pending", {}).get(digest(key))


def typical_seconds(via, model):
    """Median seconds of the successful calls of `via` on `model` in uso.jsonl, or None with none."""
    secs = sorted(e.get("elapsed_ms", 0) / 1000 for e in _usage_entries()
                  if e.get("ok") and e.get("model") == model and e.get("via") in (via, via + "_manual")
                  and e.get("elapsed_ms"))
    return secs[len(secs) // 2] if secs else None


def retain_pending(keys):
    with _budget_lock():
        try:
            saved = _budget_state()
        except state_file.Unreadable:
            return
        active = {digest(key) for key in keys}
        _save_budget({**saved, "pending": {k: v for k, v in saved.get("pending", {}).items() if k in active}})


def last_error():
    """Latest failed call, even after a later success; no key reads on views."""
    return _shown_state().get("last_error")


def error_message(error):
    """Plain-language explanation plus the safe API detail for diagnosis."""
    detail = ": ".join(str(x) for x in (error.get("status"), error.get("type"), error.get("message")) if x)
    return f"{error_explanation(error)} Por ahora cuenta el puntaje de reglas. {detail}"


def error_explanation(error):
    """What went wrong with a failed call, in one or two plain sentences."""
    status = error.get("status")
    company = error.get("company") or "Anthropic"
    # `company` is the provider's short name (APIError.details); like providers.credit, Anthropic's answers are Claude's.
    service = "Claude" if company == "Anthropic" else company
    return {
        400: f"{company} rechazó la petición. Revisa el modelo y el formato.",
        401: f"{company} rechazó la clave. Revisa tu clave en el Llavero.",
        402: f"Tu cuenta {company} no tiene saldo suficiente.",
        403: "La clave no tiene permiso para usar este modelo.",
        429: f"{company} limitó las consultas. Intenta más tarde.",
        503: f"{company} está saturado. Intenta más tarde.",
        529: f"{company} está saturado. Intenta más tarde.",
    }.get(status, {"timeout": f"{company} tardó demasiado en responder.",
                   "network": f"No pude conectar con {company}. Revisa tu conexión.",
                   "invalid_response": f"La respuesta de {service} no se pudo usar.",
                   "internal": "Hunter falló antes de recibir la lectura."}.get(error.get("kind"),
                          f"No pude completar la lectura de {service}."))


def month_usage(month=None):
    """Calls, tokens and estimated US$ for one month ("YYYY-MM", default this one)."""
    month = month or dt.date.today().strftime("%Y-%m")
    out = {"month": month, "calls": 0, "failed": 0, "input_tokens": 0, "output_tokens": 0, "usd": 0.0,
           "unpriced": []}
    try:
        lines = (DIR / "uso.jsonl").read_text(encoding="utf-8").splitlines()
    except OSError:
        return out
    for raw in lines:
        try:
            entry = json.loads(raw)
            if not str(entry["at"]).startswith(month):
                continue
            tokens_in, tokens_out = int(entry["input_tokens"]), int(entry["output_tokens"])
        except (ValueError, KeyError, TypeError):
            continue
        out["calls"] += 1
        out["failed"] += not entry.get("ok")
        out["input_tokens"] += tokens_in
        out["output_tokens"] += tokens_out
        try:
            cost = providers.cost(entry.get("model"), entry)
        except (ValueError, TypeError):
            cost = None
        if cost is not None:
            out["usd"] += cost
        elif entry.get("provider") != "claude_plan" and entry.get("model") not in out["unpriced"]:
            out["unpriced"].append(entry.get("model"))
    return out


# ---------- what leaves the Mac ----------
def vacancy(company, title, location, jd_text):
    """The job text exactly as it is sent, and as every quote is checked against."""
    body = (jd_text or "").split("\n---\n", 1)[-1].strip()
    return f"Empresa: {company or ''}\nPuesto: {title or ''}\nUbicación: {location or 'no publicada'}\n\n{body}"


def profiles_hash(profiles):
    return digest(json.dumps([[name, prof] for name, prof in profiles], sort_keys=True, ensure_ascii=False,
                             default=str))


# ---------- the answer ----------
def _text(value, limit):
    if not isinstance(value, str):
        raise ValueError("bad")
    return value.strip()[:limit]


# ---------- cache (evaluacion/<role>.json by default) ----------
def _role_file(key, sub="evaluacion"):
    return DIR / sub / (digest(key)[:32] + ".json")


def _entries(key, sub="evaluacion"):
    try:
        data = json.loads(_role_file(key, sub).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    if not isinstance(data, dict) or data.get("key") != key or not isinstance(data.get("entries"), list):
        return []
    return [e for e in data["entries"] if isinstance(e, dict)]


def cache_state(key):
    """Everything a cache-only score of this role reads besides its arguments.

    The saved switches and model choice (estado.json) and this role's cached evaluation, as raw bytes:
    a page-view memo keyed on them (app_core.score_row) can never serve a reading that a save, a fresh answer,
    a switch or a model change replaced.
    """
    out = []
    for path in (DIR / "estado.json", _role_file(key)):
        try:
            out.append(path.read_bytes())
        except OSError:
            out.append(None)
    return tuple(out)


def _store(key, entry, sub="evaluacion"):
    entries = [e for e in _entries(key, sub) if e.get("id") != entry["id"]] + [entry]
    state_file.write(_role_file(key, sub), json.dumps({"key": key, "entries": entries[-KEEP:]},
                                                      ensure_ascii=False, indent=2))


def _rejected(provider):
    """The error of an answer that failed the Mac's own check, credited to `provider`: error_explanation names it."""
    return coach._provider_error("invalid_response", "El modelo devolvió una lectura inválida.", provider).details


UNANSWERED = {"unreadable": "No pude leer el archivo de estado de Hunter, así que no llamé al modelo.",
              "budget": "El tope diario de gasto ya se usó.",
              "unpriced": "La app no tiene precio para este modelo y no gasta en él.",
              "plan_blocked": PLAN_PAUSED}


class Caller:
    """The only path that spends money: reads the key at most once, then asks the chosen model."""

    def __init__(self, keychain=None, api=None, *, timeout=30, lock=None, automatic=False,
                 sleep=time.sleep, jitter=random.random):
        self.keychain, self.api = keychain, api
        self.key, self.key_state = None, None
        self.key_state_saved = False
        self.calls = self.failed = 0
        self.consecutive_failed = 0
        self.timeout = timeout
        self.lock = lock if lock is not None else contextlib.nullcontext()
        self.automatic, self.sleep, self.jitter = automatic, sleep, jitter
        self.budget_reason = None
        self.error = None  # this caller's latest failed call; last_error() is shared with every other caller
        try:
            sel = selection("calificacion", state=_state())
            self.state_error = False
        except state_file.Unreadable:
            sel = selection("calificacion", state={})
            self.state_error = True
        self.provider, self.model = sel["provider"], sel["model"]

    def _key(self):
        # The Keychain can wait on a system dialog: this read runs outside any lock, and its outcome is
        # persisted separately under the lock.
        if self.key_state is None:
            try:
                self.key, self.key_state = providers.api_key(self.provider, self.keychain), "ok"
            except coach.NoKey:
                self.key_state = "missing"
            except ValueError:
                self.key_state = "error"
        return self.key

    def _record_key_state(self):
        """Persist the first key read's outcome; a state write, so callers run it under the lock."""
        if self.key_state is None or self.key_state_saved:
            return
        self.key_state_saved = True
        when = dt.datetime.now().isoformat(timespec="seconds")
        try:
            _save_state(**{f"key_{self.provider}": self.key_state, f"key_{self.provider}_checked_at": when,
                           **({"key": self.key_state, "key_checked_at": when}
                              if self.provider == "anthropic" else {})})
        except state_file.Unreadable:
            pass  # the state file is left untouched; the call's outcome is not lost

    def ask(self, text, names, *, system, schema, validate, via):
        """Run one caller-owned request shape through the shared budget, key, retry and failure controls."""
        self.budget_reason = None
        if self.state_error:
            self.budget_reason = "unreadable"
            return None
        if self.consecutive_failed >= 2:
            return None
        if not providers.uses_key(self.provider):
            return self._ask_plan(text, names, system, schema, validate, via)
        answer = None
        for attempt in range(3 if self.automatic else 1):
            with self.lock:
                reservation, self.budget_reason = self._reserve(text, system, schema)
                if reservation is None:
                    return None
            try:
                key = self._key()
            except Exception:
                with self.lock:
                    self._release(reservation)
                raise
            with self.lock:
                self._record_key_state()
                if not key:
                    self._release(reservation)
                    return None
            self.calls += 1
            usage, error = {}, None
            started = time.monotonic()
            try:
                answer = validate(self._send(text, key, usage, system=system, schema=schema, via=via), names)
            except coach.APIError as exc:
                error = exc.details
            except (ValueError, KeyError, TypeError):
                error = _rejected(self.provider)
            finally:
                with self.lock, _budget_lock():
                    # Log before releasing, so another process cannot spend
                    # between settlement and token accounting.
                    _log_usage(usage, self.model, answer is not None, error,
                               via=via, provider=self.provider,
                               elapsed_ms=round((time.monotonic() - started) * 1000),
                               budget_day=reservation[:10])
                    self._release(reservation)
                    if error:
                        try:
                            _save_state(last_error={**error, "at": dt.datetime.now().isoformat(timespec="seconds")})
                        except state_file.Unreadable:
                            pass
            if error:
                self.failed += 1
                self.consecutive_failed += 1
                self.error = error
            else:
                self.consecutive_failed = 0
            retryable = error is not None and (error.get("status") in (429, 529) or error.get("kind") == "timeout")
            if error is None or not self.automatic or not retryable or attempt == 2 or self.consecutive_failed >= 2:
                break
            # 1–2s then 2–3s. Retry-After is honored only within a bounded
            # 30s wait; a longer request stays pending until the next run.
            retry_after = error.get("retry_after", 0)
            if retry_after > 30:
                break
            self.sleep(max(2 ** attempt + self.jitter(), retry_after))
        return answer

    def _send(self, text, key, usage, *, system, schema, via):
        """The transport call alone -> the answer text, still unchecked; every failure leaves as an APIError."""
        try:
            # provider is passed only off the default path, so an api wrapper
            # around call_api (the Anthropic transport) keeps its signature.
            extra = {"provider": self.provider} if self.provider != "anthropic" else {}
            return (self.api or providers.call)(text, key, system=system, max_tokens=MAX_OUTPUT_TOKENS,
                                                schema=schema, timeout=self.timeout, model=self.model,
                                                usage=usage, **extra)
        except coach.APIError:
            raise
        except Exception as exc:
            raise code_failure(via, exc) from None

    def _ask_plan(self, text, names, system, schema, validate, via):
        """The same reading through the person's own Claude plan: no key and no money, so no reservation; the daily count
        and the person's confirmation about extra usage (Ajustes → Claude y gastos) stand in for the budget."""
        if plan_readings_today() >= PLAN_DAILY_READINGS:
            self.budget_reason = "plan_cap"
            return None
        answer, error, started = None, None, time.monotonic()
        self.calls += 1
        try:
            answer = validate(ask_plan(text, system, schema, self.model, via=via, timeout=PLAN_TIMEOUT), names)
        except claude_code.Failed as exc:  # says what to do in the person's words
            blocked = str(exc) == claude_code.refused()
            error = {"kind": "plan_blocked" if blocked else "plan", "message": str(exc)}
            self.budget_reason = "plan_blocked" if blocked else "plan_unavailable"
        except coach.APIError as exc:  # code_failure's: the traceback is in the failure log
            error = exc.details
            self.budget_reason = "plan_unavailable"
        except (ValueError, KeyError, TypeError):
            error = _rejected(self.provider)
            self.budget_reason = "plan_unavailable"
        finally:
            with self.lock:
                _log_usage({}, self.model, answer is not None, error, via=via,
                           provider=self.provider, elapsed_ms=round((time.monotonic() - started) * 1000),
                           budget_day=dt.date.today().isoformat())
                if error:
                    try:
                        _save_state(last_error={**error, "at": dt.datetime.now().isoformat(timespec="seconds")})
                    except state_file.Unreadable:
                        pass
        if error:
            self.failed += 1
            self.consecutive_failed += 1
            self.error = error
        else:
            self.consecutive_failed = 0
        return answer

    def unanswered(self):
        """Why the latest ask returned no answer, as one or two sentences for the person."""
        reason = self.budget_reason
        if reason == "plan_cap":
            return f"Ya se usaron las {PLAN_DAILY_READINGS} lecturas de hoy con tu plan de Claude."
        if reason in UNANSWERED:
            return UNANSWERED[reason]
        if self.key_state in ("missing", "error"):
            return _no_key(self.provider, self.key_state)
        if self.error:
            # claude_code.Failed already says what to do in the person's words
            return self.error["message"] if self.error.get("kind") == "plan" else error_explanation(self.error)
        return "El modelo no respondió."

    def _reserve(self, text, system, schema):
        return _reserve_call(text, self.model, system=system, schema=schema)

    def _release(self, reservation):
        _release_call(reservation)

    def summary(self):
        return {"calls": self.calls, "failed": self.failed, "key": self.key_state}
