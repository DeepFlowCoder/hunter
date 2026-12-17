"""«Mandar a Hunter»: the extension sends the LinkedIn job the person is viewing to /llenar/capturar.

Intent: send the job on screen, with the text the person pasted, to the pipeline through the paired extension's
door, without Hunter or the extension ever reading linkedin.com.
"""
import json
import shutil
import socket
import subprocess

import pytest

from tooling import prefill, prefill_ui, second_reader
from tooling import app_core
from tests.test_app import running, _db  # noqa: F401
from tests.test_discover import env  # noqa: F401
from tests.test_prefill import EXTENSION, ORIGIN, ext, pair

JD = ("We are hiring a backend engineer to design services, own their reliability and work with product. "
      "You will write Python, review code and talk to customers about what they need next quarter.")
NEW = "https://www.linkedin.com/jobs/view/7700000001/?trackingId=abc&refId=def"
SEND = {"url": NEW, "title": "Backend Engineer", "company": "Nuevo Co", "location": "Madrid", "texto": JD}


def send(running, token, body, **kw):
    return ext(running.app, "/llenar/capturar", body, token=token, **kw)


def rows(running):
    return _db(running, "SELECT key, url, company, title FROM opportunities ORDER BY key")


def test_the_job_on_screen_is_saved_with_its_text_score_verdict_and_ruler(running, monkeypatch):
    monkeypatch.setattr(second_reader, "enabled", lambda **_kw: False)
    token = pair(running)
    status, answer = send(running, token, SEND)
    assert status == 200 and answer["outcome"] == "saved" and answer["has_description"] is True
    assert answer["key"] == "https://www.linkedin.com/jobs/view/7700000001/"  # the tracking parameters are dropped
    assert (answer["company"], answer["title"]) == ("Nuevo Co", "Backend Engineer")
    assert answer["verdict"] in {"APPLY", "CONSIDER", "SKIP"} and isinstance(answer["score"], int)
    assert answer["ruler"] == {"consider": 60, "apply": 75} and answer["reading"] is False
    assert _db(running, "SELECT COUNT(*) FROM captured_roles WHERE key=?", (answer["key"],)) == [(1,)]
    row = app_core.find_row(answer["key"], running.targets)
    assert JD in open(row["jd_path"], encoding="utf-8").read() and "trackingId" not in row["url"]
    assert not any("linkedin.com" in c for c in running.calls)  # only the company's official board may be asked


def test_a_link_alone_is_saved_and_a_repeat_with_text_fills_the_same_row(running, monkeypatch):
    monkeypatch.setattr(second_reader, "enabled", lambda **_kw: False)
    token = pair(running)
    before = len(rows(running))
    status, first = send(running, token, {**SEND, "texto": ""})
    assert status == 200 and first["outcome"] == "saved" and first["has_description"] is False
    assert first["score"] is None and first["verdict"] == ""
    status, second = send(running, token, SEND)
    assert status == 200 and second["outcome"] == "description-added" and second["key"] == first["key"]
    assert second["has_description"] is True and second["score"] is not None
    status, third = send(running, token, {**SEND, "texto": JD + " More words so the text differs from the first paste."})
    assert third["outcome"] == "already-known" and third["key"] == first["key"]
    assert len(rows(running)) == before + 1  # one row, never a duplicate


def test_a_job_already_known_from_an_alert_takes_the_description_instead_of_a_duplicate(running, monkeypatch):
    monkeypatch.setattr(second_reader, "enabled", lambda **_kw: False)
    token = pair(running)
    key = "https://www.linkedin.com/jobs/view/4100000004/"
    (company, title), = _db(running, "SELECT company, title FROM opportunities WHERE key=?", (key,))
    assert app_core.find_row(key, running.targets)["jd_path"] in (None, "")
    before = len(rows(running))
    status, answer = send(running, token, {"url": "https://www.linkedin.com/jobs/search/?currentJobId=4100000004",
                                           "title": title, "company": company, "texto": JD})
    assert status == 200 and answer["outcome"] == "description-added" and answer["key"] == key
    assert len(rows(running)) == before


