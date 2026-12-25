"""Helpers and fixtures of test_prep.py that other test files share; imported from here, never from the test file."""
from pathlib import Path
from tooling import bank
from tooling import app_core


JD = ("# Synthetic role\n- **URL:** https://fictional.example/fde\n---\n"
      "You will build the annual capacity plan with data and SQL.\n"
      "- Partner with the exec team and influence stakeholders.\n"
      "- Scale customer onboarding with automation.\n")


def seed_bank(company):
    told = bank.candidate("story", "Capacity rebalance", "Situation: demand moved.\nAction: I built a data model.\nResult: 12% less waiting.", tags=["datos"])
    fresh = bank.candidate("story", "Onboarding agent", "Situation: slow onboarding.\nAction: I automated it.\nResult: faster.", tags=["automatizacion", "cliente"])
    asked = bank.candidate("question", "How would you size an operations team?", tags=["datos"])
    asked["company"] = company
    generic = bank.candidate("question", "How do you plan with data?")
    bank.accept([told, fresh, asked, generic], {r["id"] for r in (told, fresh, asked, generic)})
    bank.record_use(told["id"], company, "2026-11-20", "Muy bien")
    return told, fresh, asked


def _with_jd(running, key):
    """The synthetic role, applied to, with the synthetic posting as its description."""
    running.browser.post("/disposicion", dict(csrf=running.browser.csrf(), k=key, d="aplicar", volver="/"))
    row = app_core.find_row(key, running.targets)
    Path(row["jd_path"]).write_text(JD)
    return row
