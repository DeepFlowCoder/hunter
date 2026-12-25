"""Tus datos through the running app: the export download, the .zip and folder uploads, the preview and the swap.

Intent (the request to export and import data): «Exportar mis datos» entrega Hunter-datos-AAAA-MM-DD.zip; un .zip de hasta 2 GB (el mismo límite que la carpeta) y una
carpeta (archivo por archivo, nunca una ruta) llegan a un temporal; antes de «Importar» se ve qué trae; las pantallas
muestran lo importado sin reiniciar y al terminar dice «N archivos, iguales al .zip». Synthetic data, no network.
"""
import datetime
import http.client
import io
import json
import os
import re
import sqlite3
import tempfile
import time
import urllib.parse
import zipfile

import pytest

from tests.support_discover import TODAY
from tests.support_datos_zip import make_search, tree
from tests.support_decision_cards import card, cards_of, press
from tests.support_recordings import raw_upload
from tooling import datos_zip, pipeline_db


@pytest.fixture
def two_macs(running, tmp_path, monkeypatch):
    """The running app, with a «Mi búsqueda» holding the discovered roles (the old Mac) and an empty one (the new Mac)."""
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path / "tmp"))
    os.makedirs(tmp_path / "tmp")
    old, new = tmp_path / "mac-vieja", tmp_path / "mac-nueva"
    old.mkdir()
    new.mkdir()
    (old / "data").mkdir()
    import shutil
    shutil.copyfile(running.db, old / "data" / "pipeline.sqlite")
    make_search(str(old), rows=(), extra=False)
    monkeypatch.setattr(pipeline_db, "DB", str(old / "data" / "pipeline.sqlite"))
    running.app.data_root = str(old)
    running.old, running.new = old, new
    return running


def titles(path):
    con = sqlite3.connect(path)
    try:
        return sorted(r[0] for r in con.execute("SELECT title FROM opportunities"))
    finally:
        con.close()


def move_to_new_mac(env, monkeypatch):
    monkeypatch.setattr(pipeline_db, "DB", str(env.new / "data" / "pipeline.sqlite"))
    env.app.data_root = str(env.new)


def export_response(env, csrf=None):
    b = env.browser
    form = {"csrf": csrf or b.csrf("/ajustes")}
    conn = http.client.HTTPConnection("127.0.0.1", b.port, timeout=10)
    conn.request("POST", "/ajustes/exportar", body=urllib.parse.urlencode(form),
                 headers={"Cookie": b.cookie, "Content-Type": "application/x-www-form-urlencoded"})
    reply = conn.getresponse()
    out = reply.status, dict(reply.getheaders()), reply.read()
    conn.close()
    return out


def export_bytes(env):
    return export_response(env)[2]


def test_export_is_a_dated_zip_whose_list_matches_its_files(two_macs):
    b = two_macs.browser
    assert "Exportar mis datos" in b.get("/ajustes")[2]
    assert b.post("/ajustes/exportar", {})[0] == 403  # no CSRF token
    status, hdrs, data = export_response(two_macs)
    assert status == 200 and hdrs["Content-Type"] == "application/zip" and int(hdrs["Content-Length"]) == len(data)
    assert hdrs["Content-Disposition"] == f'attachment; filename="Hunter-datos-{datetime.date.today().isoformat()}.zip"'
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        manifest = json.loads(z.read("hunter-datos.json"))
        assert {e["ruta"] for e in manifest["archivos"]} == set(z.namelist()) - {"hunter-datos.json"}


def test_an_export_over_the_import_limit_warns_and_still_hands_over_the_zip_after_one_confirmation(two_macs, monkeypatch):
    """The person's words: keep their data outside Hunter. Past 2 GB Hunter cannot import the .zip back, so it says so first."""
    monkeypatch.setattr(datos_zip, "MAX_BYTES", 10)
    env = two_macs
    status, hdrs, page = export_response(env)
    assert status == 200 and "Content-Disposition" not in hdrs and b"no podr" in page
    csrf = env.browser.csrf("/ajustes")
    conn = http.client.HTTPConnection("127.0.0.1", env.browser.port, timeout=10)
    conn.request("POST", "/ajustes/exportar", body=urllib.parse.urlencode({"csrf": csrf, "seguir": "1"}),
                 headers={"Cookie": env.browser.cookie, "Content-Type": "application/x-www-form-urlencoded"})
    reply = conn.getresponse()
    body = reply.read()
    assert reply.status == 200 and reply.getheader("Content-Type") == "application/zip"
    with zipfile.ZipFile(io.BytesIO(body)) as z:
        assert "hunter-datos.json" in z.namelist()
    conn.close()


