"""The person's own Claude plan, reached only through the unmodified Claude Code program on their Mac.

Hunter launches `claude -p` with every built-in tool off and one MCP server, its own: `ToolServer` listens on
127.0.0.1 for the length of one question and answers only with the closed lookups of agente.py, which therefore
always run inside Hunter. Hunter never asks for, reads or stores a sign-in and never limits how the program signs
in: the environment goes through as it is and the program uses whatever session its own `claude auth` holds.
Models are Claude Code's aliases (MODELS), never Fable, which `-p` can bill as
credits without asking.
"""
import contextlib
import hmac
import http.server
import hashlib
import json
import os
import secrets
import selectors
import shutil
import subprocess
import tempfile
import threading
import time

try:
    import loopback
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling import loopback

# Claude Code's own aliases, never Fable (see the module note). A leaf module: second_reader reaches this one
# without joining the import cycles of providers; providers.PROVIDERS["claude_plan"] lists these.
MODELS = ("sonnet", "opus", "haiku")
SERVER = "hunter"
TIMEOUT = 120  # seconds for one question, lookups included
STATUS_TIMEOUT = 15
# A Mac app launched from the Dock has a minimal PATH, so the usual install places are tried after it.
# Claude Code bills `-p` to an API key or a cloud account whenever one is in its environment, even with a plan session,
# and an alias override can route sonnet/opus/haiku to another model. Hunter leaves the environment alone and
# abstains instead: the person chose their plan, so a send that could go elsewhere or cost money does not happen.
BILLING_ENV = ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_BASE_URL", "CLAUDE_CODE_USE_BEDROCK",
               "CLAUDE_CODE_USE_VERTEX", "CLAUDE_CODE_USE_FOUNDRY", "CLAUDE_CODE_OAUTH_TOKEN")
ALIAS_ENV = ("ANTHROPIC_MODEL", "ANTHROPIC_DEFAULT_SONNET_MODEL", "ANTHROPIC_DEFAULT_OPUS_MODEL",
             "ANTHROPIC_DEFAULT_HAIKU_MODEL", "ANTHROPIC_SMALL_FAST_MODEL", "CLAUDE_CODE_SUBAGENT_MODEL")
PLACES = ("~/.local/bin/claude", "~/.claude/local/claude", "/opt/homebrew/bin/claude", "/usr/local/bin/claude")


ACCOUNT_CHANGED = ("La cuenta de Claude Code no es la que confirmaste o no pude identificarla. No envío nada; "
                   "vuelve a encender Tu copiloto y confirma que el uso adicional de esta cuenta está apagado.")


# Claude Code exposes no signal that a send would use only the plan's included limit, so none goes while this is set.
# It is a constant only so the tests that exercise the launch can lift it; no setting or confirmation lifts it.
QUOTA_BLOCK = ("Hunter no puede comprobar que tu cuenta use solo el límite incluido de tu plan: Claude Code no muestra si el "
               "«uso adicional» está encendido, y de estarlo una pregunta podría cobrarte créditos. Por eso no envío preguntas "
               "con tu suscripción por ahora; tu pregunta no salió de tu Mac.")


class NotSent(OSError):
    """A reply none of whose bytes was accepted: the reader certainly did not get it."""
    not_sent = True


class Failed(ValueError):
    """The program could not answer: the message says what to do, in the person's words."""


def executable():
    found = shutil.which("claude")
    if found:
        return found
    for place in PLACES:
        path = os.path.expanduser(place)
        if os.path.isfile(path) and os.access(path, os.X_OK):
            return path
    return None


