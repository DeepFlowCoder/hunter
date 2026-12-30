"""Links that are not LinkedIn are read in full: public redirects, vendor links, model extraction.

Intent: a shared link that is not LinkedIn is read in full and then evaluated by the model. Pages,
vendor payloads and model answers are recorded; nothing reaches the network.
"""
from http.client import parse_headers
import io
import json
import signal
import threading
import time
import urllib.parse

import pytest
import yaml

from tooling import capture, career_sites, discover, page_extract, second_reader as sr
from tests.support_app import wait_reading, _db
from tests.support_role_fit import EVAL, JD, _set_key
from tests import support_role_fit
from tests.support_capture_links import redirecting, B, A

HOSTS = {h: A for h in ("short.example", "go.example", "jobs.example", "a.example", "acme.bamboohr.com",
                        "careers.teamtailor.com", "acme.wd5.myworkdayjobs.com", "apply.workable.com")} | {"careers.example": B}

POSTING = ('<script type="application/ld+json">' + json.dumps({
    "@type": "JobPosting", "title": "Program Manager", "hiringOrganization": {"name": "Fictional Co"},
    "jobLocation": {"address": {"addressLocality": "Remote US"}}, "description": f"<p>{JD}</p>"}) + "</script>")

PAGE = ("<html><nav>Inicio Empleos Contacto</nav><body><header><h1>Program Manager</h1></header>"
        "<p>Fictional Co · Remote US</p>"
        f"<p>{JD}</p><p>Benefits include a learning budget and flexible hours for the whole team, "
        "with a quarterly review of goals and a yearly offsite for everyone.</p>"
        "<div hidden>Secret hidden offer</div><p style='display: none'>Also hidden</p></body></html>")


@pytest.fixture
def web(monkeypatch):
    monkeypatch.setattr(capture.socket, "getaddrinfo",
                        lambda host, *a, **k: [(2, 1, 6, "", (HOSTS[host], 443))])


# ---- transport: the connection uses the address that was checked ----

def test_the_connection_goes_to_the_checked_address_without_resolving_again_or_using_a_proxy(monkeypatch):
    connected = []

    def create(address, timeout):
        connected.append(address)
        raise OSError("recorded: no network")

    monkeypatch.setattr(capture.socket, "create_connection", create)
    monkeypatch.setattr(capture.socket, "getaddrinfo", lambda *a, **k: pytest.fail("resolved a second time"))
    monkeypatch.setenv("http_proxy", "http://127.0.0.1:9")
    monkeypatch.setenv("https_proxy", "http://127.0.0.1:9")
    for url, port in (("http://jobs.example/x", 80), ("https://jobs.example/x", 443)):
        with pytest.raises(OSError):
            capture._request(url, 1, [A])
        assert connected[-1] == (A, port)


class FakeConnection:
    """Stands in for the socket layer: records where each hop connects and answers from recorded pages."""
    opened = []

    def __init__(self, host, addresses, pages):
        self.host, self.addresses, self.pages = host, addresses, pages
        FakeConnection.opened.append((host, addresses))

    def request(self, method, path, headers=None):
        self.path = path

    def getresponse(self):
        status, headers, body = self.pages[(self.host, self.path)]
        return type("R", (), {"status": status, "getheaders": lambda r: list(headers.items()),
                              "read": lambda r, n: body})()

    def close(self):
        pass


def test_every_hop_connects_to_the_addresses_checked_for_that_hop_and_sends_its_own_host(web, monkeypatch):
    pages = {("short.example", "/x"): (302, {"Location": "https://careers.example/y"}, b""),
             ("careers.example", "/y"): (200, {}, b"ok")}
    FakeConnection.opened = []
    monkeypatch.setattr(capture, "_connection",
                        lambda parts, addresses, timeout: FakeConnection(capture._host(parts), addresses, pages))
    assert capture._open("https://short.example/x", 1, hops=3)[2] == b"ok"
    assert FakeConnection.opened == [("short.example", [A]), ("careers.example", [B])]


class FakeSock:
    """A recorded socket: remembers its timeouts, answers one recorded HTTP response."""
    def __init__(self, address, reply=b""):
        self.address, self.reply, self.timeouts, self.sent, self.closed = address, reply, [], b"", False

    def settimeout(self, value): self.timeouts.append(value)
    def sendall(self, data): self.sent += data
    def makefile(self, *a, **k): return io.BytesIO(self.reply)
    def close(self): self.closed = True


def test_the_connection_falls_back_to_the_next_checked_address_and_never_to_an_unchecked_one(monkeypatch):
    tried = []

    def create(address, timeout):
        tried.append(address[0])
        if address[0] == A:
            raise OSError("recorded: unreachable")
        return FakeSock(address[0])

    monkeypatch.setattr(capture.socket, "create_connection", create)
    conn = capture._connection(capture.public_url("http://jobs.example/x"), [A, B], 5)
    conn.connect()
    assert tried == [A, B] and conn.sock.address == B


def test_one_address_cannot_use_the_time_of_the_next_for_tcp_and_tls_together_and_reading_gets_the_full_limit(monkeypatch):
    now, socks = [0.0], []
    tcp, tls = {A: 4, B: 1}, {A: 3, B: 1}  # seconds each step would take

    def spend(cost, limit):
        """A step that obeys its limit: it times out after `limit` seconds, never runs past it."""
        now[0] += min(cost, limit)
        if cost > limit:
            raise TimeoutError("recorded: too slow")

    def create(address, timeout):
        spend(tcp[address[0]], timeout)
        socks.append(FakeSock(address[0]))
        socks[-1].timeouts.append(timeout)  # a real socket is created with the connect timeout
        return socks[-1]

    class Context:
        def wrap_socket(self, sock, server_hostname):
            spend(tls[sock.address], sock.timeouts[-1])
            return sock

    monkeypatch.setattr(capture, "time", type("T", (), {"monotonic": staticmethod(lambda: now[0])}))
    monkeypatch.setattr(capture.socket, "create_connection", create)
    monkeypatch.setattr(capture.ssl, "create_default_context", Context)
    conn = capture._connection(capture.public_url("https://jobs.example/x"), [A, B], 10)
    conn.connect()
    # A: 5 s of share, 4 spent on TCP, so its handshake is held to 1 s and times out; B still fits.
    assert socks[0].timeouts == [5, 1] and socks[0].closed
    assert conn.sock is socks[1] and now[0] == 7 and now[0] <= 10
    assert conn.sock.timeouts[-1] == 10  # reading has the whole limit again


