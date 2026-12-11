"""Files the person picks or drags in the browser: the bytes travel only to this server on 127.0.0.1.

The handlers read a file from a scratch folder that exists for the length of one request, so a CV
or an import is read and then gone; whatever the person confirms later is saved by its own owner.
The page script and the request check are shared by every upload route (CV, bank, connections).
"""
import contextlib
import json
import os
import shutil
import tempfile

try:
    import bank
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling import bank

MAX_UPLOAD = bank.MAX_SOURCE  # the same 8 MB ceiling bank.extract enforces on any source


def read_body(h):
    """The request's bytes, refused unread when they are missing or past the ceiling."""
    try:
        n = int(h.headers.get("Content-Length") or 0)
    except ValueError:
        n = 0
    if n <= 0:
        raise ValueError("No llegó ningún archivo.")
    if n > MAX_UPLOAD:
        raise TooBig("Ese archivo pesa más de 8 MB; elige uno más pequeño.")
    return h.rfile.read(n)


class TooBig(ValueError):
    pass


@contextlib.contextmanager
def scratch(data, name, allowed):
    """A path to `data` under the file's own extension; the folder is removed on exit, whatever happens."""
    ext = os.path.splitext(name or "")[1].lower()
    if ext not in allowed:
        raise ValueError("Ese tipo de archivo no sirve aquí; usa " + ", ".join(sorted(allowed)) + ".")
    folder = tempfile.mkdtemp(prefix="hunter-subida-")
    try:
        path = os.path.join(folder, "archivo" + ext)
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        yield path
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def answer(h, work):
    """Run `work(h)` -> the URL to continue at; reply as JSON the page script follows."""
    try:
        url = work(h)
        h._send(200, json.dumps({"url": url}), "application/json")
    except TooBig as exc:
        h.close_connection = True
        h._send(413, json.dumps({"error": str(exc)}), "application/json")
    except (ValueError, OSError) as exc:
        h.close_connection = True
        h._send(400, json.dumps({"error": str(exc)}), "application/json")


# A form marked data-subida="/ruta" holds a file input, a drop target and a role=status line.
# Choosing or dropping a file sends it at once; the server answers where to continue.
SCRIPT = r'''
document.querySelectorAll('[data-subida]').forEach(zone => {
  const input = zone.querySelector('input[type=file]');
  const status = zone.querySelector('[role=status]');
  const csrf = zone.querySelector('input[name=csrf]').value;
  async function send(file) {
    if (!file) return;
    if (file.size > 8000000) { status.textContent = 'Ese archivo pesa más de 8 MB; elige uno más pequeño.'; return; }
    status.textContent = 'Leyendo ' + file.name + ' en este Mac…';
    const query = new URLSearchParams({nombre: file.name});
    zone.querySelectorAll('[data-extra]').forEach(x => query.set(x.name, x.value));
    try {
      const response = await fetch(zone.dataset.subida + '?' + query, {method: 'POST',
        headers: {'X-CSRF-Token': csrf, 'Content-Type': 'application/octet-stream'}, body: file});
      const result = await response.json();
      if (!response.ok) throw new Error(result.error || 'No pude leer el archivo.');
      location.href = result.url;
    } catch (error) {
      status.textContent = error.message;
      input.value = '';
    }
  }
  input.addEventListener('change', () => send(input.files[0]));
  zone.addEventListener('dragover', event => { event.preventDefault(); zone.classList.add('over'); });
  zone.addEventListener('dragleave', () => zone.classList.remove('over'));
  zone.addEventListener('drop', event => {
    event.preventDefault();
    zone.classList.remove('over');
    send(event.dataTransfer.files[0]);
  });
});
'''


def zone(csrf, action, label, hint, accept, extra_html="", **extra):
    """The picker and drop target: a real «Elegir…» button (the Mac's file chooser) plus drag and drop."""
    import html
    e = lambda v: html.escape(str(v), quote=True)
    ident = "f" + action.replace("/", "-")
    fields = "".join(f'<input type=hidden data-extra name="{e(k)}" value="{e(v)}">' for k, v in extra.items())
    return (f'<form class="drop" data-subida="{e(action)}" onsubmit="return false">'
            f'<input type=hidden name=csrf value="{e(csrf)}">{fields}{extra_html}'
            f'<label class="btn t pick" for="{ident}">{e(label)}</label>'
            f'<input id="{ident}" class=visually-hidden type=file accept="{e(accept)}">'
            f'<span class=hint>{e(hint)}</span><p role=status class=hint></p></form>')
