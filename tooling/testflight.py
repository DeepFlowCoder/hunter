#!/usr/bin/env python3
"""The App Store Connect side of shipping Hunter's iPhone app to TestFlight; used by tooling/testflight_upload.sh.

    python3 tooling/testflight.py check
    python3 tooling/testflight.py plan --version 1.12 [--renew-after 75]
    python3 tooling/testflight.py finish --version 1.12 --build 1.12
    python3 tooling/testflight.py bundle <Hunter.app>

The API key arrives as three environment variables (HUNTER_ASC_KEY_ID, HUNTER_ASC_ISSUER_ID, HUNTER_ASC_KEY_FILE, the
path of the .p8) and is never printed: every output line is a fixed sentence, a version and build number, or a bundle
path. `bundle` needs no key: it checks a built Release app before it may go to TestFlight, and ios.yml's ios-release
job runs the same check on its own Release build.
Standard library plus the `openssl` program only (ES256 is signed by it), so nothing from PyPI runs beside the key.
"""
import argparse
import base64
import datetime
import json
import os
import plistlib
import re
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

BUNDLE_ID = "io.github.deepflowcoder.hunter"
API = "https://api.appstoreconnect.apple.com"
# What the iPhone shows and what the Mac shows are one version (tooling/version.py); TestFlight keeps a build 90 days.
RENEW_AFTER_DAYS = 75
INTERNAL_GROUP = "Interno"


class Refused(Exception):
    """A plain reason, safe to print: never carries the key, the token or a response body."""


