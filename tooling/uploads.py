"""Files the person picks or drags in the browser: the bytes travel only to this server on 127.0.0.1.

The handlers read a file from a scratch folder that exists for the length of one request, so a CV
or an import is read and then gone; whatever the person confirms later is saved by its own owner.
The page script and the request check are shared by every upload route (CV, bank, connections).
The other way, `snapshot` is the scratch copy a file answer (a document, a recording) streams from.
"""
import contextlib
import json
import os
import shutil
import tempfile

try:
    import bank
    import datos_zip
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling import bank, datos_zip

MAX_UPLOAD = bank.MAX_SOURCE  # the same 8 MB ceiling bank.extract enforces on any source
MAX_BODY = 1_000_000         # bytes per form POST and per small raw-body upload (the app's ceiling)
MAX_DRAIN = 1_000_000        # bytes of a refused request body read before closing the connection
DRAIN_TIMEOUT = 5.0          # seconds to wait for the rest of a refused body while the client is still sending


def read_length(h, limit, name="Ese archivo", allow_empty=False, too_big=None):
    """The declared body length, refused unread when it is not a plain non-negative number or is past `limit`.

    One parser for every door: a non-numeric or negative Content-Length must never reach rfile.read,
    where a negative value reads to the end of the stream and holds the thread. The length it returns is
    the caller's to read, so `discard_unread` leaves that body alone; read a body only through here, or
    `discard_unread` waits on bytes the handler already took.
    """
    raw = h.headers.get("Content-Length")
    try:
        n = int(raw) if raw else 0
    except ValueError:
        raise ValueError("El tamaño que declara la petición no es válido.") from None
    if n < 0:
        raise ValueError("El tamaño que declara la petición no es válido.")
    if n == 0 and not allow_empty:
        raise ValueError("No llegó ningún archivo.")
    if n > limit:
        if too_big is None:
            size = (f"{limit / 1024 ** 3:g} GB" if limit >= 1024 ** 3 else f"{limit // 1_000_000} MB" if limit >= 1_000_000
                    else f"{max(limit // 1000, 1)} KB")
            too_big = f"{name} pesa más de {size}; elige uno más pequeño."
        raise TooBig(too_big)
    h.body_taken = True
    return n


def read_body(h):
    """The request's bytes, refused unread when they are missing or past the ceiling."""
    return h.rfile.read(read_length(h, MAX_UPLOAD, too_big="Ese archivo pesa más de 8 MB; elige uno más pequeño."))


def discard_unread(h):
    """After the answer, discard the body of a request its handler answered without reading (a door's refusal,
    a length past the ceiling), so the connection closes cleanly. The dispatcher calls it for every request."""
    if not getattr(h, "body_taken", False):
        h.close_connection = True
        drain(h, h.headers.get("Content-Length"))


def drain(h, size):
    """Discard a refused request body (bounded, with its own timeout) before the connection closes.

    Closing a socket with unread request bytes still queued resets the connection: the client can meet
    ECONNRESET while it is still sending, or lose an answer already on its way, and never read the 403 or 413.
    Even a small body is at risk, because a client may send it apart from the headers the refusal answered.
    """
    try:
        left = min(max(int(size or 0), 0), MAX_DRAIN)
    except (TypeError, ValueError):
        return
    if not left:
        return
    previous = h.connection.gettimeout()
    h.connection.settimeout(DRAIN_TIMEOUT)
    try:
        while left > 0:
            chunk = h.rfile.read(min(left, 64_000))
            if not chunk:
                break
            left -= len(chunk)
    except OSError:
        pass
    finally:
        try:
            h.connection.settimeout(previous)
        except OSError:
            pass


class TooBig(ValueError):
    pass


def body_chunks(h, limit, name="Ese archivo", allow_empty=False):
    """The request's bytes in blocks, for a body too big to hold in memory (a data .zip); refused unread past `limit`."""
    n = read_length(h, limit, name, allow_empty)
    while n > 0:
        block = h.rfile.read(min(n, 1 << 20))
        if not block:
            raise ValueError("La subida se cortó antes de terminar.")
        n -= len(block)
        yield block


def spool(h, limit, name="Ese archivo", allow_empty=False):
    """The whole body in a scratch temporary file, read BEFORE the app lock, so a stalled upload
    never freezes every screen. Returns the open file at its start; the caller closes it (which
    deletes it) in a finally. A cut or stalled transfer raises and the connection is closed."""
    n = read_length(h, limit, name, allow_empty)
    f = tempfile.TemporaryFile(prefix="hunter-cuerpo-")
    try:
        remaining = n
        while remaining > 0:
            block = h.rfile.read(min(remaining, 1 << 20))
            if not block:
                raise ConnectionError("upload cut short")
            f.write(block)
            remaining -= len(block)
        f.seek(0)
        return f
    except BaseException:
        f.close()
        raise


