"""Intent: En curso reads as a coach, not a pile of chores: groups named by the next step, in order and only when they
have rows (the approved plan «En curso por paso» of the third UX wave). Worked from the synthetic search of
tests/support_app.py, whose today is Wednesday 25 Nov 2026."""
import re
import urllib.parse

import pytest

from tooling import mail_replies, phone, workflow
from tests.support_app import Browser, _key
from tests.support_discover import TODAY

PREPARE = ("Senior Program Manager, Operations", "Operations Manager", "Product Designer")


def _main(page):
    return page.split("<main")[1].split("</main>")[0]


def _q(key):
    return urllib.parse.quote(key, safe="")


def _heads(page):
    """The lane's group names in order: headings, and the folded group's summary text up to its first « · »."""
    return [h or s.split(" · ")[0] for h, s in re.findall(r"<h2 class=cohead>([^<]+)</h2>|<summary>([^<]+)</summary>", page)
            if h or s.startswith("Esperando")]


def _send(key, day, to="Applied"):
    workflow.decide(key, "To Apply", day)
    workflow.transition(key, "Applied", "To Apply", day)
    if to != "Applied":
        workflow.transition(key, to, "Applied", day)


def _offer(running):
    key = _key(running, "Head of Operations")
    _send(key, "2026-11-10")
    for before, after in (("Applied", "Phone Screen"), ("Phone Screen", "Technical"), ("Technical", "Onsite"), ("Onsite", "Offer")):
        workflow.transition(key, after, before, "2026-11-20")
    return key


def test_the_roles_still_to_prepare_are_one_row_whose_case_holds_the_one_filled_button(running):
    for key, day in zip(PREPARE, ("2026-11-12", "2026-11-05", "2026-11-10")):
        workflow.decide(_key(running, key), "To Apply", day)
    page = _main(running.browser.get("/?carril=curso")[2])
    assert _heads(page) == ["Por preparar"]
    assert re.findall(r"<span class=item-t><span>(.*?)</span>", page) == [
        "3 postulaciones esperan su CV y su nota · la más antigua desde el 5 nov"]
    case = page.split("<section class=case")[1]
    assert re.findall(r'<a class="btn p" href="([^"]+)">([^<]+)</a>', page) == [("/por-enviar", "Preparar en orden")]
    assert "<summary>Ver las 3</summary>" in case
    for title in PREPARE:
        assert f"/?carril=curso&amp;k={_q(_key(running, title))}#caso" in case.split("<summary>Ver las 3</summary>")[1]
    assert "por preparar</span>" not in page.split("<section class=case")[0]  # the door above the list is gone


def test_an_offer_leaves_the_waiting_group_and_says_the_day_to_answer_by(running):
    key = _offer(running)
    mail_replies.set_offer_deadline(key, "Example Co", "2026-12-02", TODAY)
    page = _main(running.browser.get("/?carril=curso")[2])
    assert _heads(page) == ["Una oferta"]
    assert re.findall(r"<span class=item-t><span>(.*?)</span>", page) == ["Responde antes del 2 dic"]


def test_an_offer_without_a_confirmed_day_does_not_invent_one(running):
    _offer(running)
    page = _main(running.browser.get("/?carril=curso")[2])
    assert re.findall(r"<span class=item-t><span>(.*?)</span>", page) == ["Aún sin fecha para responder"]


def test_groups_follow_the_next_step_and_waiting_is_folded_with_its_nearest_deadline(running):
    _offer(running)
    late, fresh, talk = (_key(running, t) for t in ("Senior Program Manager, Operations", "Operations Manager", "Product Designer"))
    _send(late, "2026-11-02")
    _send(fresh, "2026-11-23")
    _send(talk, "2026-11-18", "Phone Screen")
    workflow.decide(_key(running, "Customer Service Representative"), "To Apply", "2026-11-10")
    page = _main(running.browser.get("/?carril=curso")[2])
    assert _heads(page) == ["Una oferta", "Entrevistas", "Un empujón", "Por preparar", "Esperando respuesta"]
    fold = page.split("<details class=espera")[1].split("</details>")[0]
    assert "<summary>Esperando respuesta · 1 · el plazo más próximo vence en 12 días</summary>" in fold
    assert "Operations Manager" in fold and "open" not in fold.split(">")[0]


def test_the_waiting_fold_opens_on_the_role_the_person_chose(running):
    fresh = _key(running, "Operations Manager")
    _send(fresh, "2026-11-23")
    _send(_key(running, "Senior Program Manager, Operations"), "2026-11-02")
    page = _main(running.browser.get("/?carril=curso&k=" + _q(fresh))[2])
    assert "<details class=espera open>" in page and "<h2 id=caso-t>SampleCorp · Operations Manager</h2>" in page


def test_on_the_phone_the_same_groups_are_rows_with_one_filled_button(running):
    for key, day in zip(PREPARE, ("2026-11-12", "2026-11-05", "2026-11-10")):
        workflow.decide(_key(running, key), "To Apply", day)
    _send(_key(running, "Customer Service Representative"), "2026-11-23")
    a = running.app
    b = Browser(a.port)
    b.cookie = f"{a.cookie}={a.new_session(via='phone')}"
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(phone, "allowed_hosts", lambda cfg, port: {f"127.0.0.1:{port}"})
        page = _main(b.get("/?carril=curso")[2])
    assert "<section class=case" not in page
    assert _heads(page) == ["Por preparar", "Esperando respuesta"]
    assert "<b>3 postulaciones esperan su CV y su nota</b>" in page and "<p>la más antigua desde el 5 nov · " in page
    assert re.findall(r'class="btn p" href="([^"]+)">([^<]+)</a>', page) == [("/por-enviar", "Preparar en orden")]
