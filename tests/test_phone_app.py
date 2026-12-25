"""The iPhone app's door: JSON pairing, the Mac's proof, and requests that work once.

Intent (the phone plan's part on credentials that cannot be repeated): another account on the same Mac can listen
on Hunter's port while Hunter is off, so the app first checks it talks to its own Mac (a challenge answered with
an HMAC over a key the Mac keeps in its Keychain) and then signs every request (method, route, time and nonce),
which the Mac refuses when repeated, instead of sending a fixed credential. A wrong pairing code or token does not
spend the live pairing.
"""
import base64
import datetime
import hashlib
import json
import os

from tooling import daily_notice, phone, phone_keys
from tests.support_phone import ORIGIN, _mac_on
from tests.phone_app_client import AppPhone, raw
from tests.support_phone_app import call, mint, pair
from tests.phone_key import Key

KEYCHAIN_ITEM = "job-search-as-a-process.telefono|llaves"


def stored_keys(stub_credential_store):
    """The phone keys item of the stub Keychain, decoded the way the Mac stores it."""
    value = stub_credential_store.items().get(KEYCHAIN_ITEM)
    return json.loads(base64.b64decode(value))["dispositivos"] if value else {}


def sha256(text):
    return hashlib.sha256(text.encode()).hexdigest()


def break_the_keychain():
    """The stub `security` then fails on every call, as a locked or refusing Keychain would."""
    with open(os.environ["STUB_KEYCHAIN"], "w") as f:
        f.write("not json")


# ---- pairing ----

def test_the_app_pairs_by_qr_token_and_its_keys_live_only_in_the_keychain(running, stub_credential_store):
    b, csrf = _mac_on(running)
    token, _ = mint(running, b, csrf)
    status, got = call(running, "POST", "/api/emparejar", {"t": token})
    assert status == 200 and set(got) == {"dispositivo", "llave_app", "llave_extensiones"}
    assert len(got["llave_app"]) == len(got["llave_extensiones"]) == 43 and got["llave_app"] != got["llave_extensiones"]
    device, = phone.load(running.app.phone_state)["devices"]
    assert device["id"] == got["dispositivo"] and device["label"] == "iPhone (app)" and device["signed"] is True
    on_disk = open(running.app.phone_state).read()
    assert "hash" not in device and got["llave_app"] not in on_disk and got["llave_extensiones"] not in on_disk
    assert stored_keys(stub_credential_store) == {
        got["dispositivo"]: {"app": got["llave_app"], "extensiones": got["llave_extensiones"]}}


def test_the_app_pairs_by_typed_code_and_the_pairing_is_spent(running):
    _, _, app = pair(running, "codigo")
    devices = phone.load(running.app.phone_state)["devices"]
    assert [d["id"] for d in devices] == [app.device]  # the replay inside pair() paired nothing


def test_a_wrong_token_or_code_does_not_spend_the_live_pairing(running):
    b, csrf = _mac_on(running)
    token, code = mint(running, b, csrf)
    wrong_code = "00000000" if code != "00000000" else "11111111"
    assert call(running, "POST", "/api/emparejar", {"t": "not-the-token"})[0] == 403
    assert call(running, "POST", "/api/emparejar", {"codigo": wrong_code})[0] == 403
    assert call(running, "POST", "/api/emparejar", {"t": token})[0] == 200


def test_five_wrong_tries_of_either_kind_spend_the_pairing(running):
    b, csrf = _mac_on(running)
    token, code = mint(running, b, csrf)
    wrong = "00000000" if code != "00000000" else "11111111"
    for body in ({"t": "nope"}, {"codigo": wrong}, {"t": "nope"}, {"codigo": wrong}, {"t": "nope"}):
        assert call(running, "POST", "/api/emparejar", body)[0] == 403
    assert call(running, "POST", "/api/emparejar", {"t": token})[0] == 403
    assert call(running, "POST", "/api/emparejar", {"codigo": code})[0] == 403
    assert phone.load(running.app.phone_state).get("devices", []) == []


