import hashlib
import json
import os
import sqlite3
import urllib.parse

import pytest
import yaml

from tooling import evaluator, fit_compare, interview_coach as coach, recordings as rec, role_fit, second_reader as sr, triage
from tests.test_app import running, wait_reading, _db  # noqa: F401 (running is a fixture)
from tests.test_discover import env  # noqa: F401 (env is a fixture)
from tests.test_second_reader import KEY, Store
from tests.test_triage import make_profile

LISTS = {"do": ["lead programs", "improve processes"], "avoid": ["support tickets"],
         "strengths": ["lean", "sql"], "learn": ["python"]}
JD = ("We are hiring a Program Manager to lead continuous improvement programs across operations. "
      "You will analyze data with SQL and Python and answer support tickets on weekends. Remote US.")
RESPS = [
    {"quote": "lead continuous improvement programs across operations", "weight": "central",
     "do": ["lead programs", "improve processes"], "avoid": [], "strengths": ["lean"], "learn": [], "why": "núcleo"},
    {"quote": "analyze data with SQL and Python", "weight": "secondary", "do": [], "avoid": [],
     "strengths": ["SQL"], "learn": ["python"], "why": "datos"},
    {"quote": "answer support tickets on weekends", "weight": "secondary", "do": [], "avoid": ["support tickets"],
     "strengths": [], "learn": [], "why": "soporte"}]
INVENTED = {"quote": "fully remote with equity and a four day week", "weight": "central", "do": ["lead programs"],
            "avoid": [], "strengths": ["lean"], "learn": [], "why": "inventada"}


def profile(**fit):
    prof = make_profile()
    prof["deltas"]["brands"] = []
    prof["fit"] = {**LISTS, **fit}
    return prof


def answer(resps=RESPS, name="test"):
    return {"profiles": [{"profile": name, "responsibilities": resps}]}


# What the evaluator (the default reading) answers for JD, so app-level flows that only need «a reading landed» use it.
EVAL = {"profiles": [{"profile": "test", "confidence": "alta", "disqualifiers": [], "criteria": [
    {"criterion": "role", "points": 30, "quote": "lead continuous improvement programs across operations", "why": "núcleo"},
    {"criterion": "strengths", "points": 12.5, "quote": "analyze data with SQL and Python", "why": "datos"},
    {"criterion": "level", "points": 15, "quote": "We are hiring a Program Manager", "why": "nivel"},
    {"criterion": "learning", "points": 0, "quote": "", "why": "nada nuevo"},
    {"criterion": "sector", "points": 0, "quote": "", "why": "sin sector"}]}]}


def fake_api(calls, raw=None, usage=None):
    def api(text, key, **kw):
        calls.append((text, key, kw))
        kw["usage"].update(usage or {"input_tokens": 3000, "output_tokens": 400})
        if raw is None and kw.get("system") == evaluator.SYSTEM:
            return json.dumps(EVAL)
        return json.dumps(raw if raw is not None else answer())
    return api


def score(caller=None, profiles=None, location="Remote US", jd=JD, fit_mode=True, **kw):
    return triage.score_jd_multi(jd, company="Fictional Co", title="Program Manager", location=location,
                                 profiles=profiles or [("test", profile())], role_key="role-1", caller=caller,
                                 fit_mode=fit_mode, **kw)


# ---- the numbers ----

def test_fit_score_is_three_weighted_parts_over_the_roles_responsibilities():
    res = score(role_fit.Recorded(answer()))

    fit = res["fit"]
    assert fit["status"] == "ok"
    # weights: central 2, secondary 1 -> total 4. role (2 - 1) / 4; strengths 3 / 4;
    # new: 0 + 0.5 + 1 = 1.5 / 4 = 37.5%; wanted 0.5 / 1.5; learning curve(0.375) 0.75 * 1/3
    assert fit["parts"] == {"role": 0.25, "strengths": 0.75, "learning": 0.25}
    assert fit["new"] == 0.375 and fit["wanted"] == 0.333
    assert fit["score"] == round(100 * (5 * .25 + 4 * .75 + 3 * .25) / 12, 1) == 41.7
    assert res["final_score"] == 41.7 and res["recommendation"] == "SKIP"
    assert res["current"]["score"] == res["rules_score"] == score(fit_mode=False)["final_score"]


