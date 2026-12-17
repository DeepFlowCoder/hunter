"""What each channel is offered by the real Sparkle, through Hunter's own Actualizador.

Intent source: the approved plan for the Estable/Prueba channels: Sparkle's order is
1.2 < 1.3-prueba.1 < 1.3-prueba.2 < 1.3; with a signed local list and a test user folder, Estable is not offered the
test version, Prueba is, and moving to Estable while on a test version offers nothing older.

Needs the pinned Sparkle (tooling/sparkle/SHA256SUMS) unpacked in a folder named by HUNTER_SPARKLE_DIR, which has
`Sparkle.framework` and `bin/sign_update`; the other tests never touch the network, so without it these skip.
The key is a throwaway one made here; nothing reads the Keychain.
"""
import http.server
import os
import plistlib
import pwd
import shutil
import subprocess
import sys
import threading
import uuid
from pathlib import Path

import pytest

from tooling import lista_versiones
from tooling.version import sparkle_version

ROOT = Path(__file__).resolve().parent.parent
SPARKLE = os.environ.get("HUNTER_SPARKLE_DIR")
pytestmark = pytest.mark.skipif(not (sys.platform == "darwin" and shutil.which("swiftc") and SPARKLE
                                     and (Path(SPARKLE) / "Sparkle.framework").is_dir()),
                                reason="needs macOS, swiftc and HUNTER_SPARKLE_DIR with the pinned Sparkle")
# The probe runs under a scratch HOME, yet macOS keeps its defaults, URL cache and HTTP storage in the account's own
# Library, named by bundle id; each probe's bundle id is removed from there after its run.
LIBRARY = Path(pwd.getpwuid(os.getuid()).pw_dir) / "Library"
PROBED = []

KEYGEN = """import CryptoKit
import Foundation
let k = Curve25519.Signing.PrivateKey()
print(k.rawRepresentation.base64EncodedString())
print(k.publicKey.rawRepresentation.base64EncodedString())
"""


@pytest.fixture(scope="module")
def bench(tmp_path_factory):
    work = tmp_path_factory.mktemp("canal")
    (work / "k.swift").write_text(KEYGEN)
    subprocess.run(["swiftc", str(work / "k.swift"), "-o", str(work / "k")], check=True, capture_output=True)
    seed, public = subprocess.run([str(work / "k")], capture_output=True, text=True, check=True).stdout.split()
    (work / "llave").write_text(seed)
    app = work / "Sonda.app" / "Contents"
    (app / "MacOS").mkdir(parents=True)
    (app / "Frameworks").mkdir()
    shutil.copytree(Path(SPARKLE) / "Sparkle.framework", app / "Frameworks" / "Sparkle.framework", symlinks=True)
    built = subprocess.run(["swiftc", "-O", "-swift-version", "5", "-F", str(Path(SPARKLE)), "-framework", "Sparkle",
                            "-Xlinker", "-rpath", "-Xlinker", "@executable_path/../Frameworks",
                            str(ROOT / "tooling" / "ventana" / "Actualizador.swift"),
                            str(ROOT / "tooling" / "ventana" / "AvisoDeVersion.swift"),
                            str(ROOT / "tests" / "canal_sonda" / "main.swift"), "-o", str(app / "MacOS" / "sonda")],
                           capture_output=True, text=True)
    assert built.returncode == 0, built.stderr
    handler = type("H", (http.server.SimpleHTTPRequestHandler,),
                   {"log_message": lambda *a: None, "__init__": lambda s, *a, **k: http.server.SimpleHTTPRequestHandler.__init__(s, *a, directory=str(work), **k)})
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()
    yield {"work": work, "public": public, "port": server.server_address[1], "app": work / "Sonda.app"}
    server.shutdown()


def _traces(bundle_id):
    return [LIBRARY / "Preferences" / f"{bundle_id}.plist", LIBRARY / "Caches" / bundle_id, LIBRARY / "HTTPStorages" / bundle_id]


def _forget(bundle_id):
    subprocess.run(["defaults", "delete", bundle_id], capture_output=True)  # empties cfprefsd's copy but writes an empty plist
    preferences, *folders = _traces(bundle_id)
    preferences.unlink(missing_ok=True)
    for folder in folders:
        if folder.exists():
            shutil.rmtree(folder)


