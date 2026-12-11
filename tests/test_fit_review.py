"""«Revisar K vacantes» in Lo que busco: permission before key and money, an approved cap
that holds, saved lists that read nothing, and automatic searches that pay only a role's first reading."""
import html
import threading
import urllib.parse

import yaml

from tooling import fit_review, fit_review_ui, role_fit, second_reader as sr, triage
from tests.test_app import running, wait_reading  # noqa: F401 (fixture)
from tests.test_discover import env  # noqa: F401 (fixture)
from tests.test_role_fit import JD, LISTS, _set_key, fake_api, profile
from tests.test_second_reader import Store

KEYS = [f"https://www.linkedin.com/jobs/view/41000000{n:02d}/" for n in (2, 4, 5)]  # the fixture's LinkedIn roles


def _setup(running, stub_credential_store, monkeypatch, usage=None, enable=True):
    """Six undecided roles with a description (three from the fixture, three pasted), a profile with lists, a key, a recording transport."""
    b = running.browser
    (running.profiles / "test.yaml").write_text(yaml.safe_dump(profile()), encoding="utf-8")
    for k in KEYS:
        b.post("/pegar", {"csrf": b.csrf(), "k": k, "jd": JD})
        wait_reading(b)  # the paste's own reading finishes before the key exists
    _set_key(stub_credential_store)
    calls = []
    monkeypatch.setattr(sr.coach, "call_api", fake_api(calls, usage=usage))
    role_fit.set_enabled(enable)  # with the switch off, Lo que busco shows the switch alone
    return b, calls


def _review(b):
    status, _, page = b.post("/perfil/encaje/revisar", {"csrf": b.csrf("/perfil"), "p": "test.yaml"})
    return page


def _token(page):
    return page.split('name=revision value="')[1].split('"')[0]


def test_perfil_view_and_review_screen_read_no_key_and_call_no_model(running, stub_credential_store, monkeypatch):
    b, calls = _setup(running, stub_credential_store, monkeypatch)
    reads = len(stub_credential_store.calls())

    page = b.get("/perfil?p=test.yaml")[2]
    assert "<b>6</b> pasan tus filtros · <b>0</b> con lectura vigente · <b>6</b> sin lectura" in page
    assert "Revisar 6 vacantes (≈US$" in page
    main = page[page.index("<main"):page.index("</main>")]
    assert main.count("class=p>") == 1  # project rule: Guardar stays the only filled button on /perfil
    review = _review(b)

    assert fit_review_ui.usd(0.0009) == "US$0.01" and fit_review_ui.usd(0.0) == "US$0.00"  # never understate a charge
    assert "Revisar antes de enviar" in review and "Anthropic" in review and "claude-haiku-5-5" in review
    assert "Revisé lo que se enviará" in review and "Tope de esta corrida" in review
    assert calls == [] and len(stub_credential_store.calls()) == reads


def test_confirmation_needs_the_checkbox_a_live_review_and_the_same_roles(running, stub_credential_store, monkeypatch):
    b, calls = _setup(running, stub_credential_store, monkeypatch)
    reads = len(stub_credential_store.calls())
    token = _token(_review(b))
    form = {"csrf": b.csrf("/perfil"), "p": "test.yaml", "revision": token}

    b.post("/perfil/encaje/leer", form)  # no checkbox
    b.post("/perfil/encaje/leer", {**form, "confirmo": "si", "revision": "stale"})
    changed = {**LISTS, "learn": ["python", "machine learning"]}
    (running.profiles / "test.yaml").write_text(yaml.safe_dump(profile(**changed)), encoding="utf-8")
    b.post("/perfil/encaje/leer", {**form, "confirmo": "si"})  # lists changed after the review

    assert calls == [] and len(stub_credential_store.calls()) == reads
    assert running.app.fit_review.status["total"] == 0


def test_the_text_sent_is_the_text_shown_and_leaves_nothing_else(running, stub_credential_store, monkeypatch):
    b, calls = _setup(running, stub_credential_store, monkeypatch)
    review = _review(b)
    first = fit_review.scan(triage.load_profiles(), running.app.lock)["roles"][0]
    exact = fit_review.sent_text(first)
    assert html.escape(exact) in review and html.escape(role_fit.SYSTEM) in review

    b.post("/perfil/encaje/leer", {"csrf": b.csrf("/perfil"), "p": "test.yaml", "revision": _token(review),
                                   "confirmo": "si"})
    running.app.fit_review.thread.join(10)

    assert calls[0][0] == exact and calls[0][2]["system"] == role_fit.SYSTEM
    assert len(calls) == 6 and not running.app.fit_review.status["running"]
    for banned in ("salary", "sueldo", "weights", "fit_w_", "band", "notes_raw"):
        assert banned not in calls[0][0].lower()


def test_the_approved_cap_is_never_passed_and_the_daily_budget_is_untouched(running, stub_credential_store, monkeypatch):
    # Ten cheap past readings make the typical cost tiny, so the cap is one reading's worst-case bound
    # rounded up to a cent; 9,000 in / 7,500 out (about US$0.0047) is a heavy but possible reading.
    for _ in range(10):
        sr._log_usage({"input_tokens": 1000, "output_tokens": 100}, "claude-haiku-5-5", True, via="encaje")
    b, calls = _setup(running, stub_credential_store, monkeypatch,
                      usage={"input_tokens": 9000, "output_tokens": 7500})
    daily = sr.daily_usage()["usd"]
    review = _review(b)
    cap = float(review.split("Tope de esta corrida: <b>US$")[1].split("<")[0])

    b.post("/perfil/encaje/leer", {"csrf": b.csrf("/perfil"), "p": "test.yaml", "revision": _token(review),
                                   "confirmo": "si"})
    running.app.fit_review.thread.join(10)

    st = running.app.fit_review.status
    assert len(calls) == 2 and st["reason"] == "cap"
    assert st["spent"] <= cap + 1e-9
    assert sr.daily_usage()["usd"] == daily  # manual readings log as encaje_manual
    assert "Se detuvo al llegar al tope aprobado" in b.get("/perfil?p=test.yaml")[2]


