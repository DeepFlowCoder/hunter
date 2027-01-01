"""Mis portales: which company sign-in pages Hunter's Mac window may type a saved password into.

What lives here is only what Python may know: the exact host (a company's own Workday, Eightfold, Teamtailor or BambooHR
address; a host several companies share is never offered), the email it belongs to (its password is one Keychain item made
and read by the window's native code), the date, whether the host is paused, and one line per use (host, date, outcome). The password itself never
enters this module, a receipt, `failures`, `search_log`, Tus datos or a model send: the page's form hands it to the
window's own message handler, and the window writes it to the Keychain on `security`'s standard input. The files sit
beside the form window's other per-Mac state and are never exported (`datos_zip.MACHINE_FILES`).
"""
import datetime
import ipaddress
import json
import re
import secrets
import urllib.parse
from pathlib import Path

from tooling import career_sites, prefill, state_file

FILE = "portales.json"
USES = "portales_uso.jsonl"
HOST_RX = re.compile(r"(?=.{4,253}\Z)[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)+")
ACCOUNT_RX = re.compile(r"[A-Za-z0-9._%+-]{1,100}@[A-Za-z0-9.-]{1,100}")
MAX_USES = 500
# What each ending of a use says, in the one line the person sees; the outcome words are the only thing that leaves the window.
OUTCOMES = {
    "entro": "Hunter escribió tu contraseña y pulsó Sign In. Sigue tú; Hunter no lo repite hasta que pulses Reanudar.",
    "siguio": "Hunter pulsó Sign In y la página siguió sola. Revisa que hayas entrado; Hunter no lo repite hasta que pulses Reanudar.",
    "error": "El portal no aceptó la contraseña. Hunter no lo intenta de nuevo: revísala en Mis portales y entra tú.",
    "otra_cuenta": "La página ya muestra otro correo que el de tu portal guardado. Hunter no escribió nada: entra tú.",
    "codigo": "El portal pide un código. Hunter no escribe nada aquí: entra tú.",
    "dos_pasos": "El portal entra en dos pasos. Hunter no escribe nada aquí: entra tú.",
    "cuenta_incierta": "No pude identificar con certeza el campo del correo de esta página. Hunter no escribió nada: entra tú.",
    "captcha": "Hay un captcha. Hunter no escribe nada aquí: entra tú.",
    "sin_respuesta": "El portal no respondió al Sign In. Hunter no lo intenta de nuevo: mira la página y entra tú.",
    "sin_boton": "No encontré un único botón de Sign In. Hunter no escribió nada: entra tú.",
    "sin_pulsar": "Hunter escribió tu contraseña, pero la página cambió antes del clic y no pulsé Sign In. Revisa la página y entra tú; Hunter no lo repite hasta que pulses Reanudar.",
    "tras_correo": "La página cambió al escribir tu correo: Hunter no escribió la contraseña ni pulsó Sign In. Entra tú.",
    "sin_campo": "No encontré el campo de contraseña. Hunter no escribió nada: entra tú.",
    "cancelado": "Cancelaste el permiso de tu Mac. Hunter no escribió nada: entra tú.",
    "llavero": "No pude leer la contraseña del Llavero (¿está bloqueado?). Hunter no escribió nada: entra tú.",
    "creada": "Hunter guardó una contraseña nueva en tu Llavero y la escribió en los dos campos. Crear la cuenta, los términos y el correo de verificación son tuyos.",
    "no_deshecha": "No pude confirmar cómo quedó tu Llavero: escribe ese portal en Mis portales y pulsa «Olvidar este portal»; después guárdalo de nuevo si quieres.",
    "alta_incierta": "No supe si Hunter terminó de escribir la contraseña nueva; quedó guardada en tu Llavero (Mis portales). No creé la cuenta: revisa la página y termina tú.",
    "retirada": "Mientras esperaba, la autorización de Hunter para ese portal dejó de estar vigente (cambió o se pausó): no escribió nada ni pulsó Sign In. Entra tú.",
    "sin_permiso": "No pude confirmar con Hunter que esa contraseña siguiera vigente: no escribí nada ni pulsé Sign In. Entra tú.",
    "alta_parcial": "Escribí la contraseña nueva en un campo pero no en el otro; quedó guardada en tu Llavero (Mis portales). No creé la cuenta: termina tú.",
    "no_guardada": "No pude guardar la contraseña nueva en tu Llavero, así que no escribí nada. Créala tú.",
    "no_creada": "No creé la contraseña: no escribí nada. Créala tú.",
}
# Endings that also pause the host (every press has already paused it before the click, see portales_ui.Views.reserve): Hunter
# never types again on that host until the person replaces the password or presses Reanudar, because a second try after a
# wrong password can lock an account out and a page that moved on cannot say whether it took the first.
PAUSING = {"error", "sin_respuesta", "dos_pasos"}  # a sign-in by steps stays the person's, whatever page of it comes next


def _path(name):
    return Path(prefill.STATE_DIR) / name


def _is_ip(host):
    try:
        ipaddress.ip_address(host)
        return True
    except ValueError:
        return False