def test_zip_upload_preview_confirm_and_screens_show_it_without_restart(two_macs, monkeypatch):
    env = two_macs
    b = env.browser
    zipped = export_bytes(env)
    roles = titles(str(env.old / "data" / "pipeline.sqlite"))
    assert roles
    move_to_new_mac(env, monkeypatch)
    csrf = b.csrf("/ajustes")
    assert raw_upload(b, "/ajustes/importar/zip", zipped)[0] == 403
    assert raw_upload(b, "/ajustes/importar/zip", zipped, csrf, Origin="https://untrusted.invalid")[0] == 403
    status, body = raw_upload(b, "/ajustes/importar/zip", zipped, csrf)
    assert status == 200 and json.loads(body)["url"] == "/ajustes/importar/vista"
    page = b.get("/ajustes/importar/vista")[2]
    assert f"<b>{len(roles)}</b> vacantes" in page and "<b>2</b> perfiles" in page
    assert "<b>2</b> historias" in page and "<b>3</b> documentos" in page
    assert not (env.new / "data").exists()  # the preview wrote nothing
    status, _, done = b.req("POST", "/ajustes/importar/confirmar", form={"csrf": csrf})
    assert status == 200
    n = len(os.listdir(env.new / "data" / "profiles")) and re.search(r"(\d+) archivos, iguales al \.zip", done)
    assert n and int(n.group(1)) == len(tree(env.new, skip=(datos_zip.RECORD_REL,)))  # this Mac's note of the import is not from the .zip
    for item in ("Llave de IA", "Gmail", "Extensión de Chrome", "Búsqueda diaria", "Teléfono"):
        assert item in done
    assert titles(str(env.new / "data" / "pipeline.sqlite")) == roles
    key = sqlite3.connect(env.new / "data" / "pipeline.sqlite").execute("SELECT key FROM opportunities WHERE title=?", (roles[0],)).fetchone()[0]
    status, _, page = b.get("/vacante?k=" + urllib.parse.quote(key, safe=""))
    assert status == 200 and roles[0] in page  # read by the running app, no restart
    assert b.req("POST", "/ajustes/importar/confirmar", form={"csrf": csrf})[0] == 303  # nothing left to import


def test_after_an_import_ajustes_lists_what_is_missing_until_the_person_says_it_is_in_place(two_macs, monkeypatch):
    """Intent (approved plan «Hunter como usuario», part tarjetas-de-decision): «Lo que falta» tras importar, as a card;
    the card home moved it to Ajustes, beside the settings it names."""
    env = two_macs
    b = env.browser
    zipped = export_bytes(env)
    move_to_new_mac(env, monkeypatch)
    csrf = b.csrf("/ajustes")
    raw_upload(b, "/ajustes/importar/zip", zipped, csrf)
    assert b.req("POST", "/ajustes/importar/confirmar", form={"csrf": csrf})[0] == 200
    assert json.loads((env.new / "data" / "import_record.json").read_text(encoding="utf-8")) == {"imported_on": TODAY}
    assert "Lo que falta" not in [c["title"] for c in cards_of(b.get("/")[2])]
    settings = b.get("/ajustes")[2]
    missing = card(settings, "Lo que falta")
    for item in ("Llave de IA", "Gmail", "Extensión de Chrome", "Búsqueda diaria", "Teléfono"):
        assert item in missing["text"], item
    assert press(b, missing, "Ya quedó")[1]["Location"] == "/ajustes"
    assert json.loads((env.new / "data" / "import_record.json").read_text(encoding="utf-8")) == {"imported_on": TODAY, "done_on": TODAY}
    assert "Lo que falta" not in [c["title"] for c in cards_of(b.get("/ajustes")[2])]
    b.post("/conversacion/pendientes", {"csrf": b.csrf()})  # nothing waits any more
    assert "No hay una importación pendiente en esta Mac." in b.get("/ajustes")[2]
    with zipfile.ZipFile(io.BytesIO(export_bytes(env))) as z:  # the note describes this Mac: it does not travel
        assert "data/import_record.json" not in z.namelist() and "data/pipeline.sqlite" in z.namelist()


