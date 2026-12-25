"""Files picked in the browser: Bienvenida's CV, the bank import and LinkedIn's Connections.csv.

Intent (first-time plan, items 1, 3, 4, 6, 7 and 8): the bytes travel only to Hunter on 127.0.0.1 behind
the session's CSRF token and the Origin allow-list, are read from a scratch file that is gone before the
reply, and a CV proposes exactly what the path route proposed. All files here are synthetic.
"""
import json
import os
import re
import socket
import tempfile

import pytest

from tests.test_app import running  # noqa: F401
from tests.test_cv_profile import CV
from tests.test_discover import env  # noqa: F401
from tests.test_recordings import raw_upload
from tooling import cv_master, cv_profile, linkedin_connections, profile_edit, uploads

CONNECTIONS = ("First Name,Last Name,URL,Email Address,Company,Position,Connected On\n"
               "Ana,Ficticia,,,Example Co,Program Manager,01 Jan 2026\n")


@pytest.fixture
def scratch_root(tmp_path, monkeypatch):
    """Where the upload's scratch folder is made; it must be empty again after every request."""
    root = tmp_path / "scratch"
    root.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(root))
    return root


def _cv(b, data=None, **headers):
    return raw_upload(b, "/bienvenida/cv/subir?nombre=cv.md", CV.encode() if data is None else data,
                      b.csrf("/bienvenida"), **headers)


def test_a_cv_proposes_what_the_path_route_proposed_and_leaves_no_file(running, tmp_path, scratch_root):
    b = running.browser
    path = tmp_path / "cv.md"
    path.write_text(CV, encoding="utf-8")
    expected = cv_profile.draft(str(path), examples=profile_edit.example_words(profile_edit.wizard_bases()))
    expected["maestro"] = cv_master.from_file(path)  # with no master yet, step 3 offers the CV's text as one
    status, _ = _cv(b)
    assert status == 200
    stored = [s["cv_draft"] for s in running.app.sessions.values() if "cv_draft" in s]
    assert stored == [expected]
    assert list(scratch_root.iterdir()) == []


def test_a_refused_cv_leaves_no_file_either(running, scratch_root):
    status, _ = _cv(running.browser, b"Solo un parrafo sin nada reconocible\n")
    assert status == 400 and list(scratch_root.iterdir()) == []


@pytest.mark.parametrize("path", ["/bienvenida/cv/subir?nombre=cv.md", "/banco/subir?nombre=a.md",
                                  "/fuentes/conexiones?nombre=Connections.csv"])
def test_uploads_need_the_session_token_and_an_allowed_origin(running, scratch_root, path):
    b = running.browser
    token = b.csrf("/bienvenida")
    body = CONNECTIONS.encode()
    assert raw_upload(b, path, body)[0] == 403  # no token
    assert raw_upload(b, path, body, "wrong-token")[0] == 403
    assert raw_upload(b, path, body, token, Origin="https://evil.example")[0] == 403
    status, _ = raw_upload(b, path, body, token, Origin=f"http://127.0.0.1:{b.port}")
    assert status in (200, 400)  # past the checks: the file itself is judged now
    assert not os.path.exists(linkedin_connections.CONNECTIONS_PATH) or path.startswith("/fuentes")
    assert list(scratch_root.iterdir()) == []


def test_a_refused_upload_keeps_its_403_readable_while_the_body_is_still_being_sent(running, scratch_root):
    # Intent: the release run failed when a browser sent a file with an expired token; it must see Hunter's 403,
    # not a reset connection. Closing the socket with the body still queued resets it.
    b = running.browser
    payload = b"x" * 600_000
    s = socket.socket()
    s.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 4096)  # too small to hold the body: the send waits on the server
    s.settimeout(10)
    try:
        s.connect(("127.0.0.1", b.port))
        head = (f"POST /fuentes/conexiones?nombre=Connections.csv HTTP/1.1\r\nHost: 127.0.0.1:{b.port}\r\n"
                f"Cookie: {b.cookie}\r\nX-CSRF-Token: wrong-token\r\n"
                f"Content-Type: application/octet-stream\r\nContent-Length: {len(payload)}\r\n\r\n").encode()
        s.sendall(head + payload)
        raw = b""
        while True:
            chunk = s.recv(65536)
            if not chunk:
                break
            raw += chunk
        status, _, rest = raw.partition(b"\r\n")
        assert b" 403 " in status
        assert "Formulario vencido".encode() in rest.split(b"\r\n\r\n", 1)[1]
    finally:
        s.close()
    assert list(scratch_root.iterdir()) == []


def test_a_file_past_the_ceiling_is_refused_unread(running, monkeypatch):
    monkeypatch.setattr(uploads, "MAX_UPLOAD", 100)
    status, answer = _cv(running.browser, b"x" * 101)
    assert status == 413 and "8 MB" in json.loads(answer)["error"]


