"""Every unexpected failure leaves a page and a trace.

Run through the real server of tests/test_app.py's `running` fixture: a handler that raises answers 500, the
lock is released and the next request is served; non-ASCII tokens are refused, never a TypeError.
"""
import subprocess
import sys
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest

from tooling import drafting, failures, fit_compare, fit_review, fit_ui, llm_jobs, por_enviar_ui, recordings, role_fit, second_reader
from tests.test_app import Browser, running  # noqa: F401 (fixture)
from tests.test_discover import env  # noqa: F401 (fixture)

ROOT = Path(__file__).resolve().parent.parent
SECURITY_HEADERS = ("X-Content-Type-Options", "X-Frame-Options", "Content-Security-Policy", "Referrer-Policy")


def _log(running):
    path = running.tmp_path / "search-errors.log"
    return path.read_text() if path.exists() else ""


def _boom(*args):
    raise RuntimeError("handler exploded")


def _headers_present(hdrs):
    return all(name in hdrs for name in SECURITY_HEADERS)


def test_a_get_handler_that_raises_answers_500_logs_its_route_and_keeps_serving(running, monkeypatch):
    monkeypatch.setitem(running.app.server.RequestHandlerClass.GET, "/boom", _boom)
    status, hdrs, text = running.browser.get("/boom?t=secret-token&q=private-text")
    assert status == 500 and _headers_present(hdrs)
    assert "Algo falló" in text
    log = _log(running)
    assert "[GET /boom]" in log and "RuntimeError: handler exploded" in log
    assert "secret-token" not in log and "private-text" not in log  # the query string never reaches the log
    assert running.app.lock.depth == 0
    assert running.browser.get("/")[0] == 200


def test_a_post_handler_that_raises_answers_500_logs_its_route_and_keeps_serving(running, monkeypatch):
    monkeypatch.setitem(running.app.server.RequestHandlerClass.POST, "/boom", _boom)
    b = running.browser
    status, hdrs, _ = b.post("/boom", {"csrf": b.csrf(), "texto": "body-text-private"})
    assert status == 500 and _headers_present(hdrs)
    log = _log(running)
    assert "[POST /boom]" in log and "body-text-private" not in log
    assert running.app.lock.depth == 0
    assert b.get("/")[0] == 200


def test_library_code_that_exits_is_a_500_too(running, monkeypatch):
    def leave(*args):
        raise SystemExit("library said stop")
    monkeypatch.setitem(running.app.server.RequestHandlerClass.GET, "/boom", leave)
    assert running.browser.get("/boom")[0] == 500
    assert "SystemExit" in _log(running)
    assert running.browser.get("/")[0] == 200


def test_a_non_ascii_csrf_field_and_header_get_403(running):
    b = running.browser
    assert b.post("/telefono/emparejar", {"csrf": "é"})[0] == 403
    status, _, _ = b.req("POST", "/grabaciones/subir", form=None, headers={"X-CSRF-Token": "é"})
    assert status == 403


def test_a_non_ascii_pairing_token_gets_403_and_spends_the_link(running, monkeypatch):
    monkeypatch.setattr(running.app, "phone_cfg", lambda: {"enabled": True, "host": "mac.tailnet.ts.net"})
    running.app.mint_pairing()
    assert running.browser.get("/emparejar?t=%C3%A9", cookie=False)[0] == 403
    assert running.app.pairing is None


def test_a_raising_job_leaves_its_traceback_but_not_the_prompt(running):
    prompt = "PROMPT-WITH-PRIVATE-TEXT"
    key = "sk-ant-api03-ABCDEFGHIJKLMNOP"

    def action():
        text, secret = prompt, key  # locals are never collected
        raise RuntimeError(f"model failed after {len(text)} + {len(secret)} characters")

    jobs = llm_jobs.Jobs(running.app.lock)
    handler = SimpleNamespace(sess={}, command="POST", path="/claude/leer?k=" + prompt)
    jobs.start(handler, action, label="x", back="/")
    job = handler.sess["llm_job"]
    assert job["done"].wait(5)
    assert job["error"] == "No pude completar el trabajo del modelo. Intenta de nuevo."
    log = _log(running)
    assert "[POST /claude/leer]" in log and "in action" in log
    assert prompt not in log and key not in log and "?k=" not in log


def test_a_key_echoed_in_an_error_message_is_removed_from_the_log(running):
    failures.record("POST /x", RuntimeError("401 for x-api-key: sk-ant-api03-ABCDEFGHIJKLMNOP and Bearer abcdefghijklmnop1234"))
    log = _log(running)
    assert "401 for" in log and "ABCDEFGHIJKLMNOP" not in log and "abcdefghijklmnop1234" not in log


@pytest.mark.filterwarnings("ignore::pytest.PytestUnhandledThreadExceptionWarning")
def test_a_thread_that_dies_is_recorded(running):
    failures.install_thread_hook()  # pytest swaps the hook per test; serve() installs it once per process
    def die():
        raise RuntimeError("worker died")
    t = threading.Thread(target=die, name="worker-x")
    t.start()
    t.join()
    assert "[thread worker-x]" in _log(running) and "worker died" in _log(running)


