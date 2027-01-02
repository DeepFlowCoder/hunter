"""«Adelantar sin ti hasta Revisión»: the run of roles a second form window prepares while the person works on another one.

Intent (the approved plan, «Adelanta varias sin ti hasta Revisión; luego pasas a enviarlas»): on the walk over Por enviar, Hunter's
window lists the next Workday roles after the one on screen, and one press sends them ahead; the window asks its server which
role comes next, one at a time, and opens only that role, at its own Workday first step, with the script that tells how far it
got; the walk shows each role's word. The window's own behaviour is tests/test_formulario_ventana.py's (on a Mac) and
tests/test_adelanto_puente.py's (the script, in Chrome).
"""
import sqlite3

from tests.support_app import _key
from tests.support_formulario_ui import credential, win
from tooling import adelanto, formulario_ui, por_enviar_ui, prefill

POSTING = "https://exampleco.wd5.myworkdayjobs.com/en-US/Careers/job/Mexico-City/Process-Analyst_JR-9"
OTHER = "https://samplecorp.wd1.myworkdayjobs.com/en-US/Jobs/job/Mexico-City/Operations-Manager_JR-11"
DOOR = "/llenar/ventana/adelanto"


def test_the_run_opens_one_role_at_a_time_in_the_walks_order_and_offers_a_lost_window_again():
    now = [0.0]
    run = adelanto.Adelanto(clock=lambda: now[0])
    assert run.start(["a", "b", "c"], "visita") == 3 and run.owner == "visita" and run.waiting()
    assert run.next(lambda key: key != "a") == "b" and run.state("a") is None  # «a» left Por enviar: it leaves the run
    assert run.working() == "b" and not run.report("c", "revision")  # a role still waiting has no window to tell of
    assert run.report("b", "preguntas", 3) and run.state("b") == ("preguntas", 3)
    assert run.start(["b", "c"], "otra") == 0 and run.owner == "visita"  # b's window is still open and c already waits
    assert run.next(lambda key: True) == "c"
    now[0] += adelanto.QUIET + 1
    assert run.state("c") == ("sin_noticias", 0)
    assert run.next(lambda key: True) == "" and run.state("c") == ("cerrada", 0)  # asked with no window open: c's was lost
    assert run.start(["c"], "visita") == 1 and run.state("c") == ("cola", 0)


