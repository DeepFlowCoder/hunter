#!/usr/bin/env python3
"""
gmail_alerts.py — read your LinkedIn job-alert emails from Gmail, read-only.

  - OAuth code flow with PKCE, scope gmail.readonly ONLY: the token cannot
    send, delete, move or label mail. A Desktop-app credential comes back to
    the Mac's loopback address only; a Web-application one ("web") also to the
    addresses registered with Google, which lets a paired phone connect through
    the Mac's tailnet https address (docs/gmail.md).
    A grant that comes back with any other scope is refused and not stored.
  - Only alert mail is read in full: each message's From header is checked
    before its body is downloaded. With the replies hook (mail_replies.py,
    D3), mail from pipeline companies and ATS senders that is about an
    application is also classified — and only its resulting state (reply /
    rejection / invite + time, and an interview or deadline day it names) is
    kept.
  - Secrets live in the macOS Keychain (service "job-search-as-a-process.gmail":
    client id, client secret, refresh token), written and read with the
    system `security` tool. Never in a file, never in the repo, never printed.
    The access token lives in memory for one run.
  - Incremental: after the first read, only messages added since the stored
    Gmail history id are looked at. An expired or dropped history id (a
    reconnect) falls back to a query for everything since the last good read,
    or the last `--days` days, whichever is longer; non-alert mail is listed a
    page at a time with no 200-message cap.
  - Bodies are parsed in memory by linkedin_alerts and never written to disk.

data/gmail_state.json (gitignored) keeps only non-secret state: connected,
account address, label, history id, last read and its counts, and which kind
of credential the Keychain keeps (`client_kind`). The app's
"Fuentes" screen reads that file, never the Keychain.

One-time Google Cloud setup: docs/gmail.md.

CLI:
  python3 -m tooling.gmail_alerts connect --client-json PATH   # one time; opens the browser
  python3 -m tooling.gmail_alerts sync [--days 14] [--label NAME] [--dry-run] [--json] [--if-connected]
  python3 -m tooling.gmail_alerts status
  python3 -m tooling.gmail_alerts disconnect
"""
import os
import re
import sys
import json
import base64
import contextlib
import hashlib
import secrets
import argparse
import datetime
import subprocess
import threading
import urllib.error
import urllib.parse
import urllib.request
import http.server as http_server
import email.utils

from tooling import discover
from tooling import linkedin_alerts
from tooling import pipeline_db
from tooling import state_file

SCOPE = "https://www.googleapis.com/auth/gmail.readonly"
AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
API = "https://gmail.googleapis.com/gmail/v1/users/me"
ALLOWED_HOSTS = {"accounts.google.com", "oauth2.googleapis.com", "gmail.googleapis.com"}
SENDER = linkedin_alerts.SENDER
KEYCHAIN_SERVICE = "job-search-as-a-process.gmail"
KEYCHAIN_TIMEOUT = 30  # seconds: a locked Keychain waits on a system dialog; never wait forever
STATE_PATH = os.environ.get("GMAIL_STATE") or os.path.join(discover.ROOT, "data", "gmail_state.json")
DEFAULT_DAYS = 14
TIMEOUT = 30.0
MAX_MESSAGES = 200  # alert messages listed by the first-read / fallback query
MAX_REREAD = 5000  # all mail listed to be read again after a gap; a mailbox that busy is a sign of something else

_SECRET_RX = re.compile(r"^[A-Za-z0-9._~+/=-]{1,4096}$")
_NAME_RX = re.compile(r"^[A-Za-z0-9._@-]{1,128}$")  # a Keychain service or account name
_LINE_MAX = 4000  # bytes of one `security -i` command line, under its 4096-byte line buffer


class GmailError(Exception):
    pass


class NotConnected(GmailError):
    pass


class Revoked(NotConnected):
    """Google revoked or expired the refresh token. A project left in "Testing"
    gets this every 7 days: an expected state that asks for a reconnect, not a crash."""


