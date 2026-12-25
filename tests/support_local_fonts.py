"""Helpers and fixtures of test_local_fonts.py that other test files share; imported from here, never from the test file."""
import http.client


def fetch(port, path):
    conn = http.client.HTTPConnection('127.0.0.1', port, timeout=10)
    try:
        conn.request('GET', path)
        response = conn.getresponse()
        return response.status, dict(response.getheaders()), response.read()
    finally:
        conn.close()