def test_the_walk_sends_the_next_workday_roles_ahead_and_the_window_opens_only_the_one_being_worked_on(running, role, monkeypatch):
    b, app = running.browser, running.app
    other = _key(running, "Operations Manager")
    db = sqlite3.connect(running.db)
    db.execute("UPDATE opportunities SET url=? WHERE key=?", (POSTING, role))
    db.execute("UPDATE opportunities SET url=?, status='To Apply' WHERE key=?", (OTHER, other))
    db.commit()
    db.close()
    monkeypatch.setattr(por_enviar_ui.Views, "drafts_state", lambda self, h, row: ("Aprobado", "approved"))
    walk = b.get("/por-enviar/recorrido")[2]
    assert f'data-llenar-clave="{role}"' in walk  # the role on screen is the person's own, in the window they open
    assert "<section class=box data-solo-ventana><h3>Adelantar sin ti hasta Revisión</h3>" in walk
    assert "<li>SampleCorp · Operations Manager</li>" in walk and "<button class=t>Adelantar 1 vacante</button>" in walk
    assert por_enviar_ui.AHEAD_SCRIPT not in walk
    assert b.post("/por-enviar/adelantar", {"csrf": b.csrf()})[1]["Location"] == "/por-enviar/recorrido"
    assert app.adelanto.state(other) == ("cola", 0) and app.adelanto.state(role) is None
    walk = b.get("/por-enviar/recorrido")[2]
    assert "Operations Manager: En fila" in walk and por_enviar_ui.AHEAD_SCRIPT in walk and "Adelantar 1 vacante" not in walk

    cred = credential(running)
    assert win(app, "/llenar/ventana/abrir", {"key": other, "adelanto": True}, cred=cred)[0] == 403  # not yet being worked on
    assert win(app, DOOR, {"paso": "siguiente"}, cred=cred) == (200, {"key": other})
    status, opened = win(app, "/llenar/ventana/abrir", {"key": other, "adelanto": True}, cred=cred)
    assert status == 200 and opened["url"] == OTHER + "/apply/applyManually", opened
    assert opened["scripts"][-1] == formulario_ui.AHEAD.read_text(encoding="utf-8")
    assert win(app, "/llenar/ventana/abrir", {"key": role, "adelanto": True}, cred=cred)[0] == 403
    assert formulario_ui.AHEAD.read_text(encoding="utf-8") not in win(app, "/llenar/ventana/abrir", {"key": role}, cred=cred)[1]["scripts"]
    assert "Hunter la llena ahora en una ventana detrás de la tuya." in b.get("/por-enviar/recorrido")[2]

    assert win(app, DOOR, {"paso": "estado", "key": other, "estado": "preguntas", "n": 2}, cred=cred) == (200, {"ok": True})
    assert "Se detuvo antes de Revisión: 2 preguntas por contestar tú en su ventana." in b.get("/por-enviar/recorrido")[2]
    for bad in ({"estado": "enviada"}, {"estado": "revision", "n": True}, {"estado": "revision", "n": -1}, {"paso": "otro"}):
        assert win(app, DOOR, {"paso": "estado", "key": other, "estado": "revision", **bad}, cred=cred)[0] == 422
    assert win(app, DOOR, {"paso": "estado", "key": role, "estado": "revision"}, cred=cred)[0] == 404
    assert win(app, DOOR, {"paso": "estado", "key": other, "estado": "revision"}, cred=cred)[0] == 200
    assert "En Revisión: su ventana te espera para que revises y pulses Submit tú." in b.get("/por-enviar/recorrido")[2]
    assert win(app, DOOR, {"paso": "siguiente"}, cred=cred) == (200, {"key": ""})
    # Once the role on screen is sent or skipped, the one waiting on Review comes up with its own line, not the fill's.
    b.post("/por-enviar/saltar", {"csrf": b.csrf(), "k": role})
    walk = b.get("/por-enviar/recorrido")[2]
    assert f'data-llenar-clave="{other}"' in walk and "<b>En Revisión: su ventana te espera" in walk and "Aún no se abre" not in walk
    assert win(app, DOOR, {"paso": "siguiente"}, cred=None)[0] == 401


def _fila(clock, posted, *, on=True, ok=True):
    from tooling import aviso_fila

    class Done:
        returncode = 0 if ok else 1

    def runner(argv, **kwargs):
        posted.append(argv)
        return Done()
    return aviso_fila.Avisos(clock=lambda: clock[0], runner=runner, enabled=lambda: on, program=lambda: "/app/busqueda", background=False)


def test_the_mac_notice_comes_once_per_stop_with_counts_only_and_only_when_nobody_looks():
    now, posted = [0.0], []
    run = adelanto.Adelanto(clock=lambda: now[0])
    avisos = _fila(now, posted)
    run.start(["a", "b"], "v")
    assert run.next(lambda k: True) == "a" and not avisos.run_stopped(run)  # still filling: no stop
    run.report("a", "revision")
    assert not avisos.run_stopped(run)  # b waits and only one window is open: the window will ask for it
    assert run.next(lambda k: True) == "b"
    run.report("b", "preguntas", 2)
    assert avisos.run_stopped(run) and not avisos.run_stopped(run)  # one per stop
    assert posted == [["/app/busqueda", "--aviso", "Hunter terminó de llenar: 1 espera tu Submit, 1 tiene preguntas.", "--ir", "preparando"]]
    run.start(["c"], "v")
    assert run.next(lambda k: True) == "c"
    avisos.looking()
    run.report("c", "revision")
    assert not avisos.run_stopped(run) and len(posted) == 1  # a focused poll just arrived: the stop is used up, nothing is posted
    run.start(["d"], "v")
    run.next(lambda k: True)
    now[0] += 11
    run.report("d", "revision")
    assert avisos.run_stopped(run) and posted[-1][2] == "Hunter terminó de llenar: 1 espera tu Submit."  # a new press starts a new batch, counted alone