# ---------- Keychain ----------
class Keychain:
    """Generic passwords in the login Keychain, via the system `security` tool.

    `binary` is looked up on PATH, so tests put a stub `security` first.
    A secret never sits on a command line, where the same user's `ps` could read it: `set` hands the add command
    to `security -i` on its standard input and reads the value back. The items stay created by /usr/bin/security,
    which is what lets the window program's `busqueda --apns` read the APNs key with the same tool (Apns.swift)
    without a Keychain prompt after each update of its ad hoc signed binary.
    """

    def __init__(self, service=KEYCHAIN_SERVICE, binary="security", run=subprocess.run):
        self.service, self.binary, self._run = service, binary, run

    def _call(self, args, stdin=None):
        # A locked Keychain can wait on a system dialog forever; a timeout keeps the error the
        # caller already knows how to show instead of freezing whoever asked for the key.
        try:
            return self._run(args, capture_output=True, text=True, timeout=KEYCHAIN_TIMEOUT,
                             **({"input": stdin} if stdin is not None else {}))
        except subprocess.TimeoutExpired:
            raise GmailError("Keychain timed out (a locked Keychain?)") from None

    def get(self, account):
        r = self._call([self.binary, "find-generic-password", "-s", self.service, "-a", account, "-w"])
        if r.returncode == 44:
            return None
        if r.returncode != 0:
            raise GmailError(f"Keychain read failed (security exit {r.returncode})")
        return r.stdout.rstrip("\n") or None

    def set(self, account, secret):
        if not _SECRET_RX.match(secret or ""):
            raise GmailError(f"refusing to store an unexpected {account} value")
        if not (_NAME_RX.match(self.service) and _NAME_RX.match(account)):
            raise GmailError("refusing an unexpected Keychain item name")
        # `security -i` splits each line like a shell and reads lines of at most 4096 bytes (security.c's
        # MAX_LINE_LEN), so a longer command would be cut, and quotes or spaces would end a word: both regexes keep
        # every value free of them, and a line past the ceiling is refused instead of stored cut.
        line = f'add-generic-password -U -s "{self.service}" -a "{account}" -w "{secret}"\n'
        if len(line.encode()) > _LINE_MAX:
            raise GmailError(f"refusing to store a {account} value too long for the Keychain tool")
        r = self._call([self.binary, "-i"], stdin=line)
        if r.returncode != 0:
            raise GmailError(f"Keychain write failed (security exit {r.returncode})")
        if self.get(account) != secret:
            raise GmailError("Keychain write did not keep the value")

    def delete(self, account):
        r = self._call([self.binary, "delete-generic-password", "-s", self.service, "-a", account])
        return r.returncode == 0