def test_marking_every_strength_does_not_lift_a_role_whose_work_uses_none():
    broad = profile(strengths=["lean", "sql"] + [f"strength {i}" for i in range(20)])
    unrelated = [{**r, "strengths": [], "learn": []} for r in RESPS]

    narrow_res = score(role_fit.Recorded(answer(unrelated)))
    broad_res = score(role_fit.Recorded(answer(unrelated)), profiles=[("test", broad)])

    assert narrow_res["fit"]["parts"]["strengths"] == broad_res["fit"]["parts"]["strengths"] == 0.0


def test_learning_peaks_at_the_ideal_novelty_and_top_markers_count_the_rest_less():
    assert [role_fit.curve(x, 50) for x in (0, .25, .5, .75, 1)] == [0, .5, 1, .5, 0]
    assert role_fit.curve(.3, 30) == 1 and role_fit.curve(.65, 30) == pytest.approx(.5)

    flat = score(role_fit.Recorded(answer()))["fit"]["parts"]
    topped = score(role_fit.Recorded(answer()),
                   profiles=[("test", profile(strengths=["* lean", "sql"]))])["fit"]["parts"]
    assert flat["strengths"] == .75 and topped["strengths"] == round((2 + role_fit.TOP_REST) / 4, 3)


def test_weights_and_ideal_novelty_rescore_from_the_cache_without_a_new_call(stub_credential_store):
    calls = []
    caller = sr.Caller(keychain=Store(), api=fake_api(calls))
    first = score(caller)
    other = profile(weights={"role": 1, "strengths": 1, "learning": 1}, ideal_new=40)

    again = score(sr.Caller(keychain=Store(), api=fake_api(calls)), profiles=[("test", other)])

    assert len(calls) == 1 and first["fit"]["status"] == again["fit"]["status"] == "ok"
    assert again["fit"]["parts"]["learning"] != first["fit"]["parts"]["learning"]
    assert again["final_score"] != first["final_score"]
    score(sr.Caller(keychain=Store(), api=fake_api(calls)),
          profiles=[("test", profile(learn=["python", "machine learning"]))])
    assert len(calls) == 2  # a changed list is new information: it is read again


# ---- what counts ----

def test_quotes_and_names_are_checked_by_code_on_every_read():
    res = score(role_fit.Recorded(answer(RESPS + [INVENTED, {**RESPS[0], "quote": "lead continuous"},
                                                  {**RESPS[1], "learn": ["python", "made up skill"]}])))

    fit = res["fit"]
    assert [d["problem"] for d in fit["dropped"]] == ["la cita no aparece en la vacante", "cita demasiado corta"]
    assert fit["unknown"] == ["learn: made up skill"]
    assert [r["strengths"] for r in fit["responsibilities"]][1] == ["sql"]  # canonical spelling from the list


@pytest.mark.parametrize("raw", ["not json", {"profiles": [{"profile": "test", "responsibilities": [
    {**RESPS[0], "weight": "huge"}]}]}, {"profiles": [{"profile": "test", "responsibilities": [
        {**RESPS[0], "do": "lead programs"}]}]}])
def test_a_malformed_answer_keeps_the_current_system(raw, stub_credential_store):
    calls = []
    caller = sr.Caller(keychain=Store(), api=lambda text, key, **kw: calls.append(1) or (
        raw if isinstance(raw, str) else json.dumps(raw)))

    res = score(caller)

    assert calls and caller.summary()["failed"] == 1
    assert res["fit"]["status"] == "pending" and res["final_score"] == res["current"]["score"]
    assert not (sr.DIR / "encaje").exists()


