"""The daily notice reaching a paired iPhone through APNs (tooling/apns.py), with no network.

Intent: the iPhone notice's requirements: the push carries nothing of the search (fixed title and body,
mutable-content 1, no badge), only api.push.apple.com, the key goes to the Keychain and never a file, device tokens
live and die with their device and on an APNs 410, and weekends are silent.
"""
import json
import os
import shutil
import subprocess
import urllib.parse

import pytest

from tooling import apns, daily_notice, phone
from tests.test_discover import env  # noqa: F401 (fixture used by running)
from tests.test_app import running  # noqa: F401 (fixture)
from tests.test_daily_notice import seeded  # noqa: F401 (fixture)
from tests.test_phone import HOST, _mac_on
from tests.test_phone_app import call, pair
from tests.test_recordings import raw_upload

TOKEN = "ab" * 32
OTHER = "cd" * 32
KEY_ID, TEAM_ID = "ABC123DEFG", "TEAM123456"

pytestmark = pytest.mark.skipif(not shutil.which("openssl"), reason="openssl makes the test's own APNs key")


def make_key(curve="P-256"):
    """A real PKCS#8 key as Apple's .p8 files are, made for the test."""
    done = subprocess.run(["openssl", "genpkey", "-algorithm", "EC", "-pkeyopt", f"ec_paramgen_curve:{curve}"],
                          capture_output=True, check=True)
    return done.stdout


def fake_window(tmp_path, monkeypatch, answers=None, status=200):
    """A window program that records its arguments and stdin and answers like `busqueda --apns`."""
    log = tmp_path / "apns-requests.log"
    program = tmp_path / "busqueda-apns"
    lines = answers if answers is not None else "STATUS"
    program.write_text(f"""#!/usr/bin/env python3
import json, sys
body = sys.stdin.read()
open({str(log)!r}, "a").write(json.dumps(sys.argv[1:]) + "\\n" + body + "\\n")
request = json.loads(body)
answers = {json.dumps(lines)}
for token in request["tokens"]:
    if answers == "STATUS":
        print(json.dumps({{"token": token, "status": {status}, "reason": ""}}))
    else:
        print(json.dumps({{"token": token, **answers[token]}}))
""")
    program.chmod(0o755)
    monkeypatch.setenv("BUSQUEDA_VENTANA", str(program))
    return log


def requests_sent(log):
    rows = log.read_text().splitlines() if log.exists() else []
    return [(json.loads(rows[i]), json.loads(rows[i + 1])) for i in range(0, len(rows), 2)]


@pytest.fixture
def keyed(tmp_path):
    """APNs configured through the real store_key, with the stub Keychain standing in for the login Keychain."""
    from tooling import gmail_alerts
    apns.store_key(gmail_alerts.Keychain(service=apns.SERVICE), make_key(), KEY_ID, TEAM_ID)


def paired_with_token(running, token=TOKEN):
    _, _, got = pair(running)
    auth = {"Authorization": f"Bearer {got['extensiones']}"}
    status, _ = call(running, "POST", "/api/extensiones/aviso/activar", {"token": token}, headers=auth)
    assert status == 200
    return got, auth


# ---- what leaves the Mac ----

def test_the_push_is_fixed_and_never_holds_the_sentence(seeded, tmp_path, monkeypatch, keyed):
    log = fake_window(tmp_path, monkeypatch)
    phone.save({"enabled": True, "host": HOST, "devices": []})
    phone.add_app_device("iPhone (app)")
    device_id = phone.load()["devices"][0]["id"]
    phone.set_token(device_id, TOKEN)
    state = str(tmp_path / "notice.json")
    assert daily_notice.send("2026-12-01", runner=lambda *a, **k: subprocess.CompletedProcess(a, 0),
                             state_path=state, events_path="/absent.json")
    (args, body), = requests_sent(log)
    sentence = json.loads(open(state).read())["last_text"]
    assert args == ["--apns"]
    assert body["payload"] == {"aps": {"alert": {"title": "Hunter", "body": "Hunter tiene algo para ti"},
                                       "mutable-content": 1}}
    assert body["host"] == "api.push.apple.com" and body["topic"] == "io.github.deepflowcoder.hunter"
    assert body["tokens"] == [TOKEN] and body["key_id"] == KEY_ID and body["team_id"] == TEAM_ID
    assert "decisiones" in sentence
    assert "badge" not in json.dumps(body)
    for word in ("decisiones", "Brezo", "Acme", "Entrevista", sentence):
        assert word not in json.dumps(body, ensure_ascii=False)


