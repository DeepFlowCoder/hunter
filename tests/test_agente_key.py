"""A tool loop with a key (approved plan: hunter-copiloto-clave): the two wire formats of a tool call (Anthropic and the
OpenAI-compatible one DeepSeek speaks), checked against recorded-shape replies through a fake opener, no network, and
the loop's spend guard (`agente_key.reserve`)."""
import io
import json
import threading
import urllib.error

import pytest

from tooling import agente_key, claude_code, interview_coach as coach, providers, second_reader as sr
from tests.support_providers import KEY

TOOLS = [{"name": "counts", "description": "Counts by stage.", "inputSchema": {"type": "object", "properties": {},
                                                                              "required": [], "additionalProperties": False}}]


def _response(payload):
    class Response(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False
    return Response(json.dumps(payload).encode())


def _opener(replies, sent):
    def opener(request, timeout):
        sent.append({"url": request.full_url, "headers": {k.lower(): v for k, v in request.header_items()},
                     "body": json.loads(request.data), "timeout": timeout})
        return _response(replies[len(sent) - 1])
    return opener


ANTHROPIC_TURN = {"stop_reason": "tool_use", "usage": {"input_tokens": 1200, "output_tokens": 340},
                  "content": [{"type": "thinking", "thinking": "", "signature": "sig-1"},
                              {"type": "text", "text": "Voy a mirar tus conteos."},
                              {"type": "tool_use", "id": "toolu_1", "name": "counts", "input": {}}]}


def test_anthropic_tool_step_sends_tools_in_its_own_format_and_hands_back_the_reply_untouched():
    sent = []
    opener = _opener([ANTHROPIC_TURN, {"stop_reason": "end_turn", "usage": {"input_tokens": 1500, "output_tokens": 90},
                                       "content": [{"type": "text", "text": "Vas bien."}]}], sent)
    usage = {}
    history = [{"role": "user", "text": "PREGUNTA ACTUAL\nCómo voy"}]
    first = providers.call_tools(history, TOOLS, KEY, opener, provider="anthropic", model="claude-sonnet-5-5",
                                 system="sistema", max_tokens=2000, usage=usage)
    request = sent[0]
    assert request["url"] == "https://api.anthropic.com/v1/messages" and request["headers"]["x-api-key"] == KEY
    assert request["body"]["tools"] == [{"name": "counts", "description": "Counts by stage.",
                                         "input_schema": TOOLS[0]["inputSchema"]}]
    assert request["body"]["system"] == "sistema" and "tool_choice" not in request["body"]
    assert set(request["body"]) == {"model", "max_tokens", "system", "messages", "tools"}  # no thinking or sampling settings
    assert first["calls"] == [{"id": "toolu_1", "name": "counts", "args": {}}] and first["text"] == "Voy a mirar tus conteos."
    assert usage == {"input_tokens": 1200, "output_tokens": 340}
    history += [{"role": "assistant", "raw": first["raw"]},
                {"role": "tool", "results": [{"id": "toolu_1", "text": "Postuladas: 3", "error": False}]}]
    second = providers.call_tools(history, TOOLS, KEY, opener, provider="anthropic", model="claude-sonnet-5-5",
                                  system="sistema", max_tokens=2000, last=True)
    messages = sent[1]["body"]["messages"]
    assert messages[1] == {"role": "assistant", "content": ANTHROPIC_TURN["content"]}  # the reasoning block goes back as received
    assert messages[2] == {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "toolu_1",
                                                         "content": "Postuladas: 3", "is_error": False}]}
    assert sent[1]["body"]["tool_choice"] == {"type": "none"} and second["calls"] == [] and second["text"] == "Vas bien."


def test_a_cut_or_refused_anthropic_step_is_an_error_not_a_partial_answer():
    for stop, sentence in (("max_tokens", "se cortó"), ("refusal", "rechazó contestar")):
        opener = _opener([{"stop_reason": stop, "content": [{"type": "text", "text": "Tenía 3 y"}]}], [])
        with pytest.raises(coach.APIError, match=sentence):
            providers.call_tools([{"role": "user", "text": "x"}], TOOLS, KEY, opener, provider="anthropic",
                                 model="claude-haiku-5-5", system="s", max_tokens=10)


DEEPSEEK_TURN = {"usage": {"prompt_tokens": 900, "completion_tokens": 120},
                 "choices": [{"finish_reason": "tool_calls", "message": {
                     "role": "assistant", "content": "", "reasoning_content": "pienso en los conteos",
                     "tool_calls": [{"id": "call_7", "type": "function",
                                     "function": {"name": "counts", "arguments": "{}"}}]}}]}