def test_a_failed_tls_handshake_on_one_address_moves_on_to_the_next(monkeypatch):
    wrapped = []

    class Context:
        def wrap_socket(self, sock, server_hostname):
            wrapped.append((sock.address, server_hostname))
            if sock.address == A:
                raise capture.ssl.SSLError("recorded: handshake failed")
            return sock

    socks = []
    monkeypatch.setattr(capture.socket, "create_connection",
                        lambda address, timeout: socks.append(FakeSock(address[0])) or socks[-1])
    monkeypatch.setattr(capture.ssl, "create_default_context", Context)
    conn = capture._connection(capture.public_url("https://jobs.example/x"), [A, B], 5)
    conn.connect()
    assert wrapped == [(A, "jobs.example"), (B, "jobs.example")] and socks[0].closed and conn.sock.address == B


def _sent_host(request):
    return parse_headers(io.BytesIO(request.split(b"\r\n", 1)[1]))["Host"]


@pytest.mark.parametrize("scheme, default, other", [("http", 80, 443), ("https", 443, 80)])
def test_each_hop_reaches_its_own_checked_address_and_sends_its_host_with_a_port_only_off_the_default(
        monkeypatch, scheme, default, other):
    """Intent: a fixed bug, every https link sending Host: name:443. The scheme's default port, named in the link
    or not, stays out of the Host header; the other allowed port is kept."""
    names = {"a.example": B, "go.example": A, "jobs.example": B}
    monkeypatch.setattr(capture.socket, "getaddrinfo",
                        lambda host, *a, **k: [(2, 1, 6, "", (names[host], default))])
    replies = iter([f"HTTP/1.1 302 Found\r\nLocation: {scheme}://go.example:{default}/next\r\nContent-Length: 0\r\n\r\n",
                    f"HTTP/1.1 302 Found\r\nLocation: {scheme}://jobs.example:{other}/last\r\nContent-Length: 0\r\n\r\n",
                    "HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\nok"])
    socks = []

    def create(address, timeout):
        socks.append((address, FakeSock(address[0], next(replies).encode())))
        return socks[-1][1]

    class Context:
        def wrap_socket(self, sock, server_hostname):
            return sock

    monkeypatch.setattr(capture.socket, "create_connection", create)
    monkeypatch.setattr(capture.ssl, "create_default_context", Context)
    assert capture._open(f"{scheme}://a.example/start", 5, hops=3)[2] == b"ok"
    assert [a for a, _ in socks] == [(B, default), (A, default), (B, other)]  # each hop's own checked address, in order
    assert [_sent_host(s.sent) for _, s in socks] == ["a.example", "go.example", f"jobs.example:{other}"]


def test_one_canonical_name_is_vetoed_resolved_and_sent_as_the_host(monkeypatch):
    monkeypatch.setattr(capture.socket, "getaddrinfo", lambda *a, **k: pytest.fail("a LinkedIn name was resolved"))
    for name in ("www.ｌｉｎｋｅｄｉｎ.com", "LINKEDIN.com.", "www.linkedin.com"):
        with pytest.raises(discover.FetchError, match="LinkedIn"):
            capture._check(f"https://{name}/jobs/view/1/")
    asked = []
    monkeypatch.setattr(capture.socket, "getaddrinfo",
                        lambda host, *a, **k: asked.append(host) or [(2, 1, 6, "", (A, 443))])
    parts = capture.public_url("https://jöbs.example/x")
    assert capture._check("https://jöbs.example/x") == [A] and asked == ["xn--jbs-sna.example"]
    assert capture._connection(parts, [A], 1).host == "xn--jbs-sna.example"


# ---- redirects: up to 3 hops, only for the shared page, each public ----

def test_a_link_that_redirects_twice_is_read_from_the_page_it_ends_on(web, monkeypatch, env):
    seen = []
    monkeypatch.setattr(capture, "_request", redirecting({
        "https://short.example/x": (302, {"Location": "/go"}, b""),
        "https://short.example/go": (301, {"location": "https://careers.example/jobs/7"}, b""),
        "https://careers.example/jobs/7": (200, {}, POSTING.encode())}, seen))
    notes = []
    role, route = capture.resolve("https://short.example/x", targets_path=env.targets,
                                  http=capture.client(), notes=notes)
    assert seen == [("https://short.example/x", [A]), ("https://short.example/go", [A]),
                    ("https://careers.example/jobs/7", [B])]
    assert (role.title, role.company, role.url, route) == ("Program Manager", "Fictional Co",
                                                           "https://careers.example/jobs/7", "page")
    assert notes == ["Leí la vacante en careers.example: Program Manager, Fictional Co y 29 palabras."]


@pytest.mark.parametrize("target", ["http://127.0.0.1/admin", "https://www.linkedin.com/jobs/view/1/"])
def test_a_hop_to_a_private_or_linkedin_address_is_refused_before_any_request_to_it(monkeypatch, target):
    seen = []
    monkeypatch.setattr(capture.socket, "getaddrinfo", lambda host, *a, **k: [
        (2, 1, 6, "", ("127.0.0.1" if host == "127.0.0.1" else A, 443))])
    monkeypatch.setattr(capture, "_request", redirecting({
        "https://short.example/x": (302, {"Location": target}, b"")}, seen))
    with pytest.raises(discover.FetchError):
        capture._open("https://short.example/x", 1, hops=3)
    assert seen == [("https://short.example/x", [A])]


def test_a_fourth_redirect_is_refused(web, monkeypatch):
    seen = []
    hops = {f"https://a.example/{i}": (302, {"Location": f"/{i + 1}"}, b"") for i in range(5)}
    monkeypatch.setattr(capture, "_request", redirecting(hops, seen))
    with pytest.raises(discover.FetchError, match="redirecciones"):
        capture._open("https://a.example/0", 1, hops=3)
    assert [u for u, _ in seen] == [f"https://a.example/{i}" for i in range(4)]


