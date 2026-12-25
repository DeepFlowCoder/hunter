"""Helpers and fixtures of test_prefill.py that other test files share; imported from here, never from the test file."""
import http.client
import json
from pathlib import Path
import re
from tooling import prefill
from tests.support_app import _key


FIXTURES = Path(__file__).parent / "fixtures" / "prellenado"


EXTENSION = Path(__file__).parent.parent / "extension"


ORIGIN = "chrome-extension://" + "abcdefghijklmnopabcdefghijklmnop"


FORM_URL = "https://job-boards.greenhouse.io/exampleco/jobs/4001001"


ANA = {"first_name": "Ana", "last_name": "Ficticia", "preferred_name": "Anita", "email": "ana@example.com",
       "phone": "+52 55 0000 0000", "city": "Ciudad de México, México",
       "linkedin": "https://www.linkedin.com/in/ana-ficticia", "portfolio": "https://ana.example.com",
       "github": "https://github.com/ana-ficticia", "work_authorization": "Ciudadana mexicana; sin patrocinio en México.",
       "notice_period": "2 semanas"}


def fields(system):
    return prefill.descriptors(json.loads((FIXTURES / f"{system}.fields.json").read_text(encoding="utf-8")))


def ext(app, path, body=None, *, token=None, origin=ORIGIN, host=None, method="POST", ctype="application/json"):
    c = http.client.HTTPConnection("127.0.0.1", app.port, timeout=10)
    headers = {"Host": host or f"127.0.0.1:{app.port}", "Content-Type": ctype, "X-Prellenado-Version": prefill.extension_version()}
    if origin:
        headers["Origin"] = origin
    if token:
        headers["X-Prellenado-Token"] = token
    c.request(method, path, body=json.dumps(body or {}) if method == "POST" else None, headers=headers)
    r = c.getresponse()
    status, raw = r.status, r.read()
    c.close()
    try:
        return status, json.loads(raw or b"{}")
    except ValueError:
        return status, {"html": raw.decode("utf-8")}  # the app's own refusal page, before the door


def pair(running):
    b = running.browser
    assert b.post("/prellenado/emparejar", {"csrf": b.csrf()})[0] == 303
    code = re.search(r">([A-Z0-9]{4})-([A-Z0-9]{4})<", b.get("/prellenado")[2])
    status, answer = ext(running.app, "/llenar/emparejar", {"code": f"{code[1].lower()} {code[2]}"})
    assert status == 200
    return answer["token"]


def postular(running):
    b = running.browser
    key = _key(running, "Senior Program Manager, Operations")
    assert b.post("/disposicion", {"csrf": b.csrf(), "k": key, "d": "aplicar"})[0] == 303
    return key


def code(text):
    """Source without comments: whole-line // comments, trailing '  // ' comments and <!-- -->."""
    text = re.sub(r"<!--.*?-->", "", text, flags=re.S)
    return "\n".join(line.split("  // ")[0] for line in text.splitlines() if not line.strip().startswith("//"))
