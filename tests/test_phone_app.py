"""The iPhone app's door: JSON pairing and the extensions credential."""
import datetime
import http.client
import json

from tooling import daily_notice, phone
from tests.test_discover import env  # noqa: F401 (fixture used by running)
from tests.test_app import running  # noqa: F401 (fixture)
from tests.test_phone import HOST, ORIGIN, Phone, _mac_on


def call(running, method, path, body=None, host=HOST, headers=None):
    conn = http.client.HTTPConnection("127.0.0.1", running.app.port, timeout=10)
    h = {"Host": host, **(headers or {})}
    raw = None
    if body is not None:
        raw = json.dumps(body)
        h.setdefault("Content-Type", "application/json")
    conn.request(method, path, body=raw, headers=h)
    r = conn.getresponse()
    text = r.read().decode("utf-8")
    conn.close()
    return r.status, (json.loads(text) if text.startswith("{") else text)


def mint(running, b, csrf):
    b.post("/telefono/emparejar", dict(csrf=csrf))
    return running.app.pairing[0], running.app.pairing_code[0]


def pair(running, how="t"):
    b, csrf = _mac_on(running)
    token, code = mint(running, b, csrf)
    body = {"t": token} if how == "t" else {"codigo": code}
    status, got = call(running, "POST", "/api/emparejar", body)
    assert status == 200, got
    assert call(running, "POST", "/api/emparejar", body)[0] == 403  # the same token or code, spent by the first use
    return b, csrf, got


def test_the_app_pairs_by_qr_token_and_gets_both_credentials_once(running):
    _, _, got = pair(running)
    device, = phone.load(running.app.phone_state)["devices"]
    assert device["label"] == "iPhone (app)"
    # Only digests are stored, and the two credentials differ.
    assert device["hash"] == phone.digest(got["credencial"]) and device["ext_hash"] == phone.digest(got["extensiones"])
    assert got["credencial"] != got["extensiones"]
    assert got["credencial"] not in json.dumps(device) and got["extensiones"] not in json.dumps(device)
    assert got["cookie"] == running.app.device_cookie and got["segundos"] == 90 * 86400


def test_the_device_credential_the_app_gets_opens_a_session_like_the_cookie(running):
    _, _, got = pair(running)
    p = Phone(running.app.port)
    p.jar[got["cookie"]] = got["credencial"]
    assert p.get("/")[0] == 200


def test_the_app_pairs_by_typed_code_and_the_pairing_is_spent(running):
    _, _, got = pair(running, "codigo")
    assert got["credencial"]
    assert phone.load(running.app.phone_state)["devices"][0]["label"] == "iPhone (app)"
    assert len(phone.load(running.app.phone_state)["devices"]) == 1  # the replay inside pair() paired nothing


def test_a_wrong_code_five_times_spends_the_pairing(running):
    b, csrf = _mac_on(running)
    token, code = mint(running, b, csrf)
    wrong = "00000000" if code != "00000000" else "11111111"
    for _ in range(5):
        assert call(running, "POST", "/api/emparejar", {"codigo": wrong})[0] == 403
    assert call(running, "POST", "/api/emparejar", {"codigo": code})[0] == 403
    assert phone.load(running.app.phone_state).get("devices", []) == []


def test_pairing_is_refused_off_the_tailnet_host_and_without_json(running):
    b, csrf = _mac_on(running)
    token, _ = mint(running, b, csrf)
    assert call(running, "POST", "/api/emparejar", {"t": token}, host=f"127.0.0.1:{running.app.port}")[0] == 403
    assert call(running, "POST", "/api/emparejar", {"t": token}, headers={"Content-Type": "text/plain"})[0] == 415
    assert call(running, "POST", "/api/emparejar", {"t": token}, headers={"Origin": "https://evil.example.com"})[0] == 403
    assert call(running, "POST", "/api/emparejar", {"t": token}, headers={"Origin": ORIGIN})[0] == 200


def write_notice(text, day, at):
    state = {"last_sent": day, "last_text": text}
    if at:
        state["last_at"] = at
    with open(daily_notice.STATE_PATH, "w", encoding="utf-8") as f:
        json.dump(state, f)