def test_the_sentence_is_recorded_before_the_push_leaves(seeded, tmp_path, monkeypatch, keyed):
    """The phone's extension asks the Mac for the sentence the moment the push arrives."""
    fake_window(tmp_path, monkeypatch)
    phone.save({"enabled": True, "host": HOST, "devices": []})
    phone.add_app_device("iPhone (app)")
    phone.set_token(phone.load()["devices"][0]["id"], TOKEN)
    state = str(tmp_path / "notice.json")
    seen = []

    def push(args, **kwargs):
        seen.append(daily_notice.today_sentence("2026-12-01", state))
        return subprocess.CompletedProcess(args, 0, stdout=json.dumps({"token": TOKEN, "status": 200}).encode())

    daily_notice.send("2026-12-01", runner=lambda *a, **k: subprocess.CompletedProcess(a, 0), push_runner=push,
                      state_path=state, events_path="/absent.json")
    assert seen and seen[0] and seen[0]["frase"]


def test_a_weekend_sends_no_push(seeded, tmp_path, monkeypatch, keyed):
    log = fake_window(tmp_path, monkeypatch)
    phone.save({"enabled": True, "host": HOST, "devices": []})
    phone.add_app_device("iPhone (app)")
    phone.set_token(phone.load()["devices"][0]["id"], TOKEN)
    # 2026-12-05 is a Saturday.
    assert daily_notice.send("2026-12-05", runner=lambda *a, **k: subprocess.CompletedProcess(a, 0),
                             state_path=str(tmp_path / "n.json"), events_path="/absent.json") is False
    assert requests_sent(log) == []


def test_without_a_key_nothing_is_pushed_and_the_mac_notice_still_goes(seeded, tmp_path, monkeypatch):
    log = fake_window(tmp_path, monkeypatch)
    phone.save({"enabled": True, "host": HOST, "devices": []})
    phone.add_app_device("iPhone (app)")
    phone.set_token(phone.load()["devices"][0]["id"], TOKEN)
    assert daily_notice.send("2026-12-01", runner=lambda *a, **k: subprocess.CompletedProcess(a, 0),
                             state_path=str(tmp_path / "n.json"), events_path="/absent.json")
    assert requests_sent(log) == []


def test_only_api_push_apple_com_is_ever_the_destination(tmp_path, monkeypatch, keyed):
    log = fake_window(tmp_path, monkeypatch)
    assert apns.request([TOKEN])["host"] == "api.push.apple.com"
    assert [r for _, r in requests_sent(log)] == []
    monkeypatch.setattr(apns, "HOST", "api.sandbox.push.apple.com")
    with pytest.raises(ValueError, match="api.push.apple.com"):
        apns.deliver([TOKEN])
    assert requests_sent(log) == []


def test_a_token_that_is_not_a_device_token_never_reaches_the_window_program(keyed):
    assert apns.request(["../../v1/other", TOKEN, "AB" * 32])["tokens"] == [TOKEN]


# ---- the key ----

def test_the_key_goes_to_the_keychain_and_never_to_a_file(running, tmp_path, stub_credential_store):
    b, csrf = _mac_on(running)
    pem = make_key()
    query = urllib.parse.urlencode({"nombre": "AuthKey_ABC123DEFG.p8", "id": KEY_ID, "equipo": TEAM_ID})
    assert raw_upload(b, f"/telefono/aviso/llave?{query}", pem)[0] == 403  # no CSRF header
    status, body = raw_upload(b, f"/telefono/aviso/llave?{query}", pem, csrf=csrf)
    assert status == 200, body
    keychain = json.loads(open(os.environ["STUB_KEYCHAIN"]).read())
    stored = keychain[f"{apns.SERVICE}|{apns.ACCOUNT}"]
    import base64
    assert base64.b64decode(stored) == pem.strip()
    assert json.loads(open(apns.STATE_PATH).read()) == {"key_id": KEY_ID, "team_id": TEAM_ID, "has_key": True}
    # No file under the private folders holds the key's bytes.
    root = os.path.dirname(os.path.dirname(apns.STATE_PATH))
    for folder, _, names in os.walk(root):
        for name in names:
            path = os.path.join(folder, name)
            if os.path.abspath(path) != os.path.abspath(os.environ["STUB_KEYCHAIN"]):
                assert b"BEGIN PRIVATE KEY" not in open(path, "rb").read(), path