def test_only_the_shared_page_follows_redirects_not_board_or_ats_queries(web, monkeypatch):
    seen = []
    monkeypatch.setattr(capture, "_request", redirecting({
        "https://a.example/0": (302, {"Location": "https://a.example/1"}, b""),
        "https://a.example/1": (200, {}, b"moved")}, seen))
    with pytest.raises(discover.FetchError, match="HTTP 302"):
        capture.client().get_text("https://a.example/0")
    assert [u for u, _ in seen] == ["https://a.example/0"]
    http = capture.client()
    assert http.page("https://a.example/0") == "moved" and http.final_url == "https://a.example/1"
    with pytest.raises(discover.FetchError, match="HTTP 302"):
        http.get_text("https://a.example/0")  # `page` does not leave the client following redirects


def test_a_redirect_to_a_known_vendor_is_read_with_that_vendors_contract(web, monkeypatch, env):
    seen = []
    detail = "https://acme.bamboohr.com/careers/41/detail"
    monkeypatch.setattr(capture, "_request", redirecting({
        "https://go.example/b": (302, {"Location": "https://acme.bamboohr.com/careers/41"}, b""),
        "https://acme.bamboohr.com/careers/41": (200, {}, b"<html>app shell</html>"),
        detail: (200, {}, json.dumps(BAMBOO).encode())}, seen))
    role, route = capture.resolve("https://go.example/b", targets_path=env.targets, http=capture.client())
    assert (role.title, route, role.external_id) == ("Operations Lead", "own-site", "41")
    assert seen[-1][0] == detail


def test_a_vendor_contract_that_fails_falls_back_to_the_page(web, monkeypatch, env):
    seen = []
    monkeypatch.setattr(capture, "_request", redirecting({
        "https://careers.teamtailor.com/jobs.rss": (200, {}, b"<rss><channel>not closed"),
        "https://careers.teamtailor.com/jobs/5-delivery-lead": (200, {}, POSTING.encode())}, seen))
    role, _ = capture.resolve("https://careers.teamtailor.com/jobs/5-delivery-lead", targets_path=env.targets,
                              http=capture.client())
    assert role.title == "Program Manager" and role.company == "Fictional Co"
    assert [u for u, _ in seen] == ["https://careers.teamtailor.com/jobs.rss",
                                    "https://careers.teamtailor.com/jobs/5-delivery-lead"]


# ---- vendor links: one detail request, never a search ----

BAMBOO = {"result": {"jobOpening": {
    "jobOpeningShareUrl": "https://acme.bamboohr.com/careers/41", "jobOpeningName": "Operations Lead",
    "jobOpeningStatus": "Open", "description": f"<p>{JD}</p>", "location": {"city": "Mexico City"},
    "isRemote": False, "datePosted": "2026-12-01"}}}
WORKDAY = {"jobPostingInfo": {"jobReqId": "JR-9", "title": "Process Analyst", "jobDescription": f"<p>{JD}</p>",
                              "location": "Mexico City", "country": {"descriptor": "Mexico"}}}
TEAMTAILOR = f"""<?xml version="1.0"?><rss version="2.0" xmlns:tt="https://teamtailor.com/locations"><channel>
<title>Acme Talent</title>
<item><title>Other role</title><guid>9</guid><link>https://careers.teamtailor.com/jobs/9-other</link>
<description>{JD}</description><tt:locations/></item>
<item><title>Delivery Lead</title><guid>5</guid><link>https://careers.teamtailor.com/jobs/5-delivery-lead</link>
<description>&lt;p&gt;{JD}&lt;/p&gt;</description><tt:locations><tt:location><tt:city>Madrid</tt:city>
<tt:country>Spain</tt:country></tt:location></tt:locations></item></channel></rss>"""
EIGHTFOLD = {"status": 200, "data": {"id": "77", "name": "Solutions Manager", "locations": ["Madrid, Spain"],
                                     "jobDescription": f"<p>{JD}</p>", "workLocationOption": "remote"}}


def one(url, payloads, company=""):
    seen = []

    def opener(u, timeout):
        seen.append(u)
        body = payloads[u]
        return 200, {}, body.encode() if isinstance(body, str) else json.dumps(body).encode()

    return career_sites.fetch_one(discover.PoliteClient(opener=opener, sleep=lambda s: None), url, company), seen


def test_bamboohr_link_reads_that_posting_only():
    role, seen = one("https://acme.bamboohr.com/careers/41?source=x",
                     {"https://acme.bamboohr.com/careers/41/detail": BAMBOO})
    assert (role.title, role.external_id, role.location) == ("Operations Lead", "41", "Mexico City")
    assert seen == ["https://acme.bamboohr.com/careers/41/detail"] and role.company == "Acme"
    assert role.description == JD


WD_URL = "https://acme.wd5.myworkdayjobs.com/en-US/Careers/job/Mexico-City/Process-Analyst_JR-9"
WD_DETAIL = "https://acme.wd5.myworkdayjobs.com/wday/cxs/acme/Careers/job/Mexico-City/Process-Analyst_JR-9"


def test_workday_link_reads_the_detail_path_of_its_site_with_locale_and_apply_suffix():
    role, seen = one(WD_URL + "/apply", {WD_DETAIL: WORKDAY})
    assert seen == [WD_DETAIL] and (role.title, role.external_id) == ("Process Analyst", "JR-9")
    assert role.description == JD


CAPITAL_ONE = ("https://capitalone.wd12.myworkdayjobs.com/en-US/Capital_One/job/Mexico-City-Mexico/"
               "Senior-Manager--Strategy---Operations_R1007760")
CAPITAL_ONE_DETAIL = ("https://capitalone.wd12.myworkdayjobs.com/wday/cxs/capitalone/Capital_One/job/Mexico-City-Mexico/"
                      "Senior-Manager--Strategy---Operations_R1007760")
CAPITAL_ONE_PAYLOAD = {"jobPostingInfo": {**WORKDAY["jobPostingInfo"], "jobReqId": "R1007760"}}


@pytest.mark.parametrize("step", ["autofillWithResume", "applyManually", "useMyLastApplication"])
def test_plus_reads_the_posting_behind_a_workday_application_step_link(step):
    """Workday answered HTTP 422 to the detail request made with the application step left in the path."""
    role, seen = one(f"{CAPITAL_ONE}/apply/{step}", {CAPITAL_ONE_DETAIL: CAPITAL_ONE_PAYLOAD})
    assert seen == [CAPITAL_ONE_DETAIL] and role.external_id == "R1007760" and role.description == JD


