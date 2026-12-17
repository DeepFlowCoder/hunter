#!/usr/bin/env python3
"""Runs the real Sparkle, through Hunter's own updater, as an installed Hunter of a given version and channel.

    python3 tooling/sonda_publicacion.py --sparkle-dir DIR --running 1.6 --canal estable --expect 1.7 --url URL

The release workflow's last job uses it to prove a version is published: a copy acting as the previous release reads
the live list of each chip, with a cache-busting query, and the run fails unless that list offers the new version.
`tests/canal_sonda/main.swift` is the probe (it answers the update dialog by itself) and `tests/test_canal_sparkle.py`
drives the same functions against lists it signs with a throwaway key. Needs macOS, swiftc and the pinned Sparkle
unpacked in DIR (`tooling/sparkle/descargar.sh`). The key defaults to the one built into every Hunter, so a list
signed with another one is refused here as it would be on a person's Mac. Nothing reads the Keychain.
"""
import argparse
import os
import plistlib
import pwd
import re
import shutil
import subprocess
import sys
import time
import uuid
from pathlib import Path

try:
    from actualizaciones import CLAVE_PUBLICA
    from version import sparkle_version
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling.actualizaciones import CLAVE_PUBLICA
    from tooling.version import sparkle_version

ROOT = Path(__file__).resolve().parent.parent
# The probe runs under a scratch HOME, yet macOS keeps its defaults, URL cache and HTTP storage in the account's own
# Library, named by bundle id; each run's bundle id is removed from there after it.
LIBRARY = Path(pwd.getpwuid(os.getuid()).pw_dir) / "Library"
USED = []


def list_urls():
    """Where each chip's installed Hunter reads its list: the page Actualizador.swift names plus lista-<chip>.xml."""
    page = re.search(r'paginaDeListas = "([^"]+)"', (ROOT / "tooling" / "ventana" / "Actualizador.swift").read_text(encoding="utf-8"))
    if page is None:
        raise RuntimeError("Actualizador.swift no longer names paginaDeListas")
    return [f"{page.group(1)}lista-{chip}.xml" for chip in ("apple-silicon", "intel")]


def compile_sonda(sparkle_dir, work):
    """Compiles the probe with Hunter's updater into `work`/Sonda.app and returns that bundle."""
    contents = Path(work) / "Sonda.app" / "Contents"
    (contents / "MacOS").mkdir(parents=True, exist_ok=True)
    (contents / "Frameworks").mkdir(exist_ok=True)
    if not (contents / "Frameworks" / "Sparkle.framework").exists():
        shutil.copytree(Path(sparkle_dir) / "Sparkle.framework", contents / "Frameworks" / "Sparkle.framework", symlinks=True)
    built = subprocess.run(["swiftc", "-O", "-swift-version", "5", "-F", str(sparkle_dir), "-framework", "Sparkle",
                            "-Xlinker", "-rpath", "-Xlinker", "@executable_path/../Frameworks",
                            str(ROOT / "tooling" / "ventana" / "Actualizador.swift"),
                            str(ROOT / "tooling" / "ventana" / "AvisoDeVersion.swift"),
                            str(ROOT / "tests" / "canal_sonda" / "main.swift"), "-o", str(contents / "MacOS" / "sonda")],
                           capture_output=True, text=True)
    if built.returncode != 0:
        raise RuntimeError(built.stderr)
    return Path(work) / "Sonda.app"


def traces(bundle_id):
    return [LIBRARY / "Preferences" / f"{bundle_id}.plist", LIBRARY / "Caches" / bundle_id, LIBRARY / "HTTPStorages" / bundle_id]


def _forget(bundle_id):
    subprocess.run(["defaults", "delete", bundle_id], capture_output=True)  # empties cfprefsd's copy but writes an empty plist
    preferences, *folders = traces(bundle_id)
    preferences.unlink(missing_ok=True)
    for folder in folders:
        if folder.exists():
            shutil.rmtree(folder)