def blocked(env=None, auth=None):
    """Why this launch cannot go, in the person's words: it could be billed to something other than the plan, sent elsewhere,
    or (QUOTA_BLOCK, even when the environment is clean and `auth`, the parsed `claude auth status`, positively says
    claude.ai and Anthropic's own provider) its included limit cannot be shown. A missing field is as ambiguous as another
    method or a key in the environment."""
    env = os.environ if env is None else env
    found = [n for n in BILLING_ENV if env.get(n)]
    if found:
        return (f"Claude Code encuentra {found[0]} en tu entorno y con eso cobraría a esa cuenta, no a tu suscripción. "
                "No envío nada; quítala del entorno de Hunter o elige otro proveedor en Ajustes → Claude y gastos.")
    found = [n for n in ALIAS_ENV if env.get(n)]
    if found:
        return (f"Tu entorno cambia el modelo que Claude Code usa para sonnet, opus o haiku ({found[0]}). No envío nada "
                "porque no sé qué modelo recibiría tus datos; quita esa variable o elige otro proveedor.")
    auth = auth if isinstance(auth, dict) else {}
    if auth.get("authMethod") != "claude.ai" or auth.get("apiProvider") != "firstParty":
        return ("Claude Code no inició sesión con tu suscripción de Claude (usa otra forma de acceso). No envío nada; "
                "abre `claude` en Terminal e inicia sesión con tu suscripción.")
    return QUOTA_BLOCK


def _auth(exe):
    """The parsed `claude auth status --json`, or None when it did not answer with success and a JSON object."""
    try:
        done = subprocess.run([exe, "auth", "status", "--json"], capture_output=True, text=True,
                              timeout=STATUS_TIMEOUT, stdin=subprocess.DEVNULL)
        auth = json.loads(done.stdout)
    except (OSError, subprocess.SubprocessError, ValueError):
        return None
    return auth if done.returncode == 0 and isinstance(auth, dict) else None


def identity(auth):
    """A one-way mark of the account `claude auth status` names ('' when it names none), so a confirmation the person gave
    about one account is never taken for another. It proves who is signed in, never what that account's settings are."""
    auth = auth if isinstance(auth, dict) else {}
    parts = [str(auth.get(k) or "") for k in ("email", "orgId", "subscriptionType", "authMethod")]
    return hashlib.sha256("\0".join(parts).encode()).hexdigest() if parts[0] else ""


def status():
    """{"installed", "signed_in", "detail", "blocked", "account"}: `claude auth status`, which does not call the model."""
    exe = executable()
    if not exe:
        return {"installed": False, "signed_in": False, "blocked": "", "account": "",
                "detail": "No encuentro Claude Code en este Mac. Instálalo desde claude.com/claude-code."}
    auth = _auth(exe)
    if auth is None:
        return {"installed": True, "signed_in": False, "blocked": "", "account": "",
                "detail": "No pude leer si Claude Code tiene sesión. Ábrelo una vez en Terminal con `claude`."}
    signed = auth.get("loggedIn") is True
    return {"installed": True, "signed_in": signed, "blocked": blocked(auth=auth) if signed else "",
            "account": identity(auth) if signed else "",
            "detail": "Claude Code está instalado y con sesión." if signed else
                      "Claude Code está instalado pero sin sesión. Ábrelo en Terminal con `claude` e inicia sesión."}


def command(exe, model, config_path, tool_names, system):
    """The whole argument list, so a test can read exactly what Hunter asks the program to do."""
    if model not in MODELS:
        raise Failed("Ese modelo no se usa con tu plan; elige otro en Ajustes → Claude y gastos.")
    return [exe, "-p", "--output-format", "json", "--model", model, "--tools", "", "--strict-mcp-config",
            "--mcp-config", config_path, "--allowedTools", ",".join(f"mcp__{SERVER}__{n}" for n in tool_names),
            "--setting-sources", "", "--no-session-persistence", "--disable-slash-commands",
            "--system-prompt", system]


CHUNK = 8192
EXPIRED = "Claude Code tardó más de dos minutos y lo detuve. Intenta una pregunta más corta."
TOO_LATE = "Se acabó el tiempo antes de enviar tu pregunta, así que no salió nada. Intenta de nuevo."
UNCONFIRMED = ("No pude confirmar que Claude Code recibiera toda la pregunta, así que no uso su respuesta. El recibo muestra "
               "el texto completo que Hunter intentó entregar, no cuánto alcanzó a leer.")