@pytest.mark.parametrize("tail", ["/apply/contact", "/apply/autofillWithResume/more"])
def test_a_workday_path_that_continues_after_apply_is_not_read_as_the_posting(tail):
    with pytest.raises(discover.FetchError):  # the posting's own detail is on offer, yet it is never the one asked for
        one(CAPITAL_ONE + tail, {CAPITAL_ONE_DETAIL: CAPITAL_ONE_PAYLOAD})


def test_plus_reads_the_application_page_links_of_teamtailor_and_eightfold():
    feed = {"https://careers.teamtailor.com/jobs.rss": TEAMTAILOR}
    role, _ = one("https://careers.teamtailor.com/en/jobs/5-delivery-lead/applications/new", feed)
    assert (role.title, role.external_id) == ("Delivery Lead", "5")
    detail = "https://acme.eightfold.ai/api/pcsx/position_details?position_id=77&domain=acme.com"
    role, _ = one("https://acme.eightfold.ai/careers/job/77/apply?domain=acme.com", {detail: EIGHTFOLD})
    assert (role.title, role.external_id) == ("Solutions Manager", "77")


def test_lever_and_ashby_application_links_name_the_same_posting_as_their_posting_links():
    for base in ("https://jobs.lever.co/samplecorp/0a1b2c3d", "https://jobs.ashbyhq.com/demoorg/5c1e"):
        suffix = "/application" if "ashby" in base else "/apply"
        assert capture.route(base + suffix) == capture.route(base) and capture.route(base)[0] in ("lever", "ashby")


def test_plus_reads_a_workable_application_page_from_the_page_itself(web, monkeypatch, env):
    url = "https://apply.workable.com/exampleco/j/ABC123DEF4/apply/"
    monkeypatch.setattr(capture, "_request", redirecting({url: (200, {}, POSTING.encode())}, []))
    role, route = capture.resolve(url, targets_path=env.targets, http=capture.client())
    assert (role.title, role.company, route) == ("Program Manager", "Fictional Co", "page")


def test_workday_payload_for_another_requisition_than_the_link_is_refused():
    other = {"jobPostingInfo": {**WORKDAY["jobPostingInfo"], "jobReqId": "JR-10"}}
    with pytest.raises(discover.FetchError, match="identity"):
        one(WD_URL, {WD_DETAIL: other})


def test_teamtailor_link_picks_its_posting_from_the_public_feed_and_names_the_published_company():
    feed = {"https://careers.teamtailor.com/jobs.rss": TEAMTAILOR}
    role, seen = one("https://careers.teamtailor.com/en/jobs/5-delivery-lead", feed)
    assert (role.title, role.external_id, role.company) == ("Delivery Lead", "5", "Acme Talent") and len(seen) == 1
    assert role.description == JD
    assert one("https://careers.teamtailor.com/jobs/5-delivery-lead", feed, "Hinted Co")[0].company == "Hinted Co"


def test_eightfold_link_reads_the_position_detail_and_keeps_the_domain_an_unregistered_tenant_needs():
    detail = "https://acme.eightfold.ai/api/pcsx/position_details?position_id=77&domain=acme.com"
    role, seen = one("https://acme.eightfold.ai/careers/job/77?domain=acme.com", {detail: EIGHTFOLD})
    assert seen == [detail]
    assert (role.title, role.external_id) == ("Solutions Manager", "77") and role.description == JD
    assert role.url == "https://acme.eightfold.ai/careers/job/77?domain=acme.com"
    assert career_sites.parse_url(role.url)[:2] == ("eightfold", ("acme.eightfold.ai", "acme.com"))


def test_links_that_are_not_a_vendor_posting_or_a_custom_domain_are_not_read_as_one():
    assert career_sites.fetch_one(None, "https://acme.bamboohr.com/careers") is None
    assert career_sites.fetch_one(None, "https://acme.bamboohr.com.evil.example/careers/41") is None
    assert career_sites.fetch_one(None, "https://acme.wd5.myworkdayjobs.com/Careers") is None


# ---- no structured data: the model points, Hunter keeps only what is on the page ----

GOOD = {"title": "Program Manager", "company": "Fictional Co", "location": "Remote US",
        "start": "We are hiring a Program Manager", "end": "answer support tickets on weekends"}


class Pointing:
    def __init__(self, answer_):
        self.answer = answer_

    def ask(self, text, names, **kw):
        return page_extract._validate(json.dumps(self.answer), names)


def extract(answer_):
    return lambda html: page_extract.read(html, Pointing(answer_))


def read(answer_, html=PAGE):
    return page_extract.read(html, Pointing(answer_))


def test_extraction_keeps_the_fields_and_cuts_the_description_between_the_quotes(web, monkeypatch, env):
    monkeypatch.setattr(capture, "_request", redirecting({"https://jobs.example/p/1": (200, {}, PAGE.encode())}, []))
    notes = []
    role, _ = capture.resolve("https://jobs.example/p/1", targets_path=env.targets, http=capture.client(),
                              extract=extract(GOOD), notes=notes)
    assert (role.title, role.company, role.location) == ("Program Manager", "Fictional Co", "Remote US")
    assert role.description == JD[JD.index("We are hiring"):JD.index("on weekends") + len("on weekends")]
    assert notes and notes[0].startswith("Leí la vacante en jobs.example: Program Manager, Fictional Co y ")


def test_an_invented_title_is_dropped_and_a_valid_cut_still_stands():
    found, why = read({**GOOD, "title": "Chief Happiness Officer"})
    assert (found["title"], found["company"], why) == ("", "Fictional Co", "")
    assert found["description"].startswith("We are hiring")


@pytest.mark.parametrize("change", [
    {"end": "and a four day work week"},   # a final quote that is not on the page
    {"start": "Program Manager"},          # repeated: the heading and the body
    {"end": "weekends"},                   # repeated inside the description's own text
])
def test_a_missing_or_repeated_quote_leaves_the_description_out_even_with_valid_title_and_company(change):
    html = PAGE.replace("<p>Fictional Co", "<p>weekends · Fictional Co", 1)
    found, why = read({**GOOD, **change}, html)
    assert found["description"] == "" and why == "cut"
    assert (found["title"], found["company"]) == ("Program Manager", "Fictional Co")


def test_a_field_must_be_on_the_page_as_written_and_as_whole_words():
    found, _ = read({**GOOD, "title": "Program Manage", "company": "fictional co", "location": "Remote"})
    assert (found["title"], found["company"]) == ("", "")
    assert found["location"] == "Remote"