def test_an_import_offered_by_the_conversation_card_comes_back_to_it_when_cancelled(two_macs):
    env = two_macs
    b = env.browser
    zipped = export_bytes(env)
    (env.profiles / "test.yaml").unlink()  # a first start: the home offers «Empecemos» with the import folded
    home = b.get("/")[2]
    assert cards_of(home)[0]["title"] == "Empecemos"
    csrf = b.csrf("/")
    assert raw_upload(b, "/ajustes/importar/zip", zipped, csrf)[0] == 200
    status, hdrs, _ = b.req("POST", "/ajustes/importar/cancelar", form={"csrf": csrf})
    assert (status, hdrs["Location"]) == (303, "/")
    b.get("/ajustes")  # Ajustes offers the import itself
    raw_upload(b, "/ajustes/importar/zip", zipped, csrf)
    assert b.req("POST", "/ajustes/importar/cancelar", form={"csrf": csrf})[1]["Location"] == "/ajustes"


def test_a_bad_zip_is_refused_with_its_reason_and_leaves_the_folders_alone(two_macs, monkeypatch, tmp_path):
    env = two_macs
    b = env.browser
    bad = io.BytesIO()
    with zipfile.ZipFile(bad, "w") as z:
        z.writestr("data/../../fuera.txt", "x")
        z.writestr("data/targets.yaml", "companies: []\n")
    move_to_new_mac(env, monkeypatch)
    status, body = raw_upload(b, "/ajustes/importar/zip", bad.getvalue(), b.csrf("/ajustes"))
    assert status == 400 and "«..»" in json.loads(body)["error"]
    assert not any(env.new.iterdir()) and not (tmp_path / "fuera.txt").exists()


def test_a_zip_over_2_gb_is_refused_before_it_is_read(two_macs):
    b = two_macs.browser
    csrf = b.csrf("/ajustes")
    conn = http.client.HTTPConnection("127.0.0.1", b.port, timeout=10)
    conn.putrequest("POST", "/ajustes/importar/zip")
    for k, v in {"Cookie": b.cookie, "X-CSRF-Token": csrf, "Content-Type": "application/octet-stream",
                 "Content-Length": str(2 * 1024 ** 3 + 1)}.items():
        conn.putheader(k, v)
    conn.endheaders()
    reply = conn.getresponse()
    assert reply.status == 413 and "2 GB" in json.loads(reply.read())["error"]
    conn.close()


def test_a_folder_arrives_file_by_file_and_code_is_never_kept(two_macs, monkeypatch):
    env = two_macs
    b = env.browser
    make_search(str(env.old), rows=("Analista A",), extra=False)
    (env.old / "Opportunities" / "acme" / "vacio.md").write_text("", encoding="utf-8")
    (env.old / "data" / "models").mkdir()
    (env.old / "data" / "models" / "pesado.bin").write_bytes(b"m" * 5000)
    (env.old / "tooling").mkdir()
    (env.old / "tooling" / "app.py").write_text("codigo", encoding="utf-8")
    move_to_new_mac(env, monkeypatch)
    csrf = b.csrf("/ajustes")
    conn = http.client.HTTPConnection("127.0.0.1", b.port, timeout=10)
    conn.request("POST", "/ajustes/importar/empezar", body=b"x",
                 headers={"Cookie": b.cookie, "X-CSRF-Token": csrf, "Content-Type": "application/octet-stream"})
    assert conn.getresponse().status == 200
    conn.close()
    sent = 0
    for rel in sorted(tree(env.old)):
        data = (env.old / rel).read_bytes()
        query = urllib.parse.urlencode({"ruta": "Mi búsqueda/" + rel, "m": "1765400000"})
        status, _ = raw_upload(b, "/ajustes/importar/archivo?" + query, data, csrf)
        assert status == 200, rel
        sent += 1
    assert sent == len(tree(env.old))  # includes an empty file, a model that is never kept and code
    status, body = raw_upload(b, "/ajustes/importar/listo", b"x", csrf)
    assert status == 200
    assert f"<b>{len(titles(str(env.old / 'data' / 'pipeline.sqlite')))}</b> vacantes" in b.get("/ajustes/importar/vista")[2]
    b.req("POST", "/ajustes/importar/confirmar", form={"csrf": csrf})
    assert not (env.new / "tooling").exists() and not (env.new / "data" / "models").exists()
    assert (env.new / "Opportunities" / "acme" / "vacio.md").read_bytes() == b""
    assert (env.new / "Opportunities" / "acme" / "cv.md").exists()


