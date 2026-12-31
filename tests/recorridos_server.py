#!/usr/bin/env python3
"""Serve Hunter's real app on loopback for the journeys of tests/test_recorridos_browser.py.

    python3 tests/recorridos_server.py synthetic|correo|panorama|empty HOME

`synthetic` is the search of tests/measure_ux.py; `correo` is that search plus the mail of a process the person began
outside Hunter; `panorama` is 140 invented roles over the seven stages, two of them at Lumbre; `empty` is a Mac that has never run Hunter (the folder a person imports Tus datos into). All four are isolated like tests/bench_screens.py (no real data, Keychain, model or network) and live on its day, `bench.TODAY`.
It prints one JSON line {"port", "keys", "marked", "home"} when it serves (`marked` is the second role being prepared,
whose recorded note comes back marked), then one {"entry"} per line read on stdin, and
runs until its stdin closes.
Not collected by pytest (no test_ prefix).
"""
import json
import os
import pathlib
import sys
import threading

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

# What the recorded model reply stands in for: the CV change and note it «wrote» are lines of the synthetic master.
MASTER = "# Ana Ficticia\n## Experiencia\n- Built a capacity model in SQL that cut waiting times by 12%.\n- Led a team of 6 analysts across 3 regions.\n"
VARIANT = "# Ana Ficticia · AI Builder\n## Experiencia\n- Led a team of 6 analysts across 3 regions.\n- Built synthetic evaluation tools.\n"
JD = "# Synthetic\n---\nPartner with enterprise clients to deploy LLM agents.\nRemote, Latin America.\n"
REPLY = {
    "cv_changes": [{"before": "Built synthetic evaluation tools.", "source": "M3",
                    "after": "Built a capacity model in SQL that cut waiting times by 12%.", "move_up": True,
                    "jd_quote": "Partner with enterprise clients to deploy LLM agents.", "why": "Shows delivery."}],
    "cover_note": [{"source": "", "text": "Hola equipo: me interesa la vacante."},
                   {"source": "M3", "text": "Built a capacity model in SQL that cut waiting times by 12%."}],
    "likely_questions": [],
}
# A second role being prepared, whose recorded note keeps two fact sentences the master does not back: one says a
# true fact in other words, one a figure the master lacks. The stand-in answers each posting with its own reply.
MARKED_LINE = "Lead forecasting for retail planning across stores."
MARKED_JD = f"# Synthetic\n---\n{MARKED_LINE}\nRemote, Mexico.\n"
MARKED_REPLY = {
    "cv_changes": [{"before": "Led a team of 6 analysts across 3 regions.", "source": "M3",
                    "after": "Built a capacity model in SQL that cut waiting times by 12%.", "move_up": False,
                    "jd_quote": MARKED_LINE, "why": "Shows planning."}],
    "cover_note": [{"source": "", "text": "Hola equipo: me interesa la vacante."},
                   {"source": "M3", "text": "Built a capacity model in SQL that cut waiting times by 12%."},
                   {"source": "M4", "text": "I coordinated 6 analysts spread over 3 countries."},
                   {"source": "M4", "text": "I have trained 20 analysts in forecasting."}],
    "likely_questions": [],
}


