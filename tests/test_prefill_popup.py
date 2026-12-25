"""The popup and worker states the extension plan adds: what fits the tab, «Mandar a Hunter» on a public page, Postular,
the known-system picker and the Easy Apply copy panel.

Intent (approved extension plan): the worker serves only the popup and sends only the address Chrome gives for the tab;
nothing is ever run on, read from or sent to a linkedin.com tab; each button does its one thing on the person's press.
"""
import json
import shutil
import subprocess

import pytest

from tests.support_prefill import EXTENSION
from tests.support_prefill_linkedin import JOB_TAB, worker

needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="needs node")
PAGE_TAB = {"id": 8, "url": "https://careers.fictional.example/jobs/program-lead?gh_jid=77#apply", "title": "Program Lead"}
FORM_TAB = {"id": 9, "url": "https://jobs.lever.co/othercorp/AbC-123/apply", "title": "Apply"}
PLAIN = {"id": 10, "url": "http://careers.fictional.example/jobs/1", "title": "x"}
TABS = {"7": JOB_TAB, "8": PAGE_TAB, "9": FORM_TAB, "10": PLAIN}


@needs_node
def test_the_worker_sends_only_the_tabs_own_address_for_the_fit_the_send_and_the_copy(tmp_path):
    forged = "https://evil.example/jobs/1"
    calls = [["fit-linkedin", {"type": "tab-fit", "tabId": 7, "url": forged}, "popup"],
             ["fit-page", {"type": "tab-fit", "tabId": 8}, "popup"],
             ["fit-plain", {"type": "tab-fit", "tabId": 10}, "popup"],
             ["copy", {"type": "copy", "tabId": 7, "what": "datos", "url": forged}, "popup"],
             ["copy-page", {"type": "copy", "tabId": 8, "what": "datos"}, "popup"],
             ["send-page", {"type": "page-send", "tabId": 8, "title": "T", "company": "C", "location": "L", "texto": "words", "url": forged}, "popup"],
             ["send-linkedin-as-page", {"type": "page-send", "tabId": 7, "title": "T", "company": "C"}, "popup"],
             ["send-plain", {"type": "page-send", "tabId": 10, "title": "T", "company": "C"}, "popup"],
             ["postular", {"type": "postular", "key": "k1", "misma_empresa": True}, "popup"],
             ["postular-loose", {"type": "postular", "key": "k1", "misma_empresa": "yes"}, "popup"]]
    out = worker(tmp_path, TABS, calls)
    sent = [(f["url"].rsplit("/", 1)[-1], f["body"]) for f in out["fetched"]]
    assert sent == [
        ("pestana", {"url": JOB_TAB["url"]}),
        ("pestana", {"url": PAGE_TAB["url"]}),
        ("pestana", {"url": JOB_TAB["url"], "copiar": "datos"}),
        ("capturar", {"url": PAGE_TAB["url"], "title": "T", "company": "C", "location": "L", "texto": "words"}),
        ("postular", {"key": "k1", "misma_empresa": True}),
        ("postular", {"key": "k1", "misma_empresa": False}),  # only a real true confirms
    ]
    assert out["fit-plain"] == {"ok": True, "kind": "none", "can_send": False}  # not https: nothing leaves the browser
    assert out["copy-page"]["ok"] is False and out["send-linkedin-as-page"]["ok"] is False and out["send-plain"]["ok"] is False


