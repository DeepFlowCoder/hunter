"""The spend guard of a tool loop with a key (Anthropic or DeepSeek through `providers.call_tools`).

Before the first call, and before the key is read from the Keychain, the whole loop is reserved at its worst
(`reserve`): at most `MAX_CALLS` calls, every later one carrying the prompt and `MAX_LOOKUPS` lookup texts at
`MAX_TEXT` characters, each call's output at `MAX_OUTPUT`. The loop logs each call's real tokens and releases the
reservation at the end (second_reader).
"""
import json

from tooling import claude_code, second_reader as sr

MAX_CALLS = 6
MAX_OUTPUT = 2000  # tokens of one call, the model's own reasoning included
MAX_LOOKUPS = 8
MAX_TEXT = 6000  # characters of one lookup's text


def _bound(prompt, system, tools):
    """The text and tool schema one reservation pays for: every request resends the instructions, the prompt and the tool
    definitions, and later ones carry every lookup text at its ceiling."""
    carried = prompt * MAX_CALLS + "x" * (MAX_LOOKUPS * MAX_TEXT * (MAX_CALLS - 1))
    return system * MAX_CALLS + carried, list(tools) * MAX_CALLS


def capacity(prompt, system, tools):
    """UTF-8 bytes `reserve` pays for across the whole loop, the same count `second_reader.reservation_estimate` makes."""
    text, schema = _bound(prompt, system, tools)
    return len((text + json.dumps(schema)).encode("utf-8")) + 4096


def reserve(prompt, model, lock, *, system="", tools=()):
    """-> the budget reservation covering every call of the loop at its worst: the first call carries only the prompt,
    each later one the prompt and every lookup text at its ceiling (all returned by the first reply), each call's output
    at its ceiling. A bound, not a forecast: with Opus it can exceed the default daily budget, and then the person
    raises it. `tools` are the tool definitions every call sends. Raises `claude_code.Failed` when the budget does not
    allow it or the model has no known price."""
    text, schema = _bound(prompt, system, tools)
    with lock:
        token, reason = sr._reserve_call(text, model, system="", schema=schema, max_output=MAX_OUTPUT * MAX_CALLS)
    if token is None:
        assert reason is not None  # a refused reservation always names why
        raise claude_code.Failed({"budget": "El presupuesto diario no alcanza para esta pregunta; puedes subirlo en "
                                            "Ajustes → Claude y gastos.",
                                  "unpriced": "Sin precio conocido para el modelo elegido o uno usado hoy; elige otro en "
                                              "Ajustes → Claude y gastos.",
                                  "unreadable": "No pude leer el archivo de estado; no llamé al modelo ni gasté nada."}[reason])
    return token
