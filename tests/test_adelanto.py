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
from tooling import adelanto, formulario_ui, por_enviar_ui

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