@needs_node
def test_the_worker_lists_roles_for_a_known_form_but_never_injects_or_serves_linkedin_or_a_page(tmp_path):
    page = {"id": "me", "url": PAGE_TAB["url"], "tab": {"id": 8}, "frameId": 0}
    calls = [["roles-form", {"type": "page-roles", "tabId": 9}, "popup"],
             ["roles-page", {"type": "page-roles", "tabId": 8}, "popup"],
             ["roles-linkedin", {"type": "page-roles", "tabId": 7}, "popup"],
             ["pick-form", {"type": "pick-role", "tabId": 9, "role": "key-1"}, "popup"],
             ["pick-page", {"type": "pick-role", "tabId": 8, "role": "key-1"}, "popup"],
             ["pick-linkedin", {"type": "pick-role", "tabId": 7, "role": "key-1"}, "popup"],
             ["fill-linkedin-inject", {"type": "page-fill", "tabId": 7, "role": "key-1"}, "popup"],
             ["tab-fit-from-page", {"type": "tab-fit", "tabId": 7}, page],
             ["send-from-page", {"type": "page-send", "tabId": 8}, page],
             ["postular-from-page", {"type": "postular", "key": "k"}, page]]
    out = worker(tmp_path, TABS, calls)
    assert out["roles-form"]["known"] is True and out["roles-page"]["known"] is False
    assert out["roles-linkedin"]["refused"] is True and out["pick-linkedin"]["ok"] is False and out["pick-page"]["ok"] is False
    assert out["pick-form"] == {"ok": True} and out["fill-linkedin-inject"]["ok"] is False
    assert out["tab-fit-from-page"]["ok"] is False and out["send-from-page"]["ok"] is False and out["postular-from-page"]["ok"] is False
    assert [f["url"].rsplit("/", 1)[-1] for f in out["fetched"]] == ["roles", "roles"]  # no lookup for LinkedIn or from a page
    assert all("linkedin" not in f["body"].get("url", "") for f in out["fetched"])


@needs_node
def test_the_picked_role_goes_with_the_fill_of_that_form_only(tmp_path):
    form = {"id": "me", "url": FORM_TAB["url"] + "#step", "tab": {"id": 9}, "frameId": 0}
    other = {"id": "me", "url": "https://jobs.lever.co/othercorp/other-id/apply", "tab": {"id": 9}, "frameId": 0}
    fields = [{"id": "f1", "label": "Email", "kind": "text"}]
    calls = [["before", {"type": "fill", "fields": fields}, form],
             ["pick", {"type": "pick-role", "tabId": 9, "role": "key-1"}, "popup"],
             ["after", {"type": "fill", "fields": fields}, form],
             ["elsewhere", {"type": "fill", "fields": fields}, other]]
    out = worker(tmp_path, TABS, calls)
    assert [f["body"].get("role") for f in out["fetched"]] == ["", "key-1", ""]  # the pick is for that form's address only
    assert all(f["url"].endswith("/llenar/valores") for f in out["fetched"])


HARNESS = """
const fs = require("fs"), vm = require("vm");
const els = {};
const el = (id) => els[id] || (els[id] = {id, hidden: false, disabled: false, value: "", checked: false, title: "", textContent: "",
  className: "", style: {}, attrs: {}, on: {}, setAttribute(k, v) { this.attrs[k] = v; }, addEventListener(type, f) { this.on[type] = f; },
  replaceChildren() {}, append() {}, prepend() {}});
const scenario = JSON.parse(process.argv[3]);
const sent = [], toTab = [], downloads = [], clipboard = [], seen = {};
const answer = (m) => {
  const given = scenario.answers[m.type];
  if (Array.isArray(given)) { seen[m.type] = (seen[m.type] || 0) + 1; return given[Math.min(seen[m.type], given.length) - 1]; }
  return given === undefined ? {ok: false} : given;
};
const chrome = {runtime: {sendMessage: async (m) => { sent.push(m); const a = answer(m); if (a && a.__drop) throw new Error("worker stopped"); return a; }},
  tabs: {query: async () => [{id: scenario.tabId || 9, url: scenario.url}],
         sendMessage: async (id, m) => { toTab.push(m); return (scenario.form || {})[m.type] || null; }}};
const document = {getElementById: el, createElement: (tag) => (tag === "a" ? {click() { downloads.push({href: this.href, download: this.download}); }} : {})};
const sandbox = {chrome, document, Option: function (text, value) { this.text = text; this.value = value; },
  navigator: {clipboard: {writeText: async (t) => { if (scenario.clipboardFails) throw new Error("denied"); clipboard.push(t); }}},
  URL: Object.assign(function (u) { return new URL(u); }, {createObjectURL: () => "blob:x"}), Blob: function (parts, o) { this.type = o.type; this.size = parts[0].length; }, atob, Uint8Array};
vm.runInNewContext(fs.readFileSync(process.argv[2], "utf8"), sandbox);
(async () => {
  const settle = () => new Promise((r) => setTimeout(r, 20));
  await settle();
  const log = [];
  const snap = (name) => log.push({name, hidden: Object.fromEntries(["linkedin", "easy", "send-page", "result", "page", "job", "postular-box", "same-company"]
    .map((id) => [id, el(id).hidden])), status: el("status").textContent, statusClass: el("status").className,
    disabled: Object.fromEntries(["easy-cv", "easy-note", "easy-datos", "easy-answers", "postular", "send", "send-public"].map((id) => [id, el(id).disabled]))});
  snap("opened");
  for (const step of scenario.steps || []) {
    for (const [id, value] of Object.entries(step.set || {})) { Object.assign(el(id), typeof value === "object" ? value : {value}); }
    const handler = step.submit ? el(step.submit).on.submit : el(step.click).on.click;
    await handler({preventDefault() {}});
    await settle();
    snap(step.name);
  }
  const text = (id) => el(id).textContent;
  console.log(JSON.stringify({log, sent, toTab, downloads, clipboard, fields: {count: text("send-count"), kind: text("send-kind"), note: text("send-note"),
    noteHidden: el("send-note").hidden, title: el("send-title").value, company: el("send-company").value, city: el("send-city").value,
    text: el("send-text").value, hint: text("page-hint"), easyJob: text("easy-job"), sameText: text("same-text"), result: text("result-line"), resultNote: text("result-note")}}));
})();
"""