# ---------- HTTP (Google hosts only) ----------
def _urllib_request(method, url, headers, body, timeout):
    req = urllib.request.Request(url, data=body, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read() if hasattr(e, "read") else b""


class Http:
    """JSON over HTTPS to the three Google hosts, nothing else. `opener` is injectable."""

    def __init__(self, opener=None, timeout=TIMEOUT):
        self.opener, self.timeout = opener or _urllib_request, timeout

    def call(self, method, url, *, token=None, form=None):
        if urllib.parse.urlsplit(url).hostname not in ALLOWED_HOSTS:
            raise GmailError(f"refused: {url} is not a Google OAuth/Gmail endpoint")
        headers = {"Accept": "application/json", "User-Agent": discover.USER_AGENT}
        body = None
        if token:
            headers["Authorization"] = f"Bearer {token}"
        if form is not None:
            body = urllib.parse.urlencode(form).encode()
            headers["Content-Type"] = "application/x-www-form-urlencoded"
        try:
            status, data = self.opener(method, url, headers, body, self.timeout)
        except (urllib.error.URLError, OSError) as e:
            raise GmailError(f"network error: {e}") from e
        try:
            payload = json.loads(data or b"{}")
        except ValueError:
            payload = {}
        return status, payload


# ---------- client credentials ----------
WEB = "web"  # a Web-application credential: Google returns to the exact addresses registered with it


def read_client_json(text):
    """The client file Google lets you download -> (client_id, client_secret, kind).

    `kind` is "installed" (Desktop app) or WEB (Web application)."""
    try:
        data = json.loads(text)
    except ValueError as e:
        raise GmailError("that is not the JSON file Google gave you") from e
    kind = next((k for k in ("installed", WEB) if isinstance(data, dict) and isinstance(data.get(k), dict)), None)
    if kind is None:
        raise GmailError('no "installed" or "web" block: download the JSON of a "Desktop app" or "Web application" client')
    block = data[kind]
    cid, csecret = block.get("client_id") or "", block.get("client_secret") or ""
    if not cid.endswith(".apps.googleusercontent.com") or not csecret:
        raise GmailError("the client JSON has no client_id/client_secret")
    return cid, csecret, kind


def store_client(keychain, client_json_text, state_path=None):
    """Keep the credential. Google ties a refresh token to the client that got it, so a different client (a
    Personal-mode one replacing a project left in Testing, or a Web-application one for the phone) also forgets the old
    token: Gmail waits to be connected."""
    cid, csecret, kind = read_client_json(client_json_text)
    other = keychain.get("client_id") not in (None, cid)
    keychain.set("client_id", cid)
    keychain.set("client_secret", csecret)
    if other:
        keychain.delete("refresh_token")
    state = load_state_for_write(state_path)
    state["client_saved"] = True  # lets the app show the next step without reading the Keychain
    state["client_kind"] = kind  # whether a phone can connect too (is_web), also read without the Keychain
    if other:
        state.update({"connected": False, "needs_reconnect": False, "history_id": "", "error": ""})
    save_state(state, state_path)
    return cid


def is_web(state):
    """Whether the kept credential is a Web-application one, whose sign-in may come back to the phone's address."""
    return state.get("client_kind") == WEB


def _client(keychain):
    cid, csecret = keychain.get("client_id"), keychain.get("client_secret")
    if not (cid and csecret):
        raise NotConnected("no OAuth client in the Keychain yet (see docs/gmail.md)")
    return cid, csecret


# ---------- OAuth (code flow + PKCE) ----------
def begin_auth(keychain, redirect_uri):
    """-> (auth_url, pending). `pending` stays in memory until the redirect comes back."""
    cid, _ = _client(keychain)
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    state = secrets.token_urlsafe(24)
    url = AUTH_URL + "?" + urllib.parse.urlencode({
        "client_id": cid, "redirect_uri": redirect_uri, "response_type": "code",
        "scope": SCOPE, "access_type": "offline", "prompt": "consent", "state": state,
        "code_challenge": challenge, "code_challenge_method": "S256"})
    return url, {"state": state, "verifier": verifier, "redirect_uri": redirect_uri}


def finish_auth(keychain, pending, params, *, http=None, state_path=None):
    """Exchange the redirect's code for a refresh token and keep it in the Keychain.

    `params` is the redirect's query (dict of str). Refuses a wrong state, an
    error, or a grant broader than gmail.readonly. -> the account's address.
    """
    http = http or Http()
    if not pending or not secrets.compare_digest(params.get("state") or "", pending["state"]):
        raise GmailError("the sign-in answer does not match this request; start again")
    if params.get("error"):
        raise GmailError(f"Google said: {params['error']}")
    if not params.get("code"):
        raise GmailError("Google sent no authorization code")
    cid, csecret = _client(keychain)
    status, tok = http.call("POST", TOKEN_URL, form={
        "code": params["code"], "client_id": cid, "client_secret": csecret,
        "redirect_uri": pending["redirect_uri"], "grant_type": "authorization_code",
        "code_verifier": pending["verifier"]})
    if status != 200 or not tok.get("access_token"):
        raise GmailError(f"token exchange failed: {tok.get('error') or status}")
    granted = set((tok.get("scope") or "").split())
    if granted != {SCOPE}:
        raise GmailError("Google granted a different permission than read-only Gmail; nothing stored")
    if not tok.get("refresh_token"):
        raise GmailError("Google sent no refresh token; remove the app's access in your Google account and retry")
    keychain.set("refresh_token", tok["refresh_token"])
    status, prof = http.call("GET", f"{API}/profile", token=tok["access_token"])
    address = prof.get("emailAddress", "") if status == 200 else ""
    state = load_state_for_write(state_path)
    state.update({"connected": True, "email": address, "connected_at": _now(), "error": "",
                  "history_id": "", "needs_reconnect": False, "recheck": True})
    save_state(state, state_path)
    return address


def connect_cli(keychain, client_json_text=None, *, http=None, open_browser=None, timeout=300,
                state_path=None, out=sys.stdout):
    """CLI flow: a one-shot loopback server on 127.0.0.1 catches Google's redirect."""
    if client_json_text:
        store_client(keychain, client_json_text, state_path)
    if is_web(shown_state(state_path)):
        # A Web-application credential accepts only the exact addresses registered with it, and this server's port is
        # a new one each time.
        raise GmailError('a "Web application" credential connects from the app: Fuentes -> Gmail -> Conectar Gmail')
    got = {}
    done = threading.Event()

    class Handler(http_server.BaseHTTPRequestHandler):
        def do_GET(self):
            q = urllib.parse.urlsplit(self.path)
            if q.path != "/":
                self.send_error(404)
                return
            got.update({k: v[0] for k, v in urllib.parse.parse_qs(q.query).items()})
            body = "Listo. Puedes cerrar esta pestaña y volver a la terminal.".encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            done.set()

        def log_message(self, *a):
            pass

    srv = http_server.HTTPServer(("127.0.0.1", 0), Handler)
    try:
        redirect = f"http://127.0.0.1:{srv.server_address[1]}/"
        url, pending = begin_auth(keychain, redirect)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        print("Opening your browser to sign in to Google (read-only Gmail)...", file=out)
        if open_browser is None:
            import webbrowser
            open_browser = webbrowser.open
        open_browser(url)
        if not done.wait(timeout):
            raise GmailError("no answer from the browser in time; run connect again")
    finally:
        srv.shutdown()
        srv.server_close()
    return finish_auth(keychain, pending, got, http=http, state_path=state_path)


def disconnect(keychain, state_path=None):
    """Forget the refresh token (Keychain) and mark the state disconnected."""
    keychain.delete("refresh_token")
    state = load_state_for_write(state_path)
    state.update({"connected": False, "needs_reconnect": False, "history_id": "", "error": ""})
    save_state(state, state_path)


# ---------- state (non-secret) ----------
def load_state(path=None):
    """The Gmail state; a missing file is empty, an unreadable one raises state_file.Unreadable."""
    return state_file.read(path or STATE_PATH, {})


def load_state_for_write(path=None):
    """The Gmail state for a write path: a file that fails to parse is moved aside and a fresh one starts."""
    return state_file.read_for_write(path or STATE_PATH, {})


def shown_state(path=None):
    """The state for a read-only page: an unreadable file shows as disconnected instead of failing."""
    try:
        return load_state(path)
    except state_file.Unreadable:
        return {}


def save_state(state, path=None):
    state_file.write(path or STATE_PATH, json.dumps(state, ensure_ascii=False, indent=2, sort_keys=True))


def mark_reconnect(error, state_path=None):
    """Record a revoked grant so the app asks for a one-click reconnect.

    The label and account stay; the history id is dropped like on any reconnect.
    """
    state = load_state_for_write(state_path)
    state.update({"connected": False, "needs_reconnect": True, "history_id": "",
                  "error": str(error), "last_attempt": _now()})
    save_state(state, state_path)


def _now():
    return datetime.datetime.now().isoformat(timespec="seconds")


# ---------- reading ----------
def access_token(keychain, http):
    refresh = keychain.get("refresh_token")
    if not refresh:
        raise NotConnected("Gmail is not connected")
    cid, csecret = _client(keychain)
    status, tok = http.call("POST", TOKEN_URL, form={
        "client_id": cid, "client_secret": csecret, "refresh_token": refresh,
        "grant_type": "refresh_token"})
    if status in (400, 401) and tok.get("error") == "invalid_grant":
        raise Revoked("Google revoked or expired the access; connect Gmail again")
    if status != 200 or not tok.get("access_token"):
        raise GmailError(f"token refresh failed: {tok.get('error') or status}")
    return tok["access_token"]


def _get(http, token, path, **params):
    url = f"{API}/{path}" + ("?" + urllib.parse.urlencode(params, doseq=True) if params else "")
    return http.call("GET", url, token=token)


def label_id(http, token, name):
    status, data = _get(http, token, "labels")
    if status != 200:
        raise GmailError(f"labels: HTTP {status}")
    for lab in data.get("labels") or []:
        if (lab.get("name") or "").lower() == name.lower():
            return lab["id"]
    raise GmailError(f"no Gmail label named '{name}'")


def _list_query(http, token, query, label, cap=MAX_MESSAGES):
    ids, page = [], None
    while len(ids) < cap:
        params = {"q": query, "maxResults": 100}
        if label:
            params["labelIds"] = label
        if page:
            params["pageToken"] = page
        status, data = _get(http, token, "messages", **params)
        if status != 200:
            raise GmailError(f"messages.list: HTTP {status}")
        ids += [m["id"] for m in data.get("messages") or []]
        page = data.get("nextPageToken")
        if not page:
            break
    return ids[:cap]


def _list_history(http, token, start, label):
    """-> (message ids added since `start`, newest history id) or None if `start` expired.

    Not capped: without a label this lists ALL new mail, and only the From
    check decides which bodies are read. Capping here could skip an alert
    while the history id moves past it.
    """
    ids, page, newest = [], None, start
    while True:
        params = {"startHistoryId": start, "historyTypes": "messageAdded", "maxResults": 500}
        if label:
            params["labelId"] = label
        if page:
            params["pageToken"] = page
        status, data = _get(http, token, "history", **params)
        if status == 404:
            return None
        if status != 200:
            raise GmailError(f"history.list: HTTP {status}")
        newest = data.get("historyId") or newest
        for h in data.get("history") or []:
            ids += [a["message"]["id"] for a in h.get("messagesAdded") or [] if a.get("message")]
        page = data.get("nextPageToken")
        if not page:
            return list(dict.fromkeys(ids)), newest


def since_query(state, days, now=None):
    """The Gmail window of a read with no history to continue: the last `days` days, or since the last good read
    (a day earlier, for the clock's slack) when that is longer, so the gap a revoked grant left is read too."""
    try:
        last = datetime.datetime.fromisoformat(state.get("last_sync") or "").timestamp()
    except ValueError:
        return f"newer_than:{int(days)}d"
    start = min(last - 86400, (now or datetime.datetime.now()).timestamp() - int(days) * 86400)
    return f"after:{int(start)}"


def _from_of(http, token, msg_id):
    """-> the lowercase From address, or None when the message vanished."""
    status, data = _get(http, token, f"messages/{msg_id}", format="metadata", metadataHeaders="From")
    if status == 404:
        return None  # deleted since it was listed
    if status != 200:
        raise GmailError(f"messages.get metadata: HTTP {status}")
    frm = next((h.get("value", "") for h in (data.get("payload") or {}).get("headers") or []
                if (h.get("name") or "").lower() == "from"), "")
    return email.utils.parseaddr(frm)[1].lower()


def _meta_of(http, token, msg_id):
    """The lowercase Subject and Date headers of one message, or None when it vanished. Metadata only: no body."""
    status, data = _get(http, token, f"messages/{msg_id}", format="metadata",
                        metadataHeaders=["Subject", "Date"])
    if status == 404:
        return None
    if status != 200:
        raise GmailError(f"messages.get metadata: HTTP {status}")
    headers = {str(h.get("name") or "").lower(): str(h.get("value") or "")
               for h in (data.get("payload") or {}).get("headers") or []}
    return {k: headers.get(k, "") for k in ("subject", "date")}


def _raw(http, token, msg_id):
    raw = raw_or_none(http, token, msg_id)
    if raw is None:
        raise GmailError("messages.get raw: HTTP 404")
    return raw


def raw_or_none(http, token, msg_id):
    """One message's raw bytes, None when it was deleted since."""
    status, data = _get(http, token, f"messages/{msg_id}", format="raw")
    if status == 404:
        return None
    if status != 200 or not data.get("raw"):
        raise GmailError(f"messages.get raw: HTTP {status}")
    raw = data["raw"]
    return base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4))


