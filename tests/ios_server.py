#!/usr/bin/env python3
"""Serve Hunter's real app over the synthetic search for the iPhone app's CI journey (.github/workflows/ios.yml).

    python3 tests/ios_server.py --home DIR --out FILE [--host hunter-ci.test] [--port 80]

Builds the synthetic search of tests/measure_ux.py under DIR (isolated like tests/bench_screens.py: never real data,
the Keychain or the network), turns phone access on for HOST, mints one pairing, writes {"host", "code", "db",
"download", "pair", "page", "phone", "sentence", "notice"} to FILE (db: the pipeline file, to count decisions; pair: two
roles of one company that both pass; page: the one posting address Hunter's synthetic page client answers, for the
share journey; phone: the paired-devices file; sentence: today's notice; notice: what the locked phone's notice shows
for it) and serves until it is stopped. Not collected by pytest (no test_ prefix).
"""
import argparse
import datetime
import json
import pathlib
import sys
import time
import urllib.parse

# Synthetic: invented companies only.
SENTENCE = "Va bien · 3 decisiones · Entrevista: Kiln"
# What a locked iPhone's notice shows for it: the pieces HunterCore's SentenceParts marks safe, then the way in.
NOTICE = "Va bien · 3 decisiones · Abre Hunter para ver más"
ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def prepared_download(home, key, app, core, applications):
    """Prepare one role's packet with a synthetic CV so its file route answers an attachment; returns that route."""
    variants = home / "cv-variants"
    variants.mkdir(exist_ok=True)
    (variants / "AI-Builder.pdf").write_bytes(b"%PDF-1.4\nsynthetic CV for the iPhone journey\n")
    applications.VARIANTS_DIR = variants
    template = home / "cover-letter.md"
    template.write_text("Synthetic cover note.\n", encoding="utf-8")
    applications.COVER_TEMPLATE = template
    row = core.find_row(key, app.targets_path)
    applications.prepare(row, {"cv_variant": "AI-Builder"}, "2026-12-01")
    return "/postulacion/archivo?tipo=cv&k=" + urllib.parse.quote(key, safe="")


def same_company_pair(browser, skip=2):
    """The titles of two roles of one company that both pass, in the order the deck deals them, past its first `skip`
    cards (the journey spends those on other steps): Postular on both is how the journey makes the Mac refuse one."""
    import html
    import re
    page = browser.get("/?carril=decidir")[2]
    seen = {}
    for n, card in enumerate(page.split("<article class=deck-card")[1:]):
        if '<span class="score a">' not in card:
            continue
        name = html.unescape(re.search(r'data-name="([^"]*)"', card).group(1))
        title = html.unescape(re.search(r"<h2 class=deck-title>(.*?)</h2>", card).group(1))
        company = name[:-len(title)].rstrip(" —")
        if n >= skip and company in seen:
            return seen[company], title
        if n >= skip:
            seen[company] = title
    raise SystemExit("no two roles of one company pass in the synthetic search")


def age_first_posting(browser, pipeline_db, today, days=40):
    """Date the posting of the deck's first card `days` before the synthetic search's day, past the 30 at which its
    chip turns into the warning «Puede estar cerrada» (tooling/expiry.py), so the journey's first picture of the deck
    shows that warning. The posting's day feeds only that chip: the score and the deck's order stay as they were."""
    import datetime
    import html
    import re
    card = browser.get("/?carril=decidir")[2].split("<article class=deck-card")[1]
    key = html.unescape(re.search(r'data-k="([^"]*)"', card).group(1))
    day = (datetime.date.fromisoformat(today) - datetime.timedelta(days=days)).isoformat()
    with pipeline_db.lock():
        con = pipeline_db.connect()
        con.execute("UPDATE discovered SET posted_at = ? WHERE key = ?", (day, key))
        pipeline_db.commit_back(con)


SHARE_PAGE = "https://careers.fictional.example/jobs/program-lead"
SHARE_POSTING = {"@type": "JobPosting", "title": "Program Lead", "hiringOrganization": {"name": "Fictional Co"},
                 "jobLocation": {"address": {"addressLocality": "Remote US"}},
                 "description": "<p>Lead regulated program operations across teams: own the roadmap, manage vendors and "
                                "report on delivery every quarter to the leadership of a growing company.</p>"}


