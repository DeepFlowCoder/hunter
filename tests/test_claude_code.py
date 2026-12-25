"""The Claude plan as a provider (approved plan: hunter-copiloto-pestana): Hunter launches the person's own unmodified
`claude -p` with every built-in tool off and only its own lookups, never reads or limits its sign-in, and answers the
program's lookups from inside its own process. Every test runs a stand-in program: no network, no model, no session."""
import json
import os
import threading
import time
import urllib.error
import urllib.request

import pytest

from tooling import claude_code, providers
from tests import claude_standin

REAL_BLOCK = claude_code.QUOTA_BLOCK


@pytest.fixture
def program(tmp_path, monkeypatch):
    path = claude_standin.install(tmp_path)
    monkeypatch.setattr(claude_code, "QUOTA_BLOCK", "")  # the launch tests stand in for a program that can show its quota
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


def test_it_launches_with_the_environment_untouched_and_never_asks_for_a_key(program, monkeypatch):
    monkeypatch.setenv("HUNTER_TEST_MARKER", "kept")
    program.script(answer="Listo.")
    with claude_code.ToolServer([], lambda name, args: "") as server:
        claude_code.run("p", "s", "haiku", server.url, server.secret, [])
    (launch,) = program.launches()
    assert launch["env"]["HUNTER_TEST_MARKER"] == "kept" and not launch["env_has_key"]


@pytest.mark.parametrize("name", ["ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "CLAUDE_CODE_USE_BEDROCK",
                                  "ANTHROPIC_DEFAULT_SONNET_MODEL", "ANTHROPIC_MODEL"])
def test_a_billable_connection_or_an_alias_override_in_the_environment_stops_the_launch(program, monkeypatch, name):
    # Anthropic's documentation: `-p` uses an API key present in the environment even with a plan session.
    monkeypatch.setenv(name, "x")
    with claude_code.ToolServer([], lambda n, a: "") as server:
        with pytest.raises(claude_code.Failed, match=name):
            claude_code.run("p", "s", "sonnet", server.url, server.secret, [])
    assert program.launches() == []
    assert claude_code.blocked() and claude_code.status()["blocked"] == claude_code.blocked(
        auth={"loggedIn": True, "authMethod": "claude.ai", "apiProvider": "firstParty"})


def test_a_session_that_is_not_the_claude_ai_plan_is_not_used(program):
    program.script(auth={"authMethod": "apiKey"})
    assert "suscripción" in claude_code.status()["blocked"]
    program.script(auth={"authMethod": "claude.ai", "apiProvider": "bedrock"})
    assert claude_code.status()["blocked"]
    program.script(auth={"authMethod": "claude.ai", "apiProvider": "firstParty"})
    assert claude_code.status()["blocked"] == ""


def test_a_status_that_does_not_positively_say_claude_ai_is_never_enough_to_send(program):
    # `loggedIn` alone, a failed exit or an answer that is not a JSON object all leave the mode unknown.
    assert claude_code.blocked(auth={"loggedIn": True})
    program.script(auth={"authMethod": None, "apiProvider": None})
    assert claude_code.status()["blocked"]
    program.script(auth_exit=1)
    assert claude_code.status()["signed_in"] is False
    with claude_code.ToolServer([], lambda n, a: "") as server:
        with pytest.raises(claude_code.Failed, match="No pude confirmar"):
            claude_code.run("p", "s", "sonnet", server.url, server.secret, [])
    assert program.launches() == []


def test_the_mode_is_read_again_at_launch_not_taken_from_an_earlier_look(program):
    assert claude_code.status()["blocked"] == ""  # signed in with the plan when the person looked
    program.script(auth={"authMethod": "apiKey"})  # then they changed account
    with claude_code.ToolServer([], lambda n, a: "") as server:
        with pytest.raises(claude_code.Failed, match="suscripción"):
            claude_code.run("p", "s", "sonnet", server.url, server.secret, [])
    assert program.launches() == []


def test_on_launch_is_called_only_when_the_program_really_starts(program):
    seen = []
    program.script(answer="ok")
    with claude_code.ToolServer([], lambda n, a: "") as server:
        claude_code.run("p", "s", "sonnet", server.url, server.secret, [], on_launch=lambda: seen.append(1))
        program.script(auth={"authMethod": "apiKey"})
        with pytest.raises(claude_code.Failed):
            claude_code.run("p", "s", "sonnet", server.url, server.secret, [], on_launch=lambda: seen.append(2))
    assert seen == [1]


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


