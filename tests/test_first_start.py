"""Intent (approved plan «Auditar la UX de Hunter», part primeros-minutos, chosen path: create the profile first):
a first start offers one thing, «Crear mi perfil» as the screen's one filled button, with importing folded in the same
card, and shows neither the panel of zeros nor the composer's shortcuts until roles exist."""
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
    chat = re.search(r"<section class=chat.*?</section>", page, re.S).group(0)  # the ＋ sheet has its own button
    filled = re.findall(r'<a class="btn p"[^>]*>([^<]*)</a>|<button class="?p"?[^>]*>([^<]*)</button>', chat)
    assert [a or b for a, b in filled] == ["Crear mi perfil"]
    fold = re.search(r"<details><summary>¿Ya usabas Hunter\? Trae tus datos</summary>(.*?)</details>", page, re.S)
    assert fold and "data-subida=\"/ajustes/importar/zip\"" in fold.group(1) and "data-carpeta" in fold.group(1)
    assert "<details open" not in fold.group(0)


def test_a_first_start_hides_the_panel_of_zeros_and_the_composer_shortcuts(running):
    page = _home(running, profiled=False)
    assert "class=panel" not in page and "Aplicadas" not in page
    assert "aria-label=Atajos" not in page and "¿Cómo voy?" not in page
    assert 'id=escribe' in page  # the field to write to Hunter stays


def test_roles_bring_the_panel_and_the_shortcuts_back(running):
    page = _home(running, profiled=True)
    assert "class=panel" in page and "aria-label=Atajos" in page
    assert "Empecemos" not in page
