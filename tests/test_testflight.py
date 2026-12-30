"""The App Store Connect helper behind the iPhone app's TestFlight upload (tooling/testflight.py).

Intent source: the task «GitHub firma la app y sube cada versión a TestFlight»: the iPhone shows the Mac's version with
its build number from version.sparkle_version; the build is added to the internal group; a scheduled rebuild happens
once the newest build is 75 days old; the key check prints only whether the key works. The App Store Connect service is
a stand-in opener returning the shapes of Apple's documented JSON:API replies; a real ES256 key is made with openssl.
"""
import base64
import datetime
import json
import plistlib
import subprocess
import sys
import urllib.error
from email.message import Message
from pathlib import Path

import pytest
import yaml

from tooling import testflight as tf
from tooling import version as hunter_version

ROOT = Path(__file__).resolve().parent.parent
NOW = datetime.datetime(2026, 3, 1, tzinfo=datetime.timezone.utc)


@pytest.fixture
def key(tmp_path):
    pem = tmp_path / "AuthKey.p8"
    subprocess.run(["openssl", "ecparam", "-name", "prime256v1", "-genkey", "-noout", "-out", str(tmp_path / "ec.pem")],
                   check=True, capture_output=True)
    subprocess.run(["openssl", "pkcs8", "-topk8", "-nocrypt", "-in", str(tmp_path / "ec.pem"), "-out", str(pem)],
                   check=True, capture_output=True)
    subprocess.run(["openssl", "ec", "-in", str(pem), "-pubout", "-out", str(tmp_path / "pub.pem")],
                   check=True, capture_output=True)
    return pem, tmp_path / "pub.pem"


def _raw_to_der(raw):
    def integer(b):
        b = b.lstrip(b"\0") or b"\0"
        b = (b"\0" + b) if b[0] & 0x80 else b
        return bytes([2, len(b)]) + b
    body = integer(raw[:32]) + integer(raw[32:])
    return bytes([0x30, len(body)]) + body


def _unb64(s):
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def test_the_token_is_an_es256_jwt_apple_accepts_and_the_public_key_verifies_it(key, tmp_path):
    pem, pub = key
    jwt = tf.token("ABC123DEFG", "69a6de70-0000-0000-0000-000000000000", str(pem), now=1_800_000_000)
    head, body, sig = jwt.split(".")
    assert json.loads(_unb64(head)) == {"alg": "ES256", "kid": "ABC123DEFG", "typ": "JWT"}
    assert json.loads(_unb64(body)) == {"iss": "69a6de70-0000-0000-0000-000000000000", "iat": 1_800_000_000,
                                        "exp": 1_800_000_600, "aud": "appstoreconnect-v1"}
    raw = _unb64(sig)
    assert len(raw) == 64
    (tmp_path / "sig.der").write_bytes(_raw_to_der(raw))
    (tmp_path / "msg").write_bytes(f"{head}.{body}".encode())
    verdict = subprocess.run(["openssl", "dgst", "-sha256", "-verify", str(pub), "-signature", str(tmp_path / "sig.der"),
                              str(tmp_path / "msg")], capture_output=True, text=True)
    assert verdict.stdout.strip() == "Verified OK"


def test_a_file_that_is_not_a_key_is_refused_without_echoing_it(tmp_path):
    bad = tmp_path / "x.p8"
    bad.write_text("SECRET-LOOKING-TEXT")
    with pytest.raises(tf.Refused) as raised:
        tf.token("K", "I", str(bad))
    assert "SECRET-LOOKING-TEXT" not in str(raised.value)


def test_the_build_number_of_a_first_upload_is_the_sparkle_version_the_mac_uses():
    for version in ("1.12", "1.12.1", "2"):
        assert tf.build_number(version) == hunter_version.sparkle_version(version)


def test_each_rebuild_is_higher_and_stays_three_integers():
    assert [tf.build_number("1.12", n) for n in (1, 2)] == ["1.12.1", "1.12.2"]
    assert [tf.build_number("1.12.1", n) for n in (1, 2)] == ["1.12.2", "1.12.3"]
    assert tf.build_number("2", 1) == "2.0.1"


def test_a_test_version_has_no_iphone_build():
    with pytest.raises(tf.Refused):
        tf.build_number(hunter_version.sparkle_version("1.3-prueba.1"))