def popup_states(tmp_path, **scenario):
    probe = tmp_path / "popup_states.js"
    probe.write_text(HARNESS)
    done = subprocess.run(["node", str(probe), str(EXTENSION / "popup.js"), json.dumps(scenario)],
                          capture_output=True, text=True, timeout=60, check=True)
    return json.loads(done.stdout)


SAVED = {"ok": True, "outcome": "saved", "key": "k1", "company": "Fictional Co", "title": "Program Lead", "score": 82, "verdict": "APPLY",
         "ruler": {"consider": 60, "apply": 75}, "reading": False, "has_description": True, "postular": True, "same_company": ""}
PAGE_FIT = {"ok": True, "kind": "page", "can_send": True, "match": None, "easy": None, "roles": []}
NO_FORM = {"ok": False, "error": "No veo un formulario"}


@needs_node
def test_a_public_page_offers_send_then_the_paste_box_then_postular_with_the_same_company_confirmation(tmp_path):
    found = {"title": "Program Lead", "company": "Fictional Co", "location": "Remote", "jd": "Partial description read from the page."}
    out = popup_states(
        tmp_path, tabId=8, answers={"status": {"paired": True}, "tab-fit": PAGE_FIT, "page-roles": {"ok": True, "match": None, "roles": []},
                                    "page-send": [{"ok": True, "outcome": "needs-more", "message": "Completa lo que falta.", "found": found},
                                                  {**SAVED, "same_company": "Ya postulaste a Fictional Co."}],
                                    "postular": {"ok": True, "message": "Postular: Fictional Co — Program Lead"}},
        form={}, steps=[{"name": "send-public", "click": "send-public"},
                        {"name": "edited", "set": {"send-title": "Program Lead II"}, "submit": "send-form"},
                        {"name": "unconfirmed", "click": "postular"},
                        {"name": "confirmed", "set": {"same-ok": {"checked": True}}, "click": "postular"}])
    opened, asked, edited, unconfirmed, confirmed = out["log"][0], out["log"][1], out["log"][2], out["log"][3], out["log"][4]
    assert opened["hidden"]["send-page"] is False and opened["hidden"]["linkedin"] is True and opened["hidden"]["page"] is False
    assert "No tienes vacantes en preparación" in out["fields"]["hint"]  # the Llenar section the real worker's answer opens beside the send
    assert opened["status"] == "" and opened["statusClass"] == ""  # no «no form here» error beside an offered send
    assert asked["hidden"]["linkedin"] is False and asked["hidden"]["send-page"] is True  # the paste box opens, nothing was sent as a result
    first, second = [m for m in out["sent"] if m["type"] == "page-send"]
    assert first == {"type": "page-send", "tabId": 8, "title": "", "company": "", "location": "", "texto": ""}
    assert second == {"type": "page-send", "tabId": 8, "title": "Program Lead II", "company": "Fictional Co", "location": "Remote",
                      "texto": "Partial description read from the page."}
    assert edited["hidden"]["result"] is False and edited["hidden"]["postular-box"] is False and edited["hidden"]["same-company"] is False
    assert unconfirmed["statusClass"] == "err" and "Marca «Sí, postular también a esta»" in unconfirmed["status"]
    assert not [m for m in out["sent"] if m["type"] == "postular" and not m["misma_empresa"]]
    postular, = [m for m in out["sent"] if m["type"] == "postular"]
    assert postular == {"type": "postular", "key": "k1", "misma_empresa": True}
    assert out["fields"]["sameText"] == "Ya postulaste a Fictional Co." and "Postular: Fictional Co" in confirmed["status"]
    assert out["toTab"] == [{"type": "probe"}, {"type": "probe"}]  # the page itself is only asked for a form, before and after Postular


