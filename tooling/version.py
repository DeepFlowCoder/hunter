"""The version of Hunter, shown in Ajustes. Matches the app bundle's CFBundleShortVersionString
(tooling/empaquetar.sh reads it) and the release tag `v<VERSION>` (the release workflow checks it).
A test version is `<X.Y>-prueba.<N>` (1.3-prueba.1); a stable one is `<X.Y>` or `<X.Y.Z>` (1.2.1)."""
import re

VERSION = "1.4-prueba.1"
# Where releases are published; «Buscar versión nueva» asks only this repository.
REPO = "DeepFlowCoder/hunter"

SHAPE = re.compile(r"^(\d+(?:\.\d+)*)(?:-prueba\.(\d+))?$")


def es_prueba(version=VERSION):
    m = SHAPE.match(version)
    return bool(m and m.group(2))


def sparkle_version(version):
    """The version Sparkle compares (CFBundleVersion, `<sparkle:version>`): 1.3-prueba.1 becomes 1.3.prueba.1.
    Sparkle's default comparator drops everything from a hyphen on, so 1.3-prueba.1, 1.3-prueba.2 and 1.3 would
    all be the same version; with dots it orders 1.2 < 1.3.prueba.1 < 1.3.prueba.2 < 1.3."""
    return version.replace("-", ".")


def order_key(version):
    """Sorts versions like Sparkle does for what Hunter publishes, or None when `version` is not one of them:
    a test version comes before the stable one it leads up to."""
    m = SHAPE.match(version.removeprefix("v"))
    if not m:
        return None
    numbers = tuple(int(p) for p in m.group(1).split("."))
    return (numbers, 0, int(m.group(2))) if m.group(2) else (numbers, 1, 0)