def test_the_model_sees_what_a_visitor_sees_header_included_hidden_and_navigation_left_out():
    text = page_extract.page_text(PAGE)
    assert text.splitlines()[0] == "Program Manager" and "Fictional Co · Remote US" in text  # the header's title stays
    for unseen in ("Inicio", "Secret hidden offer", "Also hidden"):
        assert unseen not in text
    assert page_extract.page_text("<nav>Menu</nav><style>p{}</style><script>var x=1</script><p>Real text</p>") == "Real text"


def test_a_short_page_is_not_called_javascript_but_a_shell_is():
    short = "<p>Program Manager at Fictional Co in Remote US. Apply by email to hr@example.test today.</p>"
    assert len(page_extract.page_text(short)) >= page_extract.MIN_PAGE
    assert read(GOOD, short)[1] == "cut"
    assert read(GOOD, "<p>Closed.</p>") == ({}, "short")
    shell = "<html><body><div id=root></div><script>window.app = 'x'.repeat(5000)</script></body></html>"
    assert read(GOOD, shell) == ({}, "js")
    noscript = "<body><noscript>You need to enable JavaScript to run this app.</noscript><script src=a.js></script>"
    assert read(GOOD, noscript) == ({}, "js")
    closed = "<body><p>Position closed.</p><script>dataLayer.push({page: 'job'})</script></body>"
    assert read(GOOD, closed) == ({}, "short")
    for lookalike in ('<div data-id="root"></div>', '<div id="rooted"></div>', '<span id="root"></span>'):
        assert read(GOOD, f"<body><p>Closed.</p>{lookalike}<script>dataLayer.push(1)</script></body>")[1] == "short"


def test_a_page_that_needs_javascript_says_so_and_asks_for_the_paste(web, monkeypatch, env):
    shell = b"<html><body><div id=root></div><script>window.app = 'x'.repeat(5000)</script></body></html>"
    monkeypatch.setattr(capture, "_request", redirecting({"https://jobs.example/p/2": (200, {}, shell)}, []))
    with pytest.raises(capture.NeedsMore, match="JavaScript"):
        capture.resolve("https://jobs.example/p/2", targets_path=env.targets, http=capture.client(),
                        extract=extract(GOOD))


def test_an_unconfirmed_description_is_never_saved_and_the_form_keeps_what_the_page_gave(web, monkeypatch, env):
    monkeypatch.setattr(capture, "_request", redirecting({"https://jobs.example/p/1": (200, {}, PAGE.encode())}, []))
    with pytest.raises(capture.NeedsMore, match="tal cual") as caught:
        capture.resolve("https://jobs.example/p/1", targets_path=env.targets, http=capture.client(),
                        extract=extract({**GOOD, "end": "and a four day work week"}))
    assert caught.value.found == {"title": "Program Manager", "company": "Fictional Co",
                                  "location": "Remote US", "jd": ""}


def test_hinted_title_and_company_do_not_let_an_unconfirmed_description_through(web, monkeypatch, env):
    monkeypatch.setattr(capture, "_request", redirecting({"https://jobs.example/p/1": (200, {}, PAGE.encode())}, []))
    with pytest.raises(capture.NeedsMore, match="tal cual"):
        capture.resolve("https://jobs.example/p/1", title="PM", company="Fictional Co", targets_path=env.targets,
                        http=capture.client(), extract=extract({**GOOD, "end": "and a four day work week"}))


def test_a_jobposting_without_a_description_gets_it_from_the_page_through_the_model(web, monkeypatch, env):
    bare = POSTING.replace(f"<p>{JD}</p>", "")
    page = PAGE.replace("<html>", "<html>" + bare)
    monkeypatch.setattr(capture, "_request", redirecting({"https://jobs.example/p/1": (200, {}, page.encode())}, []))
    role, _ = capture.resolve("https://jobs.example/p/1", targets_path=env.targets, http=capture.client(),
                              extract=extract(GOOD))
    assert role.title == "Program Manager" and role.description.startswith("We are hiring a Program Manager")
    assert role.description.endswith("answer support tickets on weekends")


def test_a_reader_that_returns_an_empty_description_opens_the_form_with_what_it_found(web, monkeypatch, env):
    empty = {"result": {"jobOpening": {**BAMBOO["result"]["jobOpening"], "description": "<p> </p>"}}}
    monkeypatch.setattr(capture, "_request", redirecting({
        "https://acme.bamboohr.com/careers/41/detail": (200, {}, json.dumps(empty).encode())}, []))
    with pytest.raises(capture.NeedsMore, match="descripción") as caught:
        capture.resolve("https://acme.bamboohr.com/careers/41", targets_path=env.targets, http=capture.client())
    assert caught.value.found["title"] == "Operations Lead" and caught.value.found["jd"] == ""


def test_a_jobposting_without_a_description_is_not_saved_when_the_model_is_off(web, monkeypatch, env):
    page = PAGE.replace("<html>", "<html>" + POSTING.replace(f"<p>{JD}</p>", ""))
    monkeypatch.setattr(capture, "_request", redirecting({"https://jobs.example/p/1": (200, {}, page.encode())}, []))
    with pytest.raises(capture.NeedsMore) as caught:
        capture.resolve("https://jobs.example/p/1", targets_path=env.targets, http=capture.client())
    assert caught.value.found["title"] == "Program Manager" and caught.value.found["jd"] == ""


def test_a_posting_without_a_title_opens_the_form_with_its_description(web, monkeypatch, env):
    page = PAGE.replace("<html>", "<html>" + POSTING.replace('"title": "Program Manager"', '"title": ""'))
    monkeypatch.setattr(capture, "_request", redirecting({"https://jobs.example/p/1": (200, {}, page.encode())}, []))
    with pytest.raises(capture.NeedsMore) as caught:
        capture.resolve("https://jobs.example/p/1", targets_path=env.targets, http=capture.client())
    assert caught.value.found["title"] == "" and caught.value.found["jd"].startswith("We are hiring")