def fetch_message(keychain, msg_id, *, http=None):
    """One message's raw bytes, read once and on request (ofertas.py); never part of a sync."""
    http = http or Http()
    return _raw(http, access_token(keychain, http), msg_id)


# What only a connect, a disconnect, a label change or another read changes. A read saves its history id only while
# these are as it found them: otherwise it would undo the person's change or take the other read's place.
CONNECTION = ("connected", "needs_reconnect", "email", "connected_at", "label", "history_id")


def fetch_alerts(keychain, state, *, http=None, days=DEFAULT_DAYS, label=None, on_other=None):
    """New messages since the last read of `state`. -> (alert raws, other events, the read's connection fields).

    Bodies are downloaded only for the LinkedIn alert sender. For every other
    sender, `on_other(msg_id, from_addr, fetch_raw, fetch_meta)` decides
    (mail_replies, mail_recruiters): company mail fetches the body only for
    pipeline companies and ATS senders; recruiter mail reads only metadata
    headers, plus the body only when the «correo» model reader is on (`mail_llm`). Only the resulting state is kept. The optional Gmail label narrows
    the first-read alert query; incremental history always covers the whole
    mailbox so company replies are seen regardless of labels. The history id
    only advances after the caller ingests, so a failed run re-reads the same
    mail next time.
    """
    http = http or Http()
    token = access_token(keychain, http)
    label = label if label is not None else state.get("label") or ""
    lid = label_id(http, token, label) if label else None
    listed = None
    if state.get("history_id"):
        listed = _list_history(http, token, state["history_id"], None)
    if listed is None:
        status, prof = _get(http, token, "profile")
        if status != 200:
            raise GmailError(f"profile: HTTP {status}")
        window = since_query(state, days)
        ids = _list_query(http, token, f"from:{SENDER} {window}", lid)
        if on_other:  # first read also scans recent mail for pipeline senders, with no cap on how much
            ids += [i for i in _list_query(http, token, window, None, MAX_REREAD) if i not in ids]
        listed = (ids, prof.get("historyId") or "")
    ids, newest = listed
    raws, events = [], []
    for msg_id in ids:
        frm = _from_of(http, token, msg_id)
        if frm is None:
            continue
        if frm == SENDER:
            raws.append(_raw(http, token, msg_id))
        elif on_other is not None:
            event = on_other(msg_id, frm, lambda mid=msg_id: _raw(http, token, mid),
                             lambda mid=msg_id: _meta_of(http, token, mid))
            if event:
                events.append(event)
    return raws, events, {"connected": True, "label": label, "history_id": str(newest or ""), "error": ""}


