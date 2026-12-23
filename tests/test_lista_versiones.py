"""The signed list of versions and the updater's settings in the downloadable app.

Intent source: the approved plan for one-click updates: a list per chip signed with Hunter's own update key, an app that
never checks, reports or installs on its own (`avisos` = `al-presionar`), Sparkle pinned by version and hash, and a button
that stays what it was in a project install. The signing itself is Sparkle's `sign_update`, exercised for real in the
live proof; here a stand-in prints its documented line and records what it was asked to sign.
"""
import base64
import plistlib
import re
import stat
import sys
from pathlib import Path

import pytest

from tooling import actualizaciones, info_plist, lista_versiones, sparkle_textos

ROOT = Path(__file__).resolve().parent.parent
SIGNATURE = base64.b64encode(bytes(range(64))).decode()


def _sign_update(tmp_path):
    """Prints Sparkle's line for a file and records which files it was asked about, in order."""
    script = tmp_path / "sign_update"
    script.write_text(f"#!{sys.executable}\nimport sys\n"
                      f"open({str(tmp_path / 'firmados')!r}, 'a').write(sys.argv[-1] + '\\n')\n"
                      f"print('sparkle:edSignature=\"{SIGNATURE}\" length=\"1234\"')\n")
    script.chmod(script.stat().st_mode | stat.S_IEXEC)
    return script


def _notes(tmp_path, version="1.1", body="- Algo <b>nuevo</b> & más: **claro** con `código`, para una persona.\n"):
    folder = tmp_path / "novedades"
    folder.mkdir(exist_ok=True)
    (folder / f"{version}.md").write_text(f"## Qué hay de nuevo\n\n{body}", encoding="utf-8")
    return folder / f"{version}.md"


def _run(tmp_path, version="1.1", notes=None, previa=None, name="lista.xml"):
    dmg = tmp_path / "Hunter-apple-silicon.dmg"
    dmg.write_bytes(b"imagen")
    out = tmp_path / name
    code = lista_versiones.main(["--sign-update", str(_sign_update(tmp_path)), "--key-file", str(tmp_path / "llave"),
                                 "--version", version, "--dmg", str(dmg), "--notas", str(notes or _notes(tmp_path, version)),
                                 "--url", f"https://github.com/DeepFlowCoder/hunter/releases/download/v{version}/Hunter-apple-silicon.dmg",
                                 "--salida", str(out)] + (["--previa", str(previa)] if previa else []))
    return code, out


def _offered(xml):
    """(version, channel) of each item, in the list's order."""
    return [(m.group(1), m.group(2) or None) for m in re.finditer(
        r"<sparkle:shortVersionString>([^<]+)</sparkle:shortVersionString>(?:\s*<sparkle:channel>([^<]+)</sparkle:channel>)?", xml)]


def test_the_list_names_the_version_its_download_and_signature_and_shows_the_notes_escaped(tmp_path):
    code, out = _run(tmp_path)
    assert code == 0
    xml = out.read_text(encoding="utf-8")
    assert "<sparkle:version>1.1</sparkle:version>" in xml
    assert f'sparkle:edSignature="{SIGNATURE}"' in xml and 'length="1234"' in xml
    assert 'url="https://github.com/DeepFlowCoder/hunter/releases/download/v1.1/Hunter-apple-silicon.dmg"' in xml
    assert _offered(xml) == [("1.1", None)] and "sparkle:channel" not in xml
    assert "<h2>Qué hay de nuevo</h2>" in xml
    # the notes are data: markup in them is escaped, only Hunter's own bold and code marks become tags
    assert "Algo &lt;b&gt;nuevo&lt;/b&gt; &amp; más: <b>claro</b> con <code>código</code>" in xml


def test_the_image_is_signed_first_and_then_the_whole_list(tmp_path):
    code, out = _run(tmp_path)
    assert code == 0
    firmados = (tmp_path / "firmados").read_text().splitlines()
    assert firmados == [str(tmp_path / "Hunter-apple-silicon.dmg"), str(out)]


