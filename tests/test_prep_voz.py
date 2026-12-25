"""Preparar's Plan and Practicar, and the spoken practice block, after the third UX wave.

Intent source: the approved third UX wave plan, part «preparar-y-voz-alta»: «Terminar mi respuesta» showed before recording
because the app's CSS had no global rule for [hidden]; on the Mac window Practicar has one filled button and one clock
(the recording's, from 0:00) while the phone and a browser keep the 2:00 clock; «Sin historia que encaje» is a calm line
with the link to Historias; in Plan the box that lets Claude choose the questions rises beside the themes, the five
repeated «Sin historia que encaje.» become one line plus a grey «sin historia» per theme, and buttons keep their size.
"""
import re
import urllib.parse
import wave

import pytest

from tests.chrome_pipe import Chrome, needs_chrome
from tests.support_app import _key
from tests.support_prep import _with_jd, seed_bank
from tooling import ensayo

pytestmark = pytest.mark.usefixtures("mac_voice")


@pytest.fixture
def mac_voice(monkeypatch):
    """The Mac window's spoken practice: macOS `say` and the local model are present."""
    monkeypatch.setattr(ensayo, "available", lambda: True)
    monkeypatch.setattr(ensayo, "lacking", lambda: [])


@pytest.fixture
def role(running):
    key = _key(running, "Senior Program Manager, Operations")
    row = _with_jd(running, key)
    seed_bank(row["company"])
    return key


def url(key, view="", n=None):
    query = {"k": key, "ronda": "Technical", **({"vista": view} if view else {}), **({"n": n} if n else {})}
    return "/preparar?" + urllib.parse.urlencode(query)


def practice_page(running, key, n):
    return running.browser.get(url(key, "practicar", n))[2]


def filled(page):
    return re.findall(r'<(?:a|button)[^>]*class="btn p[ "][^>]*>', page)


def with_phone_session(running):
    running.browser.cookie = f"{running.app.cookie}={running.app.new_session(via='phone')}"


def test_on_the_mac_window_practicar_has_one_filled_button_and_no_second_clock(running, role):
    page = practice_page(running, role, 1)
    assert len(filled(page)) == 1 and "data-say" in filled(page)[0]
    assert not re.search(r"<div class=timer data-timer", page) and ">Empezar<" not in page
    assert "Siguiente pregunta" in page
    assert not re.search(r'class="[^"]*\bp\b[^"]*\bwide\b[^"]*" href="[^"]*" data-next', page) and "btn p wide" not in page
    clock = re.search(r"<p[^>]*data-rec-clock[^>]*>([^<]*)</p>", page)
    assert clock and clock[1] == "0:00" and "hidden" in clock[0]


def test_where_it_cannot_record_the_2_minute_clock_stays(running, role):
    with_phone_session(running)
    page = practice_page(running, role, 1)
    assert re.search(r"<div class=timer data-timer", page) and ">2:00</p>" in page
    assert not re.search(r"<[a-z]+[^>]* data-rec-clock", page) and not re.search(r"<section[^>]* data-rehearsal", page)
    assert "Siguiente pregunta" in page and len(filled(page)) == 1 and "data-next" in filled(page)[0]


def test_a_theme_without_a_story_is_a_calm_line_with_the_link_to_historias(running, role):
    pages = [practice_page(running, role, n) for n in range(1, 12)]
    bare = [p for p in pages if "Sin historia para este tema" in p]
    assert bare, "the synthetic bank leaves at least one theme without a story"
    for page in bare:
        assert "Sin historia que encaje" not in page and "<p class=warn>" not in page
        line = re.search(r"<p class=hint>Sin historia para este tema[^<]*<a href=/banco>Historias</a>", page)
        assert line


def test_plan_says_the_gaps_once_and_each_theme_is_greyed(running, role):
    page = running.browser.get(url(role, "plan"))[2]
    left = re.search(r"(\d+) temas? todavía no tienen? historia · <a href=/banco>Agregar una en Historias</a>", page)
    assert left and "Sin historia que encaje" not in page
    assert page.count('<span class="st none">sin historia</span>') == int(left[1])


def test_plan_puts_the_claude_box_with_its_three_facts_beside_the_themes(running, role):
    page = running.browser.get(url(role, "plan"))[2]
    box = page[page.index("Que Claude elija las preguntas y tus historias"):]
    box = box[:box.index("</section>")]
    assert "Lee tu banco completo y esta vacante." in box and "Nunca tu CV, notas ni grabaciones." in box
    assert "Lo recibe Anthropic (EE. UU.)." in box and "Revisar lo que se enviará" in box
    assert page.index("Lo que van a evaluar") < page.index("Que Claude elija") < page.index("Lo que leíste de la empresa")
    assert page.index("Que Claude elija") < page.index("Prepara esto")
    assert "<a class=\"btn p wide\"" not in page and "tint wide" not in page and len(filled(page)) == 1


@needs_chrome
def test_a_hidden_control_is_not_drawn_and_the_recording_clock_starts_at_zero(running, role, tmp_path, monkeypatch):
    def silence(text, runner=None):
        path = tmp_path / "q.wav"
        with wave.open(str(path), "wb") as out:
            out.setnchannels(1), out.setsampwidth(2), out.setframerate(8000), out.writeframes(b"\0\0" * 800)
        return path.read_bytes()
    monkeypatch.setattr(ensayo, "speak", silence)
    chrome = Chrome(tmp_path / "profile", extra=("--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream",
                                                  "--autoplay-policy=no-user-gesture-required"))
    try:
        page = chrome.open("about:blank")
        base = f"http://127.0.0.1:{running.app.port}"
        page.navigate(f"{base}/entrar?t={running.app.mint_entry()}")
        page.navigate(base + url(role, "practicar", 1))
        shown = "(s) => { const el = document.querySelector(s); return !!el && getComputedStyle(el).display !== 'none'; }"
        assert page.eval(f"({shown})('[data-say]')") is True
        assert page.eval(f"({shown})('[data-stop]')") is False and page.eval(f"({shown})('[data-rec-clock]')") is False
        assert page.eval("(() => { const b = document.createElement('button'); b.className = 'btn'; b.hidden = true;"
                         " document.body.append(b); return getComputedStyle(b).display; })()") == "none"
        page.eval("document.querySelector('[data-say]').click()", gesture=True)
        page.wait("getComputedStyle(document.querySelector('[data-stop]')).display !== 'none'", timeout=15)
        assert page.eval("document.querySelector('[data-rec-clock]').textContent") in ("0:00", "0:01")
        assert page.eval(f"({shown})('[data-say]')") is False and page.eval(f"({shown})('[data-rec-clock]')") is True
    finally:
        chrome.close()