@pytest.fixture(scope="module", autouse=True)
def _leaves_nothing_in_library():
    """Bug guarded: every probe run left an empty plist, a Caches folder and an HTTPStorages folder in the account's Library."""
    yield
    left = [path for bundle_id in PROBED for path in _traces(bundle_id) if path.exists()]
    assert not left, left


def _publish(bench, name, versions):
    """Writes a signed list that carries `versions` in order, each release building on the one before, like the workflow."""
    work = bench["work"]
    previa = None
    for n, version in enumerate(versions):
        dmg = work / f"Hunter-{version}.dmg"
        dmg.write_bytes(b"imagen " + version.encode())
        notes = work / "novedades" / f"{version}.md"
        notes.parent.mkdir(exist_ok=True)
        notes.write_text("## Qué hay de nuevo\n\n- Algo que una persona nota al usarlo.\n", encoding="utf-8")
        out = work / (name if n == len(versions) - 1 else f"{name}.{n}")
        assert lista_versiones.main(["--sign-update", str(Path(SPARKLE) / "bin" / "sign_update"), "--key-file", str(work / "llave"),
                                     "--version", version, "--dmg", str(dmg), "--notas", str(notes), "--salida", str(out),
                                     "--url", f"http://127.0.0.1:{bench['port']}/Hunter-{version}.dmg"]
                                    + (["--previa", str(previa)] if previa else [])) == 0
        previa = out


def _offered(bench, tmp_path, name, running, choice, answer="dismiss"):
    """What the list `name` offers to Hunter `running` (e.g. 1.3-prueba.1) when the person chose `choice` (or None)."""
    datos = tmp_path / "datos"
    datos.mkdir(exist_ok=True)
    (datos / "canal-versiones").unlink(missing_ok=True)
    if choice:
        (datos / "canal-versiones").write_text(choice + "\n")
    servidor = tmp_path / "servidor"
    servidor.write_text(f'#!/bin/sh\nexec sh "{ROOT}/tooling/ventana/servidor.sh" "$@"\n')
    servidor.chmod(0o755)
    bundle_id = f"mx.hunter.sonda.{uuid.uuid4().hex}"  # new each run, so no run starts from another's Sparkle state
    PROBED.append(bundle_id)
    plist = {"CFBundleIdentifier": bundle_id, "CFBundleExecutable": "sonda", "CFBundlePackageType": "APPL",
             "CFBundleName": "Sonda", "CFBundleShortVersionString": running, "CFBundleVersion": sparkle_version(running),
             "SUPublicEDKey": bench["public"], "SURequireSignedFeed": True, "SUEnableAutomaticChecks": False,
             "SUVerifyUpdateBeforeExtraction": True, "NSAppTransportSecurity": {"NSAllowsLocalNetworking": True}, "SUSendProfileInfo": False}
    (bench["app"] / "Contents" / "Info.plist").write_bytes(plistlib.dumps(plist))
    env = {"PATH": "/usr/bin:/bin", "HOME": str(tmp_path), "DATOS": str(datos), "SONDA_SERVIDOR": str(servidor), "SONDA_ELECCION": answer,
           "HUNTER_LISTA_URL": f"http://127.0.0.1:{bench['port']}/{name}"}
    try:
        out = subprocess.run([str(bench["app"] / "Contents" / "MacOS" / "sonda")], env=env, capture_output=True, text=True, timeout=60)
    finally:
        _forget(bundle_id)
    line = [l for l in out.stdout.splitlines() if l.startswith(("OFRECE:", "SIN RESPUESTA"))]
    assert line, out.stdout + out.stderr
    aviso = [l for l in out.stdout.splitlines() if l.startswith("AVISO:")]
    _offered.aviso = aviso[0].removeprefix("AVISO:") if aviso else None  # what the window's control settles on
    return line[0].removeprefix("OFRECE:")