def test_the_next_build_skips_everything_already_uploaded():
    assert tf.next_build("1.12", []) == "1.12"
    assert tf.next_build("1.12", ["1.12"]) == "1.12.1"
    assert tf.next_build("1.12", ["1.12", "1.12.1", "1.12.2"]) == "1.12.3"
    assert tf.next_build("1.12", ["1.12.2", "1.12"]) == "1.12.3"


class Apple:
    """Stands in for App Store Connect: answers by path with the documented JSON:API shapes and records every call."""

    def __init__(self, uploaded=("2026-01-01T00:00:00Z",), builds=("1.12",), group=None, state="VALID", apps=True):
        self.calls, self.state = [], state
        self.apps = [{"id": "app1"}] if apps else []
        self.rows = [{"id": f"b{i}", "attributes": {"version": v, "uploadedDate": u}}
                     for i, (v, u) in enumerate(zip(builds, uploaded))]
        self.group = group or {"id": "g1", "attributes": {"name": "Interno", "isInternalGroup": True,
                                                         "hasAccessToAllBuilds": False}}

    def __call__(self, request, timeout):
        path = request.full_url.split("apple.com", 1)[1]
        self.calls.append((request.get_method(), path, request.data))
        assert request.get_header("Authorization").startswith("Bearer ")
        reply = {}
        if path.startswith("/v1/apps?"):
            reply = {"data": self.apps}
        elif path.startswith("/v1/builds?"):
            reply = {"data": self.rows}
        elif path.startswith("/v1/builds/"):
            reply = {"data": {"attributes": {"processingState": self.state}}}
        elif path.startswith("/v1/apps/app1/betaGroups"):
            reply = {"data": [self.group, {"id": "ext", "attributes": {"name": "Amigos", "isInternalGroup": False}}]}
        return _Reply(json.dumps(reply).encode())


class _Reply:
    def __init__(self, raw):
        self.raw = raw

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def read(self):
        return self.raw


def test_the_build_is_added_to_the_internal_group_after_apple_processes_it():
    apple = Apple()
    name = tf.finish(tf.Client(lambda: "JWT", apple), "1.12", "1.12", wait=1, sleep=lambda _: None)
    assert name == "Interno"
    post = [c for c in apple.calls if c[0] == "POST"]
    assert [(c[1], json.loads(c[2])) for c in post] == [
        ("/v1/betaGroups/g1/relationships/builds", {"data": [{"type": "builds", "id": "b0"}]})]


def test_a_group_that_already_receives_every_build_gets_no_second_add():
    group = {"id": "g1", "attributes": {"name": "Interno", "isInternalGroup": True, "hasAccessToAllBuilds": True}}
    apple = Apple(group=group)
    tf.finish(tf.Client(lambda: "JWT", apple), "1.12", "1.12", wait=1, sleep=lambda _: None)
    assert not [c for c in apple.calls if c[0] == "POST"]


def test_a_build_apple_marks_invalid_is_never_added():
    apple = Apple(state="INVALID")
    with pytest.raises(tf.Refused, match="INVALID"):
        tf.finish(tf.Client(lambda: "JWT", apple), "1.12", "1.12", wait=1, sleep=lambda _: None)
    assert not [c for c in apple.calls if c[0] == "POST"]


def test_there_is_no_internal_group_to_add_to():
    group = {"id": "x", "attributes": {"name": "Amigos", "isInternalGroup": False}}
    with pytest.raises(tf.Refused, match="internal TestFlight group"):
        tf.Client(lambda: "JWT", Apple(group=group)).internal_group("app1")