def offered(app, scratch, *, running, canal, url, public_key=CLAVE_PUBLICA, answer="dismiss", loopback=False):
    """(version offered or "nada", what the window's control settles on) to Hunter `running` (e.g. 1.3-prueba.1) with
    the channel `canal` (estable, prueba or None for none chosen) reading the list at `url`."""
    scratch = Path(scratch)
    datos = scratch / "datos"
    datos.mkdir(parents=True, exist_ok=True)
    (datos / "canal-versiones").unlink(missing_ok=True)
    if canal:
        (datos / "canal-versiones").write_text(canal + "\n")
    servidor = scratch / "servidor"
    servidor.write_text(f'#!/bin/sh\nexec sh "{ROOT}/tooling/ventana/servidor.sh" "$@"\n')
    servidor.chmod(0o755)
    bundle_id = f"mx.hunter.sonda.{uuid.uuid4().hex}"  # new each run, so no run starts from another's Sparkle state
    USED.append(bundle_id)
    plist = {"CFBundleIdentifier": bundle_id, "CFBundleExecutable": "sonda", "CFBundlePackageType": "APPL",
             "CFBundleName": "Sonda", "CFBundleShortVersionString": running, "CFBundleVersion": sparkle_version(running),
             "SUPublicEDKey": public_key, "SURequireSignedFeed": True, "SUEnableAutomaticChecks": False,
             "SUVerifyUpdateBeforeExtraction": True, "SUSendProfileInfo": False}
    if loopback:
        plist["NSAppTransportSecurity"] = {"NSAllowsLocalNetworking": True}
    (Path(app) / "Contents" / "Info.plist").write_bytes(plistlib.dumps(plist))
    env = {"PATH": "/usr/bin:/bin", "HOME": str(scratch), "DATOS": str(datos), "SONDA_SERVIDOR": str(servidor),
           "SONDA_ELECCION": answer, "HUNTER_LISTA_URL": url}
    try:
        out = subprocess.run([str(Path(app) / "Contents" / "MacOS" / "sonda")], env=env, capture_output=True, text=True, timeout=60)
    finally:
        _forget(bundle_id)
    lines = out.stdout.splitlines()
    ofrece = [l for l in lines if l.startswith(("OFRECE:", "SIN RESPUESTA"))]
    if not ofrece:
        raise RuntimeError(out.stdout + out.stderr)
    aviso = [l for l in lines if l.startswith("AVISO:")]
    return ofrece[0].removeprefix("OFRECE:"), (aviso[0].removeprefix("AVISO:") if aviso else None)


def main(argv=None):
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("--sparkle-dir", required=True)
    ap.add_argument("--running", required=True, help="the previous published version, e.g. 1.6")
    ap.add_argument("--canal", required=True, choices=["estable", "prueba"])
    ap.add_argument("--expect", required=True, help="the version that must be offered, e.g. 1.7")
    ap.add_argument("--url", action="append", help="a chip's list URL, repeated for each; default: the ones the app reads")
    ap.add_argument("--public-key", default=CLAVE_PUBLICA)
    ap.add_argument("--attempts", type=int, default=1, help="reads per URL before it counts as not offering the version")
    ap.add_argument("--pause", type=float, default=0, help="seconds between attempts")
    ap.add_argument("--loopback", action="store_true", help="allow http://127.0.0.1 lists (tests only)")
    args = ap.parse_args(argv)
    want = sparkle_version(args.expect)
    import tempfile
    with tempfile.TemporaryDirectory() as work:
        app = compile_sonda(args.sparkle_dir, work)
        failed = 0
        for url in args.url or list_urls():
            for attempt in range(1, args.attempts + 1):
                busted = f"{url}{'&' if '?' in url else '?'}comprobar={uuid.uuid4().hex}"
                got, _ = offered(app, Path(work) / "escena", running=args.running, canal=args.canal, url=busted,
                                 public_key=args.public_key, loopback=args.loopback)
                if got == want:
                    print(f"OK {url}: Hunter {args.running} ({args.canal}) is offered {got}")
                    break
                print(f"{url}: attempt {attempt}/{args.attempts}: Hunter {args.running} ({args.canal}) is offered {got}, not {want}", file=sys.stderr)
                if attempt < args.attempts:
                    time.sleep(args.pause)
            else:
                failed += 1
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