def test_a_folder_without_data_or_opportunities_is_refused_with_its_reason_and_writes_nothing(two_macs, monkeypatch):
    """Intent: «importar algún folder»: a project folder holding only code and .git is not a Hunter search."""
    env = two_macs
    b = env.browser
    move_to_new_mac(env, monkeypatch)
    csrf = b.csrf("/ajustes")
    assert raw_upload(b, "/ajustes/importar/empezar", b"x", csrf)[0] == 200
    for rel in ("tooling/app.py", "README.md", ".git/HEAD"):
        query = urllib.parse.urlencode({"ruta": "proyecto/" + rel, "m": "1765400000"})
        assert raw_upload(b, "/ajustes/importar/archivo?" + query, b"x", csrf)[0] == 200
    status, body = raw_upload(b, "/ajustes/importar/listo", b"x", csrf)
    assert status == 400 and "No encontré data/ ni Opportunities/" in json.loads(body)["error"]
    assert not (env.new / "data").exists() and os.listdir(tempfile.gettempdir()) == []


def test_cancel_removes_the_staged_files_and_phone_sessions_cannot_import(two_macs, monkeypatch, tmp_path):
    env = two_macs
    b = env.browser
    zipped = export_bytes(env)
    csrf = b.csrf("/ajustes")
    raw_upload(b, "/ajustes/importar/zip", zipped, csrf)
    held = [n for n in os.listdir(tempfile.gettempdir()) if n.startswith("hunter-import-")]
    assert held
    assert b.req("POST", "/ajustes/importar/cancelar", form={"csrf": csrf})[0] == 303
    assert os.listdir(tempfile.gettempdir()) == []
    sid = next(iter(env.app.sessions))
    env.app.sessions[sid]["via"] = "phone"
    assert b.req("POST", "/ajustes/exportar", form={"csrf": csrf})[0] == 403
    assert raw_upload(b, "/ajustes/importar/zip", zipped, csrf)[0] == 400
    assert raw_upload(b, "/ajustes/importar/empezar", b"x", csrf)[0] == 400


def test_a_phone_session_cannot_continue_a_folder_import_the_mac_started(two_macs):
    env = two_macs
    b = env.browser
    csrf = b.csrf("/ajustes")
    assert raw_upload(b, "/ajustes/importar/empezar", b"x", csrf)[0] == 200
    sid = next(iter(env.app.sessions))
    mac_via = env.app.sessions[sid].get("via")
    env.app.sessions[sid]["via"] = "phone"
    for route in ("archivo?ruta=data/x", "listo"):
        status, body = raw_upload(b, "/ajustes/importar/" + route, b"x", csrf)
        assert status == 400 and "solo desde la Mac" in json.loads(body)["error"], route
    env.app.sessions[sid]["via"] = mac_via
    assert raw_upload(b, "/ajustes/importar/archivo?ruta=data/x", b"x", csrf)[0] == 200  # the staged import survived


def test_bienvenida_step_one_offers_to_bring_your_data_and_ajustes_has_both_actions(running, monkeypatch):
    from tooling import profile_ui
    b = running.browser
    page = b.get("/ajustes")[2]
    assert "Tus datos" in page and "Exportar mis datos" in page and "Importar una carpeta o un .zip" in page
    assert "¿Ya usabas Hunter?" not in b.get("/bienvenida")[2]  # someone with a profile is adding one, not arriving
    monkeypatch.setattr(profile_ui, "private_profiles", lambda: [])
    welcome = b.get("/bienvenida")[2]
    assert "¿Ya usabas Hunter? Trae tus datos" in welcome and "data-subida=\"/ajustes/importar/zip\"" in welcome
    assert "data-carpeta=\"/ajustes/importar\"" in welcome and "webkitdirectory" in welcome


