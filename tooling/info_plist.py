"""Writes a Hunter bundle's Info.plist and its Spanish localization; both packagers call it.

    python3 tooling/info_plist.py <Contents> <nombre> <identificador> <ejecutable> [--sparkle]

The version comes from tooling/version.py, the one place it lives. The bundle declares Spanish as its
language and carries an `es.lproj`: that is what makes the Mac's own controls inside the window, such as
the file button of a form, speak Spanish for a person whose Mac is in Spanish.

`--sparkle` (the downloadable app, which embeds Sparkle) adds the updater's keys: it trusts only Hunter's own update
key, requires a signed list and a verified download before opening it, and never checks, reports the Mac or
installs on its own (the person's answer `al-presionar`: nothing leaves the Mac unless the button is pressed).
"""
import datetime
import plistlib
import sys
from pathlib import Path

try:
    from version import VERSION, sparkle_version
    from actualizaciones import CLAVE_PUBLICA
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling.version import VERSION, sparkle_version
    from tooling.actualizaciones import CLAVE_PUBLICA

MIN_MACOS = "12.0"
CATEGORY = "public.app-category.productivity"
COPYRIGHT = "Copyright © {year} Hunter. Licencia MIT."


def sparkle_keys():
    return {
        "SUPublicEDKey": CLAVE_PUBLICA,
        "SURequireSignedFeed": True,
        "SUVerifyUpdateBeforeExtraction": True,
        "SUEnableAutomaticChecks": False,
        "SUAllowsAutomaticUpdates": False,
        "SUAutomaticallyUpdate": False,
        "SUSendProfileInfo": False,
    }

MICROPHONE = "Hunter graba tus respuestas cuando ensayas en voz alta. El audio se queda en este Mac y se borra al pasarlo a texto."


def info(name, identifier, executable, version=VERSION, year=None, sparkle=False):
    data = {
        "CFBundleName": name,
        "CFBundleDisplayName": name,
        "CFBundleIdentifier": identifier,
        "CFBundleExecutable": executable,
        "CFBundleIconFile": "busqueda",
        "CFBundlePackageType": "APPL",
        "CFBundleInfoDictionaryVersion": "6.0",
        "CFBundleShortVersionString": version,
        "CFBundleVersion": sparkle_version(version),
        "CFBundleDevelopmentRegion": "es",
        "CFBundleDevelopmentLocalizations": ["es"],
        "CFBundleLocalizations": ["es"],
        "LSMinimumSystemVersion": MIN_MACOS,
        "LSApplicationCategoryType": CATEGORY,
        "NSHumanReadableCopyright": COPYRIGHT.format(year=year or datetime.date.today().year),
        "NSHighResolutionCapable": True,
        "NSMicrophoneUsageDescription": MICROPHONE,
    }
    if sparkle:
        data.update(sparkle_keys())
    return data


def write(contents, name, identifier, executable, sparkle=False):
    contents = Path(contents)
    data = info(name, identifier, executable, sparkle=sparkle)
    contents.joinpath("Info.plist").write_bytes(plistlib.dumps(data))
    lproj = contents / "Resources" / "es.lproj"
    lproj.mkdir(parents=True, exist_ok=True)
    (lproj / "InfoPlist.strings").write_text(
        f'"CFBundleName" = "{name}";\n"CFBundleDisplayName" = "{name}";\n'
        f'"NSHumanReadableCopyright" = "{data["NSHumanReadableCopyright"]}";\n', encoding="utf-8")


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if a != "--sparkle"]
    if len(args) != 4:
        sys.exit("uso: info_plist.py <Contents> <nombre> <identificador> <ejecutable> [--sparkle]")
    write(*args, sparkle="--sparkle" in sys.argv)