def test_filters_are_pass_or_fail_and_missing_data_never_discards():
    prof = make_profile()

    def states(location="", jd=""):
        return {c["name"]: c["state"] for c in triage.filters(prof, location=location, jd_text=jd)}

    assert states("Mexico City", "Salary $120,000") == {"geography": "pass", "salary": "pass",
                                                        "disqualifiers": "pass"}
    assert states("Chicago, IL")["geography"] == "fail"
    assert states("Chicago, IL", "We hire across Latin America")["geography"] == "pass"
    assert states("")["geography"] == "unknown" and states("Remote")["geography"] == "unknown"
    assert states("Mexico", "Pay: $50,000")["salary"] == "fail" and states("Mexico")["salary"] == "unknown"
    assert states("Mexico", "staffing agency role")["disqualifiers"] == "fail"
    assert {c["state"] for c in triage.filters({}, location="Paris")} == {"inactive"}


def test_a_filtered_role_is_a_skip_at_zero_and_is_never_sent(stub_credential_store):
    calls = []
    res = score(sr.Caller(keychain=Store(), api=fake_api(calls)), location="Chicago, IL",
                jd=JD.replace(" Remote US.", ""))

    assert calls == [] and res["final_score"] == 0 and res["recommendation"] == "SKIP"
    assert res["fit"]["status"] == "filtered" and res["current"]["score"] > 0


# ---- the switch, the fallback, the spend ----

def test_the_fit_switch_no_longer_chooses_the_reading_the_evaluator_does(stub_credential_store):
    assert role_fit.enabled() is True  # the evaluation's one switch, on by default
    calls = []
    res = triage.score_jd_multi(JD, company="Fictional Co", title="Program Manager", location="Remote US",
                                profiles=[("test", profile())], role_key="role-1",
                                caller=sr.Caller(keychain=Store(), api=fake_api(calls)))

    assert len(calls) == 1 and calls[0][2]["system"] == evaluator.SYSTEM  # neither the second reader nor the fit reading
    assert res["fit"]["source"] == "evaluator" and "second_reader" not in res
    role_fit.set_enabled(False)
    assert not role_fit.enabled() and not sr.enabled()


def test_on_it_sends_only_the_job_and_four_lists_and_shares_the_daily_budget(stub_credential_store):
    calls = []
    res = score(sr.Caller(keychain=Store(), api=fake_api(calls)), warm=True)

    assert len(calls) == 1
    text, key, kw = calls[0]
    assert key == KEY and kw["system"] == role_fit.SYSTEM and kw["schema"] == role_fit.SCHEMA
    assert kw["model"] == sr.MODEL
    assert "- lead programs" in text and "- support tickets" in text and "- python" in text
    for private in ("remote us", "80000", "staffing agency", "PUNTAJE DE REGLAS", "warm", "weights", "*"):
        assert private not in text.split("TAREA")[0]  # geography, salary, disqualifiers, notes stay home
    usage = [json.loads(line) for line in (sr.DIR / "uso.jsonl").read_text().splitlines()]
    assert [u["via"] for u in usage] == ["encaje"] and sr.daily_usage()["calls"] == 1
    assert res["fit"]["status"] == "ok"
    assert [d["name"] for d in res["current"]["deltas"]] == ["warm_path_bonus"]
    assert res["deltas"] == [{"name": "warm_path_bonus", "points": 0.0,
                              "reason": "warm path, base 41.7 < 60 (guard: no bonus)"}]  # same rule, fit base


def test_without_key_or_budget_the_current_system_counts_and_says_why(stub_credential_store):
    no_key = score(sr.Caller(keychain=Store(key=None), api=fake_api([])))
    assert no_key["fit"]["status"] == "pending" and no_key["final_score"] == no_key["current"]["score"]

    sr.set_daily_budget(0)
    calls = []
    broke = score(sr.Caller(keychain=Store(), api=fake_api(calls)))
    assert calls == [] and broke["fit"]["status"] == "pending"
    assert list(sr.daily_usage()["pending"].values()) == ["budget"]

    error = coach.APIError("http", "overloaded", status=529)
    failing = sr.Caller(keychain=Store(), api=lambda *a, **k: (_ for _ in ()).throw(error))
    sr.set_daily_budget(1)
    assert score(failing)["fit"]["status"] == "pending" and sr.last_error()["status"] == 529