def _b64url(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _der_to_raw(der):
    """The (r, s) of an ECDSA DER signature as the 64 bytes JWT's ES256 wants."""
    if der[0] != 0x30:
        raise Refused("openssl returned a signature of an unexpected shape")
    i = 2 if der[1] < 0x80 else 2 + (der[1] & 0x7F)
    parts = []
    for _ in range(2):
        length = der[i + 1]
        parts.append(int.from_bytes(der[i + 2:i + 2 + length], "big").to_bytes(32, "big"))
        i += 2 + length
    return parts[0] + parts[1]


def token(key_id, issuer_id, key_file, now=None, openssl="openssl"):
    """A JWT valid for 10 minutes (Apple refuses more than 20)."""
    now = int(time.time() if now is None else now)
    head = _b64url(json.dumps({"alg": "ES256", "kid": key_id, "typ": "JWT"}, separators=(",", ":")).encode())
    body = _b64url(json.dumps({"iss": issuer_id, "iat": now, "exp": now + 600, "aud": "appstoreconnect-v1"},
                              separators=(",", ":")).encode())
    signing_input = f"{head}.{body}".encode()
    done = subprocess.run([openssl, "dgst", "-sha256", "-sign", key_file], input=signing_input,
                          capture_output=True, check=False)
    if done.returncode != 0:
        raise Refused("the key file could not sign (is it the .p8 of an API key?)")
    return f"{head}.{body}.{_b64url(_der_to_raw(done.stdout))}"


class Client:
    """The few calls TestFlight needs. `opener` is urllib's `urlopen`, replaced in tests."""

    def __init__(self, make_token, opener=None, clock=time.monotonic):
        self.make_token, self.opener, self.clock = make_token, opener or urllib.request.urlopen, clock
        self._jwt, self._minted = None, 0.0

    def _bearer(self):
        # A token lives 10 minutes and a build can take 30 to process: one is minted again after 8.
        if self._jwt is None or self.clock() - self._minted > 480:
            self._jwt, self._minted = self.make_token(), self.clock()
        return self._jwt

    def call(self, method, path, query=None, body=None):
        url = API + path + ("?" + urllib.parse.urlencode(query) if query else "")
        request = urllib.request.Request(url, method=method, headers={
            "Authorization": f"Bearer {self._bearer()}", "Content-Type": "application/json"},
            data=None if body is None else json.dumps(body).encode())
        try:
            with self.opener(request, timeout=60) as reply:
                raw = reply.read()
        except urllib.error.HTTPError as e:
            raise Refused(f"App Store Connect answered {e.code} to {method} {path}") from None
        except (urllib.error.URLError, TimeoutError, OSError):
            raise Refused(f"App Store Connect did not answer {method} {path}") from None
        return json.loads(raw) if raw else {}

    def app(self):
        data = self.call("GET", "/v1/apps", {"filter[bundleId]": BUNDLE_ID})["data"]
        if not data:
            raise Refused(f"there is no app record for {BUNDLE_ID} in App Store Connect: create it once by hand")
        return data[0]["id"]

    def builds(self, app_id, version):
        """(build number, uploaded date, id) of each build of one marketing version, newest first."""
        rows = self.call("GET", "/v1/builds", {
            "filter[app]": app_id, "filter[preReleaseVersion.version]": version,
            "sort": "-uploadedDate", "limit": "200"})["data"]
        return [(r["attributes"]["version"], r["attributes"]["uploadedDate"], r["id"]) for r in rows]

    def internal_group(self, app_id):
        groups = self.call("GET", f"/v1/apps/{app_id}/betaGroups", {"limit": "200"})["data"]
        internal = [g for g in groups if g["attributes"].get("isInternalGroup")]
        named = [g for g in internal if g["attributes"].get("name") == INTERNAL_GROUP]
        if named:
            return named[0]
        if len(internal) == 1:
            return internal[0]
        raise Refused(f"there is no internal TestFlight group called {INTERNAL_GROUP}, and not exactly one other")

    def add_to_group(self, group_id, build_id):
        self.call("POST", f"/v1/betaGroups/{group_id}/relationships/builds",
                  body={"data": [{"type": "builds", "id": build_id}]})

    def state(self, build_id):
        return self.call("GET", f"/v1/builds/{build_id}")["data"]["attributes"]["processingState"]


def build_number(version, rebuild=0):
    """The CFBundleVersion of a build: the Mac's sparkle_version (tooling/version.py) for the first upload of a
    version. iOS takes one to three integers, so a rebuild (same version and code, new build) raises the last of three:
    1.12 -> 1.12.1 -> 1.12.2, and 1.12.1 -> 1.12.2. A test version has no iPhone build: its marketing version is not
    numeric."""
    if not re.fullmatch(r"\d+(\.\d+){0,2}", version):
        raise Refused(f"{version} has no iPhone build: only numeric versions go to TestFlight")
    if rebuild == 0:
        return version
    parts = [int(p) for p in version.split(".")]
    parts += [0] * (3 - len(parts))
    parts[2] += rebuild
    return ".".join(map(str, parts))


def _key(number):
    return tuple(int(p) for p in number.split("."))


def next_build(version, existing):
    """The build number to upload for `version`, given the numbers it already has: the first upload takes the plain
    version; after that, the lowest rebuild number above everything uploaded."""
    top = max((_key(n) for n in existing), default=None)
    rebuild = 0
    while top is not None and _key(build_number(version, rebuild)) <= top:
        rebuild += 1
    return build_number(version, rebuild)


def _age_days(uploaded, now):
    when = datetime.datetime.fromisoformat(uploaded.replace("Z", "+00:00"))
    return (now - when).total_seconds() / 86400


def plan(client, version, renew, now=None):
    """(build number, reason). Without `renew` it is the next number. With it, a build is wanted only when the newest
    one of this version is `renew` days old (or there is none), so a daily caller never rebuilds early."""
    now = now or datetime.datetime.now(datetime.timezone.utc)
    builds = client.builds(client.app(), version)
    number = next_build(version, [b[0] for b in builds])
    if renew is None:
        return number, "next"
    if not builds:
        return number, "none-yet"
    age = _age_days(builds[0][1], now)
    if age >= renew:
        return number, f"newest-is-{int(age)}-days-old"
    return None, f"newest-is-{int(age)}-days-old"


def finish(client, version, number, wait=1800, pause=30, sleep=time.sleep):
    """Waits for Apple to process the uploaded build, then puts it in the internal group."""
    app_id = client.app()
    deadline = time.monotonic() + wait
    while True:
        found = [b for b in client.builds(app_id, version) if b[0] == number]
        if found:
            state = client.state(found[0][2])
            if state == "VALID":
                break
            if state in ("FAILED", "INVALID"):
                raise Refused(f"Apple processed build {number} as {state}")
        if time.monotonic() >= deadline:
            raise Refused(f"build {number} was not processed within {wait // 60} minutes")
        sleep(pause)
    group = client.internal_group(app_id)
    # A group that already gets every build needs no call: Apple adds the build itself and refuses a second add.
    if not group["attributes"].get("hasAccessToAllBuilds"):
        client.add_to_group(group["id"], found[0][2])
    return group["attributes"].get("name")


def http_exceptions(app):
    """For the app and each extension it embeds: its Info.plist's path from the app's folder, and whether it keeps an
    App Transport Security exception. The debug build's journey talks http to one test host (ios/project.yml) and a
    Release build drops that exception from every bundle; a Release app that still has one must not reach TestFlight.
    An app without its own Info.plist is refused, so a wrong path never passes with nothing checked."""
    app = Path(app)
    found = []
    for plist in [app / "Info.plist", *sorted(app.glob("PlugIns/*.appex/Info.plist"))]:
        try:
            with plist.open("rb") as f:
                keeps = "NSAppTransportSecurity" in plistlib.load(f)
        except (OSError, plistlib.InvalidFileException):
            raise Refused(f"{plist} is missing or not a property list") from None
        found.append((plist.relative_to(app.parent).as_posix(), keeps))
    return found


def bundle(app):
    """Prints each bundle's answer; 1 when any keeps the exception or cannot be read."""
    try:
        found = http_exceptions(app)
    except Refused as e:
        print(str(e), file=sys.stderr)
        return 1
    for name, keeps in found:
        print(f"Release {name}: http exception {'yes' if keeps else 'no'}")
    return 1 if any(keeps for _, keeps in found) else 0


def _client():
    try:
        key_id, issuer, key_file = (os.environ[n] for n in ("HUNTER_ASC_KEY_ID", "HUNTER_ASC_ISSUER_ID",
                                                            "HUNTER_ASC_KEY_FILE"))
    except KeyError as e:
        raise Refused(f"{e.args[0]} is not set") from None
    return Client(lambda: token(key_id, issuer, key_file))


def main(argv=None):
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    sub = ap.add_subparsers(dest="command", required=True)
    sub.add_parser("check")
    p = sub.add_parser("plan")
    p.add_argument("--version", required=True)
    p.add_argument("--renew-after", type=int, nargs="?", const=RENEW_AFTER_DAYS)
    f = sub.add_parser("finish")
    f.add_argument("--version", required=True)
    f.add_argument("--build", required=True)
    b = sub.add_parser("bundle")
    b.add_argument("app")
    args = ap.parse_args(argv)
    if args.command == "bundle":
        return bundle(args.app)
    try:
        client = _client()
        if args.command == "check":
            client.app()
            print("works: the key opens App Store Connect and the app record exists")
        elif args.command == "plan":
            number, reason = plan(client, args.version, args.renew_after)
            print(f"build={number or ''}")
            print(f"reason={reason}")
        else:
            print(f"added to {finish(client, args.version, args.build)}")
    except Refused as e:
        if args.command == "check":
            print(f"does not work: {e}")
        else:
            print(str(e), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