def test_the_model_reading_starts_in_the_background_only_when_it_is_on(running, monkeypatch):
    started = []
    monkeypatch.setattr(app_core, "_read_captured", lambda key, profiles, **kw: started.append(key))
    token = pair(running)
    monkeypatch.setattr(second_reader, "enabled", lambda **_kw: False)
    assert send(running, token, SEND)[1]["reading"] is False and started == []
    monkeypatch.setattr(second_reader, "enabled", lambda **_kw: True)
    status, answer = send(running, token, {**SEND, "url": "https://www.linkedin.com/jobs/view/7700000002/", "title": "Data Engineer"})
    for thread in prefill_ui.READERS:
        thread.join(10)
    assert answer["reading"] is True and started == ["https://www.linkedin.com/jobs/view/7700000002/"]


def test_a_known_alert_row_sent_with_only_its_link_stays_without_a_description(running, monkeypatch):
    monkeypatch.setattr(second_reader, "enabled", lambda **_kw: False)
    token = pair(running)
    key = "https://www.linkedin.com/jobs/view/4100000004/"
    (company, title), = _db(running, "SELECT company, title FROM opportunities WHERE key=?", (key,))
    status, answer = send(running, token, {"url": key, "title": title, "company": company, "texto": ""})
    assert status == 200 and answer["outcome"] == "already-known" and answer["key"] == key
    assert answer["has_description"] is False and answer["score"] is None
    assert _db(running, "SELECT COUNT(*) FROM captured_roles WHERE key=?", (key,)) == [(1,)]  # it is now «la mandaste tú»


def test_a_repost_landing_on_a_known_row_gets_the_pasted_description_and_the_reading(running, monkeypatch):
    started = []
    monkeypatch.setattr(app_core, "_read_captured", lambda key, profiles, **kw: started.append(key))
    monkeypatch.setattr(second_reader, "enabled", lambda **_kw: True)
    token = pair(running)
    first = send(running, token, {**SEND, "texto": ""})[1]
    repost = {**SEND, "url": "https://www.linkedin.com/jobs/view/7700000002/"}  # same company and title, another id
    status, answer = send(running, token, repost)
    for thread in prefill_ui.READERS:
        thread.join(10)
    assert status == 200 and answer["key"] == first["key"] and answer["outcome"] == "description-added"
    assert answer["has_description"] is True and answer["reading"] is True and started == [first["key"]]
    again = send(running, token, {**repost, "url": "https://www.linkedin.com/jobs/view/7700000003/", "texto": JD + " Different words."})[1]
    assert again["outcome"] == "already-known" and again["reading"] is False and started == [first["key"]]


@pytest.mark.parametrize("url", ["https://www.linkedin.com/in/someone/", "https://www.linkedin.com/jobs/",
                                 "http://www.linkedin.com/jobs/view/7700000001/",
                                 "https://www.linkedin.com:8443/jobs/view/7700000001/", "https://u:p@www.linkedin.com/jobs/view/7700000001/",
                                 "https://www.linkedin.com/feed/?currentJobId=7700000001", ""])
def test_only_linkedin_job_addresses_with_an_id_are_accepted(running, url):
    token = pair(running)
    before = rows(running)
    status, answer = send(running, token, {**SEND, "url": url})
    assert status == 422 and "vacantes de LinkedIn" in answer["error"]
    assert rows(running) == before


def test_the_gate_is_the_extensions_own_door(running):
    a = running.app
    token = pair(running)
    before = rows(running)
    assert send(running, None, SEND)[0] == 401
    assert send(running, "guess", SEND)[0] == 401
    assert send(running, token, SEND, origin="chrome-extension://" + "p" * 32)[0] == 401
    assert send(running, token, SEND, origin=None)[0] == 403
    assert send(running, token, SEND, host="mac.tailnet.ts.net")[0] == 403
    assert send(running, token, SEND, ctype="text/plain")[0] == 415
    assert ext(a, "/llenar/capturar", token=token, method="GET")[0] == 405
    big = {**SEND, "texto": "x" * (prefill_ui.MAX_JSON + 1)}
    assert send(running, token, big)[0] == 413
    assert send(running, token, {**SEND, "company": ""})[0] == 422  # Hunter needs the company's name
    assert rows(running) == before