def test_profiles_without_lists_never_compete_with_fit_scores():
    rules_only = make_profile()
    rules_only["deltas"]["brands"] = []
    rules_only["aim"]["title_points"]["program manager"] = 25
    rules_only["skills"]["keywords"] = ["sql", "python"]
    profiles = [("lists", profile()), ("rules", rules_only)]

    res = score(role_fit.Recorded(answer(name="lists")), profiles=profiles)

    rules_score = next(p["final_score"] for p in res["profile_scores"] if p["profile"] == "rules")
    assert rules_score > res["final_score"] and res["profile"] == "lists"
    fallback = score(None, profiles=profiles)  # no reading: the current system decides, on one scale
    assert fallback["profile"] == "rules" and fallback["final_score"] == rules_score


# ---- the comparison ----

def _decided_db(tmp_path):
    db = tmp_path / "pipeline.sqlite"
    con = sqlite3.connect(db)
    con.executescript("""CREATE TABLE opportunities(key TEXT PRIMARY KEY, slug TEXT, company TEXT, title TEXT,
                         location TEXT, notes_raw TEXT, status TEXT);
                         CREATE TABLE app_decisions(id INTEGER PRIMARY KEY AUTOINCREMENT, key TEXT, day TEXT,
                         choice TEXT, reason TEXT);""")
    opps, fmap = tmp_path / "Opportunities", {}
    roles = [("a", "Remote US", "To Apply", JD), ("b", "Remote US", "Skipped", JD.replace("SQL and Python", "SQL")),
             ("c", "Chicago, IL", "Skipped", JD.replace(" Remote US.", "")), ("d", "Remote US", "Skipped", None)]
    for slug, where, choice, text in roles:
        con.execute("INSERT INTO opportunities VALUES(?,?,?,?,?,?,?)",
                    (f"key-{slug}", slug, "Fictional Co", f"Role {slug}", where, "", choice))
        con.execute("INSERT INTO app_decisions(key, day, choice, reason) VALUES(?,?,?,?)",
                    (f"key-{slug}", "2026-12-01", "Hold" if slug == "a" else choice, ""))
        if slug == "a":  # the latest decision per role is the one that counts
            con.execute("INSERT INTO app_decisions(key, day, choice, reason) VALUES(?,?,?,?)",
                        ("key-a", "2026-12-02", choice, ""))
        if text:
            (opps / slug).mkdir(parents=True)
            (opps / slug / "JD.md").write_text(f"# Role\n\n---\n\n{text}", encoding="utf-8")
            fmap[slug] = slug
    con.commit()
    con.close()
    (tmp_path / "fmap.json").write_text(json.dumps(fmap))
    return db, opps


def test_separation_counts_order_and_gate_agreement():
    roles = [{"outcome": o, "current": {"score": s, "rec": r}} for o, s, r in
             [("applied", 70, "CONSIDER"), ("skipped", 70, "CONSIDER"), ("skipped", 40, "SKIP"),
              ("hold", 90, "APPLY")]]
    m = fit_compare.separation(roles, "current")
    assert m["auc"] == .75 and m["applied_ranks"] == [1] and m["n"] == 3
    assert (m["applied_pass"], m["skipped_stopped"]) == (1, 1)


