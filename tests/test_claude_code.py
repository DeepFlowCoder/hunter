"""The Claude plan as a provider (approved plan: hunter-copiloto-pestana): Hunter launches the person's own unmodified
`claude -p` with every built-in tool off and only its own lookups, never reads or limits its sign-in, and answers the
program's lookups from inside its own process. Every test runs a stand-in program: no network, no model, no session."""
import json
import os
import urllib.error
import urllib.request

import pytest

from tooling import claude_code, providers
from tests import claude_standin


@pytest.fixture
def program(tmp_path, monkeypatch):
    path = claude_standin.install(tmp_path)
    log = tmp_path / "launches.jsonl"
    monkeypatch.setattr(claude_code, "executable", lambda: path)
    monkeypatch.setenv("STANDIN_LOG", str(log))
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)

    def script(**kwargs):
        monkeypatch.setenv("STANDIN_SCRIPT", json.dumps(kwargs))
    script()
    return type("Program", (), {"script": staticmethod(script), "launches": staticmethod(lambda: claude_standin.read_log(log))})


def _post(url, secret, body):
    request = urllib.request.Request(url, json.dumps(body).encode(), {"Content-Type": "application/json",
                                                                     "Authorization": f"Bearer {secret}"})
    return json.load(urllib.request.urlopen(request))


def test_the_launch_turns_every_built_in_tool_off_and_names_only_hunters_lookups(program):
    program.script(answer="Listo.")
    called = []
    tools = [{"name": "counts", "description": "d", "inputSchema": {"type": "object"}}]
    with claude_code.ToolServer(tools, lambda name, args: called.append(name) or "ok") as server:
        text = claude_code.run("PREGUNTA", "SISTEMA", "sonnet", server.url, server.secret, ["counts"])
    (launch,) = program.launches()
    argv = launch["argv"]
    assert text == "Listo." and launch["stdin"] == "PREGUNTA"
    assert argv[0] == "-p" and argv[argv.index("--tools") + 1] == "" and argv[argv.index("--setting-sources") + 1] == ""
    for flag in ("--strict-mcp-config", "--no-session-persistence", "--disable-slash-commands"):
        assert flag in argv
    assert argv[argv.index("--model") + 1] == "sonnet"
    assert argv[argv.index("--allowedTools") + 1] == "mcp__hunter__counts"
    assert argv[argv.index("--system-prompt") + 1] == "SISTEMA"
    assert launch["config"]["mcpServers"]["hunter"]["url"].startswith("http://127.0.0.1:")
    assert server.secret not in " ".join(argv)  # the secret goes through a private file, never the process list
    assert not os.path.exists(argv[argv.index("--mcp-config") + 1])  # and the file is gone after the answer


def test_it_never_asks_for_a_key_or_limits_how_the_program_signs_in(program, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test-not-real")
    program.script(answer="Listo.")
    with claude_code.ToolServer([], lambda name, args: "") as server:
        claude_code.run("p", "s", "haiku", server.url, server.secret, [])
    assert program.launches()[0]["env_has_key"]  # the environment goes through as it is: no key is added or removed


@pytest.mark.parametrize("model", ["fable", "claude-sonnet-5-5", "", "opus "])
def test_only_the_plans_aliases_are_launched_never_fable(model):
    with pytest.raises(claude_code.Failed, match="no se usa con tu plan"):
        claude_code.command("claude", model, "mcp.json", [], "s")
    assert providers.PROVIDERS["claude_plan"]["models"] == ["sonnet", "opus", "haiku"]


def test_the_server_answers_only_with_the_secret_and_serves_the_lookups(program):
    tools = [{"name": "counts", "description": "d", "inputSchema": {"type": "object"}}]

    def call(name, args):
        if name == "boom":
            raise ValueError("Ya hiciste 8 consultas.")
        return f"{name}:{args.get('x')}"
    with claude_code.ToolServer(tools, call) as server:
        assert server.url.startswith("http://127.0.0.1:")
        with pytest.raises(urllib.error.HTTPError) as denied:
            _post(server.url, "not-the-secret", {"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
        assert denied.value.code == 401
        assert _post(server.url, server.secret, {"jsonrpc": "2.0", "id": 1, "method": "tools/list"})["result"]["tools"] == tools
        ok = _post(server.url, server.secret, {"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                                               "params": {"name": "counts", "arguments": {"x": "1"}}})["result"]
        assert ok == {"content": [{"type": "text", "text": "counts:1"}], "isError": False}
        refused = _post(server.url, server.secret, {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                                                    "params": {"name": "boom"}})["result"]
        assert refused["isError"] and "8 consultas" in refused["content"][0]["text"]
    with pytest.raises(urllib.error.URLError):
        _post(server.url, server.secret, {"jsonrpc": "2.0", "id": 4, "method": "ping"})  # closed with the question


def test_status_tells_installed_and_signed_in_without_calling_the_model(program, monkeypatch):
    assert claude_code.status() == {"installed": True, "signed_in": True,
                                    "detail": "Claude Code está instalado y con sesión."}
    program.script(signed_in=False)
    assert claude_code.status()["signed_in"] is False and "inicia sesión" in claude_code.status()["detail"]
    assert program.launches() == []  # `auth status` never reaches the stand-in's model path
    monkeypatch.setattr(claude_code, "executable", lambda: None)
    assert claude_code.status()["installed"] is False and "claude.com/claude-code" in claude_code.status()["detail"]
    with pytest.raises(claude_code.Failed, match="No encuentro Claude Code"):
        claude_code.run("p", "s", "sonnet", "http://127.0.0.1:1/mcp", "x", [])


def test_a_program_that_fails_or_hangs_says_what_to_do_and_leaves_nothing_behind(program):
    program.script(exit=1)
    with pytest.raises(claude_code.Failed, match="no pudo contestar"):
        claude_code.run("p", "s", "sonnet", "http://127.0.0.1:1/mcp", "x", [])
    program.script(sleep=5)
    with pytest.raises(claude_code.Failed, match="más de dos minutos"):
        claude_code.run("p", "s", "sonnet", "http://127.0.0.1:1/mcp", "x", [], timeout=1)
