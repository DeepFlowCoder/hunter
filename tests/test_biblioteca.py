"""The Biblioteca's three shelves and its upcoming-interview block (the approved plan, part biblioteca).

Everything is synthetic: a bank, a CV folder and a manual contact list under tmp_path."""
import os
import urllib.parse

import yaml

from tooling import bank, documents, linkedin_connections, referrals, workflow
from tests.test_app import TODAY, _key, mac_zone, running  # noqa: F401
from tests.test_discover import env  # noqa: F401


def _story(root, id, title, body, uses=()):
    (root / "historias").mkdir(parents=True, exist_ok=True)
    header = yaml.safe_dump({"id": id, "title": title, "themes": ["datos"], "uses": list(uses)}, allow_unicode=True)
    (root / "historias" / f"{id}.md").write_text(f"---\n{header}---\n\n{body}\n", encoding="utf-8")


def _shelf(page, name):
    return page.split(f"<h2>{name}</h2>")[1].split("</a>")[0]


def _library(tmp_path, monkeypatch):
    root = tmp_path / "banco"
    _story(root, "a", "Migración de pagos", "Reduje 40% el tiempo.",
           [{"company": "X", "date": "2026-11-01", "outcome": "Bien"}] * 3)
    _story(root, "b", "Equipo en tres países", "Lideré a seis personas.")
    _story(root, "c", "Conflicto con ventas", "Negocié sin cifras.")
    monkeypatch.setattr(bank, "ROOT", root)
    cv = tmp_path / "cv"
    (cv / "variantes" / "anteriores").mkdir(parents=True)
    for name in ("maestro.md", "variantes/datos.md", "variantes/operaciones.md", "variantes/anteriores/viejo.md"):
        (cv / name).write_text("# CV\n", encoding="utf-8")
    monkeypatch.setattr(documents, "CV_ROOT", cv)
    (tmp_path / "contactos.yaml").write_text(
        "- name: Ana Pérez\n  company: Example Co\n  position: Ops Lead\n"
        "- name: Luis Mora\n  company: Example Co\n  position: Director\n", encoding="utf-8")
    monkeypatch.setattr(referrals, "MANUAL_PATH", str(tmp_path / "contactos.yaml"))
    monkeypatch.setattr(linkedin_connections, "CONNECTIONS_PATH", str(tmp_path / "ausente.csv"))
    return cv


def test_each_shelf_gives_its_number_and_status_from_the_module_that_knows_it(running, tmp_path, monkeypatch):
    cv = _library(tmp_path, monkeypatch)
    old = os.path.getmtime(cv / "maestro.md") - 100
    (cv / "maestro.pdf").write_bytes(b"%PDF-1.4")
    os.utime(cv / "maestro.pdf", (old, old))  # printed before the master changed
    page = running.browser.get("/biblioteca")[2]
    historias, documentos, contactos = (_shelf(page, n) for n in ("Historias", "Documentos", "Contactos"))
    # each shelf opens with its answer and is one link to its screen
    assert "<p class=shelf-answer>3 historias · 2 sin cifra</p>" in historias and "Falta una historia de Liderazgo y de 6 temas más." in historias
    assert "La más contada: «Migración de pagos», 3 veces." in historias
    assert "<p class=shelf-answer>CV maestro · 2 variantes</p>" in documentos  # the replaced copy never counts
    assert "CV maestro cambió" in documentos and "1 PDF por reimprimir" in documentos
    assert "<p class=shelf-answer>Sin referencias por confirmar</p>" in contactos and "Sin Connections.csv" in contactos
    assert "Conoces a alguien en 1 de tus" in contactos and "Conocen" not in page
    for name, href in (("Historias", "/banco"), ("Documentos", "/documentos"), ("Contactos", "/contactos")):
        assert f'<a class="box shelf" href="{href}"><h2>{name}</h2>' in page
    assert page.count("<a class=\"box shelf\"") == 3 and "<button" not in page.split("<main")[1].split("</main>")[0] and "Para tu entrevista" not in page


def test_a_shelf_the_code_cannot_compute_is_left_out(running, tmp_path, monkeypatch):
    _library(tmp_path, monkeypatch)
    monkeypatch.setattr(bank, "library", lambda: (_ for _ in ()).throw(OSError("sin banco")))
    page = running.browser.get("/biblioteca")[2]
    assert "<h2>Historias</h2>" not in page and "<h2>Documentos</h2>" in page and "<h2>Contactos</h2>" in page


def test_the_sidebar_keeps_the_library_views_with_their_counts(running, tmp_path, monkeypatch):
    _library(tmp_path, monkeypatch)
    for path in ("/biblioteca", "/banco"):
        side = running.browser.get(path)[2].split("<nav class=side aria-label=Principal>")[1].split("</nav>")[0]
        assert ('Historias<span class=n>3</span></a><a href="/documentos">Documentos<span class=n>3</span></a>'
                '<a href="/contactos">Contactos<span class=n>2</span>') in side


def test_the_interview_block_names_the_day_and_the_chosen_stories_and_is_the_one_filled_button(running, mac_zone, tmp_path, monkeypatch):
    _library(tmp_path, monkeypatch)
    b = running.browser
    key = _key(running, "Senior Program Manager, Operations")
    workflow.decide(key, "To Apply", "2026-11-01")
    workflow.transition(key, "Applied", "To Apply", "2026-11-01")
    workflow.transition(key, "Phone Screen", "Applied", "2026-11-02")
    assert "Para tu entrevista" not in b.get("/biblioteca")[2]  # nothing booked yet
    form = dict(csrf=b.csrf(), k=key, ronda="Phone Screen", fecha="2026-11-26", hora="10:00", zona="America/Mexico_City")
    assert b.post("/preparar/agenda", form)[0] == 303
    page = b.get("/biblioteca")[2]
    k = urllib.parse.quote(key, safe="")
    assert "<h2>Para tu entrevista del jue 26 nov · Example Co</h2>" in page
    assert "Lleva «" in page and "Migración de pagos" in page
    assert f'<a class="btn p" href="/preparar?k={k}">Preparar entrevista</a>' in page
    assert page.split("<main")[1].count('class="btn p"') == 1