def test_the_export_survives_a_reader_that_pauses(running, tmp_path):
    # The socket timeout bounds request reads, never a streamed download: a reader that pauses
    # past it (the save panel stays open) still gets the whole .zip.
    import socket as sock
    a, b = running.app, running.browser
    a.server.RequestHandlerClass.timeout = 1
    root = tmp_path / "mi-busqueda"
    (root / "data").mkdir(parents=True, exist_ok=True)
    (root / "data" / "big.bin").write_bytes(os.urandom(4 * 1024 * 1024))
    s = sock.create_connection(("127.0.0.1", b.port), timeout=30)
    try:
        body = urllib.parse.urlencode({"csrf": b.csrf("/ajustes")})
        s.sendall((f"POST /ajustes/exportar HTTP/1.1\r\nHost: 127.0.0.1:{b.port}\r\nCookie: {b.cookie}\r\n"
                   f"Content-Type: application/x-www-form-urlencoded\r\nContent-Length: {len(body)}\r\n\r\n").encode() + body.encode())
        received = b""
        while b"\r\n\r\n" not in received:
            received += s.recv(65536)
        head, data = received.split(b"\r\n\r\n", 1)
        assert b" 200 " in head.split(b"\r\n", 1)[0]
        total = int(re.search(rb"[Cc]ontent-[Ll]ength: (\d+)", head).group(1))
        time.sleep(2)  # longer than the handler's socket timeout: the writer must not be cut
        while len(data) < total:
            chunk = s.recv(65536)
            assert chunk, "the export stopped when the reader paused"
            data += chunk
    finally:
        s.close()
    assert "data/big.bin" in zipfile.ZipFile(io.BytesIO(data)).namelist()


def test_other_screens_answer_while_a_paused_reader_holds_the_export(running, tmp_path):
    # The save panel stays open with the download half read: the export streams outside the app lock, so the other
    # screens answer meanwhile (the request for short locks), and the whole .zip still arrives once reading resumes.
    import concurrent.futures
    import hashlib
    import socket as sock
    b = running.browser
    root = tmp_path / "mi-busqueda"
    (root / "data").mkdir(parents=True, exist_ok=True)
    (root / "data" / "big.bin").write_bytes(os.urandom(16 * 1024 * 1024))  # more than both socket buffers hold
    s = sock.socket(sock.AF_INET, sock.SOCK_STREAM)
    s.setsockopt(sock.SOL_SOCKET, sock.SO_RCVBUF, 64 * 1024)
    s.settimeout(30)
    s.connect(("127.0.0.1", b.port))
    try:
        body = urllib.parse.urlencode({"csrf": b.csrf("/ajustes")})
        s.sendall((f"POST /ajustes/exportar HTTP/1.1\r\nHost: 127.0.0.1:{b.port}\r\nCookie: {b.cookie}\r\n"
                   f"Content-Type: application/x-www-form-urlencoded\r\nContent-Length: {len(body)}\r\n\r\n").encode() + body.encode())
        received = b""
        while b"\r\n\r\n" not in received:
            received += s.recv(65536)
        head, data = received.split(b"\r\n\r\n", 1)
        assert b" 200 " in head.split(b"\r\n", 1)[0]
        total = int(re.search(rb"[Cc]ontent-[Ll]ength: (\d+)", head).group(1))
        with concurrent.futures.ThreadPoolExecutor(1) as pool:  # the reader reads nothing more meanwhile
            assert pool.submit(b.get, "/ajustes").result(timeout=5)[0] == 200
        while len(data) < total:
            chunk = s.recv(1024 * 1024)
            assert chunk, "the export stopped while the reader paused"
            data += chunk
    finally:
        s.close()
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        manifest = json.loads(z.read(datos_zip.MANIFIESTO))
        assert "data/big.bin" in [entry["ruta"] for entry in manifest["archivos"]]
        for entry in manifest["archivos"]:
            assert hashlib.sha256(z.read(entry["ruta"])).hexdigest() == entry["sha256"], entry["ruta"]