def test_the_launcher_keeps_the_log_and_trims_it_to_its_last_256_kib(tmp_path):
    raiz = tmp_path / "raiz"
    (raiz / "tooling").mkdir(parents=True)
    (raiz / "tooling" / "app.sh").write_text("echo 'no pude encender: boom' >&2\nexit 1\n")
    log = tmp_path / "app.log"
    log.write_bytes(b"OLD-FIRST\n" + b"x" * 300_000 + b"\nOLD-LAST\n")
    header = f'RAIZ="{raiz}"\nPYTHON="{sys.executable}"\nPATH="/usr/bin:/bin"\nLOG_PREDETERMINADO="{log}"\nSIN_APP=a\nSIN_PYTHON=b\n'
    script = tmp_path / "servidor"
    script.write_text(header + (ROOT / "tooling/ventana/servidor.sh").read_text())
    with log.open("ab") as live:  # the server of an earlier launch keeps writing to its open log
        out = subprocess.run(["sh", str(script)], capture_output=True, text=True, env={"PATH": "/usr/bin:/bin"})
        live.write(b"LIVE-WRITE\n")
    assert out.returncode == 1
    kept = log.read_text()
    assert "OLD-LAST" in kept and "OLD-FIRST" not in kept and "boom" in kept and "LIVE-WRITE" in kept
    assert log.stat().st_size <= 262144 + len("no pude encender: boom\nLIVE-WRITE\n")
    assert "boom" in out.stdout and "OLD-LAST" not in out.stdout  # the window's notice shows only this launch


def test_the_error_page_does_not_reload_itself_while_a_search_runs(running, monkeypatch):
    monkeypatch.setitem(running.app.server.RequestHandlerClass.GET, "/boom", _boom)
    running.app.search.status["running"] = True
    assert "http-equiv=refresh" in running.browser.get("/")[2]  # a normal page still follows the search
    status, _, text = running.browser.get("/boom")
    assert status == 500 and "http-equiv=refresh" not in text


def test_app_log_gets_one_line_naming_the_route_and_the_private_file(running, monkeypatch, capsys):
    monkeypatch.setitem(running.app.server.RequestHandlerClass.GET, "/boom", _boom)
    running.browser.get("/boom?t=secret-token")
    err = capsys.readouterr().err
    assert "falla en GET /boom; la traza está en search-errors.log" in err
    assert "RuntimeError" not in err and "secret-token" not in err.replace("t=…", "")


def test_record_reports_whether_the_trace_reached_the_file(running, monkeypatch):
    assert failures.record("GET /x", RuntimeError("first")) is True

    def disk_full(*args):
        raise OSError("disk full")

    monkeypatch.setattr(failures.search_log, "write", disk_full)
    assert failures.record("GET /x", RuntimeError("second")) is False


def test_a_later_batch_draft_records_the_batches_own_route(running, monkeypatch):
    def fail(*args, **kwargs):
        raise RuntimeError("draft failed")

    monkeypatch.setattr(drafting, "draft", fail)
    jobs = llm_jobs.Jobs(running.app.lock)
    reviews = por_enviar_ui.Views(SimpleNamespace(), lambda: ["k"], lambda key: {"key": key, "company": "C"},
                                  lambda: None, lambda row: {}, lambda: None, jobs, "")
    jid = por_enviar_ui.job_id("k", "application")
    lote = {"order": [jid], "results": {}, "running": True, "key": None, "each": 1,
            "cap": second_reader.RunCap(10), "model": "claude-haiku-5-5", "source": "POST /por-enviar/redactar"}
    h = SimpleNamespace(sess={}, command="GET", path="/claude")  # the handler already serves a later request
    reviews.start_one(h, lote, {jid: {"key": "k", "kind": "application"}}, 0, None, None)
    assert h.sess["llm_job"]["done"].wait(5)
    assert lote["results"][jid]["error"] == "No pude completar este borrador. Intenta de nuevo."
    log = _log(running)
    assert "[POST /por-enviar/redactar]" in log and "[GET /claude]" not in log


def test_the_sibling_workers_leave_their_cause(running, monkeypatch):
    def fail(*args, **kwargs):
        raise RuntimeError("sibling failed")
    monkeypatch.setattr(role_fit, "read", fail)
    review = fit_review.Run()
    review._run([{"key": "k", "company": "c", "title": "t", "location": "l", "jd": "j", "candidates": []}],
                None, SimpleNamespace(spent=0.0, limit=1.0))
    assert review.status["reason"] == "error: RuntimeError"
    monkeypatch.setattr(fit_compare, "score_role", fail)
    comparison = fit_ui.Run()
    comparison._run([object()], [], SimpleNamespace(summary=lambda: ""))
    assert comparison.status["error"].startswith("RuntimeError")
    monkeypatch.setattr(recordings, "diar_missing", lambda: False)
    monkeypatch.setattr(recordings, "local_diarize", fail)
    assert recordings.with_voices("audio.m4a", [])[1].startswith("No pude proponer")
    log = _log(running)
    for source in ("worker fit review", "worker fit comparison", "worker voice proposal"):
        assert f"[{source}]" in log
    assert log.count("RuntimeError: sibling failed") == 3