def _deliver(pipe, prompt, gate, outcome, stop, deadline):
    """Write the prompt without ever waiting for the program while holding the gate.

    Each step asks `gate` and does one non-blocking write inside it, so a switch-off lands before or after a write,
    never between the check and the bytes (bytes already in the pipe stay delivered). Waiting for room happens outside
    the gate. `outcome["done"]` is set only once everything was written and the pipe closed; `outcome["error"]` says
    why the program did not get all of it."""
    data = prompt.encode("utf-8")
    fd = pipe.fileno()
    try:
        os.set_blocking(fd, False)
        sent = 0
        while sent < len(data):
            if stop.is_set() or time.monotonic() >= deadline:
                raise OSError("stopped")
            with (gate() if gate else contextlib.nullcontext()):
                if stop.is_set() or time.monotonic() >= deadline:  # ended while this step waited for the gate
                    raise OSError("stopped")
                try:
                    sent += os.write(fd, data[sent:sent + CHUNK])
                    continue
                except BlockingIOError:
                    pass
            # select() refuses any fd at or above FD_SETSIZE (1024); a selector waits on any fd number.
            with selectors.DefaultSelector() as selector:
                selector.register(fd, selectors.EVENT_WRITE)
                selector.select(0.2)
        pipe.close()
        outcome["done"] = True
    except Failed as exc:
        outcome["error"] = str(exc)
    except (OSError, ValueError):
        outcome["error"] = UNCONFIRMED
    finally:
        with contextlib.suppress(OSError, ValueError):
            pipe.close()


def _reap(proc, writer, stop):
    """End an attempt: stop the writer, kill the program and release every handle, even when another process still
    holds the program's pipes open (our ends are closed, nothing more is read). Nothing is sent again. The writer
    leaves at its next step: the gate itself gives up after a second, so it is never held waiting for a permission."""
    if stop:
        stop.set()
    if proc is not None:
        with contextlib.suppress(OSError, subprocess.TimeoutExpired):
            if proc.poll() is None:
                proc.kill()
                proc.wait(timeout=1)
        for stream in (proc.stdout, proc.stderr):
            with contextlib.suppress(OSError, ValueError):
                if stream:
                    stream.close()
    if writer is not None and writer.is_alive():
        writer.join(timeout=2)