def sync(keychain=None, *, http=None, client=None, days=DEFAULT_DAYS, label=None, today=None,
         dry_run=False, targets_path=None, state_path=None, lock=None, on_other=None, recheck=None):
    """Read new alerts from Gmail and ingest their jobs. -> summary dict.

    The history id only advances after the jobs are ingested, so a failed run
    re-reads the same mail next time instead of losing it. `on_other` (see
    fetch_alerts) handles non-LinkedIn senders; summary["mail_events"] lists
    the states it recorded. `lock` (the app's, or the daily step's own) covers
    only the state reads and writes and the ingest; Gmail is read without it. A dry run writes nothing, not
    the state either. `recheck` (mail_replies.Recheck) judges the stored events again, before any new mail is read,
    when the rules or the grant changed since they were judged: summary["rechecked"] holds its counts.
    """
    keychain = keychain or Keychain()
    lock = lock or contextlib.nullcontext()
    with lock:
        begun = shown_state(state_path) if dry_run else load_state_for_write(state_path)
    try:
        rechecked = None
        if recheck is not None and recheck.needed(begun):
            # First, so new mail is linked against events the current rules filed, never against old wrong ones.
            http = http or Http()
            token = access_token(keychain, http)
            rechecked = recheck.run(lambda msg_id: raw_or_none(http, token, msg_id), dry_run=dry_run)
        raws, events, read = fetch_alerts(keychain, begun, http=http, days=days, label=label, on_other=on_other)
    except Revoked as e:
        if not dry_run:
            with lock:
                mark_reconnect(e, state_path)
        raise
    except NotConnected as e:
        if not dry_run:
            with lock:
                st = load_state_for_write(state_path)
                if st.get("connected"):
                    st.update({"connected": False, "error": str(e)})
                    save_state(st, state_path)
        raise
    except GmailError as e:
        if not dry_run:
            with lock:
                st = load_state_for_write(state_path)
                st.update({"error": str(e), "last_attempt": _now()})
                save_state(st, state_path)
        raise
    summary = linkedin_alerts.run(raws, targets_path=targets_path, client=client, today=today,
                                  dry_run=dry_run, lock=lock)
    summary["mail_events"] = events
    if not dry_run:
        with lock:
            state = load_state_for_write(state_path)
            if all(state.get(k) == begun.get(k) for k in CONNECTION):
                state.update(read)
            state.update({"last_sync": _now(), "last_messages": len(raws),
                          "last_new": len(summary["new"])})
            save_state(state, state_path)
    if recheck is not None and rechecked is not None:
        summary["rechecked"] = rechecked
        if not dry_run:
            with lock:
                state = load_state_for_write(state_path)
                recheck.done(state)
                save_state(state, state_path)
    return summary


