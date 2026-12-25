"""«Tu plan de Claude» in Ajustes → Claude y gastos: the one confirmation every Claude-plan send needs, moved here when
the Tu copiloto tab was retired. Claude Code cannot show whether the account's extra usage is on, so a send waits for the
person's word about the account signed in now. A stand-in `claude` program, the synthetic search, no network, no model."""
import json
import threading

import pytest

from tooling import claude_code, llm_send, second_reader as sr
from tests import claude_standin
from tests.test_app import running  # noqa: F401 (fixture)
from tests.test_discover import env  # noqa: F401 (fixture)

REAL_BLOCK = claude_code.QUOTA_BLOCK
STANDIN_AUTH = {"email": "persona@example.test", "subscriptionType": "max", "authMethod": "claude.ai"}  # claude_standin's own


@pytest.fixture
def program(tmp_path, monkeypatch):
    path = claude_standin.install(tmp_path)
    monkeypatch.setattr(claude_code, "QUOTA_BLOCK", "")  # stands in for a program that can show its quota
    log = tmp_path / "launches.jsonl"
    monkeypatch.setattr(claude_code, "executable", lambda: path)
    monkeypatch.setenv("STANDIN_LOG", str(log))

    def script(**kwargs):
        monkeypatch.setenv("STANDIN_SCRIPT", json.dumps(kwargs))
    script(answer='{"ok": true}')
    return type("Program", (), {"script": staticmethod(script), "launches": staticmethod(lambda: claude_standin.read_log(log))})


def _plan_send(running):
    return llm_send.send("texto revisado", {"provider": "claude_plan", "model": "sonnet", "company": "Anthropic"},
                         system="s", schema={"type": "object"}, validate=json.loads, max_tokens=100, timeout=30,
                         lock=running.app.lock)


def _confirm(b, **form):
    return b.post("/ajustes/claude/plan", {"csrf": b.csrf(), **form})


def test_a_plan_send_waits_for_the_persons_word_about_the_account_signed_in_now(running, program):
    """Intent: block sends whose cost is uncertain; one confirmation covers every plan use, for one account only."""
    b = running.browser
    page = b.get("/ajustes/claude")[2]
    assert "Tu plan de Claude" in page and "name=extra_off value=1 required" in page
    with pytest.raises(llm_send.Unavailable, match="Ajustes → Claude y gastos"):
        _plan_send(running)
    assert program.launches() == []
    assert _confirm(b)[0] == 303  # the box was not ticked
    assert sr.confirmed_account() == "" and program.launches() == []
    _confirm(b, extra_off="1")
    assert sr.confirmed_account() == claude_code.identity(STANDIN_AUTH)
    assert "<b>Confirmado.</b>" in b.get("/ajustes/claude")[2]
    assert _plan_send(running) == {"ok": True} and len(program.launches()) == 1

    program.script(answer='{"ok": true}', auth={"email": "otra@example.test"})
    claude_code.forget_status()
    page = b.get("/ajustes/claude")[2]
    assert "La cuenta con sesión cambió" in page and "name=extra_off" in page
    with pytest.raises(llm_send.Unavailable, match="no es la que confirmaste"):
        _plan_send(running)
    assert len(program.launches()) == 1

    _confirm(b, quitar="1")
    assert sr.confirmed_account() == ""


def test_while_the_quota_block_stands_the_box_explains_it_and_neither_probes_nor_saves(running, program, monkeypatch):
    """Policy: show the block; no account probe and no confirmation for a plan that cannot send."""
    b = running.browser
    monkeypatch.setattr(claude_code, "QUOTA_BLOCK", REAL_BLOCK)
    monkeypatch.setattr(claude_code, "status", lambda: pytest.fail("the account must not be probed while the block stands"))
    page = b.get("/ajustes/claude")[2]
    box = page.split("<h3>Tu plan de Claude</h3>")[1].split("</div>")[0]
    assert REAL_BLOCK.split(":")[0] in box and "name=extra_off" not in box
    assert "no salió de tu Mac" not in page  # a state, with no question asked (intent: the plan's visible fixes)
    _confirm(b, extra_off="1")
    assert sr.confirmed_account() == "" and program.launches() == []


def test_the_claude_status_is_read_outside_the_app_lock(running, program, monkeypatch):
    seen = []

    def probe():
        got = []

        def take():
            with running.app.lock:
                got.append(True)
        t = threading.Thread(target=take)
        t.start()
        t.join(2)
        seen.append(bool(got))
        return {"installed": True, "signed_in": True, "blocked": "", "detail": "ok", "account": "x"}
    monkeypatch.setattr(claude_code, "status", probe)
    claude_code.forget_status()
    running.browser.get("/ajustes/claude")
    assert seen == [True]  # another thread could take the lock while the program was being asked