def test_a_version_without_its_notes_publishes_no_list(tmp_path):
    notes = tmp_path / "novedades" / "1.1.md"
    notes.parent.mkdir()
    code, out = _run(tmp_path, notes=notes)
    assert code == 1 and not out.exists()
    assert not (tmp_path / "firmados").exists()


def test_notes_of_another_version_are_refused(tmp_path):
    code, out = _run(tmp_path, version="1.2", notes=_notes(tmp_path, "1.1"))
    assert code == 1 and not out.exists()


def test_a_signer_that_fails_stops_the_list(tmp_path):
    bad = tmp_path / "malo"
    bad.write_text(f"#!{sys.executable}\nimport sys\nsys.exit(3)\n")
    bad.chmod(0o755)
    with pytest.raises(SystemExit):
        lista_versiones.sign_file(str(bad), tmp_path / "llave", tmp_path / "x")


def test_the_app_never_checks_reports_or_installs_on_its_own_and_trusts_only_the_update_key():
    keys = info_plist.info("Hunter", "x.y", "busqueda", sparkle=True)
    assert keys["SUPublicEDKey"] == actualizaciones.CLAVE_PUBLICA
    assert len(base64.b64decode(actualizaciones.CLAVE_PUBLICA)) == 32
    assert keys["SURequireSignedFeed"] is True and keys["SUVerifyUpdateBeforeExtraction"] is True
    for off in ("SUEnableAutomaticChecks", "SUAllowsAutomaticUpdates", "SUAutomaticallyUpdate", "SUSendProfileInfo"):
        assert keys[off] is False, off
    assert "SUFeedURL" not in keys  # the list's address is the window's, per chip
    assert not any(k.startswith("SU") for k in info_plist.info("Hunter", "x.y", "busqueda"))  # project install: nothing


def test_sparkle_is_pinned_by_version_and_hash():
    lines = (ROOT / "tooling" / "sparkle" / "SHA256SUMS").read_text().strip().splitlines()
    assert len(lines) == 1
    sha, name = lines[0].split()
    assert re.fullmatch(r"[0-9a-f]{64}", sha) and re.fullmatch(r"Sparkle-2\.\d+\.\d+\.tar\.xz", name)  # a final 2.x, no beta


def test_the_last_click_says_instalar_y_reiniciar_and_the_first_stays_sparkles_own(tmp_path):
    framework = tmp_path / "Sparkle.framework"
    strings = framework / "Versions" / "B" / "Resources" / "es.lproj" / "Sparkle.strings"
    strings.parent.mkdir(parents=True)
    strings.write_bytes(plistlib.dumps({"Install Update": "Instalar actualización",
                                        "Install and Relaunch": "Instalar y volver a abrir", "Skip This Version": "No instalar"},
                                       fmt=plistlib.FMT_BINARY))
    sparkle_textos.aplicar(framework)
    got = plistlib.loads(strings.read_bytes())
    assert got["Install Update"] == "Instalar actualización"
    assert got["Install and Relaunch"] == "Instalar y reiniciar"
    assert got["Skip This Version"] == "No instalar"


def test_a_sparkle_that_renamed_its_strings_fails_the_build(tmp_path):
    framework = tmp_path / "Sparkle.framework"
    strings = framework / "Versions" / "B" / "Resources" / "es.lproj" / "Sparkle.strings"
    strings.parent.mkdir(parents=True)
    strings.write_bytes(plistlib.dumps({"Install": "x"}, fmt=plistlib.FMT_BINARY))
    with pytest.raises(SystemExit):
        sparkle_textos.aplicar(framework)


