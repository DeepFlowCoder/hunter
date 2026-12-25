"""Helpers and fixtures of test_formulario_ui.py that other test files share; imported from here, never from the test file."""
import http.client
import json
import pytest
from pathlib import Path
from tooling import applications
from tests.support_prefill import ANA, postular


PDF = b"%PDF-1.4 synthetic cv for tests\n"


def credential(running):
    """What the launcher would hand the window: read from the file the app leaves beside the entry link."""
    return Path(running.app.entry_path + "-ventana").read_text()


@pytest.fixture
def role(running):
    """The fixture's best role, decided Postular, with a CV PDF and Mis datos: what a person has done before filling."""
    b = running.browser
    key = postular(running)
    Path(applications.VARIANTS_DIR).mkdir(parents=True, exist_ok=True)
    (Path(applications.VARIANTS_DIR) / "Program-Regulated.pdf").write_bytes(PDF)
    assert b.post("/prellenado/datos", {"csrf": b.csrf(), **ANA})[0] == 303
    return key


def win(app, path, body=None, *, cred, origin=None, host=None, method="POST", ctype="application/json"):
    c = http.client.HTTPConnection("127.0.0.1", app.port, timeout=10)
    headers = {"Host": host or f"127.0.0.1:{app.port}", "Content-Type": ctype}
    if cred is not None:
        headers["X-Ventana-Clave"] = cred
    if origin:
        headers["Origin"] = origin
    c.request(method, path, body=json.dumps(body or {}) if method == "POST" else None, headers=headers)
    r = c.getresponse()
    status, raw = r.status, r.read()
    c.close()
    try:
        return status, json.loads(raw or b"{}")
    except ValueError:
        return status, {"html": raw.decode("utf-8")}  # the app's own refusal page for a foreign Host, before the door
