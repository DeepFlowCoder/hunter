"""Helpers and fixtures of test_providers.py that other test files share; imported from here, never from the test file."""
import io
import json


KEY = "synthetic-test-credential"


class Store:
    def __init__(self, key=KEY):
        self.key = key

    def get(self, account):
        return self.key


# ---------- DeepSeek transport (fake opener) ----------
def _response(payload):
    class Response(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False
    return Response(json.dumps(payload).encode())
