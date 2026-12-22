"""Intent: interview prep takes what the person read on review sites by pasting it (those sites forbid automated
reading), reads one page of the company's own site only where its robots.txt allows, sends both only after the
person reviews the exact text, keeps each question only when its quote is in the text it names, and exports the
plan as a PDF to study. Worked through the running app over the synthetic search; the company page and its
robots.txt are fixtures served by the fake transport, so nothing reaches the network."""
import json
from pathlib import Path
import re
import stat
import urllib.parse

import pytest

from tooling import app_core, discover, documents, interview_coach as coach, prep_llm, prep_sources, recordings as rec
from tests import test_discover
from tests.test_app import running, _key  # noqa: F401 (fixture)
from tests.test_discover import env, TODAY  # noqa: F401 (fixture)
from tests.test_document_pdfs import chrome  # noqa: F401 (fixture)
from tests.test_drafting import finish_claude
from tests.test_prep_llm import JD, fake_api, seed

ROBOTS = "https://www.exampleco.com/robots.txt"
PAGE = "https://www.exampleco.com/careers/how-we-hire"
TIPS = ("Glassdoor, Operations Manager interview: the recruiter asked why I was leaving my current job.\n"
        "The panel spent most of the time on how I handled a supplier that missed a deadline.")


def _role(running, jd=JD):
    """A role being prepared, with its posting saved, as Postular leaves it."""
    b = running.browser
    key = _key(running, "Senior Program Manager, Operations")
    b.post("/disposicion", dict(csrf=b.csrf(), k=key, d="aplicar", volver="/"))
    row = app_core.find_row(key, running.targets)
    Path(row["jd_path"]).write_text(jd)
    return key, row


def _serve_company_site(monkeypatch):
    monkeypatch.setitem(test_discover.URLS, ROBOTS, "prep/exampleco_robots.txt")
    monkeypatch.setitem(test_discover.URLS, PAGE, "prep/exampleco_how_we_hire.html")


def _post(running, path, key, **form):
    b = running.browser
    return b.post(path, dict(csrf=b.csrf(), k=key, ronda="Technical", **form))


def _plan(running, key, view=""):
    query = {"k": key, "ronda": "Technical", **({"vista": view, "n": 1} if view else {})}
    return running.browser.get("/preparar?" + urllib.parse.urlencode(query))[2]


def test_pasted_tips_are_kept_private_capped_and_cleared(running):
    key, row = _role(running)
    saved = documents.role_root(row) / "Prep" / ".consejos.json"
    assert "Pega lo que leíste" in _plan(running, key)
    assert _post(running, "/preparar/consejos", key, consejos=TIPS)[0] == 303
    assert json.loads(saved.read_text())["text"] == TIPS and stat.S_IMODE(saved.stat().st_mode) == 0o600
    page = _plan(running, key)
    assert "Guardé lo que pegaste" in page and TIPS.split("\n")[1] in page
    _post(running, "/preparar/consejos", key, consejos="x" * 20_001)
    assert "Es demasiado texto" in _plan(running, key) and json.loads(saved.read_text())["text"] == TIPS
    _post(running, "/preparar/consejos", key, borrar="1", consejos=TIPS)
    assert not saved.exists() and "Borré lo que pegaste" in _plan(running, key)


def test_the_company_page_is_read_only_from_its_own_site_and_only_where_robots_allows(running, monkeypatch):
    _serve_company_site(monkeypatch)
    key, row = _role(running)
    refused = {
        "https://www.glassdoor.com/Interview/Example-Co-Interview-Questions-E1.htm": "no permite que un programa lo lea",
        "https://www.linkedin.com/company/exampleco/life": "nunca abre LinkedIn",
        "https://www.otherco.com/careers": "solo lee páginas del sitio de Example Co",
        "http://www.exampleco.com/careers/how-we-hire": "dirección https",
    }
    for url, reason in refused.items():
        _post(running, "/preparar/empresa", key, url=url)
        assert reason in _plan(running, key)
    assert running.calls == [c for c in running.calls if "exampleco.com" not in c]  # none of them was requested

    _post(running, "/preparar/empresa", key, url="https://www.exampleco.com/internal/interviewers")
    assert "no permiten leer esa página" in _plan(running, key)
    assert running.calls[-1] == ROBOTS  # the rules were read, the page they forbid was not

    _post(running, "/preparar/empresa", key, url=PAGE)
    stored = json.loads((documents.role_root(row) / "Prep" / ".empresa.json").read_text())
    assert running.calls[-1] == PAGE and stored["url"] == PAGE and stored["read"] == TODAY
    assert "We value candor over polish." in stored["text"]
    assert "dataLayer" not in stored["text"] and "Cookie settings" not in stored["text"]  # only what a visitor reads
    page = _plan(running, key)
    assert "Leí la página: " in page and f'<a href="{PAGE}" rel=noreferrer target=_blank>{PAGE}</a>' in page

    _post(running, "/preparar/empresa", key, olvidar="1")
    assert prep_sources.page(row) == {} and "Quité la página de la empresa" in _plan(running, key)