@needs_node
def test_a_postular_for_a_consider_role_is_never_offered_and_points_to_decidir(tmp_path):
    consider = {**SAVED, "verdict": "CONSIDER", "score": 68, "postular": False}
    out = popup_states(tmp_path, tabId=8, answers={"status": {"paired": True}, "tab-fit": PAGE_FIT, "page-roles": {"ok": True, "match": None, "roles": []},
                                                    "page-send": consider}, steps=[{"name": "sent", "click": "send-public"}])
    sent = out["log"][1]
    assert sent["hidden"]["result"] is False and sent["hidden"]["postular-box"] is True
    assert not any(m["type"] == "postular" for m in out["sent"])


@needs_node
def test_a_page_that_is_already_a_role_offers_no_send(tmp_path):
    fit = {**PAGE_FIT, "match": {"key": "k1", "company": "Fictional Co", "title": "Program Lead", "sent": False}}
    out = popup_states(tmp_path, tabId=8, answers={"status": {"paired": True}, "tab-fit": fit, "page-roles": {"ok": True, "match": None, "roles": []}})
    assert out["log"][0]["hidden"]["send-page"] is True


@needs_node
def test_a_known_systems_form_with_no_role_shows_the_picker_and_sends_the_pick_not_an_injection(tmp_path):
    roles = {"ok": True, "known": True, "match": None, "roles": [{"key": "k1", "company": "Fictional Co", "title": "Program Lead"}]}
    out = popup_states(tmp_path, tabId=9, answers={"status": {"paired": True}, "tab-fit": {**PAGE_FIT, "kind": "form", "roles": roles["roles"]},
                                                    "page-roles": roles, "pick-role": {"ok": True}},
                       form={"fill": {"ok": True, "filled": 12, "left": 4}, "probe": NO_FORM},
                       steps=[{"name": "no-pick", "click": "fill-page"},
                              {"name": "pick", "set": {"page-role": "k1"}, "click": "fill-page"}])
    assert out["log"][0]["hidden"]["page"] is False and "no coincide con ninguna vacante" in out["fields"]["hint"]
    assert out["log"][1]["statusClass"] == "err" and "Elige primero la vacante" in out["log"][1]["status"]
    assert [m for m in out["sent"] if m["type"] in {"pick-role", "page-fill"}] == [{"type": "pick-role", "tabId": 9, "role": "k1"}]
    assert out["toTab"][-1] == {"type": "fill"} and "Llené 12; te tocan 4" in out["log"][2]["status"]


EASY = {"key": "k1", "company": "Zeta Co", "title": "Program Lead", "sent": False, "cv": True, "cv_name": "CV_Ana_Ficticia.pdf", "cv_reason": "",
        "note": False, "note_reason": "No hay nota aprobada.", "datos": True, "answers": 0}
LINKEDIN_TAB = {"ok": True, "jobId": "7700000001", "title": "Program Lead", "company": "Zeta Co"}