def test_a_test_version_is_listed_in_its_channel_beside_the_newest_stable_one(tmp_path):
    _, stable = _run(tmp_path, "1.2", name="estable.xml")
    code, out = _run(tmp_path, "1.3-prueba.1", previa=stable)
    xml = out.read_text(encoding="utf-8")
    assert code == 0 and _offered(xml) == [("1.2", None), ("1.3-prueba.1", "prueba")]
    # Sparkle compares the version with dots: its comparator would read 1.3-prueba.1 as 1.3
    assert "<sparkle:version>1.3.prueba.1</sparkle:version>" in xml and "<sparkle:version>1.2</sparkle:version>" in xml
    assert "download/v1.2/Hunter-apple-silicon.dmg" in xml  # Estable's item keeps its own download, not the test one's


def test_a_newer_test_version_replaces_the_older_one_and_the_stable_item_stays(tmp_path):
    _, stable = _run(tmp_path, "1.2", name="estable.xml")
    _, first = _run(tmp_path, "1.3-prueba.1", previa=stable, name="uno.xml")
    code, out = _run(tmp_path, "1.3-prueba.2", previa=first)
    assert code == 0 and _offered(out.read_text(encoding="utf-8")) == [("1.2", None), ("1.3-prueba.2", "prueba")]


def test_the_stable_version_that_follows_drops_the_test_one_it_replaces(tmp_path):
    _, stable = _run(tmp_path, "1.2", name="estable.xml")
    _, testing = _run(tmp_path, "1.3-prueba.2", previa=stable, name="prueba.xml")
    code, out = _run(tmp_path, "1.3", previa=testing)
    assert code == 0 and _offered(out.read_text(encoding="utf-8")) == [("1.3", None)]


def test_a_stable_patch_keeps_a_newer_test_version_in_the_list(tmp_path):
    _, stable = _run(tmp_path, "1.2", name="estable.xml")
    _, testing = _run(tmp_path, "1.3-prueba.1", previa=stable, name="prueba.xml")
    code, out = _run(tmp_path, "1.2.1", previa=testing)
    assert code == 0 and _offered(out.read_text(encoding="utf-8")) == [("1.2.1", None), ("1.3-prueba.1", "prueba")]


def test_a_test_version_with_no_stable_one_before_it_publishes_no_list(tmp_path):
    with pytest.raises(SystemExit, match="estable"):
        _run(tmp_path, "1.3-prueba.1")
    assert not (tmp_path / "lista.xml").exists()


def test_the_notes_of_a_test_version_are_in_its_own_file_and_each_item_keeps_its_own(tmp_path):
    _, stable = _run(tmp_path, "1.2", name="estable.xml")
    notes = _notes(tmp_path, "1.3-prueba.1", body="- Algo anticipado para quien prueba.\n")
    code, out = _run(tmp_path, "1.3-prueba.1", previa=stable, notes=notes)
    xml = out.read_text(encoding="utf-8")
    assert code == 0 and "Algo anticipado para quien prueba." in xml and "Algo &lt;b&gt;nuevo" in xml


def test_a_malformed_previous_list_stops_the_release(tmp_path):
    bad = tmp_path / "mala.xml"
    bad.write_text('<rss xmlns:sparkle="http://www.andymatuschak.org/xml-namespaces/sparkle"><channel><item>'
                   "<title>x</title></item></channel></rss>")
    with pytest.raises(SystemExit):
        _run(tmp_path, "1.3", previa=bad)


def test_the_bundle_version_is_the_one_sparkle_orders_and_the_short_one_is_the_tag():
    keys = info_plist.info("Hunter", "x.y", "busqueda", version="1.3-prueba.1", sparkle=True)
    assert keys["CFBundleVersion"] == "1.3.prueba.1" and keys["CFBundleShortVersionString"] == "1.3-prueba.1"


def test_the_bundle_declares_why_it_listens_so_macos_can_ask_for_the_microphone():
    """Spoken practice: without this key macOS refuses the microphone outright."""
    reason = info_plist.info("Hunter", "x.y", "busqueda")["NSMicrophoneUsageDescription"]
    assert "ensayas en voz alta" in reason and "se queda en este Mac" in reason
