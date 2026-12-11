"""Hunter serves only its two bundled fonts, without external requests."""
import http.client
from pathlib import Path

from tests.test_app import running  # noqa: F401
from tests.test_discover import env  # noqa: F401


def fetch(port, path):
    conn = http.client.HTTPConnection('127.0.0.1', port, timeout=10)
    try:
        conn.request('GET', path)
        response = conn.getresponse()
        return response.status, dict(response.getheaders()), response.read()
    finally:
        conn.close()


def test_approved_fonts_are_local_and_other_paths_are_rejected(running):
    font_dir = Path(__file__).resolve().parents[1] / 'tooling' / 'fonts'
    for name in ('spacegrotesk-latin.woff2', 'jetbrainsmono-normal-latin.woff2'):
        status, headers, body = fetch(running.app.port, '/assets/fonts/' + name)
        assert status == 200
        assert headers['Content-Type'] == 'font/woff2'
        assert headers['Cache-Control'] == 'public, max-age=31536000'
        assert body.startswith(b'wOF2')
        assert body == (font_dir / name).read_bytes()
    for path in ('/assets/fonts/other.woff2', '/assets/fonts/../app.py',
                 '/assets/fonts/%2e%2e/app.py', '/assets/fonts/OFL.txt'):
        status, _, _ = fetch(running.app.port, path)
        assert status == 404
    status, headers, _ = running.browser.get('/decidir')
    assert status == 200
    assert "font-src 'self'" in headers['Content-Security-Policy']
