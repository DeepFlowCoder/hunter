"""File answers through the running app: a document, a sent application's file and a recording's audio.

Intent (the request for short locks): each of these answers takes the app lock only to find the role and copy the
file, and streams that copy with the lock released, so a reader that pauses (a save panel left open, an audio element
that buffered enough) keeps no other screen waiting. Synthetic data, no network.
"""
import concurrent.futures
import json
import os
import re
import socket
import time
import urllib.parse
from pathlib import Path

from tests.test_app import _key, running  # noqa: F401
from tests.test_discover import TODAY, env  # noqa: F401
from tests.test_recordings import raw_upload
from tooling import app_core, applications, documents, recordings

BIG = 16 * 1024 * 1024  # more than the server's send buffer and the reader's receive buffer hold together


def _paused_read(running, path, original, change, headers=""):
    """Open `path`, read only the head and stop reading, past the handler's socket timeout: the server's write blocks on
    a full socket. Meanwhile another screen must answer and `change` rewrites the file in place; reading then resumes and
    must get `original` whole, never cut by the timeout that bounds request reads."""
    b = running.browser
    running.app.server.RequestHandlerClass.timeout = 0.5
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 64 * 1024)
    s.settimeout(30)
    s.connect(("127.0.0.1", b.port))
    try:
        s.sendall(f"GET {path} HTTP/1.1\r\nHost: 127.0.0.1:{b.port}\r\nCookie: {b.cookie}\r\n{headers}\r\n".encode())
        received = b""
        while b"\r\n\r\n" not in received:
            received += s.recv(65536)
        head, data = received.split(b"\r\n\r\n", 1)
        total = int(re.search(rb"[Cc]ontent-[Ll]ength: (\d+)", head).group(1))
        assert total == len(original) and len(data) < total
        with concurrent.futures.ThreadPoolExecutor(1) as pool:
            assert pool.submit(b.get, "/").result(timeout=5)[0] == 200, "a screen waited on the paused download"
        change()
        time.sleep(1)
        while len(data) < total:
            chunk = s.recv(1024 * 1024)
            assert chunk, "the download stopped while the reader paused"
            data += chunk
    finally:
        s.close()
    assert data == original, "the answer is not the file as it was when it was read"
    return head.decode("latin-1")


def test_a_paused_document_download_keeps_no_screen_waiting(running):
    b = running.browser
    root = Path(documents.CV_ROOT)
    root.mkdir()
    pdf = root / "maestro.pdf"
    original = b"%PDF-synthetic " + os.urandom(BIG)
    pdf.write_bytes(original)
    head = _paused_read(running, "/documentos/archivo?ruta=maestro.pdf", original,
                        lambda: pdf.write_bytes(b"%PDF-rewritten " + os.urandom(BIG)))
    assert " 200 " in head.split("\r\n", 1)[0] and "attachment; filename*=UTF-8''maestro.pdf" in head
    (root / "maestro.md").write_text("# Synthetic master", encoding="utf-8")
    assert "Synthetic master" in b.get("/documentos/archivo?ruta=maestro.md")[2]
    assert b.get("/documentos/archivo?ruta=ausente.pdf")[0] == 404
    assert b.get("/documentos/archivo?k=missing&ruta=maestro.pdf")[0] == 404


def test_a_paused_application_file_download_keeps_no_screen_waiting(running):
    b = running.browser
    k = _key(running, "Senior Program Manager, Operations")
    variants = Path(applications.VARIANTS_DIR)
    variants.mkdir()
    (variants / "Program-Regulated.pdf").write_bytes(b"%PDF-synthetic " + os.urandom(BIG))
    b.post("/disposicion", {"csrf": b.csrf(), "k": k, "d": "aplicar"})
    cv = applications.attachment(app_core.find_row(k, running.targets), "cv")
    original = cv.read_bytes()
    url = "/postulacion/archivo?k=" + urllib.parse.quote(k, safe="")
    head = _paused_read(running, url + "&tipo=cv", original, lambda: cv.write_bytes(b"%PDF-rewritten " + os.urandom(BIG)))
    assert " 200 " in head.split("\r\n", 1)[0] and 'attachment; filename="CV.pdf"' in head
    assert "Borrador desde plantilla" in b.get(url + "&tipo=nota")[2]
    assert b.get(url + "&tipo=../../outside")[0] == 404


def test_a_paused_recording_keeps_no_screen_waiting_and_ranges_hold(running):
    b = running.browser
    key = _key(running, "Senior Program Manager, Operations")
    original = os.urandom(BIG)
    path = "/grabaciones/subir?" + urllib.parse.urlencode(dict(k=key, fecha=TODAY, ronda="screen", extension=".m4a"))
    status, body = raw_upload(b, path, original, b.csrf())
    assert status == 200
    session = urllib.parse.parse_qs(urllib.parse.urlsplit(json.loads(body)["url"]).query)["sesion"][0]
    audio = recordings.audio_path(recordings.load(app_core.find_row(key, running.targets), session))
    url = "/grabaciones/audio?" + urllib.parse.urlencode(dict(k=key, sesion=session))
    head = _paused_read(running, url, original, lambda: audio.write_bytes(os.urandom(BIG)))
    assert " 200 " in head.split("\r\n", 1)[0] and "audio/mp4" in head
    audio.write_bytes(original)
    head = _paused_read(running, url, original[1000:], lambda: audio.write_bytes(os.urandom(BIG)), "Range: bytes=1000-\r\n")
    assert " 206 " in head.split("\r\n", 1)[0] and f"Content-Range: bytes 1000-{BIG - 1}/{BIG}" in head
    audio.write_bytes(original)
    status, headers, _ = b.get(url, headers={"Range": "bytes=5-9"})
    assert status == 206 and headers["Content-Range"] == f"bytes 5-9/{BIG}" and headers["Content-Length"] == "5"
    assert b.get(url, headers={"Range": f"bytes={BIG}-"})[0] == 416
    assert b.get(url.replace(session, "../../outside"))[0] == 404
