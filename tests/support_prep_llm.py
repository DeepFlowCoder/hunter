"""Helpers and fixtures of test_prep_llm.py that other test files share; imported from here, never from the test file."""
import json
from tooling import bank


JD = ("# Synthetic role\n- **URL:** https://fictional.example/fde\n---\n"
      "Own the migration of our vendor platform without losing a single client.\n"
      "- Rebuild trust with a key partner after a missed deadline.\n"
      "- Present weekly to the executive committee.\n")


VENDOR = "We moved every account to the new vendor over one quarter with zero churn."


def seed():
    """An out-of-theme story, a theme story, a case and two questions, one asked elsewhere."""
    vendor = bank.candidate("story", "Rescued a stalled vendor cutover",
                            f"Situation: a cutover had stalled for months.\nAction: I re-planned it by account cohort.\nResult: {VENDOR}")
    assert vendor["themes"] == []  # outside the eight fixed themes
    vendor["uses"] = [{"company": "Corvid Private Co", "date": "2026-10-01", "outcome": "Bien"}]
    planning = bank.candidate("story", "Capacity rebalance", "Situation: demand moved.\nAction: I built a data model.\nResult: less waiting.",
                              tags=["datos"])
    case = bank.candidate("case", "Case: partner recovery", "Structure the recovery in three steps.", hint="Start with the missed commitment")
    trust = bank.candidate("question", "Tell me about a time you rebuilt trust with a partner.")
    asked = bank.candidate("question", "How do you report to executives?")
    asked["company"] = "Corvid Private Co"
    records = [vendor, planning, case, trust, asked]
    bank.accept(records, {r["id"] for r in records})
    return vendor, planning, case, trust, asked


def fake_api(output, calls, lock=None, tokens=(1200, 300)):
    def api(text, key, **kw):
        if lock is not None:
            assert lock.depth == 0  # the network never holds the app lock
        kw["usage"].update(input_tokens=tokens[0], output_tokens=tokens[1])
        calls.append((text, key, kw))
        return json.dumps(output() if callable(output) else output)
    return api
