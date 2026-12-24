"""Hostile text in the person's data never reaches a page unescaped.

Intent: the approved plan's "escapado-comprobado" part: a test walks every GET route of
tests/test_app_routes.py with hostile text in the synthetic data (title, company, notes, profile
name, saved answers) and fails if any of it comes out raw in the HTML.
"""
import sqlite3
import urllib.parse

import yaml

from tooling import prefill
from tests.test_app import running  # noqa: F401 (fixture)
from tests.test_app_routes import GET_EXPECTED, isolated_from_repo_folders, _key  # noqa: F401 (fixture)
from tests.test_discover import env  # noqa: F401 (fixture)

# Each payload carries a marker no page owns, so a raw hit is always the payload and never the app's own markup.
SCRIPT = "<script>alert('HOSTILE-SCRIPT')</script>"
BREAKOUT = '"><img src=x onerror=alert(HOSTILE-IMG)>'
QUOTES = "\" onmouseover=\"alert(HOSTILE-QUOTE)\" '"
JS_URL = "javascript:alert(HOSTILE-JS)"

# What an unescaped payload leaves in a page, whatever tag or attribute it landed in.
RAW = ("<script>alert('HOSTILE-SCRIPT')", "<img src=x onerror=alert(HOSTILE-IMG)",
       "\" onmouseover=\"alert(HOSTILE-QUOTE)\"", "href=\"javascript:alert(HOSTILE-JS)",
       "href=javascript:alert(HOSTILE-JS)", "src=\"javascript:alert(HOSTILE-JS)")


# Each kind of data must come out, escaped, on at least one page.
REACHED = {"title": "Role &lt;script&gt;", "company": "Co &quot;&gt;&lt;img", "notes": "&lt;script&gt;alert(&#x27;HOSTILE-SCRIPT&#x27;)&lt;/script&gt; &quot; onmouseover",
           "profile": "Profile &lt;script&gt;", "answer": "Answer &quot;&gt;&lt;img"}


def _poison(env, key):
    con = sqlite3.connect(env.db)
    con.execute("UPDATE opportunities SET title=?, company=?, notes_raw=?, location=?, strengths=?, gaps=?,"
                " comp_stated=?, cv_variant=?, url=?",
                (f"Role {SCRIPT}", f"Co {BREAKOUT}", f"{SCRIPT} {QUOTES} {JS_URL}", f"City {QUOTES}",
                 SCRIPT, BREAKOUT, QUOTES, JS_URL, JS_URL))
    con.commit()
    con.close()
    for path in env.profiles.glob("*.yaml"):
        prof = yaml.safe_load(path.read_text(encoding="utf-8"))
        prof["label"] = f"Profile {SCRIPT} {QUOTES}"
        path.write_text(yaml.safe_dump(prof, allow_unicode=True), encoding="utf-8")
    for scope in ("all", key):
        prefill.save_answer(f"Question {SCRIPT} {scope}", f"Answer {BREAKOUT} {QUOTES} {JS_URL}", scope, "text")


def test_no_get_route_prints_hostile_data_raw(running, monkeypatch, tmp_path):
    monkeypatch.setattr(prefill, "DATA_PATH", tmp_path / "postular.yaml")
    key = _key(running)
    _poison(running, key)
    seen, raw, shown = 0, [], set()
    for path in sorted(GET_EXPECTED):
        if path.endswith("?k"):
            path = path[:-2] + "?k=" + urllib.parse.quote(key, safe="")
        status, _, text = running.browser.get(path)
        seen += 1
        shown |= {name for name, mark in REACHED.items() if mark in text}
        raw += [f"{path} ({status}): {needle}" for needle in RAW if needle in text]
    assert seen == len(GET_EXPECTED)
    # A payload that no page showed would pass for the wrong reason.
    assert shown == set(REACHED), f"never reached a page: {set(REACHED) - shown}"
    assert not raw, "hostile text printed raw:\n" + "\n".join(raw)
