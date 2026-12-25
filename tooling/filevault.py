"""Whether FileVault encrypts this Mac's disk. Hunter keeps the person's private data in plain files and adds no
encryption of its own, so this is the encryption the Vision promises: it reads, tells the person and blocks nothing."""
import subprocess
import sys
import threading
import time

MAC = sys.platform == "darwin"
PROGRAM = "/usr/bin/fdesetup"  # absolute: a PATH lookup could run any program of that name
TIMEOUT = 3  # seconds; `fdesetup status` answers at once and needs neither administrator nor password
TTL = 600
ON, OFF, UNKNOWN = "on", "off", "unknown"

_state = {"at": 0.0, "value": ""}
_probe = threading.Lock()  # one reading at a time, taken before the app lock like `claude_code.warm_status`


def _read() -> str:
    if not MAC:
        return UNKNOWN
    try:
        done = subprocess.run([PROGRAM, "status"], capture_output=True, text=True, timeout=TIMEOUT, check=False)
    except (OSError, subprocess.SubprocessError):
        return UNKNOWN
    words = done.stdout.strip()
    if done.returncode != 0:
        return UNKNOWN
    if words.startswith("FileVault is On"):
        return ON
    if words.startswith("FileVault is Off"):
        return OFF
    return UNKNOWN


def warm() -> None:
    """Refresh the reading when it is older than `TTL`. Only the word is kept, never the program's output."""
    if _state["value"] and time.time() - _state["at"] <= TTL:
        return
    with _probe:
        if not _state["value"] or time.time() - _state["at"] > TTL:
            _state.update(at=time.time(), value=_read())


def status() -> str:
    """`on`, `off` or `unknown`."""
    warm()
    return _state["value"] or UNKNOWN


def notice() -> str:
    """The quiet note for Bienvenida and Ajustes; empty unless FileVault is off."""
    if status() != OFF:
        return ""
    return ('<p class=warn><b>FileVault está apagado en esta Mac.</b> FileVault cifra el disco, así que quien tenga la Mac '
            'apagada o robada no puede leer tu CV, tus vacantes ni tus historias. Hunter no cifra tus archivos por su '
            'cuenta. Para encenderlo: Configuración del Sistema → Privacidad y seguridad → FileVault → Activar. '
            'Hunter sigue funcionando igual.</p>')