# RFC 9309 (section 2.2.2) and the examples of Google's robots.txt documentation: the longest matching rule wins
# and an Allow wins a tie; `*` matches any run of characters and `$` ends the path. A site's own group for Hunter
# takes the place of «*», and a byte-order mark before the first line is skipped.
@pytest.mark.parametrize("rules,path,allowed", [
    ("User-agent: *\nAllow: /\nDisallow: /demos/", "/demos/tour", False),
    ("User-agent: *\nAllow: /\nDisallow: /demos/", "/about", True),
    ("User-agent: *\nAllow: /p\nDisallow: /", "/page", True),
    ("User-agent: *\nAllow: /folder\nDisallow: /folder", "/folder/page", True),
    ("User-agent: *\nAllow: /page\nDisallow: /*.htm", "/page.htm", False),
    ("User-agent: *\nAllow: /$\nDisallow: /", "/", True),
    ("User-agent: *\nAllow: /$\nDisallow: /", "/page.htm", False),
    (f"User-agent: *\nAllow: /\n\nUser-agent: {discover.USER_AGENT.split('/')[0]}\nDisallow: /careers", "/careers/x", False),
    ("User-agent: *\nDisallow:", "/careers", True),
    ("\ufeffUser-agent: *\nDisallow: /careers", "/careers/x", False),
])
def test_robots_rules_are_read_as_the_standard_says(rules, path, allowed):
    assert prep_sources.robots_allows(rules, "https://www.exampleco.com" + path) is allowed


def _answer(row):
    """The model's answer: a question from each source, and one whose quote is not in the tips it names."""
    labels = {r["title"]: name for name, r in prep_llm.labelled(prep_llm.bank.library()).items()}
    return {"questions": [
        {"question": "Why are you leaving your current job?", "bank_question": "", "source": "consejos",
         "jd_quote": "the recruiter asked why I was leaving my current job", "story": "", "story_quote": ""},
        {"question": "Walk us through a process you improved.", "bank_question": "", "source": "empresa",
         "jd_quote": "you walk us through a real process you improved", "story": labels["Capacity rebalance"],
         "story_quote": "I built a data model."},
        {"question": "Tell me about a partner you won back.", "bank_question": "", "source": "vacante",
         "jd_quote": "Rebuild trust with a key partner after a missed deadline.", "story": "C1",
         "story_quote": "Start with the missed commitment"},
        {"question": "How would you cut costs by half?", "bank_question": "", "source": "consejos",
         "jd_quote": "they asked me to cut costs by half", "story": "", "story_quote": ""},
    ]}


def test_tips_and_page_leave_only_after_review_and_each_quote_is_checked_against_its_source(
        running, monkeypatch, stub_credential_store):
    _serve_company_site(monkeypatch)
    key, row = _role(running)
    seed()
    _post(running, "/preparar/consejos", key, consejos=TIPS)
    _post(running, "/preparar/empresa", key, url=PAGE)
    calls = []
    monkeypatch.setattr(coach, "call_api", fake_api(lambda: _answer(row), calls, running.app.lock))
    rec.gmail_alerts.Keychain(service=rec.KEYCHAIN_SERVICE).set(rec.KEYCHAIN_ACCOUNT, "synthetic-test-credential")

    page = _post(running, "/preparar/revisar", key)[2]
    assert f"También va lo que pegaste ({len(TIPS)} caracteres), como texto tuyo." in page
    assert f"También va la página de la empresa que leíste ({PAGE})." in page
    shown = re.search(r"<details><summary>Ver el texto completo</summary><pre>(.*?)</pre>", page, re.S)[1]
    assert "LO QUE PEGÓ LA PERSONA" in shown and "PÁGINA DE LA EMPRESA · " + PAGE in shown
    assert calls == []  # nothing leaves before the person confirms
    revision = re.search(r'name="revision" value="([^"]+)"', page)[1]
    _post(running, "/preparar/claude", key, revision=revision, confirmo="si")
    finish_claude(running)
    sent = calls[0][0]
    assert TIPS in sent and "We value candor over polish." in sent  # exactly what the review showed

    plan = _plan(running, key)
    assert "De lo que pegaste: «the recruiter asked why I was leaving my current job»" in plan
    assert "De la página de la empresa: «you walk us through a real process you improved»" in plan
    assert "«Rebuild trust with a key partner after a missed deadline.»" in plan
    assert "How would you cut costs by half?" not in plan and "1 pregunta descartada" in plan
    assert "Porque lo que pegaste dice: «the recruiter asked why I was leaving my current job»" in _plan(running, key, "practicar")

    _post(running, "/preparar/consejos", key, borrar="1")
    plan = _plan(running, key)
    # Quotes are checked against the text as it is now: the tips are gone, so is the question that cited them.
    assert "Why are you leaving your current job?" not in plan and "2 preguntas descartadas" in plan
    assert "pide otra versión para incluir lo nuevo" in plan


def test_the_study_pdf_holds_the_plan_and_leaves_nothing_in_the_roles_folder(running, chrome):  # noqa: F811
    key, row = _role(running, JD + "- Use data to decide where the team spends its time.\n")
    seed()
    root = documents.role_root(row)
    before = sorted(p for p in root.rglob("*"))
    plan = _plan(running, key)
    assert plan.index("Exportar PDF para estudiar") < plan.index("Practicar una por una")  # on the page, not in ⋯
    status, headers, body = _post(running, "/preparar/pdf", key)
    assert status == 200 and headers["Content-Type"] == "application/pdf"
    assert headers["Content-Disposition"] == ("attachment; filename*=UTF-8''"
                                              + urllib.parse.quote("Preparacion Example Co Técnica.pdf", safe=""))
    printed = body
    assert printed.startswith("%PDF-fake") and "Preparación · Example Co · Técnica" in printed
    # the bank's story for the posting's data line and the questions to ask them
    assert "<li>Capacity rebalance · cubre: Planeación con datos" in printed and "Pregúntales" in printed
    assert sorted(p for p in root.rglob("*")) == before

