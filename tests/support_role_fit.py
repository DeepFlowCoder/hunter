"""Helpers and fixtures of test_role_fit.py that other test files share; imported from here, never from the test file."""
import json
import yaml
from tooling import evaluator, recordings as rec, second_reader as sr, triage
from tests.support_app import wait_reading
from tests.support_second_reader import KEY
from tests.support_triage import make_profile


LISTS = {"do": ["lead programs", "improve processes"], "avoid": ["support tickets"],
         "strengths": ["lean", "sql"], "learn": ["python"]}


JD = ("We are hiring a Program Manager to lead continuous improvement programs across operations. "
      "You will analyze data with SQL and Python and answer support tickets on weekends. Remote US.")


RESPS = [
    {"quote": "lead continuous improvement programs across operations", "weight": "central",
     "do": ["lead programs", "improve processes"], "avoid": [], "strengths": ["lean"], "learn": [], "why": "núcleo"},
    {"quote": "analyze data with SQL and Python", "weight": "secondary", "do": [], "avoid": [],
     "strengths": ["SQL"], "learn": ["python"], "why": "datos"},
    {"quote": "answer support tickets on weekends", "weight": "secondary", "do": [], "avoid": ["support tickets"],
     "strengths": [], "learn": [], "why": "soporte"}]


def profile(**fit):
    prof = make_profile()
    prof["deltas"]["brands"] = []
    prof["fit"] = {**LISTS, **fit}
    return prof


def answer(resps=RESPS, name="test"):
    return {"profiles": [{"profile": name, "responsibilities": resps}]}


# What the evaluator (the default reading) answers for JD, so app-level flows that only need «a reading landed» use it.
EVAL = {"profiles": [{"profile": "test", "confidence": "alta", "disqualifiers": [], "criteria": [
    {"criterion": "role", "points": 30, "quote": "lead continuous improvement programs across operations", "why": "núcleo"},
    {"criterion": "strengths", "points": 12.5, "quote": "analyze data with SQL and Python", "why": "datos"},
    {"criterion": "level", "points": 15, "quote": "We are hiring a Program Manager", "why": "nivel"},
    {"criterion": "learning", "points": 0, "quote": "", "why": "nada nuevo"},
    {"criterion": "sector", "points": 0, "quote": "", "why": "sin sector"}]}]}


def fake_api(calls, raw=None, usage=None):
    def api(text, key, **kw):
        calls.append((text, key, kw))
        kw["usage"].update(usage or {"input_tokens": 3000, "output_tokens": 400})
        if raw is None and kw.get("system") == evaluator.SYSTEM:
            return json.dumps(EVAL)
        return json.dumps(raw if raw is not None else answer())
    return api


def score(caller=None, profiles=None, location="Remote US", jd=JD, **kw):
    return triage.score_jd_multi(jd, company="Fictional Co", title="Program Manager", location=location,
                                 profiles=profiles or [("test", profile())], role_key="role-1", caller=caller, **kw)


def _set_key(stub_credential_store):
    rec.gmail_alerts.Keychain(service=rec.KEYCHAIN_SERVICE).set(rec.KEYCHAIN_ACCOUNT, KEY)


KEYS = [f"https://www.linkedin.com/jobs/view/41000000{n:02d}/" for n in (2, 4, 5)]  # the fixture's LinkedIn roles


def setup_roles(running, stub_credential_store, monkeypatch, usage=None, raw=None):
    """A profile with lists, a key and a recording transport, then three pasted roles that the evaluation reads on paste."""
    b = running.browser
    (running.profiles / "test.yaml").write_text(yaml.safe_dump(profile()), encoding="utf-8")
    _set_key(stub_credential_store)
    calls = []
    monkeypatch.setattr(sr.coach, "call_api", fake_api(calls, raw=raw, usage=usage))
    for k in KEYS:
        b.post("/pegar", {"csrf": b.csrf(), "k": k, "jd": JD})
        wait_reading(b)
    return b, calls
