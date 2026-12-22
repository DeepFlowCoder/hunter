"""Intent (approved plan «Auditar la UX de Hunter», part primeros-minutos, chosen path: create the profile first):
a first start offers one thing, «Crear mi perfil» as the screen's one filled button, with importing folded in the same
card, and shows no numbers of zeros until roles exist."""
import re
import sqlite3

from tests.test_app import Browser, running  # noqa: F401 (fixture)
from tests.test_decision_cards import cards_of, link
from tests.test_discover import env  # noqa: F401 (fixture)


def _home(running, profiled):
    if not profiled:  # a Mac that never ran Hunter: no profile and no roles
        (running.profiles / "test.yaml").unlink()
        con = sqlite3.connect(running.db)
        con.execute("DELETE FROM opportunities")
        con.commit()
        con.close()
    a = running.app
    mac = Browser(a.port)
    mac.get(f"/entrar?t={a.mint_entry()}")
    return mac.get("/")[2]


def test_a_first_start_asks_one_thing_and_folds_the_import_into_its_card(running):
    page = _home(running, profiled=False)
    card = cards_of(page)[0]
    assert card["title"] == "Empecemos"
    assert link(card, "Crear mi perfil")["href"] == "/bienvenida"
    screen = page.split("<main")[1].split("</main>")[0]  # the ＋ sheet has its own button
    filled = re.findall(r'<a class="btn p"[^>]*>([^<]*)</a>|<button class="?p"?[^>]*>([^<]*)</button>', screen)
    assert [a or b for a, b in filled] == ["Crear mi perfil"]
    fold = re.search(r"<details><summary>¿Ya usabas Hunter\? Trae tus datos</summary>(.*?)</details>", page, re.S)
    assert fold and "data-subida=\"/ajustes/importar/zip\"" in fold.group(1) and "data-carpeta" in fold.group(1)
    assert "<details open" not in fold.group(0)


def test_a_first_start_greets_and_shows_no_numbers_of_zeros(running):
    page = _home(running, profiled=False)
    head = page.split("<div class=home-head>")[1].split("</div>")[0]
    assert "<h1 class=voice>Hola, soy Hunter. Te ayudo a decidir a qué vacantes postular y a no perder el hilo de ninguna.</h1>" in head
    assert "Llegan a primera llamada" not in page and "Aplicadas" not in page


def test_a_profile_and_its_roles_end_the_first_start(running):
    page = _home(running, profiled=True)
    assert "Empecemos" not in page and "Hola, soy Hunter" not in page
