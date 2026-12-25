"""Helpers and fixtures of test_por_enviar.py that other test files share; imported from here, never from the test file."""
import json
import re
import time
import pytest
from tooling import (app_core, cv_gen, drafting, linkedin_connections, recordings as rec,
                     referrals)
from tests.support_app import _db, _key, _force_recommendation
from tests.support_drafting import VARIANT, setup_material


ROLES = ("Senior Program Manager, Operations", "Operations Manager", "Head of Operations")


CSV = ("First Name,Last Name,Company,Position,Email Address,URL\n"
       "Rosa,Quintero,Example Co,Operations Director,rosa@fictional.example,https://www.linkedin.com/in/fictional-a\n"
       "Mario,Vela,Example Co,Talent Acquisition,mario@fictional.example,https://www.linkedin.com/in/fictional-l\n")


# Replies every gate passes against tests/test_drafting.MASTER: each line is one of its lines word for word.
CV = {"headings": {"summary": "Summary", "skills": "Skills", "experience": "Experience", "education": "Education",
                   "courses": "Courses"},
      "headline": "Operations Lead", "summary": "Built a capacity model in SQL that cut waiting times by 12%.",
      "skills": [], "education": [], "courses": [],
      "roles": [{"title": "Operations Lead", "company": "Northwind Logistics", "place": "", "dates": "2021-2024",
                 "bullets": [{"label": "", "text": "Led a team of 6 analysts across 3 regions."}]}]}


NOTE = {"cv_changes": [], "likely_questions": [],
        "cover_note": [{"source": "M5", "text": "Deployed an LLM support agent that resolved 40% of tickets."}]}


@pytest.fixture
def batch(running, tmp_path, monkeypatch, stub_credential_store):
    monkeypatch.setattr(linkedin_connections, "CONNECTIONS_PATH", str(_write(tmp_path / "Connections.csv", CSV)))
    monkeypatch.setattr(referrals, "MANUAL_PATH", str(tmp_path / "none.yaml"))
    _force_recommendation(monkeypatch, "APPLY", 90.0)
    keys = [_key(running, title) for title in ROLES]
    setup_material(app_core.find_row(keys[0], running.targets))
    (tmp_path / "cv-variants").mkdir(exist_ok=True)
    (tmp_path / "cv-variants" / "Program-Regulated.md").write_text(VARIANT)
    rec.gmail_alerts.Keychain(service=rec.KEYCHAIN_SERVICE).set(rec.KEYCHAIN_ACCOUNT, "synthetic-test-credential")
    stub_credential_store.forget()
    b = running.browser
    for key in keys:
        assert b.post("/disposicion", dict(csrf=b.csrf(), k=key, d="aplicar", volver="/"))[0] == 303
    assert [r[0] for r in _db(running, "SELECT status FROM opportunities WHERE key IN (?,?,?)", keys)] == ["To Apply"] * 3
    return running, keys


def _write(path, text):
    path.write_text(text, encoding="utf-8")
    return path


class FakeApi:
    """The model: answers each request by the schema it carries, with a reply from `replies` (CV, NOTE by default)."""

    def __init__(self, tokens=(19, 13), fail_for=None, replies=None):
        self.requests, self.tokens, self.fail_for = [], tokens, fail_for
        self.replies = {"cv": CV, "application": NOTE, **(replies or {})}

    def __call__(self, text, key, **kw):
        self.requests.append((text, key))
        kw["usage"].update(input_tokens=self.tokens[0], output_tokens=self.tokens[1])
        if self.fail_for and self.fail_for in text:
            raise drafting.coach.APIError("network", "No pude conectar.")
        schema = kw["schema"]
        step = "cv" if schema is cv_gen.SCHEMA else "answers" if "answers" in schema["properties"] else "application"
        return json.dumps(self.replies[step])


def reads(store):
    return [c for c in store.calls() if c[0] == "find-generic-password"]


def review(b):
    page = b.post("/por-enviar/revisar", dict(csrf=b.csrf()))[2]
    return page, re.search(r'name="revision" value="([^"]+)"', page).group(1)


def wait_batch(env):
    for _ in range(300):
        lotes = [s["lote"] for s in env.app.sessions.values() if s.get("lote")]
        if lotes and not lotes[0]["running"]:
            return lotes[0]
        time.sleep(.05)
    raise AssertionError("the batch did not finish")


def confirm(env, token):
    b = env.browser
    assert b.post("/por-enviar/redactar", dict(csrf=b.csrf(), revision=token, confirmo="si"))[0] == 303
    return wait_batch(env)


def drafts_of(env, keys, kind="application"):
    rows = [app_core.find_row(k, env.targets) for k in keys]
    return [len(cv_gen.drafts(r) if kind == "cv" else drafting.drafts(r, kind)) for r in rows]


def outcomes(lote):
    return {k: {step: s["outcome"] for step, s in r["steps"].items()} for k, r in lote["results"].items()}