def test_an_oversized_request_reads_the_413_while_its_body_is_still_being_sent(running):
    token = pair(running)
    payload = json.dumps({**SEND, "texto": "x" * (prefill_ui.MAX_JSON + 1)}).encode()
    s = socket.socket()
    s.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 4096)  # too small to hold the body: the send waits on the server
    s.settimeout(10)
    try:
        s.connect(("127.0.0.1", running.app.port))
        head = (f"POST /llenar/capturar HTTP/1.1\r\nHost: 127.0.0.1:{running.app.port}\r\n"
                f"Content-Type: application/json\r\nContent-Length: {len(payload)}\r\nOrigin: {ORIGIN}\r\n"
                f"X-Prellenado-Token: {token}\r\nX-Prellenado-Version: {prefill.extension_version()}\r\n\r\n").encode()
        s.sendall(head + payload)
        raw = b""
        while True:
            chunk = s.recv(65536)
            if not chunk:
                break
            raw += chunk
        status, _, rest = raw.partition(b"\r\n")
        assert b" 413 " in status
        assert json.loads(rest.split(b"\r\n\r\n", 1)[1])["error"] == "El formulario es demasiado grande."
    finally:
        s.close()


def test_the_capture_does_not_hold_the_app_lock_while_it_works(running, monkeypatch):
    seen = []
    real = app_core.capture_one
    lock = running.app.lock

    def probing(*args, **kw):
        seen.append(lock.depth)  # the handler's thread holds it only if the route wrapped the call
        return real(*args, **kw)
    monkeypatch.setattr(app_core, "capture_one", probing)
    monkeypatch.setattr(second_reader, "enabled", lambda **_kw: False)
    assert send(running, pair(running), SEND)[0] == 200 and seen == [0]


WORKER = """
const fs = require("fs"), vm = require("vm");
const manifest = JSON.parse(fs.readFileSync(process.argv[2], "utf8"));
const tabs = JSON.parse(process.argv[4]);
let listener; const fetched = []; const sessionStore = {};
const chrome = {runtime: {id: "me", getURL: (p) => "chrome-extension://me/" + p, getManifest: () => manifest,
                          onMessage: {addListener: (f) => { listener = f; }}},
                tabs: {get: async (id) => tabs[id]},
                storage: {local: {get: async () => ({token: "tok"}), set: async () => {}, remove: async () => {}},
                          session: {get: async (k) => ({[k]: sessionStore[k]}), set: async (o) => { Object.assign(sessionStore, o); }}}};
const fetchStub = async (url, init) => { fetched.push({url, token: init.headers["X-Prellenado-Token"], body: JSON.parse(init.body)});
  return {ok: true, json: async () => ({outcome: "saved"})}; };
vm.runInNewContext(fs.readFileSync(process.argv[3], "utf8"), {chrome, URL, fetch: fetchStub, console});
const ask = (message, sender) => new Promise((resolve) => { if (!listener(message, sender, resolve)) resolve(null); });
const popup = {id: "me", url: "chrome-extension://me/popup.html"};
(async () => {
  const out = {};
  for (const [name, message, sender] of JSON.parse(process.argv[5])) {
    out[name] = await ask(message, sender === "popup" ? popup : sender);
  }
  out.fetched = fetched;
  console.log(JSON.stringify(out));
})();
"""
JOB_TAB = {"id": 7, "url": "https://www.linkedin.com/jobs/view/7700000001/?trackingId=abc",
           "title": "(3) Backend Engineer | Nuevo Co | LinkedIn"}


def worker(tmp_path, tabs, calls):
    probe = tmp_path / "worker_probe.js"
    probe.write_text(WORKER)
    done = subprocess.run(["node", str(probe), str(EXTENSION / "manifest.json"), str(EXTENSION / "worker.js"),
                           json.dumps(tabs), json.dumps(calls)], capture_output=True, text=True, timeout=60, check=True)
    return json.loads(done.stdout)


@pytest.mark.skipif(shutil.which("node") is None, reason="needs node")
def test_the_worker_serves_the_popup_only_and_sends_the_tabs_own_address(tmp_path):
    send = {"type": "linkedin-send", "tabId": 7, "url": "https://evil.example/jobs/view/1234567/", "title": "Backend Engineer",
            "company": "Nuevo Co", "location": "Madrid", "texto": JD}
    page = {"id": "me", "url": "https://www.linkedin.com/jobs/view/7700000001/", "tab": {"id": 7}, "frameId": 0}
    answers = worker(tmp_path, {"7": JOB_TAB}, [["tab", {"type": "linkedin-tab", "tabId": 7}, "popup"],
                                                ["send", send, "popup"],
                                                ["from-page", send, page], ["tab-from-page", {"type": "linkedin-tab", "tabId": 7}, page]])
    assert answers["tab"] == {"ok": True, "jobId": "7700000001", "title": "Backend Engineer", "company": "Nuevo Co"}
    assert answers["send"]["outcome"] == "saved"
    assert [f["body"]["url"] for f in answers["fetched"]] == [JOB_TAB["url"]]  # the tab's address, not the message's
    assert answers["fetched"][0]["url"].endswith("/llenar/capturar") and answers["fetched"][0]["token"] == "tok"
    assert answers["from-page"]["ok"] is False and answers["tab-from-page"]["ok"] is False  # a page's message is never served