def test_cli_compares_a_read_only_copy_with_recorded_answers(tmp_path, capsys):
    db, opps = _decided_db(tmp_path)
    before = hashlib.sha256(db.read_bytes()).hexdigest(), os.stat(db).st_mtime_ns
    prof_path = tmp_path / "test.yaml"
    prof_path.write_text(yaml.safe_dump({**profile(), "name": "test"}), encoding="utf-8")
    weaker = {"profiles": [{**EVAL["profiles"][0], "criteria": [
        {**c, "points": c["points"] / 2} for c in EVAL["profiles"][0]["criteria"]]}]}
    elsewhere = {"profiles": [{**EVAL["profiles"][0], "place": "Chicago, IL"}]}
    answers = {"key-a": EVAL, "key-b": weaker, "key-c": elsewhere}
    (tmp_path / "answers.json").write_text(json.dumps(answers))

    report = fit_compare.main(["--db", str(db), "--opportunities", str(opps), "--folder-map",
                               str(tmp_path / "fmap.json"), "--profile", str(prof_path),
                               "--answers", str(tmp_path / "answers.json")])

    assert (hashlib.sha256(db.read_bytes()).hexdigest(), os.stat(db).st_mtime_ns) == before
    assert not (sr.DIR / "evaluacion").exists()  # recorded answers are never cached
    assert report["decisions"] == 4 and report["roles_with_jd"] == 3 and report["without_jd"] == 1
    by_key = {r["key"]: r for r in report["roles"]}
    assert by_key["key-a"]["outcome"] == "applied" and by_key["key-c"]["status"] == "filtered"
    assert by_key["key-c"]["new"]["score"] == 0 and by_key["key-b"]["new"]["score"] < by_key["key-a"]["new"]["score"]
    assert report["new"]["auc"] == 1.0
    out = capsys.readouterr().out
    assert "Solo 1 postulación con descripción" in out and "respuestas grabadas o simuladas" in out


# ---- the app ----

def _set_key(stub_credential_store):
    rec.gmail_alerts.Keychain(service=rec.KEYCHAIN_SERVICE).set(rec.KEYCHAIN_ACCOUNT, KEY)


def test_perfil_edits_the_lists_and_can_copy_them_to_every_profile(running):
    b = running.browser
    sr.set_laboratory(True)
    (running.profiles / "other.yaml").write_text(yaml.safe_dump(make_profile()), encoding="utf-8")
    page = b.get("/perfil?p=test.yaml")[2]
    assert "name=fit_do" in page and "Revisar" not in page  # the lists form shows whatever the switch says
    form = {"csrf": b.csrf("/perfil"), "p": "test.yaml", "titles": "program manager: 25",
            "fit_do": "* lead programs\nimprove processes", "fit_avoid": "support tickets",
            "fit_strengths": "lean\nsql", "fit_learn": "python", "fit_w_role": "5", "fit_w_strengths": "4",
            "fit_w_learning": "3", "fit_ideal": "50", "fit_todos": "1"}

    assert b.post("/perfil/encaje/listas", form)[0] == 303

    for name in ("test.yaml", "other.yaml"):
        saved = yaml.safe_load((running.profiles / name).read_text(encoding="utf-8"))
        assert saved["fit"] == {"do": ["* lead programs", "improve processes"], "avoid": ["support tickets"],
                                "strengths": ["lean", "sql"], "learn": ["python"],
                                "weights": {"role": 5, "strengths": 4, "learning": 3}, "ideal_new": 50}
    assert "* lead programs" in b.get("/perfil?p=test.yaml")[2]
    _, hdrs, _ = b.post("/perfil/encaje/listas", {**form, "fit_ideal": "120"})
    assert "entre 5 y 95" in b.get(hdrs["Location"])[2]


def test_perfil_offers_the_lists_back_from_the_earlier_copy_when_a_save_left_none(running):
    from tooling import profile_edit
    b, path = running.browser, running.profiles / "test.yaml"
    prof = yaml.safe_load(path.read_text(encoding="utf-8"))
    profile_edit.save_profile(str(path), {**prof, "fit": LISTS})
    profile_edit.save_profile(str(path), {**prof, "fit": {"do": [], "avoid": [], "strengths": [], "learn": []}})

    page = b.get("/perfil?p=test.yaml")[2]
    assert "Restaurar mis listas" in page
    assert b.post("/perfil/encaje/restaurar", {"p": "test.yaml"})[0] == 403  # CSRF still required
    assert b.post("/perfil/encaje/restaurar", {"csrf": b.csrf("/perfil"), "p": "test.yaml"})[0] == 303

    saved = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert saved["fit"]["do"] == LISTS["do"] and saved["fit"]["strengths"] == LISTS["strengths"]
    assert "Restaurar mis listas" not in b.get("/perfil?p=test.yaml")[2]  # nothing left to offer


