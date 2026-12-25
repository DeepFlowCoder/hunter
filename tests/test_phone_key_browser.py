"""The phone's browser key in real Chrome, on the tailnet address over TLS as `tailscale serve` gives it: pairing
keeps a key the page cannot export and no device cookie, a restart signs back in by itself, and a program that holds
Hunter's port while Hunter is off gets nothing that opens a session once Hunter is back."""
import http.server
import json
import socket
import ssl
import subprocess
import threading
import time

from tooling import phone, phone_pairing
from tests import chrome_pipe
from tests.chrome_pipe import needs_chrome
from tests.support_phone import HOST, IPHONE, Phone, _data, _mac_on, _restart

STORED_KEY = """new Promise((done, fail) => {
  const open = indexedDB.open("hunter-telefono", 1);
  open.onerror = () => fail(open.error);
  open.onsuccess = () => {
    const read = open.result.transaction("llave").objectStore("llave").get("dispositivo");
    read.onsuccess = () => done(read.result);
    read.onerror = () => fail(read.error);
  };
})"""


class TailnetStandIn:
    """`tailscale serve` for one name: an HTTP CONNECT proxy for Chrome that ends TLS for HOST with a throwaway
    certificate and passes the stream to whatever listens on `target` (Hunter, or what took its port). Chrome
    reaches nothing else through it."""

    def __init__(self, target, cert, key):
        self.target = target
        self.tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        self.tls.load_cert_chain(cert, key)
        self.listener = socket.create_server(("127.0.0.1", 0))
        self.port = self.listener.getsockname()[1]
        threading.Thread(target=self._accept, daemon=True).start()

    def _accept(self):
        while True:
            try:
                client, _ = self.listener.accept()
            except OSError:
                return
            threading.Thread(target=self._connect, args=(client,), daemon=True).start()

    def _connect(self, client):
        try:
            head = b""
            while b"\r\n\r\n" not in head:
                byte = client.recv(1)
                if not byte:
                    return client.close()
                head += byte
            if not head.startswith(f"CONNECT {HOST}:443 ".encode()):
                client.sendall(b"HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\n\r\n")
                return client.close()
            client.sendall(b"HTTP/1.1 200 Connection established\r\n\r\n")
            secure = self.tls.wrap_socket(client, server_side=True)
            # Chrome opens tunnels ahead of time and leaves them idle, so `target` is read when the first request
            # arrives, never when the tunnel opens: a tunnel opened before the port changed hands reaches what holds
            # it now, as `tailscale serve` does per request. One request per tunnel holds because Hunter and the
            # impostor both answer HTTP/1.0 and close.
            first = secure.recv(65536)
            if not first:
                return secure.close()
            upstream = socket.create_connection(("127.0.0.1", self.target))
            upstream.sendall(first)
        except (OSError, ssl.SSLError):
            return client.close()
        threading.Thread(target=_pump, args=(upstream, secure), daemon=True).start()
        _pump(secure, upstream)

    def close(self):
        self.listener.close()


def _pump(source, sink):
    try:
        while data := source.recv(65536):
            sink.sendall(data)
    except OSError:
        pass
    for end in (source, sink):
        try:
            end.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass


class Impostor(http.server.BaseHTTPRequestHandler):
    """What another account could put on Hunter's port: a page on Hunter's own origin whose script uses the phone's
    key to sign what it likes, and keeps every cookie it receives and the list of signatures its page sends."""
    cookies, signatures, challenges = [], [], []

    def do_GET(self):
        Impostor.cookies.append(self.headers.get("Cookie", ""))
        script = (f"const challenges = {json.dumps(Impostor.challenges)}, host = {json.dumps(HOST)};" """
          (async () => {
            const kept = await """ + STORED_KEY + """;
            const out = [];
            for (const challenge of challenges) {
              const text = new TextEncoder().encode(["hunter-telefono-v1", "entrar", host, kept.id, challenge].join("\\n"));
              const signature = await crypto.subtle.sign({name: "ECDSA", hash: "SHA-256"}, kept.llave, text);
              out.push({dispositivo: kept.id, reto: challenge, firma: btoa(String.fromCharCode(...new Uint8Array(signature)))
                .replace(/\\+/g, "-").replace(/\\//g, "_").replace(/=+$/, "")});
            }
            await fetch("/robado", {method: "POST", body: JSON.stringify(out)});
          })();""")
        self._send(f"<!doctype html><title>Hunter</title><p>Abriendo Hunter…</p><script>{script}</script>")

    def do_POST(self):
        # Only its own page's list of signatures: extending with a lone object, such as Hunter's own sign-in body,
        # would add that object's key names, which the test would then replay as signatures.
        stolen = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if not (isinstance(stolen, list) and all(isinstance(s, dict) for s in stolen)):
            return self.send_error(400)
        Impostor.signatures.extend(stolen)
        self._send("")

    def _send(self, text):
        body = text.encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def _phone(chrome, url):
    page = chrome.open("about:blank")
    page.chrome.send("Emulation.setDeviceMetricsOverride",
                     {"width": 390, "height": 844, "deviceScaleFactor": 2, "mobile": True}, page.session)
    page.chrome.send("Emulation.setUserAgentOverride", {"userAgent": IPHONE["User-Agent"]}, page.session)
    page.navigate(url)
    return page


