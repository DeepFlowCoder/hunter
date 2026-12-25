"""Helpers and fixtures of test_cv_format.py that other test files share; imported from here, never from the test file."""
import sys
import pytest
from tooling import documents as d


# Stands in for Chrome with a CV of FAKE_MM_AT_10PT millimetres of text at 10 pt, growing in
# proportion to the body size: it writes a page tree whose count is that height over the printable
# height of the @page (Letter, or the tall page the overflow probe asks for).
FAKE_CHROME = f"""#!{sys.executable}
import math, os, re, sys, urllib.parse
out = next(a.split("=", 1)[1] for a in sys.argv if a.startswith("--print-to-pdf="))
html = open(urllib.parse.unquote(sys.argv[-1].replace("file://", ""))).read()
pt = float(re.search(r"font-size:([\\d.]+)pt", html).group(1)) if "font-size:" in html else 10
tall = re.search(r"size:215.9mm ([\\d.]+)mm", html)
usable = float(tall.group(1)) - 25.4 if tall else 253.99
mm = float(os.environ["FAKE_MM_AT_10PT"]) * pt / 10
pages = max(1, math.ceil(mm / usable - 1e-9))
tree = b"" if os.environ.get("FAKE_NO_COUNT") else b"<< /Type /Pages /Count %d /Kids [ 1 0 R ] >>\\n" % pages
open(out, "wb").write(b"%PDF-fake\\n" + tree + html.encode() + b"\\n%%EOF\\n")
"""


@pytest.fixture
def fake(tmp_path, monkeypatch):
    path = tmp_path / "fake-chrome"
    path.write_text(FAKE_CHROME)
    path.chmod(0o755)
    monkeypatch.setattr(d, "CHROMES", (str(path),))

    def with_height(mm):
        monkeypatch.setenv("FAKE_MM_AT_10PT", str(mm))
    return with_height