def test_a_single_page_form_that_says_lista_counts_as_waiting_for_the_submit_in_the_mac_notice():
    now, posted = [0.0], []
    run = adelanto.Adelanto(clock=lambda: now[0])
    run.start(["a"], "v")
    assert run.next(lambda k: True) == "a"
    run.report("a", "lista")
    assert _fila(now, posted).run_stopped(run)
    assert posted[0][2] == "Hunter terminó de llenar: 1 espera tu Submit."


def test_a_run_held_by_the_window_cap_says_so_and_the_switch_or_a_missing_program_posts_nothing():
    now, posted = [0.0], []
    run = adelanto.Adelanto(clock=lambda: now[0])
    keys = [str(i) for i in range(adelanto.MAX + 1)]
    run.start(keys, "v")
    for key in keys[:adelanto.MAX]:
        assert run.next(lambda k: True) == key
        run.report(key, "revision")
    avisos = _fila(now, posted)
    assert avisos.run_stopped(run)
    assert posted[0][2] == f"Hunter llenó {adelanto.MAX} y espera: cierra una ventana para seguir la fila."
    assert _fila(now, posted, on=False).batch_ended(3) is False and len(posted) == 1
    assert avisos.batch_ended(3) and posted[-1][2] == "Hunter terminó de escribir 3 borradores."
    assert avisos.batch_ended(1) and posted[-1][2] == "Hunter terminó de escribir 1 borrador."
    assert not _fila(now, posted, ok=False).batch_ended(2)  # the window program failed: no fallback
    assert not all(word in text for text in (p[2] for p in posted) for word in ("Ribera", "Lumbre"))


def test_ajustes_switch_saves_and_a_focused_poll_marks_the_person_as_looking(running):
    from tooling import vistas
    b, app = running.browser, running.app
    assert vistas.aviso_fila() is True and "Avisarme en la Mac cuando Hunter termine: sí" in b.get("/ajustes")[2]
    assert b.post("/ajustes/aviso-fila", {"csrf": b.csrf(), "estado": "off"})[1]["Location"] == "/ajustes"
    assert vistas.aviso_fila() is False and "Avisarme en la Mac cuando Hunter termine: no" in b.get("/ajustes")[2]
    assert app.avisos.seen is None
    b.get("/?carril=panorama&etapa=1&parcial=1&foco=1")
    assert app.avisos.seen is not None


def test_the_run_takes_the_single_page_forms_of_the_allowed_systems_and_no_other_page():
    lever, ashby = "0a1b2c3d-1111-2222-3333-444455556666", "0a1b2c3d-1111-2222-3333-444455556667"
    for url, expected in (("https://job-boards.greenhouse.io/exampleco/jobs/4001001", "https://job-boards.greenhouse.io/exampleco/jobs/4001001"),
                          (f"https://jobs.lever.co/sampleco/{lever}", None),  # fixtures and tests exist; no real page measured yet
                          (f"https://jobs.ashbyhq.com/demoorg/{ashby}", None),
                          ("https://apply.workable.com/acme/j/ABC123DEF4/", None), ("https://example.com/careers/42", None), ("", None)):
        row = {"key": "k", "url": url, "status": sorted(prefill.PREPARING)[0], "company": "X", "title": "Y"}
        assert adelanto.start_page(row) == expected and adelanto.takes(row) == bool(expected), url
        if expected:  # a single-page form has no Revisión step to stop before
            assert "Revisión" not in por_enviar_ui.ahead_text(row, "detenida", 0) + por_enviar_ui.ahead_text(row, "preguntas", 2)
    assert adelanto.takes(None) is False and "lista" in adelanto.WORDS