@pytest.mark.skipif(shutil.which("node") is None, reason="needs node")
def test_the_worker_refuses_tabs_that_are_not_a_linkedin_job_and_reads_only_the_title_shape(tmp_path):
    tabs = {"1": {"id": 1, "url": "https://www.linkedin.com/feed/", "title": "Feed | LinkedIn"},
            "2": {"id": 2, "url": "https://linkedin.com.evil.example/jobs/view/7700000001/", "title": "x"},
            "3": {"id": 3, "url": "http://www.linkedin.com/jobs/view/7700000001/", "title": "x"},
            "4": {"id": 4, "url": "https://www.linkedin.com/jobs/search/?currentJobId=7700000009&keywords=pm", "title": "Jobs | LinkedIn"},
            "5": {"id": 5, "url": "https://www.linkedin.com/jobs/view/backend-engineer-at-nuevo-7700000010/",
                  "title": "Staff | Platform | Team | LinkedIn"}}
    calls = [[str(i), {"type": "linkedin-tab", "tabId": i}, "popup"] for i in range(1, 6)]
    calls.append(["send-refused", {"type": "linkedin-send", "tabId": 1, "title": "t", "company": "c"}, "popup"])
    answers = worker(tmp_path, tabs, calls)
    assert [answers[str(i)]["ok"] for i in range(1, 4)] == [False] * 3 and answers["send-refused"]["ok"] is False
    assert answers["4"] == {"ok": True, "jobId": "7700000009", "title": "", "company": ""}  # a title not shaped Puesto | Empresa | LinkedIn stays empty
    assert answers["5"] == {"ok": True, "jobId": "7700000010", "title": "", "company": ""}  # four parts are ambiguous: the person types them
    assert answers["fetched"] == []


def test_the_manifest_adds_no_permission_and_no_script_for_linkedin():
    manifest = json.loads((EXTENSION / "manifest.json").read_text())
    assert manifest["name"] == "Hunter"
    assert manifest["permissions"] == ["storage", "activeTab", "scripting"] and "contextMenus" not in json.dumps(manifest)
    assert manifest["host_permissions"] == ["http://127.0.0.1:18094/*"]
    assert not any("linkedin" in m for script in manifest["content_scripts"] for m in script["matches"])
    assert manifest["version"] == prefill.extension_version() and manifest["version"] not in {"1.2.0", "1.3.0"}
    assert "web_accessible_resources" not in manifest and "externally_connectable" not in manifest
    assert manifest["content_scripts"][0]["exclude_matches"] == ["*://*.linkedin.com/*"] and len(manifest["content_scripts"]) == 1


POPUP = """
const fs = require("fs"), vm = require("vm");
const els = {};
const el = (id) => els[id] || (els[id] = {id, hidden: false, disabled: false, value: "", textContent: "", className: "", style: {},
  attrs: {}, on: {}, setAttribute(k, v) { this.attrs[k] = v; }, addEventListener(type, f) { this.on[type] = f; },
  replaceChildren() {}, append() {}, prepend() {}});
const scenario = JSON.parse(process.argv[3]);
const sent = [], toTab = [];
const chrome = {runtime: {sendMessage: async (m) => { sent.push(m);
  return m.type === "status" ? {paired: true} : m.type === "linkedin-tab" ? scenario.tab : m.type === "linkedin-send" ? scenario.answer : {ok: false}; }},
  tabs: {query: async () => [{id: 9}], sendMessage: async (id, m) => { toTab.push(m); return null; }}};
vm.runInNewContext(fs.readFileSync(process.argv[2], "utf8"), {chrome, document: {getElementById: el, createElement: () => ({})}, Option: function () {}});
(async () => {
  const settle = () => new Promise((r) => setTimeout(r, 20));
  await settle();
  const opened = {hidden: el("linkedin").hidden, title: el("send-title").value, company: el("send-company").value,
                  jobId: el("job-id").textContent, count: el("send-count").textContent};
  el("send-text").value = scenario.text;
  el("send-text").on.input();
  const counted = el("send-count").textContent;
  el("send-title").value = scenario.title ?? el("send-title").value;
  await el("send-form").on.submit({preventDefault() {}});
  await settle();
  const r = (id) => el(id).textContent;
  console.log(JSON.stringify({opened, counted, sent, toTab, status: r("status"), statusClass: el("status").className,
    resultHidden: el("result").hidden, formHidden: el("linkedin").hidden, line: r("result-line"), chip: r("result-chip"),
    number: r("result-number"), scoreHidden: el("result-score").hidden, note: r("result-note"),
    marks: [el("mark-consider").style.left, el("mark-apply").style.left, el("mark-score").style.left], ruler: el("ruler").attrs["aria-label"]}));
})();
"""
TAB = {"ok": True, "jobId": "7700000001", "title": "Backend Engineer", "company": "Nuevo Co"}
ANSWER = {"ok": True, "outcome": "saved", "company": "Nuevo Co", "title": "Backend Engineer", "score": 68, "verdict": "CONSIDER",
          "ruler": {"consider": 60, "apply": 75}, "reading": True, "has_description": True}


