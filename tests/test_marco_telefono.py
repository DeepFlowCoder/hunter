"""The dark theme has its own surfaces (part marco-telefono-y-oscuro of the UX audit: findings sis07 and ini04).

Intent source: the part's goal (the dark theme stays the warm ink and gains a surface ladder so an empty bar and the
chart's «Postulaciones» columns read; neutral chips and scores move to --raised, the chart's whole columns and legend
swatch to --field). Runs the real app in headless Chrome with the dark appearance; skips without Chrome.
"""
from tests.chrome_pipe import needs_chrome
from tests.test_app import _key, running  # noqa: F401 (fixture)
from tests.test_discover import TODAY, env  # noqa: F401 (fixture)
from tests.test_interaction import APPLY_ROLE, chrome_page, go  # noqa: F401 (fixture)
from tooling import workflow

pytestmark = needs_chrome


def test_the_dark_theme_ladder_puts_neutral_chips_and_scores_on_raised_and_chart_columns_on_field(chrome_page, running):
    chrome, page = chrome_page
    chrome.send("Emulation.setEmulatedMedia", {"features": [{"name": "prefers-color-scheme", "value": "dark"}]}, page.session)
    go(page, "/decidir?vista=todas")
    got = page.eval("""(() => {
      const resolve = name => { const d = document.createElement('i'); d.style.backgroundColor = `var(${name})`;
        document.body.append(d); const v = getComputedStyle(d).backgroundColor; d.remove(); return v; };
      const probe = cls => { const d = document.createElement('span'); d.className = cls; d.textContent = 'x';
        document.body.append(d); const v = getComputedStyle(d).backgroundColor; d.remove(); return v; };
      const bg = sel => { const e = document.querySelector(sel); return e ? getComputedStyle(e).backgroundColor : null; };
      return {
        raised: resolve('--raised'), card: resolve('--card'), track: resolve('--track'),
        bg: resolve('--bg'), sunken: resolve('--sunken'),
        chip: probe('chip'), score: probe('score'),
        cardEl: bg('.case'), rulerTrack: bg('.case .ruler-track'),
      };
    })()""")
    assert got["chip"] == got["raised"] and got["score"] == got["raised"]
    assert got["cardEl"] == got["card"] and got["rulerTrack"] == got["track"]
    assert len({got["raised"], got["card"], got["bg"], got["sunken"]}) == 4  # the ladder steps differ
    assert got["track"] != got["card"]
    # the chart's whole columns and legend swatch take --field, so the applications behind the calls read
    key = _key(running, APPLY_ROLE)
    workflow.decide(key, "To Apply", TODAY)
    workflow.transition(key, "Applied", "To Apply", TODAY)
    go(page, "/")
    chart = page.eval("""(() => {
      const resolve = name => { const d = document.createElement('i'); d.style.backgroundColor = `var(${name})`;
        document.body.append(d); const v = getComputedStyle(d).backgroundColor; d.remove(); return v; };
      const bg = sel => { const e = document.querySelector(sel); return e ? getComputedStyle(e).backgroundColor : null; };
      return {field: resolve('--field'), column: bg('.weeks span'), legend: bg('.legend i:not(.on)')};
    })()""")
    assert chart["column"] == chart["field"] and chart["legend"] == chart["field"]
