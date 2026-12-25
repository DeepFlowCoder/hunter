"""Helpers and fixtures of test_ofertas.py that other test files share; imported from here, never from the test file."""
import sys
import pytest


OFFER = ("Subject: Offer letter - Senior Planner\r\nFrom: People <people@exampleco.com>\r\nDate: Tue, 24 Nov 2026 09:00:00 -0600\r\n"
         "Content-Type: text/plain; charset=utf-8\r\n\r\n"
         "Hi Ana, we are pleased to offer you the Senior Planner role at Example Co. Base salary: MXN 78,000 per month, "
         "a 10% annual bonus and 15 days of aguinaldo. Please reply by 2026-12-04.\r\n").encode()


# Stands in for `busqueda --cifrar|--descifrar`: same stdin protocol (hex key, newline, bytes), an authenticated
# stream cipher built from the standard library. It proves Hunter's side (what goes where), not AES-GCM itself:
# the real one is checked by test_the_window_program_seals_with_aes_gcm on a Mac.
STAND_IN = r'''#!{python}
import hashlib, hmac, json, sys
mode = sys.argv[1]
open({log!r}, "a").write(json.dumps(sys.argv[1:]) + "\n")
data = sys.stdin.buffer.read()
key, _, body = data.partition(b"\n")
if len(key) != 64:
    sys.exit(2)
def stream(n):
    out = b""
    i = 0
    while len(out) < n:
        out += hashlib.sha256(key + i.to_bytes(4, "big")).digest()
        i += 1
    return out[:n]
if mode == "--cifrar":
    sealed = bytes(a ^ b for a, b in zip(body, stream(len(body))))
    sys.stdout.buffer.write(hmac.new(key, sealed, "sha256").digest() + sealed)
else:
    tag, sealed = body[:32], body[32:]
    if not hmac.compare_digest(tag, hmac.new(key, sealed, "sha256").digest()):
        sys.exit(1)
    sys.stdout.buffer.write(bytes(a ^ b for a, b in zip(sealed, stream(len(sealed)))))
'''


class Keychain:
    def __init__(self):
        self.items = {}

    def get(self, account):
        return self.items.get(account)

    def set(self, account, secret):
        self.items[account] = secret


@pytest.fixture
def sealed_env(env, tmp_path, monkeypatch):
    log = tmp_path / 'argv.log'
    program = tmp_path / 'busqueda'
    program.write_text(STAND_IN.format(python=sys.executable, log=str(log)))
    program.chmod(0o700)
    monkeypatch.setenv('BUSQUEDA_VENTANA', str(program))
    return log


EVENT = {'id': 'abc123def456', 'key': 'role-1', 'company': 'Example Co', 'kind': 'reply', 'at': '2026-11-24', 'offer': True}


class Handler:
    def __init__(self, form=None, q=None):
        self.q, self.sess, self.flashes, self.redirected, self.pages = q or {}, {'csrf': 'tok', 'via': 'mac'}, [], [], []
        self.form = form

    def _flash(self, kind, text):
        self.flashes.append((kind, text))

    def _redirect(self, to):
        self.redirected.append(to)

    def _plain(self, status, text):
        self.pages.append((status, text))

    def page(self, active, title, body, **kw):
        self.pages.append((200, body))
        self.scripts = getattr(self, 'scripts', []) + [kw.get('script', '')]
