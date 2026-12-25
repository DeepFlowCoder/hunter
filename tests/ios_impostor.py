#!/usr/bin/env python3
"""Something else on the Mac's address, for the iPhone app's CI journey (.github/workflows/ios.yml).

    python3 tests/ios_impostor.py --port 18095 --log FILE
    python3 tests/ios_impostor.py --check FILE

Serves what another account of the same Mac could put on Hunter's port while Hunter is off: every request is
answered 200 as if it were Hunter, a challenge with a made-up signature, since it holds no pairing key. Each request
is written to FILE as one JSON line: method, path and whether it carried an Authorization header, a cookie or a body;
never their values. --check reads FILE and fails unless the app came, and sent nothing but challenges. Not collected
by pytest (no test_ prefix).
"""
import argparse
import http.server
import json
import sys
import time
import urllib.parse

# The answer of /api/reto in tooling/phone_ui.py, with a signature no key made: 43 base64url characters.
FAKE_PROOF = {"servidor": "impostor-run", "firma": "A" * 43}


def handler(log_path):
    class Impostor(http.server.BaseHTTPRequestHandler):
        def _answer(self):
            length = int(self.headers.get("Content-Length") or 0)
            body = self.rfile.read(length) if length > 0 else b""
            with open(log_path, "a", encoding="utf-8") as log:
                log.write(json.dumps({"method": self.command, "path": urllib.parse.urlsplit(self.path).path,
                                      "query": sorted(urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)),
                                      "authorization": "Authorization" in self.headers,
                                      "cookie": "Cookie" in self.headers, "body": bool(body)}) + "\n")
            data = json.dumps(dict(FAKE_PROOF, hora=int(time.time()))).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        do_GET = do_POST = do_PUT = do_DELETE = _answer

        def log_message(self, format, *args):
            pass

    return Impostor


def check(log_path):
    try:
        with open(log_path, encoding="utf-8") as log:
            seen = [json.loads(line) for line in log if line.strip()]
    except FileNotFoundError:
        seen = []
    for request in seen:
        print(json.dumps(request))
    problems = []
    if not seen:
        problems.append("the app never reached the impostor, so the journey proved nothing")
    for request in seen:
        if (request["method"], request["path"]) != ("GET", "/api/reto"):
            problems.append(f"the app sent {request['method']} {request['path']}, not only a challenge")
        elif request["query"] != ["dispositivo", "nonce", "uso"]:
            problems.append(f"a challenge asked with {request['query']}")
        for carried, name in (("authorization", "an Authorization header"), ("cookie", "a cookie"), ("body", "a body")):
            if request[carried]:
                problems.append(f"{request['method']} {request['path']} carried {name}")
    for problem in problems:
        print("impostor:", problem, file=sys.stderr)
    return 1 if problems else 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--port", type=int)
    parser.add_argument("--log")
    parser.add_argument("--check")
    args = parser.parse_args(argv)
    if args.check:
        return check(args.check)
    if not (args.port and args.log):
        parser.error("--port and --log, or --check")
    server = http.server.ThreadingHTTPServer(("127.0.0.1", args.port), handler(args.log))
    print(f"ios_impostor: answering as Hunter on 127.0.0.1:{args.port}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    sys.exit(main())
