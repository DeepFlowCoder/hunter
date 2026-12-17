#!/usr/bin/env python3
"""Time (and optionally profile) every main app screen on a SYNTHETIC data set.

    python3 tests/bench_screens.py            # wall time per screen, 3 runs
    python3 tests/bench_screens.py --profile  # plus the top cProfile entries

Builds, in a fresh temp directory, a pipeline the size of a real search:
675 vacancies with descriptions (some LinkedIn ones without), ~850 contacts in
~600 companies, two profiles (the tracked examples) and 47 target companies.
Every private path points into that directory before any tooling module is
imported, and fake `security`/`op` go first on PATH: it never reads real
data, the real Connections.csv or the Keychain, and never touches the network.
Not collected by pytest (no test_ prefix).
"""
import argparse
import cProfile
import io
import os
import pstats
import random
import shutil
import sys
import tempfile
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
N_ROLES, N_TARGETS, N_CONTACTS, N_CONTACT_COMPANIES = 675, 47, 857, 635
TODAY = "2026-12-01"
SCREENS = [("Conversación", "/"), ("Proceso", "/proceso"), ("Historial", "/historial"), ("Decidir", "/decidir"), ("Sin descripción", "/decidir?vista=sin-descripcion"),
           ("Vacante", None), ("Mi embudo", "/embudo"),
           ("Fuentes", "/fuentes"), ("Mis contactos", "/contactos")]

TITLES = ["Senior Program Manager, Operations", "Strategy & Operations Lead", "Forward Deployed Engineer",
          "Business Operations Manager", "AI Transformation Lead", "Solutions Engineer, Applied AI",
          "Deployment Strategist", "Chief of Staff", "Project Manager", "Customer Success Manager",
          "Marketplace Operations Manager", "Software Engineer", "Data Analyst", "Account Executive",
          "Digital Transformation Manager", "BizOps Analyst", "Operational Excellence Lead"]
WORDS = ("strategy operations program manager stakeholders roadmap marketplace pricing incentives supply demand "
         "unit economics llm genai agentic automation process improvement change management sql python "
         "dashboards analytics cross-functional executive leadership remote mexico spain madrid cdmx "
         "fintech saas logistics consulting customers delivery quality metrics okrs planning budget").split()
POSITIONS = ["Program Manager", "Talent Acquisition Partner", "Senior Recruiter", "Software Engineer",
             "Head of Operations", "Strategy & Operations Lead", "Product Manager", "Data Scientist",
             "Account Executive", "Solutions Engineer", "Chief of Staff", "Operations Analyst"]


