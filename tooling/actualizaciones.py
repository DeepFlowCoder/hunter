"""«Buscar versión nueva» (Ajustes): one GET to GitHub's latest-release endpoint, only when the person presses it.

Nothing here runs on its own and nothing is downloaded or installed: the answer names the new version and links
to its release page, where the zip for each Mac and its SHA256 are. The request is anonymous and sends nothing
about the person.
"""
import json
import re
import urllib.error
import urllib.request

try:
    from version import REPO, VERSION
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling.version import REPO, VERSION

MAX_BYTES = 256_000
TAG = re.compile(r"^v?(\d+(?:\.\d+)*)$")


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


def _parts(version):
    m = TAG.match(version or "")
    return tuple(int(p) for p in m.group(1).split(".")) if m else None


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
        latest = _parts(data["tag_name"])
        url = data.get("html_url", "")
    except (ValueError, KeyError, TypeError):
        latest, url = None, ""
    if latest is None:
        return {"estado": "error", "texto": "La respuesta de GitHub no trae una versión que entienda."}
    # A link only if it is this repository's own release page: never an address the response chose.
    if not url.startswith(f"https://github.com/{repo}/releases/"):
        url = f"https://github.com/{repo}/releases"
    name = ".".join(map(str, latest))
    if latest > _parts(current):
        return {"estado": "nueva", "texto": f"Hay una versión nueva: Hunter {name}. Tienes la {current}.", "url": url}
    return {"estado": "al-dia", "texto": f"Ya tienes la versión más reciente (Hunter {current}).", "url": url}
