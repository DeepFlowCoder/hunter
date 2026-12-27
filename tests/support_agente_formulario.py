"""Helpers and fixtures of the form agent's tests that several files share; imported from here, never from a test file."""
import json
from types import SimpleNamespace

import pytest

from tooling import agente_formulario as agent, datos, linkedin_connections, prefill, second_reader as sr
from tests.support_prefill import ANA
from tests.support_providers import KEY, Store

TODAY = "2026-12-27"
ROLE = {"key": "https://job-boards.greenhouse.io/exampleco/jobs/4001001", "company": "Example Co", "title": "Program Manager"}
ANSWERS = [
    {"question": "Do you have the legal right to work in Mexico?", "answer": "Yes", "scope": "all", "kind": "choice"},
    {"question": "Do you need visa sponsorship?", "answer": "No", "scope": "all", "kind": "choice"},
    {"question": "Would you relocate for this role?", "answer": "Yes, within Mexico", "scope": "other-role", "kind": "choice"},
    {"question": "What is your expected salary?", "answer": "50000 MXN", "scope": "all", "kind": "text"},
    {"question": "Why do you want to work here?", "answer": "I like the mission", "scope": "all", "kind": "text"},
]
DATA = {**{k: "" for k, _, _ in prefill.FIELDS}, **ANA, "answers": ANSWERS}
RIGHT, SPONSOR, RELOCATE = (prefill.answer_id(a) for a in ANSWERS[:3])


def field(ident, kind, label, options=(), name="", type_=""):
    return {"id": ident, "kind": kind, "type": type_ or kind, "name": name or ident, "label": label, "options": list(options)}


# The descriptors of a Greenhouse-style form whose questions are worded in ways the exact-label rules do not know.
FIELDS = [
    field("f0", "file", "Resume/CV", name="resume"),
    field("f1", "text", "First Name", name="first_name"),
    field("f2", "text", "Mobile number (include country code)", name="question_1"),
    field("f3", "radio", "Are you currently authorized to work in Mexico?", ["Yes", "No"], name="question_2"),
    field("f4", "text", "Where are you currently based?", name="question_3"),
    field("f5", "select", "Will you now or in the future require visa sponsorship?", ["Yes", "No"], name="question_4"),
    field("f6", "select", "Gender", ["Female", "Male", "Decline to self identify"], name="gender"),
    field("f7", "text", "Expected salary", name="question_5"),
    field("f8", "checkbox", "I agree to receive marketing messages", name="question_6"),
    field("f9", "text", "Did you use AI tools to write this application?", name="question_7"),
    field("f10", "textarea", "Why do you want to work at Example Co?", name="question_8"),
    field("f11", "text", "Background check consent and arbitration terms", name="question_9"),
    field("f12", "file", "Vitae (PDF)", name="question_10"),
    field("f13", "select", "Which country are you in?", ["Mexico", "Spain", "Chile"], name="question_11"),
]


def decisions(fields=FIELDS, data=DATA, *, pdf=True):
    return prefill.plan(prefill.descriptors(fields), data, ROLE["key"], "greenhouse", pdf=pdf)


def context(*, files=("cv",), fields=FIELDS, data=DATA):
    described = prefill.descriptors(fields)
    return agent.Context(ROLE, described, decisions(fields, data), data, list(files), TODAY)


class Reads(Store):
    """The Keychain stub that notes what budget was held when the key was read."""

    def __init__(self):
        super().__init__(KEY)
        self.held = []

    def get(self, account):
        self.held.append(bool(sr._budget_state().get("reserved")))
        return super().get(account)


def script(*steps, sent=None):
    """A stand-in for providers.call_tools that answers each step in turn: {"calls": [(name, args)]}."""
    sent = [] if sent is None else sent

    def call(history, tools, key, opener=None, *, provider, model, system, max_tokens, timeout=60, usage=None, last=False):
        sent.append({"history": json.loads(json.dumps(history, default=str)), "tools": [t["name"] for t in tools], "key": key, "last": last})
        step = steps[len(sent) - 1]
        usage.update({"input_tokens": 2000, "output_tokens": 300})
        return {"text": "", "raw": [], "calls": [{"id": f"t{len(sent)}-{i}", "name": n, "args": a} for i, (n, a) in enumerate(step)]}
    call.sent = sent
    return call


def on(provider="anthropic", model="claude-haiku-5-5"):
    sr.set_selection(agent.USE, provider, model)
    agent.activate(provider, model, TODAY)


@pytest.fixture
def form_world(monkeypatch):
    """Mis datos as ANA, no contact names known, the form agent switched on with Haiku 5.5."""
    monkeypatch.setattr(prefill, "load_data", lambda path=None: DATA)
    monkeypatch.setattr(datos, "current", lambda: {k: v for k, v in DATA.items() if isinstance(v, str)})
    contacts = SimpleNamespace(by_company={"Example Co": [{"name": "Zorbina Veldráez"}]})
    monkeypatch.setattr(linkedin_connections, "load", lambda targets_path=None: contacts)
    agent.RUNS.clear()
    on()
    return DATA
