"""D6: narrow, read-only Gmail intake; idempotency is local, never a mail label."""
import contextlib
import email
import email.policy
import email.utils
from html.parser import HTMLParser
import re

try:
    import capture
    import gmail_alerts as gm
    import pipeline_db as db
except ImportError:
    from tooling import capture, gmail_alerts as gm, pipeline_db as db


def eligible(headers, account):
    addresses = lambda name: [a.lower() for _, a in email.utils.getaddresses([headers.get(name, "")])]
    return (addresses("from") == [account.lower()] and account.lower() in addresses("to")
            and headers.get("subject", "").casefold().startswith("vacante"))


class _Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links, self.text = [], []

    def handle_starttag(self, tag, attrs):
        href = dict(attrs).get("href", "")
        if tag == "a" and href.startswith(("https://", "http://")):
            self.links.append(href)

    def handle_data(self, text):
        self.text.append(text)


def forms(raw, account):
    msg = email.message_from_bytes(raw, policy=email.policy.default)
    if not eligible({k.lower(): str(v) for k, v in msg.items()}, account):
        return []
    subject = str(msg.get("Subject", ""))[len("Vacante"):].strip(" :·-")
    part = msg.get_body(preferencelist=("plain", "html"))
    if part is None:
        return []
    body = part.get_content()
    if part.get_content_type() == "text/html":
        parser = _Links()
        parser.feed(body)
        body = "\n".join(parser.text + parser.links)
    urls = list(dict.fromkeys(x.rstrip(".,;)") for x in re.findall(r"https?://[^\s<>]+", body)))
    if not urls:
        _, title, company = capture.fields(subject)
        return [dict(texto=body, title=title, company=company)]
    return [dict(texto=url + " · " + subject) for url in urls]


def sync(submit, *, keychain=None, http=None, state_path=None, lock=None):
    """Only fetch raw bodies after validating From, To and prefix in metadata.

    submit receives a form through the exact desktop resolve-and-score path.
    The account is re-read from Gmail, not trusted from the local state file.
    Failed messages remain retryable; no raw message/body is stored here.
    """
    if not gm.load_state(state_path).get("connected"):
        return {"captured": 0, "pending": 0}
    lock = lock or contextlib.nullcontext()
    http = http or gm.Http()
    try:
        token = gm.access_token(keychain or gm.Keychain(), http)
    except gm.Revoked as exc:
        gm.mark_reconnect(exc, state_path)
        raise
    status, profile = gm._get(http, token, "profile")
    account = profile.get("emailAddress", "").lower()
    if status != 200 or not re.fullmatch(r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9.-]+", account):
        raise gm.GmailError("No pude verificar la dirección de tu Gmail.")
    with lock:
        con = db.connect()
        try:
            seen = {x[0] for x in con.execute("SELECT message_id FROM captured_mail WHERE account=?", (account,))}
        finally:
            con.close()
    ids = gm._list_query(http, token, f"from:{account} to:{account} subject:Vacante newer_than:30d", None)
    summary = {"captured": 0, "pending": 0}
    for message_id in dict.fromkeys(ids):
        if message_id in seen:
            continue
        status, data = gm._get(http, token, f"messages/{message_id}", format="metadata",
                               metadataHeaders=["From", "To", "Subject"])
        if status != 200:
            raise gm.GmailError(f"messages.get metadata: HTTP {status}")
        headers = {h.get("name", "").lower(): h.get("value", "") for h in data.get("payload", {}).get("headers", [])}
        if not eligible(headers, account):
            continue
        inputs = forms(gm._raw(http, token, message_id), account)
        if not inputs:
            summary["pending"] += 1
            continue
        try:
            for form in inputs:
                submit(form)
        except (ValueError, OSError):
            summary["pending"] += 1
            continue
        with lock:
            con = db.connect()
            con.execute("INSERT OR IGNORE INTO captured_mail(account,message_id) VALUES(?,?)", (account, message_id))
            db.commit_back(con)
        summary["captured"] += len(inputs)
    return summary


def main():
    try:
        from app_core import capture_one
        import triage
    except ImportError:
        from tooling.app_core import capture_one
        from tooling import triage
    # Like daily.sh's other CLI steps, this runs inside scheduled_daily's
    # process lock. Acquiring it again in a child would deadlock the scheduler.
    lock = contextlib.nullcontext()
    profiles, http = triage.load_profiles(), capture.client()
    def submit(form):
        return capture_one(form, profiles, targets_path=capture.discover.TARGETS_PATH,
                           http=http, lock=lock)
    try:
        result = sync(submit, lock=lock)
    except gm.Revoked as exc:
        print(f"Captura por correo: reconecta Gmail en Fuentes ({exc}).")
        return 0
    except gm.GmailError as exc:
        print(f"Captura por correo: {exc}")
        return 1
    print(f"Captura por correo: {result['captured']} vacante(s), {result['pending']} pendiente(s); correo sin cambios.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
