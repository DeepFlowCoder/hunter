"""The activation screen of «El caso, listo» in real Chrome: the cap field stays narrow and Activar leads the folded steps.

Intent source: the approved plan of the third UX wave, part «caso-listo-decision-primero»: the cap field no longer
stretches across the whole screen, «Activar» (the only filled button) comes before the folded table of steps, and the
mode rows keep 44 px to touch. Skips without Chrome.
"""
import pytest

from tests.chrome_pipe import Chrome, needs_chrome, settle_page

pytestmark = needs_chrome

MEASURE = """(() => {
  const r = e => e.getBoundingClientRect();
  const tope = document.getElementById('tope'), go = [...document.querySelectorAll('main button.p, main .btn.p')].filter(b => b.offsetParent);
  const table = document.querySelector('.review-table');
  return {tope: r(tope).width, topeH: r(tope).height, scroll: document.documentElement.scrollWidth, inner: innerWidth,
          buttons: go.length, goTop: r(go[0]).top, stepsTop: r(document.querySelector('details.caso-steps')).top, goH: r(go[0]).height, tableVisible: table.checkVisibility(),
          radios: [...document.querySelectorAll('input[name=modo]')].map(i => r(i.closest('label')).height)};
})()"""


@pytest.fixture
def screen(running, tmp_path):
    chrome = Chrome(tmp_path / "profile")
    try:
        page = chrome.open("about:blank")
        page.navigate(f"http://127.0.0.1:{running.app.port}/entrar?t={running.app.mint_entry()}")

        def show(width, height, mobile):
            chrome.send("Emulation.setDeviceMetricsOverride", {"width": width, "height": height, "deviceScaleFactor": 1,
                                                               "mobile": mobile}, page.session)
            if mobile:  # touch targets are 44 px only for a coarse pointer
                chrome.send("Emulation.setTouchEmulationEnabled", {"enabled": True}, page.session)
                chrome.send("Emulation.setEmulatedMedia", {"features": [{"name": "pointer", "value": "coarse"}]}, page.session)
            page.navigate(f"http://127.0.0.1:{running.app.port}/ajustes/caso-listo")
            settle_page(page)
            return page.eval(MEASURE)
        yield show
    finally:
        chrome.close()


@pytest.mark.parametrize("width,height,mobile", [(1280, 900, False), (390, 844, True)])
def test_the_cap_field_is_narrow_and_activar_is_the_one_filled_button_before_the_folded_steps(screen, width, height, mobile):
    got = screen(width, height, mobile)
    assert got["tope"] <= 120 and (got["topeH"] >= 44 or not mobile)  # a number of at most two digits never takes the line
    assert got["scroll"] <= got["inner"]
    assert got["buttons"] == 1  # its 44 px touch area is the shared ::after of ui_base, covered by test_phone_width
    assert got["goTop"] < got["stepsTop"]  # Activar no longer waits behind the steps table
    assert got["tableVisible"] is False  # the table is folded
    assert all(h >= 44 or not mobile for h in got["radios"])