def test_connections_are_checked_before_they_are_kept(running, tmp_path, monkeypatch):
    kept = tmp_path / "linkedin" / "Connections.csv"
    monkeypatch.setattr(linkedin_connections, "CONNECTIONS_PATH", str(kept))
    b = running.browser
    csrf = b.csrf("/fuentes")
    status, answer = raw_upload(b, "/fuentes/conexiones?nombre=Connections.csv", b"nada que ver\n1,2\n", csrf)
    assert status == 400 and "cabecera" in json.loads(answer)["error"] and not kept.exists()
    status, answer = raw_upload(b, "/fuentes/conexiones?nombre=Connections.csv", CONNECTIONS.encode(), csrf)
    assert status == 200 and kept.read_text(encoding="utf-8") == CONNECTIONS
    assert "1 conexiones disponibles" in b.get("/fuentes")[2]


def test_an_export_whose_lines_end_in_crlf_is_kept_byte_for_byte_and_private(running, tmp_path, monkeypatch):
    """Intent: the approved part «Todas las escrituras privadas por un solo camino» keeps this upload working: CSV
    lines end in CRLF by the format's own rule, and the private write must keep and verify them unchanged."""
    kept = tmp_path / "linkedin" / "Connections.csv"
    monkeypatch.setattr(linkedin_connections, "CONNECTIONS_PATH", str(kept))
    b = running.browser
    body = CONNECTIONS.replace("\n", "\r\n").encode()
    status, answer = raw_upload(b, "/fuentes/conexiones?nombre=Connections.csv", body, b.csrf("/fuentes"))
    assert status == 200, answer
    assert kept.read_bytes() == body and oct(kept.stat().st_mode & 0o777) == "0o600"
    assert "1 conexiones disponibles" in b.get("/fuentes")[2]


def test_the_pickers_replace_the_typed_paths(running):
    b = running.browser
    for page, text in (("/bienvenida", "Elegir mi CV…"), ("/banco", "Elegir archivo…"), ("/fuentes", "Elegir Connections.csv…")):
        html = b.get(page)[2]
        assert text in html and "data-subida=" in html and 'name=ruta' not in html


def test_bienvenida_shows_no_navigation_and_never_a_placeholder_value(running):
    b = running.browser
    for step in ("1", "2", "3"):
        page = b.get(f"/bienvenida?paso={step}&base=ai-fde")[2]
        assert "<nav class=side" not in page and "<nav class=mobile-tabs" not in page
        values = re.findall(r'value="([^"]*)"|<textarea[^>]*>([^<]*)</textarea>', page)
        assert not [v for pair in values for v in pair if re.search(r"&lt;|<your|<remote", v)]
    assert "Paso 3 de 3" in b.get("/bienvenida?paso=3&base=ai-fde")[2]


def test_the_plain_words_are_on_both_screens_and_the_fine_weights_stay_folded(running):
    b = running.browser
    for page in (b.get("/perfil")[2], b.get("/bienvenida?paso=3&base=ai-fde")[2]):
        for words in ("Puestos que buscas", "Rango que buscas", "Palabras que descartan una vacante"):
            assert words in page
    assert "Sueldo mínimo que aceptas" in b.get("/perfil")[2] and "Sueldo mínimo al año" in b.get("/bienvenida?paso=3&base=ai-fde")[2]
    perfil = b.get("/perfil")[2]
    fine = perfil[perfil.index("<details><summary>Afinar la calificación"):]
    for name in ("skills", "band_min", "band_max", "disqualifiers", "seniority", "sector", "tier2", "relocation", "brands",
                 "apply", "consider", "fit_w_role", "fit_ideal"):
        assert f"<textarea name={name}" in fine or f"<input name={name}" in fine  # drawn to be typed, not just carried
    head = perfil[:perfil.index("<details><summary>Afinar la calificación")]
    for name in ("titles", "hard_floor"):
        assert f"<textarea name={name}" in head or f"<input name={name}" in head


def test_crear_perfil_starts_the_first_search_and_goes_to_como_va(running):
    b = running.browser
    form = {"csrf": b.csrf("/bienvenida"), "base": "ai-fde", "name": "datos", "titles": "analista de datos: 25",
            "pais": "CO", "ciudades": "Bogotá", "skills": "datos: sql"}
    status, headers, _ = b.post("/bienvenida", form)
    assert (status, headers["Location"]) == (303, "/")
    assert running.app.search.status["started"]
    if running.app.search.thread:
        running.app.search.thread.join(30)
    assert "Crear perfil y buscar" in b.get("/bienvenida?paso=3&base=ai-fde")[2]