def test_a_vendor_result_without_a_company_opens_the_form_with_what_it_has(web, monkeypatch, env):
    monkeypatch.setattr(capture, "_request", redirecting({
        "https://acme.bamboohr.com/careers/41/detail": (200, {}, json.dumps(BAMBOO).encode())}, []))
    real = career_sites.fetch_one

    def unnamed(*args):
        role = real(*args)
        role.company = ""
        return role

    monkeypatch.setattr(career_sites, "fetch_one", unnamed)
    with pytest.raises(capture.NeedsMore) as caught:
        capture.resolve("https://acme.bamboohr.com/careers/41", targets_path=env.targets, http=capture.client())
    assert caught.value.found["title"] == "Operations Lead" and caught.value.found["company"] == ""
    assert caught.value.found["jd"]


def test_a_page_that_answers_without_vacancy_data_is_not_saved_from_typed_fields_when_the_model_is_off(web, monkeypatch, env):
    monkeypatch.setattr(capture, "_request", redirecting({
        "https://jobs.example/p/4": (200, {}, b"<html><body><p>Welcome to our careers page, apply by mail.</p></body></html>")}, []))
    with pytest.raises(capture.NeedsMore, match="sin el modelo") as caught:
        capture.resolve("https://jobs.example/p/4", title="Program Manager", company="Fictional Co",
                        targets_path=env.targets, http=capture.client())
    assert caught.value.found["title"] == "Program Manager"


def test_a_network_failure_still_saves_the_typed_fields_as_before(web, monkeypatch, env):
    def down(url, timeout, addresses):
        raise OSError("recorded: no route")

    monkeypatch.setattr(capture, "_request", down)
    role, _ = capture.resolve("https://jobs.example/p/4", title="Program Manager", company="Fictional Co",
                              targets_path=env.targets, http=capture.client())
    assert (role.title, role.company, role.description) == ("Program Manager", "Fictional Co", "")


def test_a_short_static_page_gets_the_neutral_paste_message_not_the_javascript_one(web, monkeypatch, env):
    monkeypatch.setattr(capture, "_request", redirecting({
        "https://jobs.example/p/3": (200, {}, b"<html><body><p>Position closed.</p></body></html>")}, []))
    with pytest.raises(capture.NeedsMore) as caught:
        capture.resolve("https://jobs.example/p/3", targets_path=env.targets, http=capture.client(),
                        extract=extract(GOOD))
    assert "muy poco texto" in str(caught.value) and "JavaScript" not in str(caught.value)


# ---- no model reading: the page's own title fills Puesto and Empresa for the person to review ----
# Intent: a walk-through with invented data pasted the link of a page titled «Analista de Operaciones - Empresa
# Inventada» with no model key; the form came back with Puesto and Empresa empty although the title holds both.

PAGINA = ("<html><body><header><a href=/>Empresa Inventada</a></header><main><h1>Analista de Operaciones</h1>"
          "<p>Monterrey, Nuevo León · Híbrido</p><p>Buscamos una persona analista de operaciones que mida los "
          "procesos de atención, arme tableros semanales con SQL y proponga mejoras con logística y finanzas.</p>"
          "<p>Requisitos: tres años en operaciones, SQL intermedio y buena comunicación escrita.</p></main></body></html>")


def titled(title, body=PAGINA):
    return body.replace("<html>", f"<html><head><title>{title}</title></head>", 1)


class Silent:
    """No key, no budget or no answer: the caller gives nothing back."""

    def ask(self, text, names, **kw):
        return None


@pytest.mark.parametrize("title, url, expected", [
    ("Analista de Operaciones - Empresa Inventada", "https://empleo.ejemplo.org/v/1",
     {"title": "Analista de Operaciones", "company": "Empresa Inventada"}),
    ("Empresa Inventada | Analista de Operaciones", "https://www.empresainventada.com/v/1",  # the site names itself first
     {"title": "Analista de Operaciones", "company": "Empresa Inventada"}),
    ("Analista de Operaciones | Empresa Inventada Careers", "https://jobs.example/p/1",
     {"title": "Analista de Operaciones", "company": "Empresa Inventada"}),
    ("Senior Analyst at Fictional Co", "https://jobs.example/p/1", {"title": "Senior Analyst", "company": "Fictional Co"}),
    ("Analista &amp; Datos \u2014 Telefónica", "https://www.telefonica.com/v/1",
     {"title": "Analista & Datos", "company": "Telefónica"}),
    ("Analista de Operaciones - Monterrey - Empresa Inventada", "https://jobs.example/p/1", {}),  # which is the company?
    ("Empleos - Empresa Inventada", "https://jobs.example/p/1", {}),
    ("Careers at Fictional Co", "https://jobs.example/p/1", {}),
    ("Analista de Operaciones", "https://jobs.example/p/1", {}),
])
def test_the_page_title_gives_puesto_and_empresa_only_when_it_holds_exactly_one_of_each(title, url, expected):
    assert capture.title_fields(titled(title), url) == expected


def test_the_page_title_is_the_documents_own_not_a_picture_label_a_comment_or_a_script_string():
    # Intent: the title reader keeps the rule that an <svg>'s <title> is a picture's label, and ignores titles that
    # sit in a comment or a script, while it reads the entities and inner tags of the real one.
    page = ("<!-- <title>Viejo - Otra</title> --><svg><title>Logo - Marca</title></svg>"
            "<script>var t = '<title>Script - Falso</title>';</script>"
            "<title>Analista &amp; Datos - <b>Empresa</b> Inventada</title><title>Segundo - Otro</title>")
    assert capture.title_fields(f"<html><head>{page}</head></html>", "https://jobs.example/p/1") == \
        {"title": "Analista & Datos", "company": "Empresa Inventada"}


@pytest.mark.parametrize("hostile", ["<title" * 200_000, "<title>" * 200_000, "<!--" * 200_000])
def test_the_page_title_is_read_in_linear_time(hostile):
    # Same CPU timer as the deeply nested page below: a search for <title>…</title> would rescan the rest of a
    # 1.4 MB page from every unclosed tag and run for hours.
    def over_limit(signum, frame):
        raise AssertionError("reading the page title used more than 3 s of CPU")

    previous = signal.signal(signal.SIGPROF, over_limit)
    signal.setitimer(signal.ITIMER_PROF, 3)
    try:
        found = capture.title_fields(hostile, "https://jobs.example/p/1")
    finally:
        signal.setitimer(signal.ITIMER_PROF, 0)
        signal.signal(signal.SIGPROF, previous)
    assert found == {}


@pytest.mark.parametrize("model, reason", [(None, "sin el modelo"),
                                           (lambda html: page_extract.read(html, Silent()), "con el modelo")])