def test_a_renewal_is_due_once_the_newest_build_is_75_days_old_and_not_before():
    def uploaded(days):
        return (NOW - datetime.timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")
    young = tf.plan(tf.Client(lambda: "JWT", Apple(uploaded=(uploaded(74),))), "1.12", 75, now=NOW)
    old = tf.plan(tf.Client(lambda: "JWT", Apple(uploaded=(uploaded(75),))), "1.12", 75, now=NOW)
    assert young == (None, "newest-is-74-days-old")
    assert old == ("1.12.1", "newest-is-75-days-old")


def test_the_renewal_looks_only_at_the_newest_build_of_the_version():
    rows = tf.plan(tf.Client(lambda: "JWT", Apple(builds=("1.12.1", "1.12"), uploaded=("2026-02-27T00:00:00Z", "2025-12-01T00:00:00Z"))),
                   "1.12", 75, now=NOW)
    assert rows[0] is None


def test_the_check_prints_only_whether_the_key_works(key, capsys, monkeypatch):
    pem, _ = key
    monkeypatch.setenv("HUNTER_ASC_KEY_ID", "KEYID12345")
    monkeypatch.setenv("HUNTER_ASC_ISSUER_ID", "issuer")
    monkeypatch.setenv("HUNTER_ASC_KEY_FILE", str(pem))
    apple = Apple()
    monkeypatch.setattr(tf.urllib.request, "urlopen", apple)
    assert tf.main(["check"]) == 0
    out = capsys.readouterr().out
    assert out.startswith("works")
    assert "KEYID12345" not in out and "issuer" not in out and "PRIVATE" not in out


def test_a_refused_key_prints_no_funciona_and_never_the_answer_body(key, capsys, monkeypatch):
    pem, _ = key
    monkeypatch.setenv("HUNTER_ASC_KEY_ID", "KEYID12345")
    monkeypatch.setenv("HUNTER_ASC_ISSUER_ID", "issuer")
    monkeypatch.setenv("HUNTER_ASC_KEY_FILE", str(pem))

    def refuse(request, timeout):
        raise urllib.error.HTTPError(request.full_url, 401, "bad", Message(), None)
    monkeypatch.setattr(tf.urllib.request, "urlopen", refuse)
    assert tf.main(["check"]) == 1
    out = capsys.readouterr().out
    assert out.startswith("does not work") and "401" in out
    assert "KEYID12345" not in out


def test_a_missing_app_record_says_to_create_it_once():
    with pytest.raises(tf.Refused, match="create it once"):
        tf.Client(lambda: "JWT", Apple(apps=False)).app()


def _built_app(folder, kept=()):
    """Hunter.app as a Release build lays it out: each bundle's Info.plist holds the properties ios/project.yml gives its
    target, written binary as Xcode writes it, with the http exception dropped except from the targets in `kept`."""
    targets = yaml.safe_load((ROOT / "ios" / "project.yml").read_text(encoding="utf-8"))["targets"]
    app = folder / "Hunter.app"
    for name, target in targets.items():
        if target["type"] not in ("application", "app-extension"):
            continue
        info = dict(target["info"]["properties"])
        if name not in kept:
            info.pop("NSAppTransportSecurity", None)
        bundle = app if target["type"] == "application" else app / "PlugIns" / f"{name}.appex"
        bundle.mkdir(parents=True, exist_ok=True)
        (bundle / "Info.plist").write_bytes(plistlib.dumps(info, fmt=plistlib.FMT_BINARY))
    return app


def _stubs(tmp_path, archive_fails=False, archived=None):
    """Programs the shell script calls, as recorders on PATH that keep only their argument lists. The archive step lays
    `archived` (a clean Release app unless given) where the archive keeps its app, and the bundle check is the real one."""
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    log = tmp_path / "calls.log"
    archived = archived or _built_app(tmp_path / "built")

    def stub(name, body):
        path = bin_ / name
        path.write_text(f'#!/bin/sh\n{body}\n')
        path.chmod(0o755)

    stub("curl", f'echo "curl $*" >> {log}')
    stub("shasum", "cat >/dev/null")
    stub("unzip", 'mkdir -p "$4/xcodegen/bin"; printf "#!/bin/sh\\nexit 0\\n" > "$4/xcodegen/bin/xcodegen"; chmod +x "$4/xcodegen/bin/xcodegen"')
    refusal = 'echo "Cloud signing permission error: no access to cloud-managed distribution certificates"; exit 65'
    lay = ('while [ $# -gt 0 ]; do [ "$1" = -archivePath ] && dest="$2"; shift; done; '
           f'mkdir -p "$dest/Products/Applications" && cp -R {archived} "$dest/Products/Applications/"')
    stub("xcodebuild", f'echo "xcodebuild $*" >> {log}\ncase "$1" in archive) {refusal if archive_fails else lay};; esac')
    stub("python3", f'echo "python3 $*" >> {log}\nif [ "$4" = bundle ]; then exec {sys.executable} "$@"; fi\n'
                    'if [ "$4" = plan ]; then echo build=1.12.1; echo reason=next; fi')
    return bin_, log


def _run_script(tmp_path, args, archive_fails=False, archived=None):
    bin_, log = _stubs(tmp_path, archive_fails, archived)
    env = {"PATH": f"{bin_}:/usr/bin:/bin", "HUNTER_ASC_KEY": "PRIVATE-KEY-TEXT", "HUNTER_ASC_KEY_ID": "KEYID12345",
           "HUNTER_ASC_ISSUER_ID": "issuer", "HUNTER_ASC_TEAM_ID": "TEAM123456"}
    root = ROOT
    done = subprocess.run(["bash", str(root / "tooling" / "testflight_upload.sh"), *args], cwd=root, env=env,
                          capture_output=True, text=True)
    return done, log.read_text() if log.exists() else ""


def test_the_script_passes_the_macs_version_the_planned_build_and_the_cloud_signing_flags_to_xcodebuild(tmp_path):
    done, calls = _run_script(tmp_path, ["1.12"])
    assert done.returncode == 0, done.stderr
    archive = next(c for c in calls.splitlines() if c.startswith("xcodebuild archive"))
    for part in ("-allowProvisioningUpdates", "-authenticationKeyID KEYID12345", "-authenticationKeyIssuerID issuer",
                 "MARKETING_VERSION=1.12", "CURRENT_PROJECT_VERSION=1.12.1", "DEVELOPMENT_TEAM=TEAM123456",
                 "generic/platform=iOS"):
        assert part in archive
    export = next(c for c in calls.splitlines() if "-exportArchive" in c)
    assert "-allowProvisioningUpdates" in export
    assert "python3 -E -S tooling/testflight.py finish --version 1.12 --build 1.12.1" in calls
    assert "PRIVATE-KEY-TEXT" not in done.stdout + done.stderr + calls


def test_an_archive_whose_app_kept_the_http_exception_is_never_exported_to_testflight(tmp_path):
    """Intent source: the task that found the Release build's http exception script running before the app's
    Info.plist was written (ios-release failed twice with Hunter.app keeping the exception), so a TestFlight build
    could ship with it: the upload checks its archive before the export sends anything."""
    done, calls = _run_script(tmp_path, ["1.12"], archived=_built_app(tmp_path / "built", kept={"Hunter"}))
    assert done.returncode == 1
    assert "Release Hunter.app/Info.plist: http exception yes" in done.stdout.splitlines()
    assert "xcodebuild archive" in calls
    assert "-exportArchive" not in calls and "testflight.py finish" not in calls


def _bundle_check(app):
    """The check as the upload and ios.yml's Release build run it: python3 -E -S, no site-packages."""
    return subprocess.run([sys.executable, "-E", "-S", "tooling/testflight.py", "bundle", str(app)], cwd=ROOT,
                          capture_output=True, text=True, timeout=60)


def test_the_bundle_check_names_the_bundle_that_kept_the_http_exception_and_passes_one_that_dropped_it(tmp_path):
    """Intent source: as above. The kept case is what ios-release saw: the app's own Info.plist kept the exception while
    the share and notification extensions had dropped theirs."""
    kept = _bundle_check(_built_app(tmp_path / "kept", kept={"Hunter"}))
    assert kept.returncode == 1
    assert kept.stdout.splitlines() == [
        "Release Hunter.app/Info.plist: http exception yes",
        "Release Hunter.app/PlugIns/HunterShare.appex/Info.plist: http exception no",
        "Release Hunter.app/PlugIns/HunterWidget.appex/Info.plist: http exception no",
        "Release Hunter.app/PlugIns/NotificationService.appex/Info.plist: http exception no"]
    dropped = _bundle_check(_built_app(tmp_path / "dropped"))
    assert dropped.returncode == 0, dropped.stderr
    assert dropped.stdout.splitlines() == [
        "Release Hunter.app/Info.plist: http exception no",
        "Release Hunter.app/PlugIns/HunterShare.appex/Info.plist: http exception no",
        "Release Hunter.app/PlugIns/HunterWidget.appex/Info.plist: http exception no",
        "Release Hunter.app/PlugIns/NotificationService.appex/Info.plist: http exception no"]


def test_the_bundle_check_refuses_a_path_that_holds_no_built_app(tmp_path):
    """Bug guarded: the archive keeping its app somewhere else, and the check passing with nothing checked."""
    done = _bundle_check(tmp_path / "Hunter.xcarchive" / "Products" / "Applications" / "Hunter.app")
    assert done.returncode == 1
    assert "Hunter.app/Info.plist is missing" in done.stderr and not done.stdout


def test_the_script_says_which_role_the_key_needs_when_apple_refuses_cloud_signing(tmp_path):
    done, _ = _run_script(tmp_path, ["1.12"], archive_fails=True)
    assert done.returncode == 1
    assert "needs the Admin role" in done.stderr
    assert "PRIVATE-KEY-TEXT" not in done.stdout + done.stderr


def test_a_renewal_that_is_not_due_builds_nothing(tmp_path):
    bin_, _ = _stubs(tmp_path)
    (bin_ / "python3").write_text('#!/bin/sh\necho "build="; echo "reason=newest-is-3-days-old"\n')
    root = ROOT
    env = {"PATH": f"{bin_}:/usr/bin:/bin", "HUNTER_ASC_KEY": "k", "HUNTER_ASC_KEY_ID": "i",
           "HUNTER_ASC_ISSUER_ID": "s", "HUNTER_ASC_TEAM_ID": "t"}
    done = subprocess.run(["bash", str(root / "tooling" / "testflight_upload.sh"), "1.12", "renew"], cwd=root,
                          env=env, capture_output=True, text=True)
    assert done.returncode == 0 and "newest-is-3-days-old" in done.stdout
    assert not (tmp_path / "calls.log").exists() or "xcodebuild" not in (tmp_path / "calls.log").read_text()


def test_a_renewal_asks_apple_whether_the_newest_build_is_old_enough_and_a_release_does_not(tmp_path):
    """Bug guarded: renew mode dropping --renew-after would upload a new build every day."""
    (tmp_path / "release").mkdir()
    (tmp_path / "renew").mkdir()
    _, release_calls = _run_script(tmp_path / "release", ["1.12"])
    _, renew_calls = _run_script(tmp_path / "renew", ["1.12", "renew"])

    def plan_line(calls):
        return next(c for c in calls.splitlines() if "testflight.py plan" in c)

    assert "--renew-after" not in plan_line(release_calls)
    assert plan_line(renew_calls).endswith("--renew-after")


def test_a_build_that_takes_longer_than_a_token_lives_is_still_added_with_a_fresh_token():
    """Bug guarded: finish signed one 10-minute token and polled Apple for up to 30 minutes, ending in a 401."""
    now = [0.0]
    minted = []

    def make():
        minted.append(now[0])
        return f"JWT{len(minted)}"

    class Slow(Apple):
        def __call__(self, request, timeout):
            self.polls = getattr(self, "polls", 0) + 1
            self.state = "PROCESSING" if self.polls < 6 else "VALID"
            return super().__call__(request, timeout)

    apple = Slow()

    def sleep(_):
        now[0] += 400

    client = tf.Client(make, apple, clock=lambda: now[0])
    tf.finish(client, "1.12", "1.12", wait=3600, sleep=sleep)
    assert len(minted) >= 2 and minted == sorted(minted) and minted[-1] - minted[0] >= 480
    assert [c for c in apple.calls if c[0] == "POST"]


def test_every_app_and_extension_bundle_takes_the_version_the_release_passes():
    """Intent source: «the iPhone shows the same version as the Mac». Bug guarded: XcodeGen writes the literals 1.0 and
    1 into a generated Info.plist unless the target names the build settings, so every upload would be 1.0 build 1."""
    targets = yaml.safe_load((ROOT / "ios" / "project.yml").read_text(encoding="utf-8"))["targets"]
    shipped = {n: t for n, t in targets.items() if t["type"] in ("application", "app-extension")}
    assert sorted(shipped) == ["Hunter", "HunterShare", "HunterWidget", "NotificationService"]
    for name, target in shipped.items():
        props = target["info"]["properties"]
        assert props["CFBundleShortVersionString"] == "$(MARKETING_VERSION)", name
        assert props["CFBundleVersion"] == "$(CURRENT_PROJECT_VERSION)", name


def test_the_helper_that_sits_beside_the_key_imports_only_the_standard_library():
    """Intent source: the workflows run it as python3 -E -S beside the App Store Connect key, with no package installed."""
    import ast
    tree = ast.parse((ROOT / "tooling" / "testflight.py").read_text(encoding="utf-8"))
    names = {a.name.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    names |= {n.module.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module}
    assert names and names <= set(sys.stdlib_module_names), names