def clear_model_reread(state_path=None):
    """Forget the pending re-read of stored mail with the model: the person turned the model off, so nothing waits for it."""
    st = load_state_for_write(state_path)
    if st.pop("model_reread", None):
        save_state(st, state_path)


def mail_handlers(state_path=None, *, lock=None, dry_run=False, model=None):
    """The non-alert mail callbacks from the Fuentes switches in the state, shared by the app and the CLI.

    When recruiter reading is on and its rules mark is missing on an existing connection, under `lock` clear
    history_id and set the mark before the read, so that first read looks back over recent mail once. A dry run
    writes nothing. -> (on_other, recheck): the company reader and its recheck are None when the company-mail
    switch is off or the pipeline has no company; the recruiter callback is None when its switch is off, and
    `on_other` is None when neither callback exists. `model` is the factory of the run's model reader
    (`mail_llm.reader`, called with the lock) that the app and `mail_sync` pass in; it is never imported here, which
    would join `mail_llm` to this module's import cycle. A dry run never reads with a model.
    """
    from tooling import mail_recruiters, mail_replies
    lock = lock or contextlib.nullcontext()
    with lock:
        if dry_run:
            st = shown_state(state_path)
        else:
            st = load_state_for_write(state_path)
            if (st.get("connected") and mail_recruiters.reads(st)
                    and st.get("recruiter_rules") != mail_recruiters.VERSION):
                st["history_id"] = ""
                st["recruiter_rules"] = mail_recruiters.VERSION
                save_state(st, state_path)
    reads_company, reads_recruiters = mail_replies.reads_company_mail(st), mail_recruiters.reads(st)
    reader = model(lock=lock) if model and (reads_company or reads_recruiters) and not dry_run else None
    company = mail_replies.handler(lock=lock, dry_run=dry_run, reader=reader) if reads_company else None
    recruiter = mail_recruiters.handler(lock=lock, dry_run=dry_run, reader=reader) if reads_recruiters else None
    on_other = mail_recruiters.router(company=company, recruiter=recruiter)
    # The model reads the stored process mail once after it is turned on; the mark stays until a recheck's reader has read it.
    recheck = mail_replies.Recheck(lock=lock, reader=reader if st.get(mail_replies.MODEL_REREAD) else None) if company else None
    return on_other, recheck