def test_with_no_model_reading_the_form_gets_puesto_and_empresa_from_the_page_title(web, monkeypatch, env, model, reason):
    page = titled("Analista de Operaciones - Empresa Inventada")
    monkeypatch.setattr(capture, "_request", redirecting({"https://jobs.example/p/1": (200, {}, page.encode())}, []))
    with pytest.raises(capture.NeedsMore) as caught:
        capture.resolve("https://jobs.example/p/1", targets_path=env.targets, http=capture.client(), extract=model)
    assert caught.value.found == {"title": "Analista de Operaciones", "company": "Empresa Inventada", "location": "", "jd": ""}
    assert reason in str(caught.value) and "completa el puesto y la empresa" not in str(caught.value)
    assert str(caught.value).endswith("Llené «Puesto» y «Empresa» con el título de la página: revísalos.")


def test_the_page_title_never_completes_a_role_on_its_own(web, monkeypatch, env):
    untitled = POSTING.replace('"title": "Program Manager", "hiringOrganization": {"name": "Fictional Co"}, ', "")
    page = titled("Program Manager - Fictional Co", PAGE.replace("<html>", "<html>" + untitled))
    monkeypatch.setattr(capture, "_request", redirecting({"https://jobs.example/p/1": (200, {}, page.encode())}, []))
    with pytest.raises(capture.NeedsMore, match="con el título de la página") as caught:
        capture.resolve("https://jobs.example/p/1", targets_path=env.targets, http=capture.client())
    assert (caught.value.found["title"], caught.value.found["company"]) == ("Program Manager", "Fictional Co")
    assert caught.value.found["jd"].startswith("We are hiring")  # the posting's own description, kept for the form


@pytest.mark.parametrize("typed, model", [
    ({"title": "Program Manager", "company": "Fictional Co"}, None),
    ({}, extract({**GOOD, "end": "and a four day work week"})),  # verified title and company, unconfirmed description
])
def test_typed_or_verified_puesto_and_empresa_win_over_the_page_title(web, monkeypatch, env, typed, model):
    page = titled("Program Manager, Operations - Fictional Company", PAGE)
    monkeypatch.setattr(capture, "_request", redirecting({"https://jobs.example/p/1": (200, {}, page.encode())}, []))
    with pytest.raises(capture.NeedsMore) as caught:
        capture.resolve("https://jobs.example/p/1", targets_path=env.targets, http=capture.client(), extract=model, **typed)
    assert (caught.value.found["title"], caught.value.found["company"]) == ("Program Manager", "Fictional Co")
    assert "título de la página" not in str(caught.value)


def test_a_deeply_nested_page_is_read_in_linear_time():
    # The 3 s are this process's CPU time (ITIMER_PROF), not the wall clock: on a busy Mac the wall clock
    # also counts other programs' turns. The timer also stops a parser that scans the open elements on every
    # tag at 3 s; at this depth it would otherwise run for about 20 minutes.
    def over_limit(signum, frame):
        raise AssertionError("reading the page used more than 3 s of CPU")

    previous = signal.signal(signal.SIGPROF, over_limit)
    signal.setitimer(signal.ITIMER_PROF, 3)
    try:
        text = page_extract.page_text("<div>" * 100_000 + "Hello" + "</span>" * 100_000 + "</div>" * 100_000)
    finally:
        signal.setitimer(signal.ITIMER_PROF, 0)
        signal.signal(signal.SIGPROF, previous)
    assert text == "Hello"


# ---- the app: a shared link is read in the background, saved with rules, and evaluated ----

def _model(running, stub_credential_store):
    sr.set_laboratory(True)
    (running.profiles / "test.yaml").write_text(yaml.safe_dump(support_role_fit.profile()), encoding="utf-8")
    _set_key(stub_credential_store)
    sr.key_saved("anthropic")
    running.app.capture_client_factory = capture.client


def _until(b, path, text):
    for _ in range(200):
        page = b.get(path)[2]
        if text in page:
            return page
        time.sleep(.05)
    raise AssertionError(f"{text!r} never showed on {path}")


def _opened(b, hdrs):
    """The page a background capture ends on: /claude answers while it works, then redirects."""
    assert hdrs["Location"] == "/claude"
    for _ in range(200):
        status, h, _ = b.get("/claude")
        if status == 303:
            return h["Location"]
        time.sleep(.05)
    raise AssertionError("the capture never finished")


def _score(running, key):
    return _db(running, "SELECT score FROM opportunities WHERE key=?", (key,))[0][0]


def test_a_shared_link_is_read_in_the_background_and_its_evaluation_is_applied_after_a_slow_model(
        running, stub_credential_store, monkeypatch):
    _model(running, stub_credential_store)
    b = running.browser
    monkeypatch.setattr(capture, "_check", lambda url: [A])
    monkeypatch.setattr(capture, "_request", redirecting({
        "https://jobs.example/p/1": (302, {"Location": "https://jobs.example/p/1/"}, b""),
        "https://jobs.example/p/1/": (200, {}, PAGE.encode())}, []))
    hold_extraction, hold_reading, sent, timeouts, held = threading.Event(), threading.Event(), [], [], []

    def api(text, key, **kw):
        extraction = kw["schema"] is page_extract.SCHEMA
        sent.append(text)
        timeouts.append(kw["timeout"])
        entered = time.monotonic()
        assert (hold_extraction if extraction else hold_reading).wait(10)
        time.sleep(max(0.0, 3.2 - (time.monotonic() - entered)))  # every answer takes over the old 3 s cut
        held.append(time.monotonic() - entered)
        kw["usage"].update({"input_tokens": 900, "output_tokens": 100})
        return json.dumps(GOOD if extraction else EVAL)

    monkeypatch.setattr(sr.coach, "call_api", api)

    t0 = time.monotonic()
    status, hdrs, _ = b.post("/capturar", {"csrf": b.csrf("/capturar"), "texto": "https://jobs.example/p/1"})
    assert status == 303 and hdrs["Location"] == "/claude" and time.monotonic() - t0 < 2  # extraction still held
    assert "Leyendo el enlace…" in b.get("/claude")[2]
    hold_extraction.set()
    vacante = _opened(b, hdrs)
    assert vacante.startswith("/vacante?k=")
    key = urllib.parse.unquote(vacante.split("k=", 1)[1])
    rules_score = _score(running, key)
    page = b.get(vacante)[2]
    assert "Leí la vacante en jobs.example: Program Manager, Fictional Co" in page
    assert "Leyendo la descripción…" in page and "Leída por Claude" not in page
    hold_reading.set()
    wait_reading(b)
    assert "Leída por Claude · hoy" in _until(b, vacante, "Leída por Claude")
    for _ in range(100):  # the reading's own result is saved after its label shows
        if _score(running, key) != rules_score:
            break
        time.sleep(0.05)
    assert (rules_score, _score(running, key)) == (67, 58)  # rules 67; the evaluation's 57.5, saved
    # extraction saw the visible page, not the hidden text; the reading saw the verified description
    assert "Program Manager" in sent[0] and "Secret hidden offer" not in sent[0] and "Inicio" not in sent[0]
    assert "We are hiring a Program Manager" in sent[1] and "Benefits include" not in sent[1]
    assert len(held) == 2 and all(h >= 3.2 for h in held)  # both calls outlasted the old limit and still applied
    assert all(t > 3 for t in timeouts)  # neither call has the old 3 s limit


