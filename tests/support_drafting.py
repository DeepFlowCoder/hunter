"""Helpers and fixtures of test_drafting.py that other test files share; imported from here, never from the test file."""
import json
from pathlib import Path
import pytest
from tooling import applications as a, bank, documents


MASTER = """# Ana Ficticia
## Northwind Logistics · Operations Lead · 2021-2024
- Built a capacity model in SQL that cut waiting times by 12%.
- Led a team of 6 analysts across 3 regions.
- Deployed an LLM support agent that resolved 40% of tickets.
"""


VARIANT = """# Ana Ficticia · AI Builder
## Experiencia
- Led a team of 6 analysts across 3 regions.
- Built a capacity model in SQL that cut waiting times by 12%.
- Built synthetic evaluation tools.
"""


JD = ("# Synthetic\n---\nPartner with enterprise clients to deploy LLM agents.\n"
      "Design evaluation harnesses for support agents.\nRemote, Latin America.\n")


OUTPUT = {  # each "source" is the line the model names; the invented change and sentence name one that lacks them
    "cv_changes": [
        {"before": "Built synthetic evaluation tools.", "source": "M5",
         "after": "Deployed an LLM support agent that resolved 40% of tickets.",
         "move_up": True, "jd_quote": "Partner with enterprise clients to deploy LLM agents.", "why": "Matches deployment."},
        {"before": "Led a team of 6 analysts across 3 regions.", "source": "M4",
         "after": "Led a team of 9 analysts at Google across 3 regions.",
         "move_up": False, "jd_quote": "Design evaluation harnesses for support agents.", "why": "Invented on purpose."},
        {"before": "A line that is not in the variant.", "source": "M3",
         "after": "Built a capacity model in SQL that cut waiting times by 12%.",
         "move_up": False, "jd_quote": "Remote, Latin America.", "why": "Wrong anchor."},
    ],
    "cover_note": [
        {"source": "", "text": "Hola equipo de Fictional: la vacante pide desplegar agentes LLM con clientes."},
        {"source": "M5", "text": "Deployed an LLM support agent that resolved 40% of tickets."},
        {"source": "M4", "text": "Llevo 10 años liderando equipos."},
        {"source": "", "text": "Me encantaría conversar."}],
    "likely_questions": [
        {"question": "How would you evaluate a support agent?", "jd_quote": "Design evaluation harnesses for support agents.", "story": "H1"},
        {"question": "An invented question?", "jd_quote": "Not in the description at all.", "story": "H9"},
    ],
}


def setup_material(row, variant_dir=None):
    master = documents.CV_ROOT / "maestro.md"
    master.parent.mkdir(parents=True, exist_ok=True)
    master.write_text(MASTER)
    (Path(variant_dir or a.VARIANTS_DIR)).mkdir(parents=True, exist_ok=True)
    story = bank.candidate("story", "Support agent rollout",
                           "Situation: tickets grew.\nAction: I deployed an LLM support agent.\nResult: it resolved 40% of tickets.",
                           tags=["automatizacion"])
    bank.accept([story], {story["id"]})
    return story


@pytest.fixture
def drafted(prepared):
    env, row, result = prepared
    setup_material(row)
    (Path(a.VARIANTS_DIR) / "AI-Builder.md").write_text(VARIANT)
    jd = documents.role_root(row) / "JD.md"
    jd.write_text(JD)
    row = {**row, "jd_path": str(jd)}
    return env, row, result


class Store:
    def __init__(self, key="synthetic-test-credential"):
        self.key, self.calls = key, []

    def get(self, account):
        self.calls.append(account)
        return self.key


def fake_api(output, calls):
    def api(text, key, **kw):
        kw['usage'].update(input_tokens=19, output_tokens=13)
        calls.append((text, key, kw))
        return json.dumps(output)
    return api


def finish_claude(running):
    job = next(s['llm_job'] for s in running.app.sessions.values() if s.get('llm_job'))
    assert job['done'].wait(3), 'fake Claude worker did not finish'
    status, headers, _ = running.browser.get('/claude')
    assert status == 303
    return headers['Location']