def host_of(text):
    """The exact host of an https page address or of a bare host; ValueError says why a host is not accepted."""
    raw = str(text or "").strip().lower()
    if not raw:
        raise ValueError("Escribe la dirección del portal.")
    parts = urllib.parse.urlsplit(raw if "://" in raw else "https://" + raw)
    if parts.scheme != "https" or parts.username or parts.password:
        raise ValueError("Hunter solo usa portales https.")
    try:
        host = parts.hostname or ""
        port = parts.port
    except ValueError:
        raise ValueError("La dirección del portal no es válida.") from None
    if port not in (None, 443):
        raise ValueError("Hunter solo usa portales en el puerto normal de https.")
    host = host.rstrip(".")
    if _is_ip(host):
        raise ValueError("Escribe el nombre del portal, no una dirección numérica.")
    if not HOST_RX.fullmatch(host) or host == "linkedin.com" or host.endswith(".linkedin.com"):
        raise ValueError("Ese portal no es válido para Hunter.")
    return host


def account_of(text):
    value = str(text or "").strip()
    if not ACCOUNT_RX.fullmatch(value):
        raise ValueError("Escribe el correo con el que entras a ese portal.")
    return value


def load():
    """{host: entry}; an existing file that cannot be read raises state_file.Unreadable, it is never replaced."""
    hosts = state_file.read(_path(FILE), {}).get("hosts", {})
    return hosts if isinstance(hosts, dict) else {}


def _save(hosts):
    state_file.write(_path(FILE), json.dumps({"hosts": hosts}, ensure_ascii=False, indent=2))


def saved(host):
    return load().get(host)


def today():
    return datetime.date.today().isoformat()


def remember(host, account):
    """A password was saved or replaced for `host`: one entry, never paused again by an older failure."""
    hosts = state_file.read_for_write(_path(FILE), {}).get("hosts", {})
    hosts[company_host(host)] = {"cuenta": account_of(account), "guardado": today(), "v": secrets.token_hex(8)}
    _save(hosts)


def company_host(text):
    """`host_of`, and only for a host that names one company (its own subdomain at Workday, Eightfold, Teamtailor or
    BambooHR): a host many companies share cannot tell whose account a password is, so Hunter leaves it to the person."""
    host = host_of(text)
    if not any(rx.fullmatch(host) for rx in career_sites.VENDOR_HOSTS.values()):
        raise ValueError("Ese portal lo comparten varias empresas: Hunter no puede saber de cuál es la cuenta. Entra tú.")
    return host


def version_of(entry):
    """What a look at a portal saw: changes whenever the entry is saved, replaced, paused, resumed or forgotten."""
    return (entry or {}).get("v") or None


def state_of(entry):
    """«ausente» (nothing saved: a create-account page may get a new password), «disponible» or «pausada» (never typed or
    replaced by Hunter until the person replaces the password or presses Reanudar)."""
    return "ausente" if not entry else "pausada" if entry.get("pausado") else "disponible"


def forget(host):
    hosts = state_file.read_for_write(_path(FILE), {}).get("hosts", {})
    hosts.pop(host, None)
    _save(hosts)


def pause(host, paused=True):
    hosts = state_file.read_for_write(_path(FILE), {}).get("hosts", {})
    if host in hosts:
        hosts[host] = {**{k: v for k, v in hosts[host].items() if k not in ("pausado", "v")}, **({"pausado": True} if paused else {}),
                       "v": secrets.token_hex(8)}
        _save(hosts)


def log_use(host, outcome, today_=None):
    """One line of use: host, date, outcome word. The newest MAX_USES stay."""
    if outcome not in OUTCOMES:
        raise ValueError("Resultado desconocido.")
    path = _path(USES)
    lines = []
    try:
        lines = [x for x in path.read_text(encoding="utf-8").splitlines() if x][-(MAX_USES - 1):]
    except FileNotFoundError:
        pass
    lines.append(json.dumps({"host": host_of(host), "date": today_ or today(), "outcome": outcome}, ensure_ascii=False))
    state_file.write(path, "\n".join(lines) + "\n")


def uses(limit=20):
    try:
        lines = _path(USES).read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        return []
    out = []
    for line in lines[-limit:]:
        try:
            out.append(json.loads(line))
        except ValueError:
            continue
    return list(reversed(out))


def offered(rows):
    """The company-own hosts where a role in Preparando applies, Workday's first, each once."""
    hosts = []
    for row in rows:
        if row.get("status") not in prefill.PREPARING:
            continue
        url = prefill.apply_url(row)
        host = (urllib.parse.urlsplit(url).hostname or "").lower() if url else ""
        if host and host not in hosts and any(rx.fullmatch(host) for rx in career_sites.VENDOR_HOSTS.values()):
            hosts.append(host)
    workday = career_sites.VENDOR_HOSTS["workday"]
    return sorted(hosts, key=lambda x: (not workday.fullmatch(x), hosts.index(x)))


def entrance(url, rows):
    """(host, saved entry or None) for an https page address whose host is exactly the apply host of a role in `rows` in
    Preparando; None for any other page. The caller answers a None with nothing at all."""
    try:
        host = company_host(url)
    except ValueError:
        return None
    if urllib.parse.urlsplit(str(url)).scheme != "https" or host not in offered(rows):
        return None
    return host, load().get(host)