def popup(tmp_path, **scenario):
    probe = tmp_path / "popup_linkedin.js"
    probe.write_text(POPUP)
    done = subprocess.run(["node", str(probe), str(EXTENSION / "popup.js"), json.dumps({"tab": TAB, "answer": ANSWER, **scenario})],
                          capture_output=True, text=True, timeout=60, check=True)
    return json.loads(done.stdout)


@pytest.mark.skipif(shutil.which("node") is None, reason="needs node")
def test_the_popup_prefills_counts_words_sends_the_paste_and_draws_score_verdict_and_ruler(tmp_path):
    out = popup(tmp_path, text="  Backend engineer\n\nPython  and services ")
    assert out["opened"] == {"hidden": False, "title": "Backend Engineer", "company": "Nuevo Co", "jobId": "7700000001",
                             "count": "0 palabras · sin texto, mando solo el enlace"}
    assert out["counted"] == "5 palabras"
    send, = [m for m in out["sent"] if m["type"] == "linkedin-send"]
    assert send == {"type": "linkedin-send", "tabId": 9, "title": "Backend Engineer", "company": "Nuevo Co", "location": "",
                    "texto": "  Backend engineer\n\nPython  and services "}
    assert out["toTab"] == []  # nothing is asked of the LinkedIn tab itself
    assert out["resultHidden"] is False and out["formHidden"] is True and out["scoreHidden"] is False
    assert out["chip"] == "● CONSIDERAR" and out["number"] == "68 de 100" and out["marks"] == ["60%", "75%", "68%"]
    assert "considerar desde 60, aplicar desde 75" in out["ruler"] and "modelo sigue leyendo" in out["note"]
    assert out["line"] == "Guardada en Hunter: la mandaste tú."


@pytest.mark.skipif(shutil.which("node") is None, reason="needs node")
def test_the_popup_asks_for_the_missing_name_and_shows_the_apps_refusal_and_a_link_only_result(tmp_path):
    blank = popup(tmp_path, text="", title="   ")
    assert not [m for m in blank["sent"] if m["type"] == "linkedin-send"] and blank["statusClass"] == "err"
    assert "puesto y la empresa" in blank["status"] and blank["resultHidden"] is True
    refused = popup(tmp_path, text="x", answer={"ok": False, "error": "La app no responde en http://127.0.0.1:18094."})
    assert refused["statusClass"] == "err" and "La app no responde" in refused["status"] and refused["resultHidden"] is True
    for known, has, line in ((True, True, "la dejé como estaba"), (True, False, "sigue sin descripción")):
        shown = popup(tmp_path, text="", answer={**ANSWER, "outcome": "already-known", "has_description": has,
                                                 "score": 68 if has else None})
        assert line in shown["line"] and "no cambié nada" not in shown["line"]
    added = popup(tmp_path, text="x", answer={**ANSWER, "outcome": "description-added"})
    assert "la completé, sin duplicarla" in added["line"]
    alone = popup(tmp_path, text="", answer={**ANSWER, "score": None, "verdict": "", "has_description": False, "reading": False})
    assert alone["scoreHidden"] is True and "Sin descripción todavía" in alone["note"]