@needs_node
def test_a_prepared_linkedin_role_shows_the_copy_panel_whose_buttons_write_only_on_press_and_touch_no_tab(tmp_path):
    import base64
    pdf = base64.b64encode(b"%PDF-1.4 cv").decode()
    out = popup_states(
        tmp_path, tabId=7, answers={"status": {"paired": True}, "linkedin-tab": LINKEDIN_TAB,
                                    "tab-fit": {"ok": True, "kind": "linkedin", "can_send": True, "match": {"key": "k1"}, "easy": EASY, "roles": []},
                                    "copy": [{"ok": True, "easy": {"file": {"name": "CV_Ana_Ficticia.pdf", "data": pdf}}},
                                             {"ok": True, "easy": {"text": "Email: ana@example.com"}},
                                             {"ok": False, "error": "No hay nota aprobada."}]},
        steps=[{"name": "cv", "click": "easy-cv"}, {"name": "datos", "click": "easy-datos"}])
    opened = out["log"][0]
    assert opened["hidden"]["easy"] is False and opened["hidden"]["linkedin"] is True and opened["hidden"]["result"] is True
    assert opened["disabled"] == {"easy-cv": False, "easy-note": True, "easy-datos": False, "easy-answers": True, "postular": False,
                                 "send": False, "send-public": False}
    assert [m["type"] for m in out["sent"][:3]] == ["status", "linkedin-tab", "tab-fit"]  # opening only looks up: no copy was asked for
    cv, datos = out["log"][1], out["log"][2]
    assert [d["download"] for d in out["downloads"]] == ["CV_Ana_Ficticia.pdf"] and "Súbelo tú" in cv["status"]
    assert out["clipboard"] == ["Email: ana@example.com"] and "Pégalos tú" in datos["status"]
    assert [m for m in out["sent"] if m["type"] == "copy"] == [{"type": "copy", "tabId": 7, "what": "cv"}, {"type": "copy", "tabId": 7, "what": "datos"}]
    assert out["toTab"] == []  # nothing is asked of the LinkedIn tab, ever


@needs_node
def test_the_copy_panel_says_so_when_chrome_refuses_the_clipboard_or_hunter_has_nothing(tmp_path):
    out = popup_states(
        tmp_path, tabId=7, clipboardFails=True,
        answers={"status": {"paired": True}, "linkedin-tab": LINKEDIN_TAB,
                 "tab-fit": {"ok": True, "kind": "linkedin", "can_send": True, "match": {"key": "k1"}, "easy": {**EASY, "note": True}, "roles": []},
                 "copy": [{"ok": True, "easy": {"text": "A note."}}, {"ok": False, "error": "Falta algo."}]},
        steps=[{"name": "denied", "click": "easy-note"}, {"name": "empty", "click": "easy-datos"}])
    assert out["clipboard"] == [] and out["log"][1]["statusClass"] == "err" and "no me dejó copiar" in out["log"][1]["status"]
    assert out["log"][2]["status"] == "Falta algo." and out["log"][2]["statusClass"] == "err"


@needs_node
def test_a_linkedin_job_without_a_prepared_role_keeps_the_send_form_and_no_panel(tmp_path):
    out = popup_states(tmp_path, tabId=7, answers={"status": {"paired": True}, "linkedin-tab": LINKEDIN_TAB,
                                                    "tab-fit": {"ok": True, "kind": "linkedin", "can_send": True, "match": None, "easy": None, "roles": []}})
    assert out["log"][0]["hidden"]["linkedin"] is False and out["log"][0]["hidden"]["easy"] is True


