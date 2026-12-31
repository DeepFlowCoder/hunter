"""Page.wait keeps waiting when one of its polls meets a navigation.

Intent source: the reduced-motion tab press test of tests/test_interaction.py failed on main with «Runtime.evaluate:
Inspected target navigated or closed» while go()'s wait polled during the move to /ajustes. A poll that meets a
navigation must keep the wait going until its condition holds or its deadline passes.

Chrome gives that answer to a poll the document being left had received and not answered when the next document
commits. On main it took a poll landing in a moment's gap; here the page being left forces it: it stays busy past the
poll's arrival, starts the move to another site (so the next document commits in another process, without it), and
stays busy until the next document has asked for its stylesheet.
"""
import http.server
import threading
import time

from tests.chrome_pipe import Chrome, Navigated, needs_chrome

pytestmark = needs_chrome
# Longer than Page.wait's 50 ms between polls, so a poll reaches the page while it is busy and before the move starts.
BUSY_BEFORE_THE_MOVE = 0.3
LEAVE = """<!doctype html><title>left</title><script>
function hold(path) { const r = new XMLHttpRequest(); r.open('GET', path, false); r.send(); }
function leave(next) { hold('/busy'); location.href = next; hold('/until-next'); }
</script>"""
NEXT = '<!doctype html><title>next</title><link rel=stylesheet href="/next.css">'


def serve():
    arrived = threading.Event()

    class Pages(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == "/busy":
                time.sleep(BUSY_BEFORE_THE_MOVE)
            elif self.path == "/until-next":
                arrived.wait(10)
            elif self.path == "/next.css":
                arrived.set()
            body = {"/left": LEAVE, "/next": NEXT}.get(self.path, "").encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/css" if self.path.endswith(".css") else "text/html")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Pages)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def test_a_poll_that_meets_a_navigation_keeps_the_wait_going_until_the_next_document_holds(tmp_path, monkeypatch):
    server = serve()
    port = server.server_address[1]
    # localhost is another site than 127.0.0.1, so Chrome commits the next document in another renderer process.
    following = f"http://localhost:{port}/next"
    chrome = Chrome(tmp_path / "profile")
    try:
        page = chrome.open(f"http://127.0.0.1:{port}/left")
        met, ask = [], page.eval

        def watched(expression, context=None, wait=False, gesture=False):
            try:
                return ask(expression, context, wait, gesture)
            except Navigated as error:
                met.append(str(error))
                raise

        page.eval(f"setTimeout(() => leave({following!r}), 0)")
        monkeypatch.setattr(page, "eval", watched)
        page.wait(f"location.href === {following!r} && document.readyState === 'complete'")
        monkeypatch.undo()
        assert met, "no poll met the navigation, so this run did not test the wait"
        assert page.eval("location.href") == following
    finally:
        chrome.close()
        server.shutdown()