def isolate(tmp):
    """Point every private path at tmp; must run before importing tooling."""
    bindir = os.path.join(tmp, "stub-bin")
    os.makedirs(bindir)
    for name in ("security", "op", "claude"):  # `claude` too: Ajustes asks it for its sign-in state, which is the person's own
        p = os.path.join(bindir, name)
        with open(p, "w") as f:
            f.write("#!/bin/sh\necho \"bench stub: refused $*\" >&2\nexit 44\n")
        os.chmod(p, 0o755)
    env = {
        "PATH": bindir + os.pathsep + os.environ.get("PATH", ""), "TMPDIR": os.path.join(tmp, "t"),
        "PIPELINE_ROOT": tmp, "PIPELINE_DB": os.path.join(tmp, "data", "pipeline.sqlite"),
        "PIPELINE_XLSX": os.path.join(tmp, "data", "pipeline.xlsx"),
        "PIPELINE_JS": os.path.join(tmp, "data", "pipeline_data.js"),
        "PIPELINE_FMAP": os.path.join(tmp, "data", "opp_folder_map.json"),
        "PIPELINE_SQL": os.path.join(tmp, "data", "pipeline.sql"),
        "PIPELINE_JH_TASKS": os.path.join(tmp, "data", "jh_tasks.json"),
        "OPPORTUNITIES_DIR": os.path.join(tmp, "Opportunities"),
        "REPORTS_DIR": os.path.join(tmp, "data", "reports"),
        "DISCOVER_TARGETS": os.path.join(tmp, "data", "targets.yaml"),
        "PROFILES_DIR": os.path.join(tmp, "data", "profiles"),
        "SECOND_READER_DIR": os.path.join(tmp, "data", "segundo_lector"),
        "LINKEDIN_CONNECTIONS": os.path.join(tmp, "data", "linkedin", "Connections.csv"),
        "CONTACTOS_PATH": os.path.join(tmp, "data", "contactos.yaml"),
        "GMAIL_STATE": os.path.join(tmp, "data", "gmail_state.json"),
        "LINKEDIN_INBOX": os.path.join(tmp, "data", "linkedin", "inbox"),
        "PHONE_STATE": os.path.join(tmp, "data", "phone.json"),
        "SAME_COMPANY_STATE": os.path.join(tmp, "data", "misma_empresa.json"),
        "MAIL_EVENTS": os.path.join(tmp, "data", "mail_events.json"),
        "DAILY_NOTICE_STATE": os.path.join(tmp, "data", "daily_notice.json"),
        "CV_VARIANTS_DIR": os.path.join(tmp, "data", "cv", "variantes"),
        "CV_LEGACY_VARIANTS_DIR": os.path.join(tmp, "data", "cv-variants"),
        "EVALUATIONS_DIR": os.path.join(tmp, "data", "evaluations"),
        "RECORDINGS_DIR": os.path.join(tmp, "recordings"),
    }
    # A shell can hand down any private path. The ones not bound above are dropped, so each falls back to its
    # place under tmp or to none; HUNTER_DATOS is dropped rather than bound because the app runs as the packaged
    # one whenever it is set.
    for name in ("HUNTER_DATOS", "PIPELINE_BACKUP_DIR", "PIPELINE_SNAPSHOT_DIR", "BOARD_DISCOVERY_CACHE",
                 "PREFILL_DATA", "PREFILL_DIR", "CV_DIR", "BANK_DIR", "SURVEY_PATH", "MEMORIA_PATH", "TARGETING_PROFILE",
                 "INTERVIEW_DATA_DIR", "BUSQUEDA_VENTANA"):
        os.environ.pop(name, None)
    os.environ.update(env)
    # pipeline_db.WORK is the folder and prefix of each connection's own work file
    # (derived from tempfile at import time; tempfile caches its dir, so set it too).
    tempfile.tempdir = env["TMPDIR"]
    for d in ("t", "data/profiles", "data/linkedin", "data/reports"):
        os.makedirs(os.path.join(tmp, d), exist_ok=True)
    for name in os.listdir(os.path.join(ROOT, "tooling", "profiles")):
        shutil.copy(os.path.join(ROOT, "tooling", "profiles", name),
                    os.path.join(tmp, "data", "profiles", name.replace(".example", "")))
    sys.path.insert(0, ROOT)


def build(tmp, rng):
    from tooling import discover, pipeline_db, triage, workflow, outreach
    for path in (pipeline_db.WORK, pipeline_db.DB, discover.OPPS_DIR, triage.PROFILES_DIR):
        if not os.path.realpath(path).startswith(os.path.realpath(tmp) + os.sep):
            raise SystemExit(f"bench: {path} is outside the synthetic dir; refusing to run")
    targets = [f"Synth Target {i:02d}" for i in range(N_TARGETS)]
    with open(os.environ["DISCOVER_TARGETS"], "w", encoding="utf-8") as f:
        for i, c in enumerate(targets):
            f.write(f'- {{company: "{c}", bucket: global, ats: greenhouse, token: "synth{i:02d}", '
                    f'geos: ["Remote"], aliases: ["Synth T{i:02d}"], why: "bench"}}\n')
    others = [f"Alert Company {i:03d}" for i in range(160)]
    roles = []
    for i in range(N_ROLES):
        company = targets[i % N_TARGETS] if i < 470 else rng.choice(others)
        title = rng.choice(TITLES)
        linkedin = i >= 470
        desc = "" if linkedin and i % 3 == 0 else " ".join(rng.choice(WORDS) for _ in range(450))
        roles.append(discover.Role("linkedin" if linkedin else "greenhouse", company,
                                   "linkedin" if linkedin else f"synth{i % N_TARGETS:02d}", f"id{i:05d}",
                                   f"{title} {i}", location=rng.choice(["Remote - Mexico", "Madrid", "CDMX"]),
                                   url=f"https://example.invalid/jobs/{i}", posted_at=TODAY, description=desc,
                                   meta={"needs_jd": True} if not desc else {}))
    discover.ingest(roles, today=TODAY)
    # contacts: 857 people in 635 companies, about a quarter of them where roles exist
    role_companies = targets + others
    companies = rng.sample(role_companies, 150) + [f"Elsewhere {i:03d}" for i in range(N_CONTACT_COMPANIES - 150)]
    with open(os.environ["LINKEDIN_CONNECTIONS"], "w", encoding="utf-8") as f:
        f.write("Notes:\n\"synthetic\"\n\nFirst Name,Last Name,URL,Email Address,Company,Position,Connected On\n")
        for i in range(N_CONTACTS):
            company = companies[i] if i < len(companies) else rng.choice(companies)
            f.write(f"Person{i},Synth{i},,,{company},{rng.choice(POSITIONS)},01 Jan 2025\n")
    triage.run_daily(triage.load_profiles(), targets_path=os.environ["DISCOVER_TARGETS"])
    # some decisions, stages and referral asks so En curso, Embudo and the map have content
    con = pipeline_db.connect()
    try:
        keys = [r[0] for r in con.execute(
            "SELECT key FROM opportunities WHERE rec IN ('APPLY','CONSIDER') ORDER BY rowid").fetchall()]
    finally:
        con.close()
    for n, key in enumerate(keys[:40]):
        workflow.decide(key, ("To Apply", "Hold", "Skipped")[n % 3], "2026-11-20")
    for key in keys[:40:3][:8]:
        workflow.transition(key, "Applied", "To Apply", "2026-11-22")
    for key in keys[40:52]:
        outreach.confirm(key, "referral", "", "", "sent", "2026-11-24", fp="0" * 24)
    return keys


