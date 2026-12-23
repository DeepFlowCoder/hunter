"""One reviewed send for a use that sends text and reads back a validated answer (the «perfil» use: voice, «Armar mis listas», public
profile; the «negociacion» use: counteroffer wording), through any provider.

A key is read only for providers that use one; the person's own Claude plan goes through the unmodified program with an
MCP server that lists no tool (claude_code.py). Its own module so voz and survey_ai share it without importing each other."""
import time

try:
    import interview_coach as coach
    import providers
    import second_reader as sr
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling import interview_coach as coach, providers, second_reader as sr

USE = "perfil"


class Unavailable(ValueError):
    """Hunter's voice cannot answer this time: the message says why and the fixed question carries on."""


def _plan_send(text, sel, *, system, schema, validate, timeout):
    """Ask the person's own Claude plan with no lookups (claude_code.ask_plain) and check the shape with `validate`."""
    try:
        import claude_code
    except ImportError:  # pragma: no cover - exercised when imported as a package
        from tooling import claude_code
    try:
        raw = claude_code.ask_plain(text, system, schema, sel["model"], account=sr.confirmed_account(), timeout=timeout)
    except claude_code.Failed as exc:
        raise Unavailable(str(exc)) from None
    return validate(raw)


def send(text, sel, *, system, schema, validate, max_tokens, timeout, lock, api=None, keychain=None, use=USE):
    """One reviewed send through the chosen provider -> `validate`'s result. A key is read only for providers that use
    one, after the caller's `check`; the plan's send is logged without tokens (it costs no money). Raises
    Unavailable with what to do."""
    try:
        sr._state()
    except sr.state_file.Unreadable as exc:
        raise Unavailable(str(exc)) from None
    if not providers.uses_key(sel["provider"]):
        ok, error, started = False, None, time.monotonic()
        try:
            out = _plan_send(text, sel, system=system, schema=schema, validate=validate, timeout=timeout)
            ok = True
            return out
        except Unavailable as exc:
            error = {"kind": "plan", "message": str(exc)}
            raise
        except (ValueError, KeyError, TypeError):
            error = {"kind": "invalid_response", "message": "El modelo devolvió una respuesta inválida."}
            raise Unavailable(error["message"]) from None
        finally:
            with lock:
                sr._log_usage({}, sel["model"], ok, error, via=use, provider=sel["provider"],
                              elapsed_ms=round((time.monotonic() - started) * 1000))
    # A use inside the daily money budget reserves its worst case before the key is read; the call settles it.
    reservation = None
    if use in sr.BUDGET_VIAS:
        with lock:
            reservation, reason = sr._reserve_call(text, sel["model"], system=system, schema=schema, max_output=max_tokens)
        if reservation is None:
            raise Unavailable({"budget": "El presupuesto diario no alcanza para este borrador; puedes subirlo en Ajustes → Claude y gastos.",
                               "unpriced": "Sin precio conocido para el modelo elegido o uno usado hoy; elige otro en Ajustes → Claude y gastos.",
                               "unreadable": "No pude leer el archivo de estado; no llamé al modelo ni gasté nada."}[reason or "unreadable"])
    try:
        key = providers.api_key(sel["provider"], keychain)
    except (coach.NoKey, ValueError) as exc:
        if reservation:
            with lock, sr._budget_lock():
                sr._release_call(reservation)
        if isinstance(exc, coach.NoKey):
            raise Unavailable(f"Falta tu clave de {sel['company']} en el Llavero; guárdala en Ajustes → Claude y gastos.") from None
        raise Unavailable(f"No pude leer tu clave de {sel['company']} del Llavero. No se envió texto.") from None
    try:
        return coach.logged_call(text, key, via=use, lock=lock, api=api, system=system, max_tokens=max_tokens,
                                 schema=schema, timeout=timeout, provider=sel["provider"], model=sel["model"],
                                 validate=validate, reservation=reservation)
    except coach.APIError as exc:
        raise Unavailable(str(exc)) from None