def test_stop_ends_the_run_between_roles(running, stub_credential_store, monkeypatch):
    b, calls = _setup(running, stub_credential_store, monkeypatch)
    inside, release, fast = threading.Event(), threading.Event(), fake_api(calls)

    def slow(text, key, **kw):
        inside.set()
        release.wait(10)
        return fast(text, key, **kw)

    monkeypatch.setattr(sr.coach, "call_api", slow)
    b.post("/perfil/encaje/leer", {"csrf": b.csrf("/perfil"), "p": "test.yaml", "revision": _token(_review(b)),
                                   "confirmo": "si"})
    assert inside.wait(10)

    b.post("/perfil/encaje/detener", {"csrf": b.csrf("/perfil"), "p": "test.yaml"})
    release.set()
    running.app.fit_review.thread.join(10)

    assert len(calls) == 1 and running.app.fit_review.status["reason"] == "stopped"


def test_saving_other_lists_reads_nothing_and_going_back_reuses_the_readings(running, stub_credential_store, monkeypatch):
    b, calls = _setup(running, stub_credential_store, monkeypatch)
    b.post("/perfil/encaje/leer", {"csrf": b.csrf("/perfil"), "p": "test.yaml", "revision": _token(_review(b)),
                                   "confirmo": "si"})
    running.app.fit_review.thread.join(10)
    assert len(calls) == 6
    form = {"csrf": b.csrf("/perfil"), "p": "test.yaml", "titles": "program manager: 25",
            "fit_do": "lead programs\nimprove processes", "fit_avoid": "support tickets",
            "fit_strengths": "lean\nsql", "fit_learn": "python\nmachine learning", "fit_w_role": "5",
            "fit_w_strengths": "4", "fit_w_learning": "3", "fit_ideal": "50"}

    b.post("/perfil/encaje/listas", form)
    page = b.get("/perfil?p=test.yaml")[2]

    assert len(calls) == 6  # saving buys nothing
    assert "6 lecturas quedaron viejas" in page and "<b>0</b> con lectura vigente" in page

    b.post("/perfil/encaje/listas", {**form, "fit_learn": "python"})
    page = b.get("/perfil?p=test.yaml")[2]
    assert len(calls) == 6 and "<b>6</b> con lectura vigente · <b>0</b> sin lectura" in page


def test_turning_it_on_asks_for_the_daily_budget_and_saves_it(running, stub_credential_store, monkeypatch):
    b, _ = _setup(running, stub_credential_store, monkeypatch, enable=False)
    off = b.get("/perfil?p=test.yaml")[2]
    assert 'name=centavos' in off
    assert 'name=fit_do' not in off and "pasan tus filtros" not in off and "Guardar listas" not in off  # item 6 of the first-time plan

    b.post("/perfil/encaje", {"csrf": b.csrf("/perfil"), "p": "test.yaml", "estado": "on"})
    assert not role_fit.enabled()
    b.post("/perfil/encaje", {"csrf": b.csrf("/perfil"), "p": "test.yaml", "estado": "on", "centavos": "35"})

    assert role_fit.enabled() and sr.daily_usage()["limit_usd"] == 0.35


def test_an_automatic_search_pays_only_a_roles_first_reading(stub_credential_store, monkeypatch, tmp_path):
    monkeypatch.setattr(sr, "DIR", tmp_path / "sr")
    _set_key(stub_credential_store)
    calls = []
    cands = [("test", role_fit.prefs(profile()))]
    other = [("test", role_fit.prefs(profile(learn=["python", "machine learning"])))]
    args = dict(company="Fictional Co", title="Program Manager", location="Remote US", jd_text=JD)
    first = role_fit.read("role-a", candidates=cands, caller=sr.Caller(keychain=Store(), api=fake_api(calls),
                                                                         automatic=True), **args)
    assert first["status"] == "ok" and len(calls) == 1

    stale = role_fit.read("role-a", candidates=other, caller=sr.Caller(keychain=Store(), api=fake_api(calls),
                                                                         automatic=True), **args)
    assert stale["status"] == "pending" and len(calls) == 1  # waits for the person's Revisar

    new = role_fit.read("role-b", candidates=other, caller=sr.Caller(keychain=Store(), api=fake_api(calls),
                                                                       automatic=True), **args)
    assert new["status"] == "ok" and len(calls) == 2


def test_run_cap_holds_reserved_plus_spent_under_its_limit():
    cap = sr.RunCap(0.01)
    assert cap.reserve(0.006)
    assert not cap.reserve(0.006)  # in flight counts
    cap.settle(0.006, {"input_tokens": 20000, "output_tokens": 4000}, "claude-haiku-5-5")  # US$0.004 real
    assert abs(cap.spent - 0.004) < 1e-12 and cap.reserved == 0
    assert cap.reserve(0.006) and not cap.reserve(0.0001)