def _until(page, condition, timeout=10):
    """Like Page.wait, across the reloads the page script makes: a question the leaving document cannot answer is
    asked again."""
    deadline = time.monotonic() + timeout
    while True:
        try:
            if page.eval(f"Boolean({condition})"):
                return
        except (AssertionError, RuntimeError):
            pass
        if time.monotonic() > deadline:
            raise TimeoutError(condition)
        time.sleep(0.05)


HOME = "location.pathname === '/' && document.readyState === 'complete' && !document.getElementById('telefono')"


def _cookie_names(chrome):
    return sorted(c["name"] for c in chrome.send("Storage.getCookies")["cookies"])




@needs_chrome
def test_the_key_pairs_signs_back_in_and_gives_whatever_holds_the_port_nothing_lasting(running, tmp_path,
                                                                                         monkeypatch):
    cert, key = tmp_path / "cert.pem", tmp_path / "key.pem"
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", str(key), "-out", str(cert),
                    "-days", "1", "-subj", f"/CN={HOST}"], check=True, capture_output=True)
    b, csrf = _mac_on(running)
    impostor = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Impostor)
    threading.Thread(target=impostor.serve_forever, daemon=True).start()
    tailnet = TailnetStandIn(running.app.port, cert, key)
    chrome = chrome_pipe.Chrome(str(tmp_path / "profile"), extra=[
        f"--proxy-server=http://127.0.0.1:{tailnet.port}", "--ignore-certificate-errors"])
    try:
        # A pairing that runs out before the browser sends its key: the page says so, forgets the key and offers a
        # new code.
        b.post("/telefono/emparejar", dict(csrf=csrf))
        ttl = phone_pairing.PAIR_TTL
        monkeypatch.setattr(phone_pairing, "PAIR_TTL", -1)
        page = _phone(chrome, f"https://{HOST}/emparejar?t={running.app.pairing[0]}")
        _until(page, "!document.getElementById('otro').hidden")
        assert page.eval("document.getElementById('aviso').textContent").startswith("Este emparejamiento venció.")
        assert page.eval(STORED_KEY, wait=True) is None
        assert phone.load(running.app.phone_state).get("devices", []) == []
        monkeypatch.setattr(phone_pairing, "PAIR_TTL", ttl)  # not undo(): `running` patched through the same fixture

        # Pairing with the code: the browser makes its key, keeps it and is in, with a session cookie only.
        page = _phone(chrome, f"https://{HOST}/")
        _until(page, "!document.getElementById('emparejar').hidden && document.activeElement.id === 'codigo'")
        b.post("/telefono/emparejar", dict(csrf=csrf))
        page.eval(f"document.getElementById('codigo').value = {json.dumps(running.app.pairing_code[0])}")
        page.eval("document.querySelector('#emparejar form').submit()")
        _until(page, HOME)
        assert _cookie_names(chrome) == [running.app.cookie]
        device, = phone.load(running.app.phone_state)["devices"]
        assert set(device) == {"id", "label", "key", "paired_at", "last_seen"}
        kept = page.eval(f"{STORED_KEY}.then(k => [k.id, k.llave.type, k.llave.extractable, k.llave.algorithm.namedCurve])",
                         wait=True)
        assert kept == [device["id"], "private", False, "P-256"]
        assert page.eval(f"{STORED_KEY}.then(k => crypto.subtle.exportKey('pkcs8', k.llave)).then(() => 'exported', "
                         "e => e.name)", wait=True) == "InvalidAccessError"

        # Hunter restarts: the page signs this run's challenge and is back without a word typed.
        _restart(running.app)
        page.chrome.send("Page.reload", {}, page.session)
        _until(page, HOME)
        assert _cookie_names(chrome) == [running.app.cookie]

        # Hunter stops and another program takes its port. A challenge of the stopped run was taken beforehand.
        Impostor.cookies.clear()
        Impostor.signatures.clear()
        Impostor.challenges[:] = [_data(Phone(running.app.port).get("/")[2], "reto"), "reto-que-eligio-el-impostor"]
        _restart(running.app)
        tailnet.target = impostor.server_address[1]
        page.chrome.send("Page.reload", {}, page.session)
        deadline = time.monotonic() + 10
        while len(Impostor.signatures) < 2:
            assert time.monotonic() < deadline, "the impostor's page did not sign"
            time.sleep(0.05)
        received = Impostor.cookies[-1]
        assert received.split("=")[0] == running.app.cookie and running.app.device_cookie not in received

        # Hunter is back. What the impostor kept opens nothing: the session died with the stopped run, and every
        # signature is of a challenge this run never issued.
        tailnet.target = running.app.port
        replay = Phone(running.app.port)
        replay.jar = dict(pair.split("=", 1) for pair in received.split("; "))
        status, _, text = replay.get("/")
        assert status == 403 and "data-modo=entrar" in text and replay.set == []
        for signature in Impostor.signatures:
            assert replay.post_json("/emparejar/entrar", signature)[0] == 403 and replay.set == []
        assert not any(s.get("via") == "phone" for s in running.app.sessions.values())

        # The phone itself opens Hunter again by itself.
        page.chrome.send("Page.reload", {}, page.session)
        _until(page, HOME)
    finally:
        chrome.close()
        tailnet.close()
        impostor.shutdown()
        impostor.server_close()