def test_pairing_is_refused_off_the_tailnet_host_and_without_json(running):
    b, csrf = _mac_on(running)
    token, _ = mint(running, b, csrf)
    assert call(running, "POST", "/api/emparejar", {"t": token}, host=f"127.0.0.1:{running.app.port}")[0] == 403
    assert call(running, "POST", "/api/emparejar", {"t": token}, headers={"Content-Type": "text/plain"})[0] == 415
    assert call(running, "POST", "/api/emparejar", {"t": token}, headers={"Origin": "https://evil.example.com"})[0] == 403
    assert call(running, "POST", "/api/emparejar", {"t": token}, headers={"Origin": ORIGIN})[0] == 200


def test_a_keychain_that_cannot_be_written_pairs_nothing_and_says_so(running):
    b, csrf = _mac_on(running)
    token, _ = mint(running, b, csrf)
    break_the_keychain()
    status, got = call(running, "POST", "/api/emparejar", {"t": token})
    assert status == 503 and "llavero" in got["error"]
    assert phone.load(running.app.phone_state).get("devices", []) == []


# ---- the Mac's proof ----

def test_the_mac_proves_it_holds_each_key_and_names_its_server_run(running):
    _, _, app = pair(running)
    for purpose in ("app", "extensiones"):
        status, answer = app.challenge(purpose)  # AppPhone checks the HMAC with the key the phone holds
        assert status == 200 and answer["servidor"] == running.app.phone_keys.server
        assert abs(answer["hora"] - datetime.datetime.now().timestamp()) < 60


def test_the_challenge_answers_nothing_for_an_unknown_device_or_a_bad_request(running):
    _, _, app = pair(running)
    nonce = "a" * 24
    assert call(running, "GET", f"/api/reto?dispositivo=nadie123&nonce={nonce}&uso=app")[0] == 401
    assert call(running, "GET", f"/api/reto?dispositivo={app.device}&nonce=short&uso=app")[0] == 400
    assert call(running, "GET", f"/api/reto?dispositivo={app.device}&nonce={nonce}&uso=todo")[0] == 400
    assert call(running, "GET", f"/api/reto?dispositivo={app.device}&nonce={nonce}&uso=app",
                host=f"127.0.0.1:{running.app.port}")[0] == 403
    assert call(running, "POST", f"/api/reto?dispositivo={app.device}&nonce={nonce}&uso=app", {})[0] == 405


def test_a_locked_keychain_answers_503_and_opens_nothing(running):
    _, _, app = pair(running)
    running.app.phone_keys = phone_keys.Store()  # a new run must read the Keychain again
    break_the_keychain()
    status, answer = call(running, "GET", f"/api/reto?dispositivo={app.device}&nonce={'b' * 24}&uso=app")
    assert status == 503 and "llavero" in answer["error"]


# ---- signed requests ----

def test_a_signed_request_works_once_and_its_copy_is_refused(running):
    _, _, app = pair(running)
    assert app.call("GET", "/api/extensiones/frase")[0] == 200
    copied = app.last
    assert app.resend("GET", "/api/extensiones/frase", header=copied)[0] == 403
    assert app.resend("POST", "/api/extensiones/compartir", {"url": "https://example.com/x"}, header=copied)[0] == 403
    assert app.call("GET", "/api/extensiones/frase")[0] == 200  # a fresh one still works


def test_a_request_signed_for_another_time_server_run_route_or_key_is_refused(running):
    _, _, app = pair(running)
    # The Mac's clock stands still: its proof gives whole seconds, so a second ticking before a later request
    # would bring the one signed WINDOW + 1 ahead back inside the window.
    at = datetime.datetime.now().timestamp()
    running.app.phone_keys.clock = lambda: at
    _, proof = app.challenge("extensiones")
    server, now = proof["servidor"], proof["hora"]
    path = "/api/extensiones/frase"

    def send(header):
        return app.resend("GET", path, header=header)[0]

    assert send(app.header("extensiones", "GET", path, server, now - phone_keys.WINDOW - 1)) == 403
    assert send(app.header("extensiones", "GET", path, server, now + phone_keys.WINDOW + 1)) == 403
    assert send(app.header("extensiones", "GET", path, "another-server-run", now)) == 403
    assert send(app.header("extensiones", "GET", "/api/extensiones/compartir", server, now)) == 403
    assert send(app.header("extensiones", "POST", path, server, now)) == 403
    assert send(app.header("extensiones", "GET", path, server, now, key=app.keys["app"])) == 403
    assert send(app.header("app", "GET", path, server, now)) == 403
    assert send(app.header("extensiones", "GET", path, server, now)) == 200


