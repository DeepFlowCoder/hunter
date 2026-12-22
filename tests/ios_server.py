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

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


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
    app, _, _, _ = measure_ux.start(home, port=args.port)
    from tooling import phone
    phone.enable(args.host, app.phone_state)
    app.mint_pairing()
    from tooling import pipeline_db
    pathlib.Path(args.out).write_text(json.dumps({"host": args.host, "code": app.pairing_code[0], "db": pipeline_db.DB}),
                                      encoding="utf-8")
    print(f"ios_server: Hunter on 127.0.0.1:{app.port} for {args.host}", flush=True)
    while True:
        time.sleep(3600)


if __name__ == "__main__":
    main()