def test_deepseek_tool_step_uses_function_tools_and_returns_the_message_with_its_reasoning():
    sent = []
    opener = _opener([DEEPSEEK_TURN, {"usage": {"prompt_tokens": 1000, "completion_tokens": 30},
                                      "choices": [{"finish_reason": "stop", "message": {"role": "assistant",
                                                                                         "content": "Vas bien."}}]}], sent)
    usage = {}
    history = [{"role": "user", "text": "PREGUNTA ACTUAL\nCómo voy"}]
    first = providers.call_tools(history, TOOLS, KEY, opener, provider="deepseek", model="deepseek-v4-pro",
                                 system="sistema", max_tokens=2000, usage=usage)
    assert sent[0]["url"] == providers.DEEPSEEK_URL and sent[0]["headers"]["authorization"] == "Bearer " + KEY
    assert sent[0]["body"]["tools"] == [{"type": "function", "function": {
        "name": "counts", "description": "Counts by stage.", "parameters": TOOLS[0]["inputSchema"]}}]
    assert sent[0]["body"]["messages"][0] == {"role": "system", "content": "sistema"}
    assert first["calls"] == [{"id": "call_7", "name": "counts", "args": {}}]
    assert usage == {"input_tokens": 900, "output_tokens": 120}
    history += [{"role": "assistant", "raw": first["raw"]},
                {"role": "tool", "results": [{"id": "call_7", "text": "Postuladas: 3", "error": False}]}]
    second = providers.call_tools(history, TOOLS, KEY, opener, provider="deepseek", model="deepseek-v4-pro",
                                  system="sistema", max_tokens=2000, last=True)
    messages = sent[1]["body"]["messages"]
    assert messages[2] == DEEPSEEK_TURN["choices"][0]["message"]  # reasoning_content stays with its tool call
    assert messages[3] == {"role": "tool", "tool_call_id": "call_7", "content": "Postuladas: 3"}
    assert sent[1]["body"]["tool_choice"] == "none" and second["text"] == "Vas bien."


def test_a_tool_call_whose_arguments_are_not_json_is_run_with_no_arguments_not_with_guesses():
    turn = json.loads(json.dumps(DEEPSEEK_TURN))
    turn["choices"][0]["message"]["tool_calls"][0]["function"]["arguments"] = "{no json"
    got = providers.call_tools([{"role": "user", "text": "x"}], TOOLS, KEY, _opener([turn], []), provider="deepseek",
                               model="deepseek-flash", system="s", max_tokens=10)
    assert got["calls"][0]["args"] == {}


@pytest.mark.parametrize("provider,model,company", [("anthropic", "claude-haiku-5-5", "Anthropic"),
                                                    ("deepseek", "deepseek-flash", "DeepSeek")])
def test_a_rejected_step_names_the_company_and_never_echoes_the_key_or_the_question(provider, model, company):
    def opener(request, timeout):
        raise urllib.error.HTTPError(request.full_url, 401, "err", {}, io.BytesIO(json.dumps(
            {"error": {"type": "auth failed " + KEY, "message": "bad key " + KEY + " for question zafiro"}}).encode()))
    with pytest.raises(coach.APIError, match="rechazó la clave") as exc:
        providers.call_tools([{"role": "user", "text": "zafiro"}], TOOLS, KEY, opener, provider=provider, model=model,
                             system="s", max_tokens=10)
    assert KEY not in str(exc.value.details) and "zafiro" not in str(exc.value.details)
    assert company in str(exc.value)


def test_an_unknown_provider_is_refused_before_anything_is_built():
    with pytest.raises(ValueError, match="Proveedor desconocido"):
        providers.call_tools([{"role": "user", "text": "x"}], TOOLS, KEY, provider="otro", model="m", system="s",
                             max_tokens=10)


def test_a_loop_whose_worst_case_the_budget_cannot_cover_is_refused_and_a_covered_one_holds_it_until_released():
    """Policy: the whole loop's worst case is reserved against the daily money budget before any key is read."""
    lock = threading.RLock()
    sr.set_daily_budget("0.01")
    with pytest.raises(claude_code.Failed, match="presupuesto diario no alcanza"):
        agente_key.reserve("pregunta", "claude-haiku-5-5", lock, tools=TOOLS)
    assert sr.daily_usage()["reserved_usd"] == 0
    sr.set_daily_budget("5.00")
    token = agente_key.reserve("pregunta", "claude-haiku-5-5", lock, tools=TOOLS)
    assert sr.daily_usage()["reserved_usd"] > 0
    sr._release_call(token)
    assert sr.daily_usage()["reserved_usd"] == 0