def serve(app):
    server = app.serve()
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def synthetic(home):
    from tests import measure_ux
    app, _, keys, _ = measure_ux.start(home)
    from tooling import app_core, applications, discover, documents, drafting, gmail_alerts, workflow
    from tests.support_discover import fake_client
    key = keys[60]  # measure_ux leaves it as To Apply: a role being prepared
    row = app_core.find_row(key, app.targets_path)
    marked = next(k for k in keys[63:] if not app_core.find_row(k, app.targets_path).get("status"))
    workflow.decide(marked, "To Apply", measure_ux.bench.TODAY)
    documents.CV_ROOT.mkdir(parents=True, exist_ok=True)
    (documents.CV_ROOT / "maestro.md").write_text(MASTER, encoding="utf-8")
    variants = pathlib.Path(os.environ["CV_VARIANTS_DIR"])
    variants.mkdir(parents=True, exist_ok=True)
    variant = "Data-GTM"  # the variant the synthetic profile names for this role
    (variants / f"{variant}.md").write_text(VARIANT, encoding="utf-8")
    applications.VARIANTS_DIR = variants
    for role, text in ((row, JD), (app_core.find_row(marked, app.targets_path), MARKED_JD)):
        jd = documents.role_root(role) / "JD.md"
        jd.parent.mkdir(parents=True, exist_ok=True)
        jd.write_text(text, encoding="utf-8")
    # The recorded reply replaces the network call and a synthetic string the Keychain read: no model, no key.
    drafting.coach.call_api = lambda text, key, **kw: (kw["usage"].update(input_tokens=19, output_tokens=13),
                                                       json.dumps(MARKED_REPLY if MARKED_LINE in text else REPLY))[1]
    gmail_alerts.Keychain.get = lambda self, account: "synthetic-test-credential"
    board = json.dumps([{"id": "r1", "text": "Program Lead", "categories": {"location": "Madrid, Spain"}}]).encode()
    app.client_factory = lambda: fake_client(overrides={discover.lever_url("ejemplo"): (200, {}, board)})
    # The link a person sends from ＋ answers 404, recorded: the page that does not exist.
    app.capture_client_factory = lambda: discover.PoliteClient(opener=lambda url, timeout: (404, {}, b""), retries=0)
    app.marked = marked
    return app, keys


def correo(home):
    """The synthetic search with an undecided role (keys[62]) that company mail shows the person applied to and was
    invited for: the reply and the invitation with its date, as mail_replies.process stores them."""
    app, keys = synthetic(home)
    from tooling import app_core, mail_replies
    company = app_core.find_row(keys[62], app.targets_path)["company"]
    mail_replies.save_events([
        {"id": "19b3f0c2a1d4e500", "company": company, "kind": "reply", "at": "2026-11-20", "key": keys[62],
         "rules": mail_replies.RULES_VERSION},
        {"id": "19b3f0c2a1d4e501", "company": company, "kind": "invite", "at": "2026-11-23", "key": keys[62],
         "rules": mail_replies.RULES_VERSION, "on": "interview", "date": "2027-01-04", "time": "14:00 America/Monterrey"}])
    return app, keys


# Panorama's search: 140 invented roles. 96 wait to be decided, 44 are in motion, and two of the 96 are Lumbre's.
LUMBRE = (("Lumbre", "Group Program Manager"), ("Lumbre", "Strategy Program Manager"))
IN_MOTION = (("To Apply", 12), ("Applied", 14), ("Phone Screen", 8), ("Technical", 5), ("Onsite", 3), ("Offer", 2))
STATUS_CHAIN = ("To Apply", "Applied", "Phone Screen", "Technical", "Onsite", "Offer")