def test_a_link_whose_description_cannot_be_confirmed_reopens_the_form_with_the_extracted_fields_and_saves_nothing(
        running, stub_credential_store, monkeypatch):
    _model(running, stub_credential_store)
    b = running.browser
    monkeypatch.setattr(capture, "_check", lambda url: [A])
    monkeypatch.setattr(capture, "_request", redirecting({"https://jobs.example/p/1": (200, {}, PAGE.encode())}, []))

    def api(text, key, **kw):
        kw["usage"].update({"input_tokens": 900, "output_tokens": 100})
        return json.dumps({**GOOD, "end": "and a four day work week"})

    monkeypatch.setattr(sr.coach, "call_api", api)
    before = _db(running, "SELECT COUNT(*) FROM opportunities")
    status, hdrs, _ = b.post("/capturar", {"csrf": b.csrf("/capturar"), "texto": "https://jobs.example/p/1"})
    assert _opened(b, hdrs) == "/capturar"
    page = b.get("/capturar")[2]
    assert "tal cual aparece" in page and "https://jobs.example/p/1" in page
    assert 'value="Program Manager"' in page and 'value="Fictional Co"' in page  # from the page, not typed
    assert _db(running, "SELECT COUNT(*) FROM opportunities") == before


def test_a_failed_link_reopens_the_form_with_the_text_and_what_was_found_and_saves_nothing(running, monkeypatch):
    b = running.browser
    monkeypatch.setattr(capture, "_check", lambda url: [A])
    shell = b"<html><body><div id=root></div><script>window.app=1</script></body></html>"
    monkeypatch.setattr(capture, "_request", redirecting({"https://jobs.example/p/2": (200, {}, shell)}, []))
    running.app.capture_client_factory = capture.client
    before = _db(running, "SELECT COUNT(*) FROM opportunities")
    status, hdrs, _ = b.post("/capturar", {"csrf": b.csrf("/capturar"), "texto": "https://jobs.example/p/2",
                                           "company": "Fictional Co"})
    assert _opened(b, hdrs) == "/capturar"
    page = b.get("/capturar")[2]
    assert "la página no trae texto de vacante" in page and "https://jobs.example/p/2" in page and "Fictional Co" in page
    assert _db(running, "SELECT COUNT(*) FROM opportunities") == before


# ---- a page the model could not read: the form names what stopped it ----
# Intent: the owner's ask that with no key and no usable model the screens say why nothing reads, instead of the
# old «sin clave, sin presupuesto o sin respuesta», which named three causes for one that happened.

def test_a_page_the_model_could_not_read_names_the_one_reason_that_stopped_it(running, stub_credential_store, monkeypatch):
    b = running.browser
    monkeypatch.setattr(capture, "_check", lambda url: [A])
    monkeypatch.setattr(capture, "_request", redirecting({"https://jobs.example/p/1": (200, {}, PAGE.encode())}, []))
    running.app.capture_client_factory = capture.client

    def sent():
        status, hdrs, _ = b.post("/capturar", {"csrf": b.csrf("/capturar"), "texto": "https://jobs.example/p/1"})
        assert _opened(b, hdrs) == "/capturar"
        return b.get("/capturar")[2]

    lead = "No pude leer la página con el modelo. "
    assert lead + "Falta tu clave de Anthropic en el Llavero. Pega la descripción" in sent()

    _set_key(stub_credential_store)
    sr.key_saved("anthropic")
    sr.set_daily_budget(0)
    assert lead + "El tope diario de gasto ya se usó. Pega la descripción" in sent()

    sr.set_daily_budget(1)

    def refused(text, key, **kw):
        raise sr.coach.APIError("http", "invalid x-api-key", status=401, error_type="authentication_error")

    monkeypatch.setattr(sr.coach, "call_api", refused)
    assert lead + "Anthropic rechazó la clave. Revisa tu clave en el Llavero. Pega la descripción" in sent()

    sr.set_selection("calificacion", "claude_plan", "sonnet")
    assert lead + "Tu plan de Claude está en pausa: Hunter no puede comprobar" in sent()


# ---- the app: with no key, Mandar vacante shows the page title's Puesto and Empresa (intent at «no model reading») ----

def test_with_no_key_mandar_vacante_reopens_with_puesto_and_empresa_from_the_page_title_and_saves_nothing(
        running, monkeypatch):
    b = running.browser
    monkeypatch.setattr(capture, "_check", lambda url: [A])
    page = titled("Analista de Operaciones - Empresa Inventada")
    monkeypatch.setattr(capture, "_request", redirecting({"https://jobs.example/p/5": (200, {}, page.encode())}, []))
    running.app.capture_client_factory = capture.client
    before = _db(running, "SELECT COUNT(*) FROM opportunities")
    status, hdrs, _ = b.post("/capturar", {"csrf": b.csrf("/capturar"), "texto": "https://jobs.example/p/5"})
    assert _opened(b, hdrs) == "/capturar"
    form = b.get("/capturar")[2]
    assert 'value="Analista de Operaciones"' in form and 'value="Empresa Inventada"' in form
    assert "Llené «Puesto» y «Empresa» con el título de la página" in form
    assert _db(running, "SELECT COUNT(*) FROM opportunities") == before
