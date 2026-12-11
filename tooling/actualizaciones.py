"""«Buscar versión nueva» (Ajustes).

In the downloadable app the window does it: Sparkle (tooling/ventana/Actualizador.swift) reads the signed list of
versions for this chip from the public page and, only after a click on «Instalar y reiniciar», replaces the app.
`CLAVE_PUBLICA` is the public half of the key that signs that list and every disk image (tooling/lista_versiones.py);
the private half is a secret of the public copy and never lives in the code. This module's route does nothing then.

From a project install (no Sparkle) the button is what it always was: one GET to GitHub's latest-release endpoint,
only when the person presses it. Nothing is downloaded or installed: the answer names the new version and links to
its release page, where the disk image for each Mac and its SHA256 are. The request is anonymous and sends nothing
about the person.
"""
import os
import json
import urllib.error
import urllib.request

try:
    from version import REPO, VERSION, order_key
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling.version import REPO, VERSION, order_key

# Sparkle's SUPublicEDKey: base64 of the Ed25519 public key.
CLAVE_PUBLICA = "NWuKkaSOcpDOePsKETnYzzPPCRxaZX0ScLPi05k01UE="
MAX_BYTES = 256_000



def integrado():
    """True inside the downloadable app, whose header (tooling/empaquetar.sh) says its window carries the updater."""
    return os.environ.get("HUNTER_ACTUALIZA") == "1"


def _open(url, timeout):
    """Anonymous GET, no redirects, bounded read. Returns (status, body)."""
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *args, **kwargs):
            return None
    req = urllib.request.Request(url, headers={"User-Agent": "Hunter-update-check",
                                               "Accept": "application/vnd.github+json"})
    try:
        with urllib.request.build_opener(NoRedirect).open(req, timeout=timeout) as r:
            return r.status, r.read(MAX_BYTES + 1)
    except urllib.error.HTTPError as e:
        with e:
            return e.code, b""


def check(opener=None, current=VERSION, repo=REPO):
    """Returns {"estado": "nueva"|"al-dia"|"sin-versiones"|"error", "texto": ..., "url": ...}."""
    opener = opener or _open
    try:
        status, body = opener(f"https://api.github.com/repos/{repo}/releases/latest", 10)
    except (urllib.error.URLError, OSError, ValueError):
        return {"estado": "error", "texto": "No pude conectar con GitHub. Revisa tu conexión e inténtalo de nuevo."}
    if status == 404:
        return {"estado": "sin-versiones", "texto": "Todavía no hay versiones publicadas."}
    if status != 200 or len(body) > MAX_BYTES:
        return {"estado": "error", "texto": f"GitHub no respondió como se esperaba (código {status})."}
    try:
        data = json.loads(body)
        tag = data["tag_name"].removeprefix("v")
        latest = order_key(tag)
        url = data.get("html_url", "")
    except (ValueError, KeyError, TypeError, AttributeError):
        tag, latest, url = "", None, ""
    if latest is None:
        return {"estado": "error", "texto": "La respuesta de GitHub no trae una versión que entienda."}
    # A link only if it is this repository's own release page: never an address the response chose.
    if not url.startswith(f"https://github.com/{repo}/releases/"):
        url = f"https://github.com/{repo}/releases"
    # GitHub's latest-release endpoint never returns a test version, so «nueva» here is always a stable one.
    if latest > (order_key(current) or ((0,), 1, 0)):
        return {"estado": "nueva", "texto": f"Hay una versión nueva: Hunter {tag}. Tienes la {current}.", "url": url}
    return {"estado": "al-dia", "texto": f"Ya tienes la versión más reciente (Hunter {current}).", "url": url}