@pytest.mark.parametrize("data", [b"", b"not a key", None, b"-----BEGIN PRIVATE KEY-----\nAAAA\n-----END PRIVATE KEY-----\n"])
def test_a_file_that_is_not_a_p256_key_is_refused_and_stores_nothing(running, data):
    b, csrf = _mac_on(running)
    data = make_key("secp384r1") if data is None else data
    query = urllib.parse.urlencode({"nombre": "k.p8", "id": KEY_ID, "equipo": TEAM_ID})
    status, _ = raw_upload(b, f"/telefono/aviso/llave?{query}", data, csrf=csrf)
    assert status in (400, 413)
    assert not os.path.exists(os.environ["STUB_KEYCHAIN"])
    assert apns.configured() is False


def test_the_ids_must_be_ten_letters_or_digits(running):
    b, csrf = _mac_on(running)
    query = urllib.parse.urlencode({"nombre": "k.p8", "id": "abc", "equipo": TEAM_ID})
    assert raw_upload(b, f"/telefono/aviso/llave?{query}", make_key(), csrf=csrf)[0] == 400
    assert apns.configured() is False


# ---- device tokens ----

def test_a_token_is_kept_per_device_and_the_wrong_credential_or_a_bad_token_is_refused(running):
    got, auth = paired_with_token(running)
    assert phone.load(running.app.phone_state)["devices"][0]["apns_token"] == TOKEN
    assert call(running, "POST", "/api/extensiones/aviso/activar", {"token": "not hex"}, headers=auth)[0] == 400
    assert call(running, "POST", "/api/extensiones/aviso/activar", {"token": OTHER},
                headers={"Authorization": f"Bearer {got['credencial']}"})[0] == 401  # the device credential is no door
    assert phone.load(running.app.phone_state)["devices"][0]["apns_token"] == TOKEN
    assert call(running, "POST", "/api/extensiones/aviso/desactivar", {}, headers=auth)[0] == 200
    assert "apns_token" not in phone.load(running.app.phone_state)["devices"][0]


def test_unpairing_drops_the_token_with_the_device(running):
    paired_with_token(running)
    device_id = phone.load(running.app.phone_state)["devices"][0]["id"]
    assert phone.remove_device(device_id, running.app.phone_state)
    assert phone.tokens(phone.load(running.app.phone_state)) == []
    paired_with_token(running)
    phone.disable(running.app.phone_state)
    assert phone.tokens(phone.load(running.app.phone_state)) == []


def test_apple_410_drops_only_that_token(tmp_path, monkeypatch, keyed):
    phone.save({"enabled": True, "host": HOST, "devices": []})
    phone.add_app_device("iPhone (app)")
    phone.add_app_device("iPad (app)")
    first, second = (d["id"] for d in phone.load()["devices"])
    phone.set_token(first, TOKEN)
    phone.set_token(second, OTHER)
    fake_window(tmp_path, monkeypatch, answers={TOKEN: {"status": 410, "reason": "Unregistered"},
                                                OTHER: {"status": 200, "reason": ""}})
    assert apns.notify() == 1
    assert phone.tokens(phone.load()) == [(second, OTHER)]


def test_a_refused_token_that_was_replaced_meanwhile_is_kept(tmp_path):
    phone.save({"enabled": True, "host": HOST, "devices": []})
    phone.add_app_device("iPhone (app)")
    device_id = phone.load()["devices"][0]["id"]
    phone.set_token(device_id, OTHER)
    assert phone.drop_token(device_id, TOKEN) is False
    assert phone.tokens(phone.load()) == [(device_id, OTHER)]


# ---- Probar aviso ----

def test_probar_aviso_sends_one_now_to_that_device_only(running, tmp_path, monkeypatch, keyed):
    log = fake_window(tmp_path, monkeypatch)
    got, auth = paired_with_token(running)
    status, answer = call(running, "POST", "/api/extensiones/aviso/probar", {}, headers=auth)
    assert status == 200, answer
    (_, body), = requests_sent(log)
    assert body["tokens"] == [TOKEN] and body["payload"]["aps"]["mutable-content"] == 1


def test_probar_aviso_without_a_key_says_so_and_sends_nothing(running, tmp_path, monkeypatch):
    log = fake_window(tmp_path, monkeypatch)
    got, auth = paired_with_token(running)
    status, answer = call(running, "POST", "/api/extensiones/aviso/probar", {}, headers=auth)
    assert status == 409 and "llave" in answer["error"]
    assert requests_sent(log) == []


def test_without_the_window_program_the_switch_says_why(running, keyed, monkeypatch):
    b, _ = _mac_on(running)
    got, auth = paired_with_token(running)
    page = b.get("/ajustes/telefono")[2]
    assert "programa de su ventana" in page
    status, answer = call(running, "POST", "/api/extensiones/aviso/probar", {}, headers=auth)
    assert status == 409 and "ventana" in answer["error"]