def test_the_extensions_credential_returns_todays_sentence_and_when_it_was_made(running):
    _, _, got = pair(running)
    today = datetime.date.today().isoformat()
    write_notice("Va bien · 2 decisiones · Entrevista: Kiln", today, f"{today}T06:41:00-06:00")
    auth = {"Authorization": f"Bearer {got['extensiones']}"}
    status, body = call(running, "GET", "/api/extensiones/frase", headers=auth)
    assert (status, body) == (200, {"frase": "Va bien · 2 decisiones · Entrevista: Kiln", "hecha": f"{today}T06:41:00-06:00"})


def test_a_sentence_from_another_day_is_not_todays(running):
    _, _, got = pair(running)
    yesterday = (datetime.date.today() - datetime.timedelta(days=1)).isoformat()
    write_notice("Va bien · 0 decisiones", yesterday, f"{yesterday}T06:41:00-06:00")
    status, body = call(running, "GET", "/api/extensiones/frase", headers={"Authorization": f"Bearer {got['extensiones']}"})
    assert (status, body) == (200, {"frase": None, "hecha": None})


def test_the_extensions_credential_opens_only_extension_routes_and_the_device_credential_does_not_open_them(running):
    _, _, got = pair(running)
    ext = {"Authorization": f"Bearer {got['extensiones']}"}
    # Not a session: no screen opens with it, whether as header or as the device cookie.
    assert call(running, "GET", "/", headers=ext)[0] == 403
    assert call(running, "GET", "/", headers={"Cookie": f"{got['cookie']}={got['extensiones']}"})[0] == 403
    assert call(running, "GET", "/api/extensiones/otra", headers=ext)[0] == 404
    # The device credential is not the extensions one.
    assert call(running, "GET", "/api/extensiones/frase", headers={"Authorization": f"Bearer {got['credencial']}"})[0] == 401
    assert call(running, "GET", "/api/extensiones/frase")[0] == 401
    assert call(running, "GET", "/api/extensiones/frase", headers={"Authorization": f"Token {got['extensiones']}"})[0] == 401
    assert call(running, "GET", "/api/extensiones/frase", headers=ext, host=f"127.0.0.1:{running.app.port}")[0] == 403


def test_the_extensions_credential_is_revoked_and_expires_with_its_device(running):
    b, csrf, got = pair(running)
    ext = {"Authorization": f"Bearer {got['extensiones']}"}
    assert call(running, "GET", "/api/extensiones/frase", headers=ext)[0] == 200
    state = phone.load(running.app.phone_state)
    state["devices"][0]["last_seen"] = (datetime.datetime.now() - datetime.timedelta(days=91)).isoformat(timespec="seconds")
    phone.save(state, running.app.phone_state)
    assert call(running, "GET", "/api/extensiones/frase", headers=ext)[0] == 401  # expired with the device
    state["devices"][0]["last_seen"] = datetime.datetime.now().isoformat(timespec="seconds")
    phone.save(state, running.app.phone_state)
    assert call(running, "GET", "/api/extensiones/frase", headers=ext)[0] == 200
    b.post("/telefono/desvincular", dict(csrf=csrf, id=state["devices"][0]["id"]))
    assert call(running, "GET", "/api/extensiones/frase", headers=ext)[0] == 401  # revoked with the device


def test_a_browser_paired_device_has_no_extensions_credential(running):
    _, device = phone.add_device("iPhone", running.app.phone_state)
    assert "ext_hash" not in device


def test_send_records_when_the_notice_was_made(tmp_path, monkeypatch):
    import io
    state = tmp_path / "notice.json"
    monkeypatch.setattr(daily_notice, "summary", lambda *a, **k: "Va bien · 2 decisiones")
    when = datetime.datetime(2026, 12, 22, 6, 41, tzinfo=datetime.timezone(datetime.timedelta(hours=-6)))
    assert daily_notice.send("2026-12-22", runner=lambda *a, **k: type("R", (), {"returncode": 0})(),
                             state_path=str(state), out=io.StringIO(), now=when)
    assert daily_notice.today_sentence("2026-12-22", str(state)) == {
        "frase": "Va bien · 2 decisiones", "hecha": "2026-12-22T06:41:00-06:00"}
