"""Helpers and fixtures of test_agente_tarjeta.py that other test files share; imported from here, never from the test file."""
import json
import pytest
from tooling import (agente_tarjeta as agent, datos, documents,
                     second_reader as sr)
from tests.support_providers import KEY, Store


TODAY = "2026-12-21"


CONTACT = "Zor" + "bina Vel" + "dráez"


JD = ("Tailspin Toys busca un analista de datos con 4 años de experiencia en SQL y Python.\n"
      f"Escribe a hiring@tailspin.example o al 81 1234 5678; tu contacto es {CONTACT}.")


CV = ("# Marta Ruiz\nmarta@example.org · 555-0100-77\n\n## Experiencia\n- Analista de datos en Fabrikam (2019-2024)\n"
      "- Redujo el tiempo de reporte en un 30%.")


STORIES = [{"kind": "story", "title": "El tablero de liderazgo", "themes": ["liderazgo"], "body": "Lideré a 3 analistas."}]


class Reads(Store):
    """The Keychain stub that notes what budget was held when the key was read."""

    def __init__(self):
        super().__init__(KEY)
        self.held = []

    def get(self, account):
        self.held.append(bool(sr._budget_state().get("reserved")))
        return super().get(account)


@pytest.fixture
def agent_world(tmp_path, monkeypatch):
    jd = tmp_path / "jd.md"
    jd.write_text("encabezado\n---\n" + JD, encoding="utf-8")
    (tmp_path / "cv").mkdir()
    (tmp_path / "cv" / "maestro.md").write_text(CV, encoding="utf-8")
    monkeypatch.setattr(documents, "CV_ROOT", tmp_path / "cv")
    monkeypatch.setattr(datos, "current", lambda: {"first_name": "Marta", "last_name": "Ruiz",
                                                    "email": "marta@example.org", "phone": "555-0100-77"})
    monkeypatch.setattr(agent.bank, "library", lambda: STORIES)
    monkeypatch.setattr(agent, "names_pattern", lambda targets_path=None: agent.agente.name_pattern([CONTACT], ["Marta Ruiz"]))
    monkeypatch.setattr(agent.cv_gen, "drafts", lambda row: [])
    monkeypatch.setattr(agent.drafting, "drafts", lambda row, kind: [])
    monkeypatch.setattr(agent.caso, "open_questions_left", lambda row: [])
    return {"key": "https://boards.example/tailspin/1", "company": "Tailspin Toys", "title": "Analista de datos",
            "jd_path": str(jd)}


def on(provider="anthropic", model="claude-haiku-5-5"):
    sr.set_selection(agent.USE, provider, model)
    agent.activate(provider, model, TODAY)


def script(*steps, sent=None):
    """A stand-in for providers.call_tools that answers each step in turn: {"text", "calls": [(name, args)]}."""
    sent = [] if sent is None else sent

    def call(history, tools, key, opener=None, *, provider, model, system, max_tokens, timeout=60, usage=None, last=False):
        sent.append({"history": json.loads(json.dumps(history, default=str)), "tools": [t["name"] for t in tools],
                     "key": key, "last": last})
        step = steps[len(sent) - 1]
        usage.update({"input_tokens": 2000, "output_tokens": 300})
        return {"text": step.get("text", ""), "raw": [], "calls": [
            {"id": f"t{len(sent)}-{i}", "name": n, "args": a} for i, (n, a) in enumerate(step.get("calls", []))]}
    call.sent = sent
    return call


def ask(row, request, thread=None, api=None, keychain=None, today=TODAY):
    thread = thread or agent.Thread()
    return agent.ask(row, request, thread, today, api=api, keychain=keychain or Reads()), thread


# ---------- the card ----------
class Page:
    def __init__(self):
        self.sess, self.redirected, self.plain = {"csrf": "tok"}, None, None

    def _redirect(self, to):
        self.redirected = to

    def _plain(self, status, text):
        self.plain = (status, text)

    def _flash(self, kind, text):
        self.flash = (kind, text)
