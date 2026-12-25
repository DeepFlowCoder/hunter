"""Helpers and fixtures of test_document_pdfs.py that other test files share; imported from here, never from the test file."""
import sys
import pytest
from tooling import documents as d


# Stands in for Chrome: writes "%PDF-" plus the printed HTML and the %%EOF trailer,
# so tests can see which source was rendered. FAKE_CHROME_FAIL makes it fail like a
# crash before printing; FAKE_CHROME_EXIT is its exit status after writing, and
# FAKE_CHROME_CUT writes only the first half of the file.
FAKE_CHROME = f"""#!{sys.executable}
import os, sys, urllib.parse
if os.environ.get("FAKE_CHROME_FAIL"):
    sys.exit(1)
out = next(a.split("=", 1)[1] for a in sys.argv if a.startswith("--print-to-pdf="))
page = urllib.parse.unquote(sys.argv[-1].replace("file://", ""))
pdf = b"%PDF-fake\\n" + open(page, "rb").read() + b"\\n%%EOF\\n"
open(out, "wb").write(pdf[:len(pdf) // 2] if os.environ.get("FAKE_CHROME_CUT") else pdf)
sys.exit(int(os.environ.get("FAKE_CHROME_EXIT", "0")))
"""


@pytest.fixture
def chrome(tmp_path, monkeypatch):
    path = tmp_path / "fake-chrome"
    path.write_text(FAKE_CHROME)
    path.chmod(0o755)
    monkeypatch.setattr(d, "CHROMES", (str(path),))
    return path
