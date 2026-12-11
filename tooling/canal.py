"""The channel of versions the person receives in the downloadable app: «Estable» or «Prueba» (Ajustes).

The choice is one word in a file of the person's data folder (`HUNTER_DATOS`, set by the bundle's launcher), so it
survives every update. With no choice made it is Estable, except in a test version, which starts in Prueba. The
window reads the same file through `servidor --canal` (tooling/ventana/servidor.sh) and passes Sparkle the channels
it may offer. Changing channel never installs anything: Sparkle only offers versions newer than the one running.
"""
import os
from pathlib import Path

try:
    import bank
    from version import VERSION, es_prueba
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling import bank
    from tooling.version import VERSION, es_prueba

ESTABLE, PRUEBA = "estable", "prueba"
CANALES = (ESTABLE, PRUEBA)
NOMBRES = {ESTABLE: "Estable", PRUEBA: "Prueba"}
FRASE = ("Estable recibe las versiones publicadas. Prueba recibe también versiones anticipadas. "
         "Cambiar de canal nunca instala una versión anterior.")
ARCHIVO = "canal-versiones"


def _archivo():
    datos = os.environ.get("HUNTER_DATOS")
    return Path(datos) / ARCHIVO if datos else None


def inicial(version=None):
    version = VERSION if version is None else version
    return PRUEBA if es_prueba(version) else ESTABLE


def leer(version=None):
    archivo = _archivo()
    try:
        elegido = archivo.read_text(encoding="utf-8").strip() if archivo else ""
    except OSError:
        elegido = ""
    return elegido if elegido in CANALES else inicial(version)


def guardar(canal):
    archivo = _archivo()
    if canal not in CANALES:
        raise ValueError("Elige Estable o Prueba.")
    if archivo is None:
        raise OSError("No encuentro la carpeta de datos de Hunter.")
    bank.private_write(archivo, canal + "\n")
