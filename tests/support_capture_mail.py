"""Helpers of test_capture_mail.py that other test files share; imported from here, never from the test file."""
import base64
from email.message import EmailMessage
import json
import urllib.parse

from tests.support_gmail_alerts import FakeGoogle


ACCOUNT = "test.person@example.com"


def message(subject="Vacante Senior Program Manager, Operations at Example Co", sender=ACCOUNT, to=ACCOUNT, html=False):
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = sender, to, subject
    if html:
        msg.set_content('<p>Una vacante</p><a href="https://job-boards.greenhouse.io/exampleco/jobs/4001001">Ver</a>', subtype="html")
    else:
        msg.set_content("https://job-boards.greenhouse.io/exampleco/jobs/4001001")
    return msg


class MailGoogle(FakeGoogle):
    def __init__(self, messages):
        super().__init__()
        self.mail = messages
        self.mail_calls = []

    def __call__(self, method, url, headers, body, timeout):
        u = urllib.parse.urlsplit(url)
        q = urllib.parse.parse_qs(u.query)
        if u.path.endswith("/messages"):
            assert method == "GET"
            assert q["q"] == [f"from:{ACCOUNT} to:{ACCOUNT} subject:Vacante newer_than:30d"]
            self.mail_calls.append((method, u.path, q))
            return 200, json.dumps({"messages": [{"id": i} for i in self.mail]}).encode()
        if "/messages/" in u.path:
            assert method == "GET"
            self.mail_calls.append((method, u.path, q))
            msg = self.mail[u.path.rsplit("/", 1)[-1]]
            if q.get("format") == ["metadata"]:
                assert set(q["metadataHeaders"]) == {"From", "To", "Subject"}
                result = {"payload": {"headers": [{"name": k, "value": str(v)} for k, v in msg.items()]}}
            else:
                result = {"raw": base64.urlsafe_b64encode(msg.as_bytes()).decode()}
            return 200, json.dumps(result).encode()
        return super().__call__(method, url, headers, body, timeout)