def test_switch_vacante_breakdown_and_fallback(running, stub_credential_store, monkeypatch):
    b = running.browser
    sr.set_laboratory(True)
    k = "https://www.linkedin.com/jobs/view/4100000004/"
    prof = yaml.safe_load((running.profiles / "test.yaml").read_text(encoding="utf-8"))
    (running.profiles / "test.yaml").write_text(yaml.safe_dump({**prof, "fit": LISTS}), encoding="utf-8")
    assert b.post("/perfil/encaje", {"csrf": b.csrf("/perfil"), "estado": "on"})[0] == 404  # the second switch is gone
    assert role_fit.enabled()

    status, hdrs, _ = b.post("/pegar", {"csrf": b.csrf(), "k": k, "jd": JD})  # no key yet
    wait_reading(b)
    page = b.get(hdrs["Location"])[2]
    assert "Evaluación no disponible" in page and "Llavero" in page

    _set_key(stub_credential_store)
    calls = []
    monkeypatch.setattr(sr.coach, "call_api", fake_api(calls))
    b.post("/pegar", {"csrf": b.csrf(), "k": k, "jd": JD + " "})
    wait_reading(b)
    page = b.get("/vacante?k=" + urllib.parse.quote(k, safe=""))[2]
    # role 30 + strengths 25 * .5 + level 15; learning and sector are bajo
    assert len(calls) == 1 and "Cita de la vacante: «lead continuous improvement programs across operations»" in page
    assert "Ubicación: <b>" in page and "Reglas por palabras clave: " in page
    assert _db(running, "SELECT score FROM opportunities WHERE key=?", (k,))[0][0] == 58  # 57.5 rounds up
    assert _db(running, "SELECT orig_score FROM scores WHERE url=?", (k,))[0][0] != 58  # scores keep the rules


def test_comparar_reads_only_after_the_explicit_post(running, stub_credential_store, monkeypatch):
    b = running.browser
    sr.set_laboratory(True)
    k = "https://www.linkedin.com/jobs/view/4100000004/"
    prof = yaml.safe_load((running.profiles / "test.yaml").read_text(encoding="utf-8"))
    (running.profiles / "test.yaml").write_text(yaml.safe_dump({**prof, "fit": LISTS}), encoding="utf-8")
    b.post("/pegar", {"csrf": b.csrf(), "k": k, "jd": JD})
    b.post("/disposicion", {"csrf": b.csrf(), "k": k, "d": "descartar"})
    _set_key(stub_credential_store)
    calls = []
    monkeypatch.setattr(sr.coach, "call_api", fake_api(calls))
    reads = len(stub_credential_store.calls())

    page = b.get("/comparar")[2]

    assert "Qué tan bien separa cada sistema" in page and "Leer con el modelo" in page
    assert calls == [] and len(stub_credential_store.calls()) == reads  # a view never reads the key
    assert b.post("/comparar/leer", {"csrf": b.csrf("/comparar")})[0] == 303
    running.app.fit_run.thread.join(5)
    assert len(calls) == 1 and role_fit.enabled()  # reading for the comparison never switches the evaluation
    page = b.get("/comparar")[2]
    assert "Lectura terminada" in page and "Descartaste" in page and 'data-label="Evaluación">58 ·' in page


KEYS = [f"https://www.linkedin.com/jobs/view/41000000{n:02d}/" for n in (2, 4, 5)]  # the fixture's LinkedIn roles


def setup_roles(running, stub_credential_store, monkeypatch, usage=None, raw=None):
    """A profile with lists, a key and a recording transport, then three pasted roles that the evaluation reads on paste."""
    b = running.browser
    (running.profiles / "test.yaml").write_text(yaml.safe_dump(profile()), encoding="utf-8")
    _set_key(stub_credential_store)
    calls = []
    monkeypatch.setattr(sr.coach, "call_api", fake_api(calls, raw=raw, usage=usage))
    for k in KEYS:
        b.post("/pegar", {"csrf": b.csrf(), "k": k, "jd": JD})
        wait_reading(b)
    return b, calls
