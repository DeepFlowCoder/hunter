"""What Hunter.app does around its own files: the Chrome extension copy and «Quitar Hunter de esta Mac».

The bundle never writes inside itself, so the prefill extension is copied to the person's data folder
(`HUNTER_DATOS`, set by the bundle's `servidor`) at every start, where Chrome's «Cargar descomprimida» can
reach it. A project install runs from the repo and has no such variable: its extension is already in `extension/`.

Removing Hunter never deletes the person's data. It turns off the daily search, optionally deletes Hunter's
keys from the Keychain, and says where the data folder is so the person decides about it.
"""
import os
import shutil
import subprocess
import tempfile

try:
    import gmail_alerts
    import phone_keys
    import providers
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling import gmail_alerts, phone_keys, providers

DATOS_ENV = "HUNTER_DATOS"
EXTENSION_DIR = "Extensión de Chrome"
GMAIL_ACCOUNTS = ("client_id", "client_secret", "refresh_token")
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def data_folder():
    """The person's «Mi búsqueda» folder in a bundle; None when running from the project."""
    return os.environ.get(DATOS_ENV) or None


def sync_extension(root=ROOT):
    """Replaces the data folder's extension copy with the bundle's current one. Returns the copy, or None."""
    datos = data_folder()
    source = os.path.join(root, "extension")
    if not datos or not os.path.isdir(source):
        return None
    dest = os.path.join(datos, EXTENSION_DIR)
    # Built beside the destination and swapped in, so Chrome never reads a half-copied extension.
    staging = tempfile.mkdtemp(prefix=".extension-", dir=datos)
    try:
        new = os.path.join(staging, "nueva")
        shutil.copytree(source, new, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        old = os.path.join(staging, "vieja")
        if os.path.exists(dest):
            os.rename(dest, old)
        os.rename(new, dest)
    finally:
        shutil.rmtree(staging, ignore_errors=True)
    return dest


def extension_folder(root=ROOT):
    """Where the person loads the extension from: the data folder's copy, or `extension/` in the project."""
    if data_folder():
        return os.path.join(data_folder(), EXTENSION_DIR)
    return os.path.join(root, "extension")


def show(path, opener=None):
    """Reveals a folder in Finder. `BUSQUEDA_MOSTRAR` replaces `open` only in tests."""
    program = opener or os.environ.get("BUSQUEDA_MOSTRAR") or "/usr/bin/open"
    return subprocess.run([program, path], capture_output=True, check=False).returncode == 0


def open_chrome(url="chrome://extensions", opener=None):
    """Opens Chrome on its extensions page. The Mac does it: Chrome refuses chrome:// links from a web page."""
    program = opener or os.environ.get("BUSQUEDA_MOSTRAR") or "/usr/bin/open"
    return subprocess.run([program, "-a", "Google Chrome", url], capture_output=True, check=False).returncode == 0


def key_services():
    """Every Keychain entry Hunter itself writes: (label, service, account)."""
    out = [("Gmail: " + a, gmail_alerts.KEYCHAIN_SERVICE, a) for a in GMAIL_ACCOUNTS]
    for info in providers.PROVIDERS.values():
        if info["keychain"] is None:
            continue
        service, account = info["keychain"]
        out.append((f"Llave de {info['short']}", service, account))
    out.append(("Llaves de la app del iPhone", phone_keys.SERVICE, phone_keys.ACCOUNT))
    return out


def delete_keys(run=subprocess.run):
    """Deletes Hunter's own Keychain entries; returns (deleted, absent) lists of labels."""
    deleted, absent = [], []
    for label, service, account in key_services():
        ok = gmail_alerts.Keychain(service=service, run=run).delete(account)
        (deleted if ok else absent).append(label)
    return deleted, absent


def data_summary():
    """Where the data is, for the person to keep or trash."""
    return data_folder() or os.path.join(ROOT, "data")