def run(profile):
    tmp = os.path.realpath(tempfile.mkdtemp(prefix="bench-screens-"))
    try:
        isolate(tmp)
        keys = build(tmp, random.Random(7))
        from tooling import app as appmod
        from tooling.daily_schedule import Schedule
        from tooling import app_core
        from tests.test_daily_schedule import FakeLaunchd
        from tests import test_app
        real_conn = test_app.http.client.HTTPConnection

        class SlowConn(real_conn):  # the test client gives up after 10 s; a slow screen must still be measured
            def __init__(self, host, port, timeout=None):
                super().__init__(host, port, timeout=900)
        test_app.http.client.HTTPConnection = SlowConn
        Browser = test_app.Browser
        app_core._today = lambda: TODAY
        entry = os.path.join(tmp, "entry")
        os.makedirs(entry, mode=0o700)
        a = appmod.App(0, os.path.join(entry, "entrada"), targets_path=os.environ["DISCOVER_TARGETS"],
                       schedule=Schedule(os.path.join(tmp, "repo"), os.path.join(tmp, "LA"), FakeLaunchd()))
        server = a.serve()
        prof = {"p": None}
        base = server.RequestHandlerClass

        class Profiled(base):
            def do_GET(self):
                if prof["p"] is None:
                    return super().do_GET()
                prof["p"].enable()
                try:
                    return super().do_GET()
                finally:
                    prof["p"].disable()
        server.RequestHandlerClass = Profiled
        threading.Thread(target=server.serve_forever, daemon=True).start()
        b = Browser(a.port)
        b.get(f"/entrar?t={a.mint_entry()}")
        import urllib.parse
        vacante = "/vacante?k=" + urllib.parse.quote(keys[60], safe="")
        rows = []
        for label, path in SCREENS:
            path = path or vacante
            times = []
            for i in range(3):
                t0 = time.perf_counter()
                status, _, body = b.get(path)
                times.append(time.perf_counter() - t0)
                assert status == 200, (path, status, body[:300])
            rows.append((label, times))
            if profile:
                prof["p"] = cProfile.Profile()
                b.get(path)
                out = io.StringIO()
                pstats.Stats(prof["p"], stream=out).sort_stats("cumulative").print_stats(18)
                prof["p"] = None
                print(f"\n===== {label} ({path[:40]}) =====")
                print("\n".join(out.getvalue().splitlines()[:45]))
        server.shutdown()
        print(f"\n{'Pantalla':<16} {'1ª (s)':>8} {'2ª (s)':>8} {'3ª (s)':>8}")
        for label, times in rows:
            print(f"{label:<16} " + " ".join(f"{t:8.2f}" for t in times))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--profile", action="store_true")
    run(ap.parse_args().profile)
