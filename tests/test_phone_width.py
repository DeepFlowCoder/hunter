"""No screen is wider than a phone (plan de pulido de pantallas, criterio 11).

Exports every synthetic screen of tests/measure_ux.py, opens each in headless Chrome emulating a 390 px
phone and asserts the page does not scroll sideways. Skipped without Chrome. Fonts are the app's own files.
"""
import json
import shutil
import subprocess
import sys
import uuid
from pathlib import Path

import pytest

from tests.chrome_pipe import CHROME, Chrome

ROOT = Path(__file__).resolve().parents[1]
WIDTH = 390


@pytest.mark.skipif(not Path(CHROME).exists(), reason="needs Chrome")
def test_no_screen_is_wider_than_390_px_on_a_phone(tmp_path):
    phase = f"anchura-{uuid.uuid4().hex[:8]}"
    out = ROOT / "data" / "ux-review" / phase
    try:
        done = subprocess.run([sys.executable, str(ROOT / "tests" / "measure_ux.py"), phase], cwd=ROOT,
                              capture_output=True, text=True, timeout=600)
        assert done.returncode == 0, done.stderr[-2000:]
        names = json.loads((out / "screens.json").read_text())
        assert len(names) > 20
        fonts = (ROOT / "tooling" / "fonts").as_uri()
        pages = tmp_path / "pages"
        pages.mkdir()
        for name in names:
            html = (out / f"{name}.html").read_text().replace("url(/assets/fonts/", f"url({fonts}/")
            (pages / f"{name}.html").write_text(html)
        chrome = Chrome(tmp_path / "profile")
        wide = {}
        try:
            page = chrome.open("about:blank")
            chrome.send("Emulation.setDeviceMetricsOverride", {"width": WIDTH, "height": 844, "deviceScaleFactor": 1,
                                                               "mobile": True}, page.session)
            for name in names:
                url = (pages / f"{name}.html").as_uri()
                chrome.send("Page.navigate", {"url": url}, page.session)
                page.wait(f"location.href === {json.dumps(url)} && document.readyState === 'complete'")
                width = page.eval("Math.max(document.documentElement.scrollWidth, document.body.scrollWidth)")
                if width > WIDTH:
                    wide[name] = width
        finally:
            chrome.close()
        assert not wide, f"wider than {WIDTH}px: {wide}"
    finally:
        shutil.rmtree(out, ignore_errors=True)