def synthetic_pages(discover):
    """The one posting the share journey sends from Safari. Hunter reads pages through this client, so nothing
    leaves the runner; any other address answers 404."""
    page = ('<html><script type="application/ld+json">' + json.dumps(SHARE_POSTING) + "</script></html>").encode()
    return lambda: discover.PoliteClient(opener=lambda url, timeout: (200, {}, page) if url == SHARE_PAGE
                                         else (404, {}, b"{}"), sleep=lambda s: None)


class MemoryKeychain:
    """The phone keys (tooling/phone_keys.py) of this server, in its memory: the journey never writes a real Keychain,
    and the commands the Keychain store runs are tests/test_phone_keys.py's to check."""

    def __init__(self):
        self.items = {}

    def get(self, account):
        return self.items.get(account)

    def set(self, account, secret):
        self.items[account] = secret

    def delete(self, account):
        return self.items.pop(account, None) is not None


def _with_http(allowed, host):
    return lambda state, port: allowed(state, port) | {f"http://{host}"}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--home", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--host", default="hunter-ci.test")
    ap.add_argument("--port", type=int, default=80)
    args = ap.parse_args(argv)
    home = pathlib.Path(args.home)
    home.mkdir(parents=True, exist_ok=True)
    from tests import measure_ux
    app, browser, keys, _ = measure_ux.start(home, port=args.port)
    from tooling import app_core, applications, discover, phone, phone_keys
    app.capture_client_factory = synthetic_pages(discover)
    app.phone_keys = phone_keys.Store(keychain=MemoryKeychain())
    phone.enable(args.host, app.phone_state)
    # The simulator test runner can take more than the usual five minutes to start; the pairing minted here must
    # still be valid when it types the code. Patched in the module that reads it, after the app's private paths are set.
    for name in ("tooling.phone_pairing",):
        if name in sys.modules:
            sys.modules[name].PAIR_TTL = 3600
    # The CI host is served over http, so the page's POSTs carry an http origin that phone.allowed_origins (https only,
    # right for the real tailnet) refuses.
    for name in ("tooling.phone",):
        if name in sys.modules:
            module = sys.modules[name]
            module.allowed_origins = _with_http(module.allowed_origins, args.host)
    # A Secure session cookie is never stored or sent over http, so each page request would start a new session and
    # the deck's POST would carry a token from another one.
    for name in ("tooling.phone_ui",):
        if name in sys.modules:
            sys.modules[name].SESSION_FLAGS = "HttpOnly; SameSite=Strict; Path=/"
    app.mint_pairing()
    download = prepared_download(home, keys[60], app, app_core, applications)
    from tooling import daily_notice, pipeline_db
    # Today's notice, as the weekday run leaves it: the phone's extension asks the Mac for exactly this sentence.
    # Recorded again on every ask: the journey runs for twenty minutes or more, and a run that crosses midnight would
    # otherwise find "today's" sentence dated yesterday and the extension would keep its placeholder.
    def record_today():
        now = datetime.datetime.now().astimezone()
        pathlib.Path(daily_notice.STATE_PATH).write_text(json.dumps(
            {"last_sent": now.date().isoformat(), "last_text": SENTENCE, "last_at": now.isoformat(timespec="seconds")}),
            encoding="utf-8")

    real_today_sentence = daily_notice.today_sentence

    def today_sentence(*args, **kwargs):
        record_today()
        return real_today_sentence(*args, **kwargs)

    daily_notice.today_sentence = today_sentence
    record_today()
    age_first_posting(browser, pipeline_db, measure_ux.bench.TODAY)
    pair = same_company_pair(browser)
    pathlib.Path(args.out).write_text(json.dumps({"host": args.host, "code": app.pairing_code[0], "db": pipeline_db.DB,
                                                  "download": download, "pair": list(pair), "page": SHARE_PAGE,
                                                  "phone": phone.STATE_PATH, "sentence": SENTENCE, "notice": NOTICE}),
                                      encoding="utf-8")
    print(f"ios_server: Hunter on 127.0.0.1:{app.port} for {args.host}, pairing valid for {int(app.pairing_code[1] - time.time())} s", flush=True)
    while True:
        time.sleep(3600)


if __name__ == "__main__":
    main()