def run(prompt, system, model, url, secret, tool_names, timeout=TIMEOUT, gate=None, on_launch=None, deadline=None, account=None):
    """Ask the program once -> its answer text. The prompt goes in through stdin from memory, the secret through a private file.

    The mode is read again here, at launch, never taken from an earlier look: the person may have changed account since.
    `gate` is a context manager held while the program is started: it may refuse (raise Failed) right before anything is
    handed over. The prompt is written to the program's stdin by a thread started under the gate, so the hand-over never
    waits on the program and never touches disk. `on_launch` is called once the program has started with it. `deadline`
    is the caller's own monotonic limit when the lookups it serves must end at the same moment. `account`, when given, is
    the identity the person confirmed: any other account (or one that cannot be identified) is refused before anything is sent."""
    if QUOTA_BLOCK:  # fixed, so nothing is resolved or run, not even the account query, to learn it
        raise Failed(QUOTA_BLOCK)
    deadline = deadline or time.monotonic() + timeout  # one deadline for the whole attempt, the account check included
    exe = executable()
    if not exe:
        raise Failed(status()["detail"])
    auth = _auth(exe)
    if auth is None or auth.get("loggedIn") is not True:
        raise Failed("No pude confirmar que Claude Code tenga sesión con tu suscripción. No envío nada; revisa `claude auth status` en Terminal.")
    why = blocked(auth=auth)
    if why:
        raise Failed(why)
    if account is not None and (not account or identity(auth) != account):
        raise Failed(ACCOUNT_CHANGED)
    folder = tempfile.mkdtemp(prefix="hunter-claude-")
    proc = writer = stop = None
    try:
        os.chmod(folder, 0o700)
        config = os.path.join(folder, "mcp.json")
        fd = os.open(config, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as f:
            json.dump({"mcpServers": {SERVER: {"type": "http", "url": url,
                                               "headers": {"Authorization": f"Bearer {secret}"}}}}, f)
        args = command(exe, model, config, tool_names, system)
        with (gate() if gate else contextlib.nullcontext()):
            if time.monotonic() >= deadline:
                raise Failed(TOO_LATE)
            try:
                proc = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                        text=True, cwd=folder)
            except OSError:
                raise Failed("No pude lanzar Claude Code. Revisa que siga instalado.") from None
            pipe, proc.stdin = proc.stdin, None  # communicate() must not also touch it
            # Delivery starts while the gate still holds, from a thread: a program that is slow to read must not hold
            # the gate or the deadline, and the conversation never reaches disk.
            outcome, stop = {}, threading.Event()
            writer = threading.Thread(target=_deliver, args=(pipe, prompt, gate, outcome, stop, deadline), daemon=True,
                                     name="hunter-prompt-writer")
            try:
                writer.start()
            except RuntimeError:
                pipe.close()
                raise Failed("Hunter no pudo iniciar el envío de tu pregunta: no la entregué. Intenta de nuevo.") from None
            if on_launch:
                on_launch()
        left = deadline - time.monotonic()
        try:
            if left <= 0:
                raise subprocess.TimeoutExpired(args, 0)
            out, _ = proc.communicate(timeout=left)
        except subprocess.TimeoutExpired:
            raise Failed(EXPIRED) from None
        writer.join(timeout=max(min(deadline - time.monotonic(), 5), 0))  # the pipe is closed: the writer ends
        if not outcome.get("done"):
            raise Failed(outcome.get("error") or UNCONFIRMED)
    finally:
        try:
            _reap(proc, writer, stop)
        finally:
            shutil.rmtree(folder, ignore_errors=True)
    try:
        reply = json.loads(out)
        text, failed = str(reply["result"]), bool(reply.get("is_error"))
    except (ValueError, KeyError, TypeError):
        text, failed = "", True
    if proc.returncode or failed or not text.strip():
        raise Failed("Claude Code no pudo contestar. Revisa que tenga sesión (en Terminal: `claude auth status`) "
                     "y que tu plan tenga límite disponible.")
    return text


