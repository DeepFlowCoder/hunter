#!/usr/bin/env python3
"""Serve Hunter's real app over the synthetic search for the iPhone app's CI journey (.github/workflows/ios.yml).

    python3 tests/ios_server.py --home DIR --out FILE [--host hunter-ci.test] [--port 80]

Builds the synthetic search of tests/measure_ux.py under DIR (isolated like tests/bench_screens.py: never real data,
the Keychain or the network), turns phone access on for HOST, mints one pairing, writes {"host", "code", "db"} to FILE (db: the pipeline file, to count decisions)
and serves until it is stopped. Not collected by pytest (no test_ prefix).
"""
import argparse
import json
import pathlib
import sys
import time
import urllib.parse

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
    app, _, keys, _ = measure_ux.start(home, port=args.port)
    from tooling import app_core, applications, phone
    phone.enable(args.host, app.phone_state)
    # The simulator test runner can take more than the usual five minutes to start; the pairing minted here must
    # still be valid when it types the code. Patched in the module that reads it, after the app's private paths are set.
    for name in ("phone_pairing", "tooling.phone_pairing"):
        if name in sys.modules:
            sys.modules[name].PAIR_TTL = 3600
    # The CI host is served over http, so the page's POSTs carry an http origin that phone.allowed_origins (https only,
    # right for the real tailnet) refuses.
    for name in ("phone", "tooling.phone"):
        if name in sys.modules:
            module = sys.modules[name]
            module.allowed_origins = _with_http(module.allowed_origins, args.host)
    # A Secure session cookie is never stored or sent over http, so each page request would start a new session and
    # the deck's POST would carry a token from another one.
    for name in ("phone_ui", "tooling.phone_ui"):
        if name in sys.modules:
            sys.modules[name].SESSION_FLAGS = "HttpOnly; SameSite=Strict; Path=/"
    app.mint_pairing()
    download = prepared_download(home, keys[60], app, app_core, applications)
    from tooling import pipeline_db
    pathlib.Path(args.out).write_text(json.dumps({"host": args.host, "code": app.pairing_code[0], "db": pipeline_db.DB,
                                                  "download": download}),
                                      encoding="utf-8")
    print(f"ios_server: Hunter on 127.0.0.1:{app.port} for {args.host}, pairing valid for {int(app.pairing_code[1] - time.time())} s", flush=True)
    while True:
        time.sleep(3600)


if __name__ == "__main__":
    main()
