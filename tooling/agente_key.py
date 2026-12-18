"""Tu copiloto with a key: the same lookups as the plan engine, driven by a small tool loop over Anthropic or DeepSeek.

The model never sees the person's files: it names a lookup, Hunter runs it in this process (`agente.Tools`, the same
object the plan engine serves) and returns its text, at most `agente.MAX_LOOKUPS` per question and `MAX_CALLS` calls
to the provider, the last one with tools off so a question always ends in text. Before the first call the worst
case of the whole loop is reserved against the daily budget (`via: "asistente"`); each call logs its real tokens and
the reservation is released at the end. The key is read only after that, and only for a provider the person
confirmed (`agente.key_consent`). Everything the model received is kept in `thread` and `tools.received`, as with
the plan, and the answer goes through the same `copiloto.verify_free`.
"""
import time

try:
    import agente
    import claude_code
    import copiloto
    import interview_coach as coach
    import providers
    import second_reader as sr
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling import agente, claude_code, copiloto, interview_coach as coach, providers, second_reader as sr

MAX_CALLS = 6
MAX_OUTPUT = 2000  # tokens of one call, the model's own reasoning included
CALL_TIMEOUT = 60  # seconds of one call; the whole question still ends at claude_code.TIMEOUT


def tool_defs():
    return [{k: v for k, v in t.items() if k != "label"} for t in agente.TOOLS]


def reserve(prompt, model, lock):
    """-> the budget reservation covering every call of the loop at its worst: the first call carries only the prompt,
    each later one the prompt and every lookup text at its ceiling (all returned by the first reply), each call's output
    at its ceiling. A bound, not a forecast: with Opus it can exceed the default daily budget, and then the person
    raises it. Raises `claude_code.Failed` when the budget does not allow it or the model has no known price."""
    carried = prompt * MAX_CALLS + "x" * (agente.MAX_LOOKUPS * agente.MAX_TEXT * (MAX_CALLS - 1))
    with lock:
        token, reason = sr._reserve_call(agente.SYSTEM * MAX_CALLS + carried, model, system="", schema=tool_defs(),
                                         max_output=MAX_OUTPUT * MAX_CALLS)
    if token is None:
        raise claude_code.Failed({"budget": "El presupuesto diario no alcanza para esta pregunta; puedes subirlo en "
                                            "Ajustes → Claude y gastos.",
                                  "unpriced": "Sin precio conocido para el modelo elegido o uno usado hoy; elige otro en "
                                              "Ajustes → Claude y gastos.",
                                  "unreadable": "No pude leer el archivo de estado; no llamé al modelo ni gasté nada."}[reason])
    return token


def _log(usage, model, provider, ok, error, started, reservation, lock):
    with lock, sr._budget_lock():
        sr._log_usage(usage, model, ok, error, via=agente.USE, provider=provider,
                      elapsed_ms=round((time.monotonic() - started) * 1000), budget_day=reservation[:10])


def run(tools, thread, question, today, sel, lock, keychain=None, api=None):
    """One question with a key: -> {"sentences", "dropped", "lookups", "sent"}; raises `claude_code.Failed`."""
    provider, model = sel["provider"], sel["model"]
    thread.live = []
    deadline = tools.deadline = time.monotonic() + claude_code.TIMEOUT
    tools.on_lookup = lambda name: thread.live.append(agente.LABEL_OF[name])
    text = agente.prompt(thread, question, today, tools.names)
    gate = agente.switch_gate(tools.allowed, claude_code.Failed)
    reservation = reserve(text, model, lock)
    try:
        try:
            key = providers.api_key(provider, keychain)
        except coach.NoKey:
            raise claude_code.Failed(f"Falta tu clave de {providers.PROVIDERS[provider]['company']} en el Llavero; "
                                     "guárdala en Ajustes → Claude y gastos.") from None
        except ValueError as exc:
            raise claude_code.Failed(str(exc)) from None
        thread.last_sent = text
        thread.launched += 1
        history, answer, send = [{"role": "user", "text": text}], "", api or providers.call_tools
        for step in range(MAX_CALLS):
            left = deadline - time.monotonic()
            if left <= 0:
                raise claude_code.Failed("Se acabó el tiempo de la pregunta; no hay más consultas.")
            with gate():  # checked right before the send: a switch-off lands before a call or after it
                pass
            usage, started = {}, time.monotonic()
            try:
                reply = send(history, tool_defs(), key, provider=provider, model=model, system=agente.SYSTEM,
                             max_tokens=MAX_OUTPUT, timeout=min(CALL_TIMEOUT, left), usage=usage,
                             last=step == MAX_CALLS - 1)
            except coach.APIError as exc:
                _log(usage, model, provider, False, exc.details, started, reservation, lock)
                raise claude_code.Failed(str(exc)) from None
            _log(usage, model, provider, True, None, started, reservation, lock)
            if not reply["calls"] or step == MAX_CALLS - 1:
                answer = reply["text"]
                break
            history.append({"role": "assistant", "raw": reply["raw"]})
            results = []
            for call in reply["calls"]:
                try:
                    results.append({"id": call["id"], "text": tools.call(call["name"], call["args"]), "error": False})
                except agente.Refusal as refusal:
                    results.append({"id": call["id"], "text": str(refusal), "error": True})
            history.append({"role": "tool", "results": results})
    finally:
        tools.close()
        with lock, sr._budget_lock():
            sr._release_call(reservation)
    sentences, dropped = copiloto.verify_free(answer, text + "\n" + tools.sent(), thread.labels.known())
    return {"sentences": sentences, "dropped": dropped, "lookups": [r["label"] for r in tools.received], "sent": text}