def main(argv=None, *, model=None):
    ap = argparse.ArgumentParser(prog="gmail_alerts.py",
                                 description="Read LinkedIn job-alert emails from Gmail (read-only).")
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("connect", help="one-time sign-in; opens the browser")
    c.add_argument("--client-json", help="the Desktop-app client JSON downloaded from Google Cloud "
                   "(stored in the Keychain; delete the file afterwards)")
    s = sub.add_parser("sync", help="read new alert emails and ingest their jobs")
    s.add_argument("--days", type=int, default=DEFAULT_DAYS, help="first read / fallback window in days")
    s.add_argument("--label", help="only read alerts under this Gmail label (remembered)")
    s.add_argument("--replies", action="store_true",
                   help="also detect replies, rejections and invites from pipeline companies "
                        "and ATS senders, and recruiter messages copied by LinkedIn to Gmail "
                        "into «¿Es una oportunidad?» decisions, unless their Fuentes switches are off")
    s.add_argument("--targets", help="targets YAML (default: data/targets.yaml)")
    s.add_argument("--dry-run", action="store_true", help="read and resolve, but write nothing")
    s.add_argument("--json", action="store_true")
    s.add_argument("--if-connected", action="store_true",
                   help="do nothing (exit 0) unless Gmail was connected on this Mac")
    sub.add_parser("status", help="show the non-secret connection state")
    sub.add_parser("disconnect", help="forget the Gmail token (Keychain) on this Mac")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "connect":
            text = None
            if a.client_json:
                with open(a.client_json, encoding="utf-8") as f:
                    text = f.read()
            address = connect_cli(Keychain(), text)
            print(f"connected: {address or 'Gmail'} (read-only). "
                  + (f"You can now delete {a.client_json}." if a.client_json else ""))
        elif a.cmd == "sync":
            lock = pipeline_db.lock()  # the daily step runs beside the app: its state and ingest wait for each other
            with lock:
                st = load_state_for_write()
            if a.if_connected and st.get("needs_reconnect"):
                print("gmail: reconnect needed (open the app: Fuentes → Reconecta Gmail); skipped", file=sys.stderr)
                return 0
            if a.if_connected and not st.get("connected"):
                return 0
            on_other = recheck = None
            if a.replies:
                on_other, recheck = mail_handlers(lock=lock, dry_run=a.dry_run, model=model)
            summary = sync(days=a.days, label=a.label, targets_path=a.targets, dry_run=a.dry_run,
                           lock=lock, on_other=on_other, recheck=recheck)
            if a.json:
                print(json.dumps(summary, ensure_ascii=False, indent=2, default=str))
            else:
                linkedin_alerts.print_summary(summary)
                for e in summary.get("mail_events") or []:
                    print(f"mail: {e.get('company') or 'reclutador'}: {e['kind']}")
                if summary.get("rechecked"):
                    print("mail: stored events judged again: "
                          + ", ".join(f"{k} {v}" for k, v in summary["rechecked"].items()))
        elif a.cmd == "status":
            st = load_state()
            print(json.dumps({k: st.get(k) for k in ("connected", "needs_reconnect", "email", "label", "last_sync",
                                                    "last_messages", "last_new", "error")},
                             ensure_ascii=False, indent=2))
        elif a.cmd == "disconnect":
            disconnect(Keychain())
            print("disconnected: the Gmail token was removed from the Keychain")
    except Revoked as e:
        # Recorded in the state by sync(); the app shows the reconnect prompt.
        print(f"gmail: reconnect needed: {e} (open the app: Fuentes → Reconecta Gmail)", file=sys.stderr)
        return 0 if a.cmd == "sync" else 3
    except state_file.Unreadable as e:
        print(f"gmail: {e}", file=sys.stderr)
        return 1
    except NotConnected as e:
        print(f"gmail: not connected: {e}", file=sys.stderr)
        return 3
    except GmailError as e:
        print(f"gmail: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