def snapshot(path, start=0, size=None):
    """`size` bytes of `path` from `start` (to its end when None) in a nameless private scratch file, open at its start;
    closing it deletes it. Taken under the app lock and sent after it: the reader may pause for as long as it likes
    without holding the lock, and a writer that changes the file meanwhile never reaches the answer."""
    f = tempfile.TemporaryFile(prefix="hunter-respuesta-")
    try:
        with open(path, "rb") as source:
            source.seek(start)
            remaining = os.fstat(source.fileno()).st_size - start if size is None else size
            while remaining > 0:
                block = source.read(min(remaining, 1 << 20))
                if not block:
                    break
                f.write(block)
                remaining -= len(block)
        f.seek(0)
        return f
    except BaseException:
        f.close()
        raise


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
    const max = Number(zone.dataset.max || 8000000);
    if (file.size > max) { status.textContent = 'Ese archivo pesa más de ' + (max >= 1024 ** 3 ? max / 1024 ** 3 + ' GB' : max >= 1000000 ? Math.round(max / 1000000) + ' MB' : Math.max(1, Math.round(max / 1000)) + ' KB') + '; elige uno más pequeño.'; return; }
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


def zone(csrf, action, label, hint, accept, extra_html="", max_bytes=None, primary=False, **extra):
    """The picker and drop target: a real «Elegir…» button (the Mac's file chooser) plus drag and drop."""
    import html
    e = lambda v: html.escape(str(v), quote=True)
    ident = "f" + action.replace("/", "-")
    fields = "".join(f'<input type=hidden data-extra name="{e(k)}" value="{e(v)}">' for k, v in extra.items())
    limit = f' data-max="{int(max_bytes)}"' if max_bytes else ""
    return (f'<form class="drop" data-subida="{e(action)}"{limit} onsubmit="return false">'
            f'<input type=hidden name=csrf value="{e(csrf)}">{fields}{extra_html}'
            f'<label class="btn {"p" if primary else "t"} pick" for="{ident}">{e(label)}</label>'
            f'<input id="{ident}" class=visually-hidden type=file accept="{e(accept)}">'
            f'<span class=hint>{e(hint)}</span><p role=status class=hint></p></form>')


# A form marked data-carpeta="/ruta-base" picks a whole folder. The window's panel hands the page its files, each with
# its path inside the folder, never a path on disk. Only data/, Opportunities/, recordings/, canal-versiones and
# hunter-datos.json are sent: the project's code, .git and the like never leave the page.
CARPETA_SCRIPT = r'''
document.querySelectorAll('[data-carpeta]').forEach(zone => {
  const input = zone.querySelector('input[type=file]');
  const status = zone.querySelector('[role=status]');
  const csrf = zone.querySelector('input[name=csrf]').value;
  const base = zone.dataset.carpeta;
  const TOPS = ['data', 'Opportunities', 'recordings'];
  const EXC = __EXCLUDED__;
  const excluded = rel => { const s = rel.split('/'); const n = s[s.length - 1];
    return EXC.machine.includes(rel) || s.some(x => EXC.dirs.includes(x)) || EXC.suffixes.some(x => n.endsWith(x)) || EXC.prefixes.some(x => n.startsWith(x)) || n === '.DS_Store'; };
  const relevant = p => { const s = p.split('/'); for (const d of [0, 1]) {
    if (s.length > d + 1 && TOPS.includes(s[d])) return !excluded(s.slice(d).join('/'));
    if (s.length === d + 1 && ['canal-versiones', 'hunter-datos.json'].includes(s[d])) return true; } return false; };
  const post = (path, init) => fetch(base + path, {method: 'POST', headers: {'X-CSRF-Token': csrf, 'Content-Type': 'application/octet-stream'}, ...init})
    .then(async r => { const j = await r.json(); if (!r.ok) throw new Error(j.error || 'No pude leer la carpeta.'); return j; });
  input.addEventListener('change', async () => {
    const files = [...input.files].filter(f => relevant(f.webkitRelativePath || f.name));
    try {
      await post('/empezar');
      let hechos = 0, i = 0;
      const worker = async () => { while (i < files.length) { const f = files[i++];
        await post('/archivo?' + new URLSearchParams({ruta: f.webkitRelativePath || f.name, m: String(Math.floor(f.lastModified / 1000))}), {body: f});
        hechos++; status.textContent = 'Leyendo ' + hechos + ' de ' + files.length + ' archivos en este Mac…'; } };
      await Promise.all([worker(), worker(), worker(), worker()]);
      location.href = (await post('/listo')).url;
    } catch (error) { status.textContent = error.message; input.value = ''; }
  });
});
'''

CARPETA_SCRIPT = CARPETA_SCRIPT.replace("__EXCLUDED__", json.dumps({
    "dirs": sorted(datos_zip.EXCLUDED_DIRS), "suffixes": list(datos_zip.EXCLUDED_SUFFIXES),
    "prefixes": list(datos_zip.EXCLUDED_PREFIXES),
    "machine": sorted(datos_zip.MACHINE_FILES)}))


def carpeta_zone(csrf, base, label, hint):
    """The folder picker: «Elegir carpeta…» opens the Mac's panel on folders; the files go to `base`/empezar, /archivo and /listo."""
    import html
    e = lambda v: html.escape(str(v), quote=True)
    ident = "f" + base.replace("/", "-")
    return (f'<form class="drop" data-carpeta="{e(base)}" onsubmit="return false">'
            f'<input type=hidden name=csrf value="{e(csrf)}">'
            f'<label class="btn t pick" for="{ident}">{e(label)}</label>'
            f'<input id="{ident}" class=visually-hidden type=file webkitdirectory multiple>'
            f'<span class=hint>{e(hint)}</span><p role=status class=hint></p></form>')