def test_sparkle_orders_the_versions_hunter_publishes(bench):
    work = bench["work"]
    (work / "orden.swift").write_text(
        'import Foundation\nimport Sparkle\nlet c = SUStandardVersionComparator.default\n'
        'let v = ["1.2", "1.3.prueba.1", "1.3.prueba.2", "1.3.prueba.10", "1.3", "1.10.prueba.1", "1.10"]\n'
        'for i in 0..<v.count - 1 { print(v[i], v[i + 1], c.compareVersion(v[i], toVersion: v[i + 1]).rawValue) }\n'
        # the spelling with a hyphen is why Hunter's bundle and lists use dots: Sparkle ignores everything after the hyphen
        'print("hyphen", c.compareVersion("1.3-prueba.1", toVersion: "1.3-prueba.2").rawValue)\n')
    subprocess.run(["swiftc", "-F", SPARKLE, "-framework", "Sparkle", "-Xlinker", "-rpath", "-Xlinker", SPARKLE,
                    str(work / "orden.swift"), "-o", str(work / "orden")], check=True, capture_output=True)
    lines = subprocess.run([str(work / "orden")], capture_output=True, text=True, check=True).stdout.splitlines()
    assert [l.split()[-1] for l in lines[:-1]] == ["-1"] * 6  # each is older than the next
    assert lines[-1] == "hyphen 0"


def test_estable_is_not_offered_the_test_version_and_prueba_is(bench, tmp_path):
    _publish(bench, "uno.xml", ["1.2", "1.3-prueba.1"])
    assert _offered(bench, tmp_path, "uno.xml", "1.2", "estable") == "nada"
    assert _offered.aviso == "quieto"  # the window's control has nothing to offer
    assert _offered(bench, tmp_path, "uno.xml", "1.2", "prueba") == "1.3.prueba.1"
    assert _offered.aviso == "oferta:1.3-prueba.1|prueba"  # the item's own version and channel reach the control


def test_a_choice_never_made_starts_in_estable_and_a_test_version_starts_in_prueba(bench, tmp_path):
    _publish(bench, "dos.xml", ["1.2", "1.3-prueba.2"])
    assert _offered(bench, tmp_path, "dos.xml", "1.2", None) == "nada"
    assert _offered(bench, tmp_path, "dos.xml", "1.3-prueba.1", None) == "1.3.prueba.2"


def test_moving_to_estable_while_on_a_test_version_offers_nothing_older(bench, tmp_path):
    _publish(bench, "tres.xml", ["1.2", "1.3-prueba.1"])
    assert _offered(bench, tmp_path, "tres.xml", "1.3-prueba.1", "estable") == "nada"  # 1.2 is older: not offered
    assert _offered(bench, tmp_path, "tres.xml", "1.3-prueba.1", "prueba") == "nada"  # already the newest test one


def test_the_stable_version_that_follows_reaches_the_ones_on_a_test_version(bench, tmp_path):
    _publish(bench, "cuatro.xml", ["1.2", "1.3-prueba.2", "1.3"])
    assert _offered(bench, tmp_path, "cuatro.xml", "1.3-prueba.2", "estable") == "1.3"
    assert _offered.aviso == "oferta:1.3|"  # a stable item carries no channel: no tag
    assert _offered(bench, tmp_path, "cuatro.xml", "1.3-prueba.2", "prueba") == "1.3"


def test_the_control_follows_the_real_dialog_choices_an_extraction_and_a_failed_download(bench, tmp_path):
    _publish(bench, "cinco.xml", ["1.2", "1.3"])
    assert _offered(bench, tmp_path, "cinco.xml", "1.2", "estable", "skip") == "1.3" and _offered.aviso == "quieto"  # skipped: quiet again
    assert _offered(bench, tmp_path, "cinco.xml", "1.2", "estable", "dismiss") == "1.3" and _offered.aviso == "oferta:1.3|"
    # the bench's image is served and Sparkle reports it extracted: the control says it is ready to install
    assert _offered(bench, tmp_path, "cinco.xml", "1.2", "estable", "install") == "1.3" and _offered.aviso == "lista:1.3|"
    # the image is gone from the loopback server: the download fails, and the control says to look again, never «up to date»
    (bench["work"] / "Hunter-1.3.dmg").unlink()
    assert _offered(bench, tmp_path, "cinco.xml", "1.2", "estable", "install") == "1.3" and _offered.aviso == "fallo"


def test_pressing_search_while_the_dialog_is_open_keeps_what_it_found(bench, tmp_path):
    _publish(bench, "seis.xml", ["1.2", "1.3"])
    assert _offered(bench, tmp_path, "seis.xml", "1.2", "estable", "pausa") == "1.3" and _offered.aviso == "oferta:1.3|"