class ToolServer:
    """A minimal MCP server over HTTP (JSON-RPC) for one question: 127.0.0.1 only, one fresh secret."""

    def __init__(self, tools, call, serve=None):
        """`tools`: [{"name", "description", "inputSchema"}]; `call(name, arguments)` -> text, may raise ValueError.
        With `serve(name, arguments, write)` a lookup answers through `write(text, is_error)` itself, so it decides when
        its reply leaves; it must call `write` once."""
        self.secret = secrets.token_urlsafe(24)
        outer = self

        class Handler(http.server.BaseHTTPRequestHandler):
            timeout = 1  # a result is written while holding the delivery lock: a reader that stalls cannot hold it

            def log_message(self, *args):  # the program's own log is the only one
                pass

            def _send(self, status, body=None):
                data = json.dumps(body).encode() if body is not None else b""
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_POST(self):
                given = self.headers.get("Authorization", "")
                if not hmac.compare_digest(given.encode(), f"Bearer {outer.secret}".encode()):
                    return self._send(401, {"error": "unauthorized"})
                try:
                    size = int(self.headers.get("Content-Length", "0"))
                    message = json.loads(self.rfile.read(min(size, 1 << 20)))
                except (ValueError, OSError):
                    return self._send(400, {"error": "bad request"})
                if not isinstance(message, dict):
                    return self._send(400, {"error": "bad request"})
                if outer._serve and message.get("method") == "tools/call" and message.get("id") is not None:
                    params = message.get("params") if isinstance(message.get("params"), dict) else {}
                    sent = []

                    def write(text, error):
                        sent.append(1)
                        self._send_now({"jsonrpc": "2.0", "id": message["id"], "result": {
                            "content": [{"type": "text", "text": text}], "isError": error}})
                    try:
                        outer._serve(str(params.get("name")), params.get("arguments") or {}, write)
                    except OSError:  # the program stopped reading: `serve` recorded the delivery as uncertain
                        pass
                    except Exception:
                        if not sent:
                            write("No pude leer esa consulta ahora; contesta con lo que ya tienes.", True)
                    return
                reply = outer.handle(message)
                self._send(202 if reply is None else 200, reply)

            def _send_now(self, body):
                """The whole reply in one send that never waits for the reader: it goes out whole or raises, so the
                switch's lock is never held by a stalled reader."""
                try:  # everything before the one send fails with no byte written
                    data = json.dumps(body).encode()
                    raw = (b"HTTP/1.0 200 OK\r\nContent-Type: application/json\r\nContent-Length: "
                           + str(len(data)).encode() + b"\r\n\r\n" + data)
                    self.connection.setblocking(False)
                    wrote = self.connection.send(raw)
                except Exception as exc:  # nothing was accepted: the reader never got a byte
                    raise NotSent(str(exc)) from None
                if wrote == 0:
                    raise NotSent("nothing was written")
                if wrote != len(raw):
                    raise OSError("the reply was only partly written")

            def do_GET(self):
                self._send(405, {"error": "post only"})

        self._tools, self._call, self._serve = tools, call, serve
        self.httpd = loopback.Server(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}/mcp"
        # serve_forever polls every 0.5 s by default and shutdown() waits for that poll, so each answer paid up to half a second.
        self._thread = threading.Thread(target=self.httpd.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True)

    def handle(self, message):
        method, ident = message.get("method"), message.get("id")
        if ident is None:  # a notification
            return None
        params = message.get("params") if isinstance(message.get("params"), dict) else {}
        if method == "initialize":
            result = {"protocolVersion": params.get("protocolVersion") or "2025-03-26",
                      "capabilities": {"tools": {}}, "serverInfo": {"name": "hunter", "version": "1"}}
        elif method == "tools/list":
            result = {"tools": self._tools}
        elif method == "tools/call":
            try:
                text, error = self._call(str(params.get("name")), params.get("arguments") or {}), False
            except ValueError as exc:
                text, error = str(exc), True
            result = {"content": [{"type": "text", "text": text}], "isError": error}
        elif method == "ping":
            result = {}
        else:
            return {"jsonrpc": "2.0", "id": ident, "error": {"code": -32601, "message": "method not found"}}
        return {"jsonrpc": "2.0", "id": ident, "result": result}

    def __enter__(self):
        self._thread.start()
        return self

    def __exit__(self, *exc):
        self.httpd.shutdown()
        self.httpd.server_close()


def ask_plain(text, system, schema, model, *, account, timeout=TIMEOUT):
    """One reviewed send with no lookups -> the program's answer text. It gets an MCP server that lists no tool, so only
    `text` reaches it. The program has no schema flag, so the shape goes in the system prompt and the caller validates."""
    def refuse(name, arguments):
        raise ValueError("Sin consultas.")
    shaped = system + "\nResponde solo con un objeto JSON, sin texto fuera de él, que cumpla este esquema: " + json.dumps(schema)
    with ToolServer([], refuse) as server:
        raw = run(text, shaped, model, server.url, server.secret, [], timeout=timeout, account=account).strip()
    if raw.startswith("```"):
        raw = raw.strip("`").removeprefix("json").strip()
    return raw