def test_a_request_signed_before_hunter_restarted_opens_nothing_after(running):
    _, _, app = pair(running)
    assert app.call("GET", "/api/extensiones/frase")[0] == 200
    before = app.last
    running.app.phone_keys = phone_keys.Store()  # what a new start builds: a new server run, keys read again
    assert app.resend("GET", "/api/extensiones/frase", header=before)[0] == 403
    assert app.call("GET", "/api/extensiones/frase")[0] == 200  # the keys came back from the Keychain


def test_a_fixed_credential_opens_nothing(running):
    _, _, app = pair(running)
    key = phone_keys.b64url(app.keys["extensiones"])
    for headers in ({}, {"Authorization": f"Bearer {key}"}, {"Authorization": "Bearer nope"},
                    {"Authorization": f"Hunter dispositivo={app.device}"}):
        assert call(running, "GET", "/api/extensiones/frase", headers=headers)[0] == 401
    assert call(running, "GET", "/", headers={"Cookie": f"{running.app.device_cookie}={key}"})[0] == 403
    assert call(running, "GET", "/api/extensiones/otra")[0] == 404


def test_the_app_key_opens_a_session_that_lives_in_this_server_and_the_extensions_key_does_not(running):
    _, _, app = pair(running)
    status, answer = app.session()
    assert status == 200 and answer["cookie"] == running.app.cookie
    jar = {"Cookie": f"{answer['cookie']}={answer['sesion']}"}
    assert call(running, "GET", "/", headers=jar)[0] == 200
    assert running.app.sessions[answer["sesion"]]["via"] == "phone"
    assert app.call("POST", "/api/sesion", purpose="extensiones")[0] == 403
    assert app.call("GET", "/api/extensiones/frase", purpose="app")[0] == 403
    status, again = app.session()  # a new session ends the device's earlier one
    assert status == 200 and call(running, "GET", "/", headers=jar)[0] == 403
    assert call(running, "GET", "/", headers={"Cookie": f"{again['cookie']}={again['sesion']}"})[0] == 200
    running.app.sessions.clear()  # what stopping Hunter does to every session
    assert call(running, "GET", "/", headers={"Cookie": f"{again['cookie']}={again['sesion']}"})[0] == 403


def test_a_tailnet_answer_without_a_session_says_so_for_the_app(running):
    pair(running)
    for method in ("GET", "POST"):
        status, _, headers = raw(running.app.port, method, "/", {} if method == "POST" else None)
        assert status == 403 and headers.get("X-Hunter-Session") == "none"
    status, _, headers = raw(running.app.port, "GET", "/", host=f"127.0.0.1:{running.app.port}")
    assert "X-Hunter-Session" not in headers


def test_keys_and_sessions_end_with_their_device(running, stub_credential_store):
    b, csrf, app = pair(running)
    _, opened = app.session()
    jar = {"Cookie": f"{opened['cookie']}={opened['sesion']}"}
    state = phone.load(running.app.phone_state)
    state["devices"][0]["last_seen"] = (datetime.datetime.now() - datetime.timedelta(days=91)).isoformat(timespec="seconds")
    phone.save(state, running.app.phone_state)
    assert app.call("GET", "/api/extensiones/frase") == (401, None)  # expired: the challenge itself is refused
    assert call(running, "GET", "/", headers=jar)[0] == 403
    state["devices"][0]["last_seen"] = datetime.datetime.now().isoformat(timespec="seconds")
    phone.save(state, running.app.phone_state)
    assert app.call("GET", "/api/extensiones/frase")[0] == 200
    _, opened = app.session()
    b.post("/telefono/desvincular", dict(csrf=csrf, id=app.device))
    assert app.call("GET", "/api/extensiones/frase") == (401, None)
    assert call(running, "GET", "/", headers={"Cookie": f"{opened['cookie']}={opened['sesion']}"})[0] == 403
    assert stored_keys(stub_credential_store) == {}


