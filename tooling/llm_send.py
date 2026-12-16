"""One reviewed send for Hunter's «perfil» use (voice, «Armar mis listas», public profile) through any provider.

A key is read only for providers that use one; the person's own Claude plan goes through the unmodified program with an
MCP server that lists no tool (claude_code.py). Its own module so voz and survey_ai share it without importing each other."""
import json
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


class _NoTools(ValueError):
    pass


def _plan_send(text, sel, *, system, schema, validate, timeout):
    """Ask the person's own Claude plan with no lookups: the program gets an MCP server that lists no tool, so only
    the reviewed text reaches it. It has no schema flag, so the shape goes in the system prompt and `validate` checks it."""
    try:
        import agente
        import claude_code
    except ImportError:  # pragma: no cover - exercised when imported as a package
        from tooling import agente, claude_code

    def refuse(name, arguments):
        raise _NoTools("Sin consultas.")
    shaped = system + "\nResponde solo con un objeto JSON, sin texto fuera de él, que cumpla este esquema: " + json.dumps(schema)
    try:
        with claude_code.ToolServer([], refuse) as server:
            raw = claude_code.run(text, shaped, sel["model"], server.url, server.secret, [], timeout=timeout,
                                  account=agente.confirmed_account())
    except claude_code.Failed as exc:
        raise Unavailable(str(exc)) from None
    raw = raw.strip()
    if raw.startswith("```"):
        raw = raw.strip("`").removeprefix("json").strip()
    return validate(raw)


def send(text, sel, *, system, schema, validate, max_tokens, timeout, lock, api=None, keychain=None):
    """One reviewed send through the chosen provider -> `validate`'s result. A key is read only for providers that use
    one, after the caller's `check`; the plan's send is logged without tokens (it costs no money). Raises
    Unavailable with what to do."""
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
                sr._log_usage({}, sel["model"], ok, error, via=USE, provider=sel["provider"],
                              elapsed_ms=round((time.monotonic() - started) * 1000))
    try:
        key = providers.api_key(sel["provider"], keychain)
    except coach.NoKey:
        raise Unavailable(f"Falta tu clave de {sel['company']} en el Llavero; guárdala en Ajustes → Claude y gastos.") from None
    except ValueError:
        raise Unavailable(f"No pude leer tu clave de {sel['company']} del Llavero. No se envió texto.") from None
    try:
        return coach.logged_call(text, key, via=USE, lock=lock, api=api, system=system, max_tokens=max_tokens,
                                 schema=schema, timeout=timeout, provider=sel["provider"], model=sel["model"],
                                 validate=validate)
    except coach.APIError as exc:
        raise Unavailable(str(exc)) from None


