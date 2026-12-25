"""Helpers and fixtures of test_second_reader.py that other test files share; imported from here, never from the test file."""
import json
from pathlib import Path
from tooling import evaluator, triage
from tests.support_triage import make_profile


KEY = "synthetic-test-credential"


JD = ("# Delivery Lead — Fictional Co\n\n- **Source:** manual (board `app`, id `x`)\n- **URL:** https://example.com/jobs/1\n"
      "\n---\n\nWe are a SaaS company hiring a Senior Delivery Lead to run client-facing technical deployments "
      "of our platform.\nYou will own rollout programs end to end with enterprise customers.\n"
      "Remote within the Americas, any time zone from UTC-8 to UTC-3.\nMust have SQL and Python. Nice to have: Lean.\n")


class Store:
    def __init__(self, key=KEY):
        self.key, self.calls = key, []

    def get(self, account):
        self.calls.append(account)
        return self.key


def score(caller=None, jd=JD, profiles=None, **kw):
    return triage.score_jd_multi(jd, company="Fictional Co", title="Delivery Lead", location="",
                                 profiles=profiles or [("test", make_profile())], role_key="role-1",
                                 caller=caller, **kw)


def ask(caller):
    return caller.ask("synthetic", ["test"], system=evaluator.SYSTEM, schema=evaluator.SCHEMA,
                      validate=evaluator._validate, via=evaluator.VIA)


def _daily_env(env):
    from tooling import discover, pipeline_db
    from tests.support_discover import fake_client
    from tests.support_discover import TODAY
    discover.run(env.targets, client=fake_client(), today=TODAY)
    paths = [Path(triage.OPPS_DIR) / folder / "JD.md" for folder in pipeline_db.load_fmap().values()]
    assert len(paths) > 2
    for path in paths:
        path.write_text(JD)
    return paths


ANSWER = {"profiles": [{"profile": "test", "confidence": "alta", "disqualifiers": [], "criteria": [
    {"criterion": "role", "points": 30, "quote": "run client-facing technical deployments of our platform", "why": "núcleo"},
    {"criterion": "strengths", "points": 25, "quote": "Must have SQL and Python", "why": "datos"},
    {"criterion": "level", "points": 15, "quote": "hiring a Senior Delivery Lead", "why": "nivel"},
    {"criterion": "learning", "points": 0, "quote": "", "why": "nada"},
    {"criterion": "sector", "points": 15, "quote": "We are a SaaS company", "why": "sector"}]}]}


def fake_api(calls, *, raw=None, usage=None):
    def api(text, key, **kw):
        calls.append((text, key, kw))
        kw["usage"].update(usage or {"input_tokens": 3000, "output_tokens": 400})
        return raw if raw is not None else json.dumps(ANSWER)
    return api