def test_unlinking_one_app_keeps_the_others_keys_and_turning_access_off_deletes_the_item(running, stub_credential_store):
    b, csrf, first = pair(running)
    token, _ = mint(running, b, csrf)
    second = AppPhone(running.app.port, call(running, "POST", "/api/emparejar", {"t": token})[1])
    assert set(stored_keys(stub_credential_store)) == {first.device, second.device}
    b.post("/telefono/desvincular", dict(csrf=csrf, id=first.device))
    assert set(stored_keys(stub_credential_store)) == {second.device}
    assert second.call("GET", "/api/extensiones/frase")[0] == 200
    b.post("/telefono/apagar", dict(csrf=csrf))
    assert KEYCHAIN_ITEM not in stub_credential_store.items()


def test_an_app_paired_by_the_earlier_version_must_pair_again(running):
    """The earlier app kept a fixed device credential and a fixed extensions credential."""
    _mac_on(running)
    old_device, old_ext = "credencial-fija-del-dispositivo", "credencial-fija-de-extensiones"
    stamp = datetime.datetime.now().isoformat(timespec="seconds")
    state = phone.load(running.app.phone_state)
    state["devices"] = [{"id": "viejo123", "label": "iPhone (app)", "hash": sha256(old_device),
                         "ext_hash": sha256(old_ext), "paired_at": stamp, "last_seen": stamp}]
    phone.save(state, running.app.phone_state)
    assert phone.devices(phone.load(running.app.phone_state)) == []
    assert call(running, "GET", "/api/extensiones/frase", headers={"Authorization": f"Bearer {old_ext}"})[0] == 401
    assert call(running, "GET", "/", headers={"Cookie": f"{running.app.device_cookie}={old_device}"})[0] == 403
    assert call(running, "GET", f"/api/reto?dispositivo=viejo123&nonce={'a' * 24}&uso=app")[0] == 401


def test_a_browser_paired_device_opens_nothing_at_the_apps_door(running):
    """A browser pairs with a key of its own (tooling/phone.py), never the app's keys. Keys minted for its id leave
    only the device's record to refuse it."""
    _mac_on(running)
    device = phone.add_device("iPhone", phone.new_device_id(), Key().raw, running.app.phone_state)
    assert "signed" not in device and "hash" not in device and "ext_hash" not in device
    running.app.phone_keys.mint(device["id"], [])
    assert call(running, "GET", f"/api/reto?dispositivo={device['id']}&nonce={'a' * 24}&uso=app")[0] == 401


# ---- the sentence the widget and the notice read ----

def write_notice(text, day, at):
    state = {"last_sent": day, "last_text": text}
    if at:
        state["last_at"] = at
    with open(daily_notice.STATE_PATH, "w", encoding="utf-8") as f:
        json.dump(state, f)


def test_a_signed_request_returns_todays_sentence_and_when_it_was_made(running):
    _, _, app = pair(running)
    today = datetime.date.today().isoformat()
    write_notice("Va bien · 2 decisiones · Entrevista: Kiln", today, f"{today}T06:41:00-06:00")
    status, body = app.call("GET", "/api/extensiones/frase")
    assert (status, body) == (200, {"frase": "Va bien · 2 decisiones · Entrevista: Kiln", "hecha": f"{today}T06:41:00-06:00"})


def test_a_sentence_from_another_day_is_not_todays(running):
    _, _, app = pair(running)
    yesterday = (datetime.date.today() - datetime.timedelta(days=1)).isoformat()
    write_notice("Va bien · 0 decisiones", yesterday, f"{yesterday}T06:41:00-06:00")
    assert app.call("GET", "/api/extensiones/frase") == (200, {"frase": None, "hecha": None})


def test_send_records_when_the_notice_was_made(tmp_path, monkeypatch):
    import io
    state = tmp_path / "notice.json"
    monkeypatch.setattr(daily_notice, "summary", lambda *a, **k: "Va bien · 2 decisiones")
    when = datetime.datetime(2026, 12, 22, 6, 41, tzinfo=datetime.timezone(datetime.timedelta(hours=-6)))
    assert daily_notice.send("2026-12-22", runner=lambda *a, **k: type("R", (), {"returncode": 0})(),
                             state_path=str(state), out=io.StringIO(), now=when)
    assert daily_notice.today_sentence("2026-12-22", str(state)) == {
        "frase": "Va bien · 2 decisiones", "hecha": "2026-12-22T06:41:00-06:00"}