def panorama(home):
    import random
    from tests import bench_screens as bench
    bench.isolate(str(home))
    from tooling import app, app_core, applications, discover, pipeline_db, triage, workflow
    from tooling.daily_schedule import Schedule
    from tests.support_daily_schedule import FakeLaunchd
    rng = random.Random(11)
    # The note a Postular prepares comes from the template shipped with Hunter; without it (RECORRIDOS_BROKEN_NOTE) the
    # decision is saved and its folder cannot be prepared, the answer a person gets when preparation fails.
    if not os.environ.get("RECORRIDOS_BROKEN_NOTE"):
        applications.COVER_TEMPLATE = ROOT / "templates" / "cover-letter.md"

    def role(i, company, title):
        words = " ".join(rng.choice(bench.WORDS) for _ in range(450))
        return discover.Role("greenhouse", company, f"tok{i % 9:02d}", f"id{i:04d}", title, location="Remote - Mexico",
                             url=f"https://example.invalid/{i}", posted_at=bench.TODAY, description=words)
    roles = [role(n, *pair) for n, pair in enumerate(LUMBRE)]
    roles += [role(n, f"Invented Co {n % 40:02d}", rng.choice(bench.TITLES)) for n in range(10, 300)]
    pathlib.Path(os.environ["DISCOVER_TARGETS"]).write_text("", encoding="utf-8")
    discover.ingest(roles, today=bench.TODAY)
    triage.run_daily(triage.load_profiles(), targets_path=os.environ["DISCOVER_TARGETS"])
    con = pipeline_db.connect()
    try:
        rows = con.execute("SELECT key, company, rec FROM opportunities WHERE rec IN ('APPLY','CONSIDER') ORDER BY rowid").fetchall()
    finally:
        con.close()
    lumbre = [r[0] for r in rows if r[1] == "Lumbre"]
    others = [r[0] for r in rows if r[1] != "Lumbre"]
    moving, rest = others[:44], others[44:]
    for key in rest[94:]:  # past the 96 that stay undecided, discarded so the deck holds exactly 96
        workflow.decide(key, "Skipped", bench.TODAY)
    n = 0
    for status, count in IN_MOTION:
        for key in moving[n:n + count]:
            ago = (n % 5) + 1
            day = f"2026-11-{30 - ago:02d}"
            workflow.decide(key, "To Apply", day)
            for before, after in zip(STATUS_CHAIN, STATUS_CHAIN[1:STATUS_CHAIN.index(status) + 1]):
                workflow.transition(key, after, before, day)
            n += 1
    # Roles of other origins among the undecided: the first six the person brought, the next six with a confirmed referral.
    from tooling import outreach
    brought, referred = rest[:6], rest[6:12]
    con = pipeline_db.connect()
    try:
        con.executemany("INSERT INTO captured_roles VALUES (?, '2026-11-01', 'manual')", [(k,) for k in brought])
        pipeline_db.commit_back(con)
    finally:
        con.close()
    for key in referred:
        outreach.confirm(key, "referral", "", "", action="sent", today=bench.TODAY)
        outreach.confirm(key, "referral", "", "", action="confirmed", today=bench.TODAY)
    app_core._today = lambda: bench.TODAY
    entry = home / "entry"
    entry.mkdir(mode=0o700)
    a = app.App(0, str(entry / "entrada"), targets_path=os.environ["DISCOVER_TARGETS"],
                schedule=Schedule(str(home / "repo"), str(home / "LA"), FakeLaunchd()))
    a.lumbre = lumbre
    a.origins = {"r": brought, "k": referred}
    return a, lumbre


def empty(home):
    from tests import bench_screens as bench
    bench.isolate(str(home))
    from tooling import app, app_core
    from tooling.daily_schedule import Schedule
    from tests.support_daily_schedule import FakeLaunchd
    # The search imported here is the synthetic one, dated bench.TODAY. On the real calendar every visit runs
    # workflow.auto_close, which archives an application 30 silent days after its stage began, so the roles that arrive
    # would leave En curso as the days pass: the new Mac lives on the day of the Mac the data left.
    app_core._today = lambda: bench.TODAY
    entry = home / "entry"
    entry.mkdir(mode=0o700)
    return app.App(0, str(entry / "entrada"), targets_path=os.environ["DISCOVER_TARGETS"],
                   schedule=Schedule(str(home / "repo"), str(home / "LA"), FakeLaunchd())), []


def main(argv):
    mode, home = argv[1], pathlib.Path(argv[2])
    home.mkdir(parents=True, exist_ok=True)
    app, keys = {"synthetic": synthetic, "correo": correo, "panorama": panorama}.get(mode, empty)(home)
    if mode not in ("synthetic", "correo"):
        serve(app)
    print(json.dumps({"port": app.port, "keys": keys if mode == "panorama" else keys[60:63], "marked": getattr(app, "marked", ""), "origins": getattr(app, "origins", {}), "home": str(home)}), flush=True)
    # A one-time entry link is spent by the first browser that follows it: each line on stdin mints another.
    for _ in sys.stdin:
        print(json.dumps({"entry": app.mint_entry()}), flush=True)


if __name__ == "__main__":
    main(sys.argv)
