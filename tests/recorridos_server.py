#!/usr/bin/env python3
"""Serve Hunter's real app on loopback for the journeys of tests/test_recorridos_browser.py.

    python3 tests/recorridos_server.py synthetic|correo|empty HOME

`synthetic` is the search of tests/measure_ux.py; `correo` is that search plus the mail of a process the person began
outside Hunter; `empty` is a Mac that has never run Hunter (the folder a person imports Tus datos into). Both are isolated like tests/bench_screens.py: no real data, Keychain, model or network.
It prints one JSON line {"port", "keys", "home"} when it serves, then one {"entry"} per line read on stdin, and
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


def serve(app):
    server = app.serve()
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def synthetic(home):
    from tests import measure_ux
    app, _, keys, _ = measure_ux.start(home)
    from tooling import app_core, applications, discover, documents, drafting, gmail_alerts
    from tests.support_discover import fake_client
    key = keys[60]  # measure_ux leaves it as To Apply: a role being prepared
    row = app_core.find_row(key, app.targets_path)
    documents.CV_ROOT.mkdir(parents=True, exist_ok=True)
    (documents.CV_ROOT / "maestro.md").write_text(MASTER, encoding="utf-8")
    variants = pathlib.Path(os.environ["CV_VARIANTS_DIR"])
    variants.mkdir(parents=True, exist_ok=True)
    variant = "Data-GTM"  # the variant the synthetic profile names for this role
    (variants / f"{variant}.md").write_text(VARIANT, encoding="utf-8")
    applications.VARIANTS_DIR = variants
    jd = documents.role_root(row) / "JD.md"
    jd.parent.mkdir(parents=True, exist_ok=True)
    jd.write_text(JD, encoding="utf-8")
    # The recorded reply replaces the network call and a synthetic string the Keychain read: no model, no key.
    drafting.coach.call_api = lambda text, key, **kw: (kw["usage"].update(input_tokens=19, output_tokens=13), json.dumps(REPLY))[1]
    gmail_alerts.Keychain.get = lambda self, account: "synthetic-test-credential"
    board = json.dumps([{"id": "r1", "text": "Program Lead", "categories": {"location": "Madrid, Spain"}}]).encode()
    app.client_factory = lambda: fake_client(overrides={discover.lever_url("ejemplo"): (200, {}, board)})
    # The link a person sends from ＋ answers 404, recorded: the page that does not exist.
    app.capture_client_factory = lambda: discover.PoliteClient(opener=lambda url, timeout: (404, {}, b""), retries=0)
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


def empty(home):
    from tests import bench_screens as bench
    bench.isolate(str(home))
    from tooling import app
    from tooling.daily_schedule import Schedule
    from tests.support_daily_schedule import FakeLaunchd
    entry = home / "entry"
    entry.mkdir(mode=0o700)
    return app.App(0, str(entry / "entrada"), targets_path=os.environ["DISCOVER_TARGETS"],
                   schedule=Schedule(str(home / "repo"), str(home / "LA"), FakeLaunchd())), []


def main(argv):
    mode, home = argv[1], pathlib.Path(argv[2])
    home.mkdir(parents=True, exist_ok=True)
    app, keys = {"synthetic": synthetic, "correo": correo}.get(mode, empty)(home)
    if mode not in ("synthetic", "correo"):
        serve(app)
    print(json.dumps({"port": app.port, "keys": keys[60:63], "home": str(home)}), flush=True)
    # A one-time entry link is spent by the first browser that follows it: each line on stdin mints another.
    for _ in sys.stdin:
        print(json.dumps({"entry": app.mint_entry()}), flush=True)


if __name__ == "__main__":
    main(sys.argv)