def test_the_server_listens_without_asking_the_resolver_for_the_host_name(monkeypatch):
    # Bug: the bind went through http.server, which calls socket.getfqdn. On a hosted macOS runner the first such
    # lookup in a process stalls about 35 s, so a question there waited that long before the program even started.
    def resolver_asked(*_):
        raise AssertionError("the tool server asked the resolver for the host name")
    monkeypatch.setattr("socket.getfqdn", resolver_asked)
    with claude_code.ToolServer([], lambda n, a: "") as server:
        assert _post(server.url, server.secret, {"jsonrpc": "2.0", "id": 1, "method": "ping"}) == {"jsonrpc": "2.0", "id": 1, "result": {}}


def test_status_tells_installed_and_signed_in_without_calling_the_model(program, monkeypatch):
    got = claude_code.status()
    assert got["account"] == claude_code.identity({"email": "persona@example.test", "subscriptionType": "max", "authMethod": "claude.ai"})
    assert got == {"installed": True, "signed_in": True, "blocked": "", "account": got["account"],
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


def test_the_screen_exporters_isolation_puts_a_refusing_claude_first_on_the_path(tmp_path):
    """tests/measure_ux.py opens Ajustes, which asks `claude auth status`: outside pytest only this stub keeps it from the
    person's own session. The subprocess gets a disposable PATH and nothing runs until the path is proved to be the stub."""
    import subprocess
    import sys
    code = ("import os, shutil, subprocess, sys; from tests import bench_screens as b; b.isolate(sys.argv[1]); "
            "exe = shutil.which('claude'); print(exe); "
            "sys.exit(3) if os.path.dirname(exe) != os.path.join(sys.argv[1], 'stub-bin') else None; "
            "print(subprocess.run([exe, 'auth', 'status', '--json'], capture_output=True).returncode)")
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    home = tmp_path / "exporter-home"
    home.mkdir()
    bare = tmp_path / "bare-bin"  # a PATH with no `claude` at all: any other one found would be the person's own
    bare.mkdir()
    env = {"PATH": f"{bare}:{os.path.dirname(sys.executable)}:/usr/bin:/bin", "HOME": str(home)}
    done = subprocess.run([sys.executable, "-c", code, str(home)], capture_output=True, text=True, cwd=root, env=env)
    out = done.stdout.split()
    assert len(out) == 2, done.stderr
    assert out[0] == str(home / "stub-bin" / "claude") and out[1] == "44"


def test_a_refusal_at_the_gate_starts_nothing_and_a_passed_gate_covers_the_hand_over(program):
    import contextlib
    events = []

    @contextlib.contextmanager
    def closed():
        raise claude_code.Failed("Tu copiloto está apagado.")
        yield

    import threading
    holders = set()

    @contextlib.contextmanager
    def open_gate():
        me = threading.get_ident()
        holders.add(me)
        try:
            yield
        finally:
            holders.discard(me)
    program.script(answer="ok")
    with claude_code.ToolServer([], lambda n, a: "") as server:
        with pytest.raises(claude_code.Failed, match="apagado"):
            claude_code.run("p", "s", "sonnet", server.url, server.secret, [], gate=closed, on_launch=lambda: events.append("x"))
        assert events == [] and program.launches() == []
        claude_code.run("p", "s", "sonnet", server.url, server.secret, [], gate=open_gate,
                        on_launch=lambda: events.append(threading.get_ident() in holders))
    assert events == [True]  # the launch is reported by the thread that still holds the gate
    assert program.launches()[0]["stdin"] == "p"


def test_a_long_prompt_is_handed_over_whole_and_never_holds_the_gate_while_the_program_works(program):
    import contextlib
    import time
    prompt = "x" * 1_000_000  # far past a pipe's buffer: a pipe write would wait for the program to read it
    held = []

    @contextlib.contextmanager
    def gate():
        start = time.monotonic()
        yield
        held.append(time.monotonic() - start)
    prompt = "MARCA-SINTETICA " + prompt
    program.script(read_delay=2, answer="ok", marker="MARCA-SINTETICA")  # the program reads nothing for two seconds
    with claude_code.ToolServer([], lambda n, a: "") as server:
        assert claude_code.run(prompt, "s", "sonnet", server.url, server.secret, [], gate=gate) == "ok"
    launch = program.launches()[0]
    assert launch["stdin"] == prompt and held and held[0] < 1.0
    assert launch["leaks"] == []  # the conversation never reaches a file Hunter made in the launch folder


def test_a_slow_program_is_stopped_at_the_deadline_even_when_it_never_reads_its_prompt(program):
    import time
    program.script(read_delay=30)
    start = time.monotonic()
    with claude_code.ToolServer([], lambda n, a: "") as server:
        with pytest.raises(claude_code.Failed, match="más de dos minutos"):
            claude_code.run("y" * 1_000_000, "s", "sonnet", server.url, server.secret, [], timeout=1)
    assert time.monotonic() - start < 10


def test_a_switch_off_lands_before_or_after_a_write_never_between_the_check_and_the_bytes(program, monkeypatch):
    import contextlib
    import time
    prompt = "z" * 1_000_000
    state = {"inside": False, "entries": 0, "outside_writes": 0}
    real_write = os.write

    def watched_write(fd, data):
        if not state["inside"]:
            state["outside_writes"] += 1
        return real_write(fd, data)
    monkeypatch.setattr(claude_code.os, "write", watched_write)

    @contextlib.contextmanager
    def gate():
        state["entries"] += 1
        if state["entries"] > 6:  # the switch goes off while the program is not reading and text is still waiting
            raise claude_code.Failed("Apagaste el copiloto.")
        state["inside"] = True
        try:
            yield
        finally:
            state["inside"] = False
    program.script(read_delay=1, answer="ok")
    start = time.monotonic()
    with claude_code.ToolServer([], lambda n, a: "") as server:
        with pytest.raises(claude_code.Failed, match="Apagaste"):
            claude_code.run(prompt, "s", "sonnet", server.url, server.secret, [], gate=gate)
    assert time.monotonic() - start < 10
    received = len(program.launches()[0]["stdin"])
    assert state["outside_writes"] == 0 and 0 < received < len(prompt)


def test_a_program_that_closes_its_input_early_does_not_get_its_answer_accepted(program):
    program.script(read_only=10, answer="ok")
    with claude_code.ToolServer([], lambda n, a: "") as server:
        with pytest.raises(claude_code.Failed, match="No pude confirmar que Claude Code recibiera"):
            claude_code.run("q" * 1_000_000, "s", "sonnet", server.url, server.secret, [])


def test_an_answer_is_refused_when_delivery_cannot_be_confirmed(program, monkeypatch):
    monkeypatch.setattr(claude_code, "_deliver", lambda pipe, *args: pipe.close())  # a writer that ends without reporting success
    program.script(answer="ok")
    with claude_code.ToolServer([], lambda n, a: "") as server:
        with pytest.raises(claude_code.Failed, match="No pude confirmar que Claude Code recibiera"):
            claude_code.run("p", "s", "sonnet", server.url, server.secret, [])


def test_a_child_holding_the_pipes_open_cannot_keep_an_attempt_or_its_writer_alive(program):
    import threading
    import time
    program.script(read_only=10, hold=8, answer="ok")  # the program exits early; a child keeps its pipes open
    start = time.monotonic()
    with claude_code.ToolServer([], lambda n, a: "") as server:
        with pytest.raises(claude_code.Failed):
            claude_code.run("q" * 1_000_000, "s", "sonnet", server.url, server.secret, [], timeout=1)
    assert time.monotonic() - start < 7  # one deadline and a short cleanup, not the child's eight seconds
    assert not [t for t in threading.enumerate() if t.name == "hunter-prompt-writer"]


def test_a_step_waiting_for_the_gate_when_the_attempt_ends_writes_nothing():
    import contextlib
    import threading
    read_end, write_end = os.pipe()
    stop, outcome = threading.Event(), {}

    @contextlib.contextmanager
    def gate():
        stop.set()  # the attempt ends while this step waits for its turn
        yield
    claude_code._deliver(os.fdopen(write_end, "w"), "q" * 100, gate, outcome, stop, time.monotonic() + 60)
    assert os.read(read_end, 10) == b""  # end of input with no byte before it
    os.close(read_end)
    assert not outcome.get("done") and outcome["error"]


def test_a_step_after_the_deadline_writes_nothing():
    read_end, write_end = os.pipe()
    outcome = {}
    claude_code._deliver(os.fdopen(write_end, "w"), "q" * 100, None, outcome, threading.Event(), time.monotonic() - 1)
    assert os.read(read_end, 10) == b""
    os.close(read_end)
    assert not outcome.get("done")


def test_a_deadline_already_spent_launches_nothing(program, monkeypatch):
    real_auth = claude_code._auth

    def slow_auth(exe):
        time.sleep(0.3)
        return real_auth(exe)
    monkeypatch.setattr(claude_code, "_auth", slow_auth)
    program.script(answer="ok")
    started = []
    real_popen = claude_code.subprocess.Popen
    monkeypatch.setattr(claude_code.subprocess, "Popen", lambda *a, **k: started.append(a[0][1]) or real_popen(*a, **k))
    with claude_code.ToolServer([], lambda n, a: "") as server:
        with pytest.raises(claude_code.Failed, match="antes de enviar"):
            claude_code.run("p", "s", "sonnet", server.url, server.secret, [], timeout=0.1)
    assert "-p" not in started  # the time ran out in the account check: only `auth status` ran


def test_the_account_check_counts_against_the_one_deadline(program, monkeypatch):
    import time
    real_auth = claude_code._auth

    def slow_auth(exe):
        time.sleep(3)
        return real_auth(exe)
    monkeypatch.setattr(claude_code, "_auth", slow_auth)
    program.script(read_delay=30)
    start = time.monotonic()
    with claude_code.ToolServer([], lambda n, a: "") as server:
        with pytest.raises(claude_code.Failed, match="más de dos minutos"):
            claude_code.run("p", "s", "sonnet", server.url, server.secret, [], timeout=5)
    assert time.monotonic() - start < 6.5  # 5 s in all, not 3 s plus 5 s


def test_a_writer_that_cannot_start_leaves_no_private_folder_behind(program, monkeypatch, tmp_path):
    import threading
    monkeypatch.setattr(claude_code.tempfile, "tempdir", str(tmp_path))

    class NoStart(threading.Thread):
        def start(self):
            if self.name == "hunter-prompt-writer":
                raise RuntimeError("can't start new thread")
            super().start()
    monkeypatch.setattr(claude_code.threading, "Thread", NoStart)
    program.script(answer="ok")
    with claude_code.ToolServer([], lambda n, a: "") as server:
        with pytest.raises(claude_code.Failed, match="no pude iniciar|no pudo iniciar"):
            claude_code.run("p", "s", "sonnet", server.url, server.secret, [])
    assert [p for p in tmp_path.iterdir() if p.name.startswith("hunter-claude-")] == []


def test_run_refuses_an_account_other_than_the_confirmed_one_or_one_it_cannot_identify_before_sending_anything(program):
    """Intent: block sends whose cost is uncertain; the confirmation covers one account only."""
    mine = claude_code.identity({"email": "persona@example.test", "subscriptionType": "max", "authMethod": "claude.ai"})
    program.script(answer="Listo.")
    with claude_code.ToolServer([], lambda n, a: "") as server:
        for confirmed in ("", "otra"):
            with pytest.raises(claude_code.Failed, match="no es la que confirmaste"):
                claude_code.run("p", "s", "sonnet", server.url, server.secret, [], account=confirmed)
        assert program.launches() == []
        claude_code.run("p", "s", "sonnet", server.url, server.secret, [], account=mine)
    assert len(program.launches()) == 1


def test_an_account_without_an_email_cannot_be_told_apart_from_another_of_its_organisation():
    """Intent: block sends whose cost is uncertain: the confirmation is about one account, never an organisation (review round 17)."""
    assert claude_code.identity({"orgId": "o", "subscriptionType": "max", "authMethod": "claude.ai"}) == ""
    assert claude_code.identity({"email": "a@example.test"}) != claude_code.identity({"email": "b@example.test"})


def test_without_a_way_to_see_the_extra_usage_setting_the_plan_never_launches(program, monkeypatch):
    """Policy: the tab stays, the block is explained and nothing is sent."""
    assert REAL_BLOCK
    monkeypatch.setattr(claude_code, "QUOTA_BLOCK", REAL_BLOCK)
    assert claude_code.status()["blocked"] == REAL_BLOCK
    with claude_code.ToolServer([], lambda n, a: "") as server:
        with pytest.raises(claude_code.Failed, match="uso adicional"):
            claude_code.run("p", "s", "sonnet", server.url, server.secret, [])
    assert program.launches() == []


def test_the_blocked_launcher_refuses_before_resolving_the_program_or_asking_about_the_account(monkeypatch):
    """Policy: the fixed block is returned before anything is run, the account query included."""
    monkeypatch.setattr(claude_code, "QUOTA_BLOCK", REAL_BLOCK)
    monkeypatch.setattr(claude_code, "executable", lambda: pytest.fail("the program must not be resolved"))
    monkeypatch.setattr(claude_code, "_auth", lambda exe: pytest.fail("the account must not be asked"))
    with pytest.raises(claude_code.Failed, match="no puede comprobar") as stopped:
        claude_code.run("p", "s", "sonnet", "http://127.0.0.1:1/", "secret", [])
    # only a stopped send says the question stayed; screens show the block as a state (intent: the plan's visible fixes)
    assert str(stopped.value) == f"{REAL_BLOCK} Tu pregunta no salió de tu Mac." and "no salió" not in REAL_BLOCK
