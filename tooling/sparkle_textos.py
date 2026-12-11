"""Hunter's Spanish for the update dialog: overrides a few strings of the Sparkle framework copied into the bundle.

    python3 tooling/sparkle_textos.py <Sparkle.framework>

Sparkle ships its own Spanish ("Instalar actualización" for the first click, "Instalar y volver a abrir" for the
last); Hunter's last click says «Instalar y reiniciar». Only the keys named here change, and they must exist: a Sparkle whose strings
were renamed fails the build instead of silently showing English or the old text. Runs before the bundle is signed.
"""
import plistlib
import sys
from pathlib import Path

TEXTOS = {
    "Install and Relaunch": "Instalar y reiniciar",
}


def aplicar(framework):
    archivo = Path(framework) / "Versions" / "B" / "Resources" / "es.lproj" / "Sparkle.strings"
    datos = plistlib.loads(archivo.read_bytes())
    faltan = [k for k in TEXTOS if k not in datos]
    if faltan:
        raise SystemExit(f"Sparkle ya no trae los textos {faltan}: revisa tooling/sparkle_textos.py")
    datos.update(TEXTOS)
    archivo.write_bytes(plistlib.dumps(datos, fmt=plistlib.FMT_BINARY))


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("uso: sparkle_textos.py <Sparkle.framework>")
    aplicar(sys.argv[1])