@needs_node
def test_a_paste_box_sent_again_with_too_little_keeps_the_box_and_never_says_received(tmp_path):
    found = {"title": "Program Lead", "company": "Fictional Co", "location": "", "jd": ""}
    more = {"ok": True, "outcome": "needs-more", "message": "Falta el texto de la vacante.", "found": found}
    out = popup_states(tmp_path, tabId=8, answers={"status": {"paired": True}, "tab-fit": PAGE_FIT, "page-roles": {"ok": True, "match": None, "roles": []},
                                                    "page-send": [more, more]},
                       steps=[{"name": "open", "click": "send-public"}, {"name": "again", "submit": "send-form"}])
    again = out["log"][2]
    assert again["hidden"]["linkedin"] is False and again["hidden"]["result"] is True  # still the box, no result
    assert again["status"] == "Falta el texto de la vacante." and again["statusClass"] == "err"
    assert out["fields"]["result"] != "Hunter la recibió." and out["fields"]["count"] == "0 palabras · pega aquí el texto de la vacante"


@needs_node
def test_a_dropped_worker_reply_frees_the_button_and_says_it_may_already_be_saved(tmp_path):
    out = popup_states(tmp_path, tabId=8, answers={"status": {"paired": True}, "tab-fit": PAGE_FIT, "page-roles": {"ok": True, "match": None, "roles": []},
                                                    "page-send": {"__drop": True}}, steps=[{"name": "send", "click": "send-public"}])
    sent = out["log"][1]
    assert sent["disabled"]["send-public"] is False and sent["statusClass"] == "err" and "Decidir" in sent["status"]


@needs_node
def test_a_role_hunter_already_has_shows_its_score_and_postular_without_sending_it_again(tmp_path):
    known = {**SAVED, "outcome": "already-known"}
    out = popup_states(tmp_path, tabId=7, url="https://www.linkedin.com/jobs/view/7700000001/",
                       answers={"status": {"paired": True}, "linkedin-tab": LINKEDIN_TAB,
                                "tab-fit": {"ok": True, "kind": "linkedin", "can_send": True, "match": None, "easy": None, "roles": [], "known": known}})
    opened = out["log"][0]
    assert opened["hidden"]["result"] is False and opened["hidden"]["postular-box"] is False and opened["hidden"]["linkedin"] is True
    assert opened["status"] == ""
    assert out["fields"]["result"] == "Hunter ya la tiene." and not any(m["type"] in {"linkedin-send", "page-send"} for m in out["sent"])
    assert out["toTab"] == []


@needs_node
def test_a_linkedin_tab_that_is_no_job_is_sent_no_message(tmp_path):
    out = popup_states(tmp_path, tabId=7, url="https://www.linkedin.com/feed/",
                       answers={"status": {"paired": True}, "linkedin-tab": {"ok": False}, "page-roles": {"ok": False, "refused": True},
                                "tab-fit": {"ok": True, "kind": "none", "can_send": False}}, form={"probe": {"ok": True, "company": "x", "title": "y"}})
    assert out["toTab"] == [] and out["log"][0]["hidden"]["job"] is True


@needs_node
def test_the_note_under_a_score_names_its_source(tmp_path):
    notes = []
    for source in ("leída por Claude", "por reglas"):
        out = popup_states(tmp_path, tabId=7, url="https://www.linkedin.com/jobs/view/7700000001/",
                           answers={"status": {"paired": True}, "linkedin-tab": LINKEDIN_TAB,
                                    "tab-fit": {"ok": True, "kind": "linkedin", "can_send": True, "match": None, "easy": None, "roles": [],
                                                "known": {**SAVED, "outcome": "already-known", "source": source}}})
        notes.append(out["fields"]["resultNote"])
    assert notes[0].startswith("Puntaje (leída por Claude)") and notes[1].startswith("Puntaje (por reglas)")


@needs_node
def test_a_held_role_in_interviews_shows_its_stage_and_never_sends_the_person_to_decidir(tmp_path):
    held = {**SAVED, "outcome": "already-known", "postular": False, "stage": "Primera llamada"}
    out = popup_states(tmp_path, tabId=7, url="https://www.linkedin.com/jobs/view/7700000001/",
                       answers={"status": {"paired": True}, "linkedin-tab": LINKEDIN_TAB,
                                "tab-fit": {"ok": True, "kind": "linkedin", "can_send": True, "match": None, "easy": None, "roles": [], "known": held}})
    assert out["fields"]["result"] == "Hunter ya la tiene · Primera llamada." and "Decidir" not in out["fields"]["resultNote"]
