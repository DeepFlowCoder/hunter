"""Where the product clicks a send button, by reading the source.

Intent (the approved plan for sending with permission): `tooling/enviar_ventana.js` holds the one function that presses a final button, and the
server emits that text only from `envio_ui.Views.enviar` after `envio_auto.may_send` allowed and the attempt was written;
no other file of the product clicks, submits or dispatches a mouse event at a page's send button. The scan is the guard a
new click path trips; behaviour is tested in test_enviar_browser.py and test_envio_ui.py.
"""
import hashlib
import inspect
import json
import re
from pathlib import Path

from tooling import envio_ui, portales_ui

ROOT = Path(__file__).resolve().parents[1]
CLICKS = re.compile(r"\.click\(|requestSubmit\(|\.submit\(|new MouseEvent\(|initMouseEvent|dispatchEvent\(\s*new (Mouse|Pointer)Event")
MANIFEST = json.loads((ROOT / "extension" / "manifest.json").read_text(encoding="utf-8"))
# Everything that runs in a company's page or is handed to it: the extension's content scripts, the form window's own
# scripts, what the window evaluates there, and the Python that builds or serves any of that. Hunter's own pages and
# windows (menu, capture sheet, the app's forms) are not in this list: their clicks never reach an employer.
IN_THE_COMPANYS_PAGE = sorted({f"extension/{name}" for entry in MANIFEST["content_scripts"] for name in entry["js"]}
                              | {"tooling/ventana/Formulario.swift", "tooling/envio_ui.py", "tooling/formulario_ui.py",
                                 "tooling/prefill_ui.py", "tooling/fill_window.py"})


def handed_to_a_page():
    """Every script file that some Python or Swift file of the product names as a literal: what the window or the server
    can inject into an employer's page, derived so a new script is scanned without being listed."""
    named = {m for p in (ROOT / "tooling").rglob("*") if p.suffix in {".py", ".swift"}
             for m in re.findall(r"[\"']([\w-]+\.js)[\"']", p.read_text(encoding="utf-8"))}
    return sorted(f"{folder}/{name}" for name in named for folder in ("tooling", "extension") if (ROOT / folder / name).is_file())


def code(text):
    text = re.sub(r"<!--.*?-->", "", text, flags=re.S)
    return "\n".join(line.split("  // ")[0] for line in text.splitlines() if not line.strip().startswith("//"))


def clicks_in(text):
    return len(CLICKS.findall(code(text)))


def test_the_scan_sees_a_click_in_every_kind_of_file_that_reaches_a_page():
    assert clicks_in("button.click();") == 1
    assert clicks_in('SCRIPT = "document.querySelector(\'button\').click()"') == 1  # JavaScript built inside Python
    assert clicks_in('web.evaluateJavaScript("form.requestSubmit()")') == 1  # evaluated by Swift
    assert clicks_in("el.dispatchEvent(new MouseEvent('click'))") == 1  # the regex counts one hit per click path
    assert clicks_in("// button.click() is what the next line does not do") == 0


def test_every_script_that_reaches_a_companys_page_clicks_only_where_expected_and_the_send_function_is_the_one_final_press():
    scanned = sorted(set(IN_THE_COMPANYS_PAGE) | set(handed_to_a_page()))
    assert {"tooling/puente_ventana.js", "tooling/enviar_ventana.js", "tooling/avanzar_ventana.js", "extension/form.js"} <= set(scanned)
    assert [name for name in scanned if not (ROOT / name).is_file()] == []
    found = {name: clicks_in((ROOT / name).read_text(encoding="utf-8")) for name in scanned}
    assert {name: n for name, n in found.items() if n} == {
        "extension/form.js": 2,           # the two functions named in the next test
        "tooling/enviar_ventana.js": 1,   # the one press of a final button
        "tooling/avanzar_ventana.js": 1,  # the one press of a step's advance button, from its own fixed table
        "tooling/entrar_ventana.js": 1,   # the one press of a portal's own Sign In (Mis portales), never a send
        "tooling/envio_ui.py": 1,         # Hunter's own «Llenar en Hunter» button on the permit screen, never a control of an employer's page
    }


def function_of(text, hit):
    """The name of the function declared last before `hit` in the form script (its functions open at two spaces)."""
    return re.findall(r"^  (?:async )?function (\w+)\(", text[:hit], flags=re.M)[-1]


def test_form_js_clicks_in_exactly_two_named_functions_and_the_second_only_ever_presses_a_checkbox():
    """Intent: a click site added to form.js later, a send button's included, fails here by name instead of passing a bare count."""
    text = code((ROOT / "extension" / "form.js").read_text(encoding="utf-8"))
    assert [function_of(text, m.start()) for m in CLICKS.finditer(text)] == ["press", "tick"]
    # press(): a labelled question's own control; it refuses submit, reset and image buttons before it clicks.
    press = text[text.index("  function press("):text.index("  function press(") + 1800]
    assert 'control && ["submit", "reset", "image"].includes(control.type)' in press
    # tick(): an unticked consent box of a labelled question, reached only through boxIsUsable, which accepts nothing but a checkbox input.
    usable = text[text.index("  function boxIsUsable("):text.index("  function tick(")]
    assert 'box instanceof HTMLInputElement' in usable and 'box.type !== "checkbox"' in usable and "return false" in usable
    tick = text[text.index("  function tick("):]
    tick = tick[:tick.index("\n  }\n") + 5]
    assert tick.index("if (!boxIsUsable(id, box)) return false;") < tick.index("new MouseEvent(")
    assert tick.count("dispatchEvent(") == 1 and "box.dispatchEvent(new MouseEvent(" in tick  # the event goes to the checkbox itself, never to another element


def test_the_press_script_is_read_only_by_the_door_that_checked_every_condition_first():
    owners = [p.relative_to(ROOT).as_posix() for p in (ROOT / "tooling").rglob("*")
              if p.suffix in {".py", ".swift", ".js"} and re.search(r"[\"']enviar_ventana\.js[\"']", p.read_text(encoding="utf-8"))]
    assert sorted(owners) == ["tooling/envio_ui.py"]
    source = inspect.getsource(envio_ui.Views.enviar)
    assert source.count("ENVIAR_JS.read_text") == 1
    assert source.index("envio_auto.may_send(") < source.index("envio_auto.begin_attempt(") < source.index("ENVIAR_JS.read_text")
    assert "ENVIAR_JS" not in inspect.getsource(envio_ui).replace(source, "").replace("ENVIAR_JS = Path", "")


def test_the_press_function_is_called_nowhere_else_and_presses_a_button_only_form_js_calls_ready():
    script = code((ROOT / "tooling" / "enviar_ventana.js").read_text(encoding="utf-8"))
    assert script.count("button.click()") == 1 and script.count("const button = form.finalButton()") == 1
    assert script.index("native.postMessage({ type: \"clic\"") < script.index("const button = form.finalButton()") < script.index("button.click()")
    assert "if (latched) return" in script
    for path in [*(ROOT / "tooling").rglob("*"), *(ROOT / "extension").rglob("*")]:
        if path.suffix in {".js", ".swift", ".html"} and path.name != "enviar_ventana.js":
            assert "HunterEnviar.press" not in path.read_text(encoding="utf-8"), path



def test_only_the_form_windows_bridge_calls_the_advance_step():
    callers = [p.relative_to(ROOT).as_posix() for folder in ("tooling", "extension") for p in (ROOT / folder).rglob("*")
               if p.suffix in {".py", ".swift", ".js", ".html"} and p.name != "avanzar_ventana.js"
               and re.search(r"HunterAvanzar\.step\(", p.read_text(encoding="utf-8"))]
    assert sorted(callers) == ["tooling/puente_ventana.js"]
def test_the_sign_in_script_presses_only_a_labelled_sign_in_once_and_only_the_sign_in_door_hands_it_out():
    """Intent (Mis portales): the window types a saved password and presses a portal's Sign In; that click is a different script
    from the send, it is the script's only click, it comes after the latch is set, the window runs only the text whose hash
    Portales.swift pins, and only `portales_ui.Views.entrar` reads the file."""
    text = (ROOT / "tooling" / "entrar_ventana.js").read_text(encoding="utf-8")
    script = code(text)
    assert script.count(".click()") == 1 and script.index("state.pressed = true;") < script.index(".click()")
    assert "create" not in script.split("const SIGN_IN")[1].split("\n")[0].lower()
    pinned = re.search(r'huellaDelGuion = "([0-9a-f]{64})"', (ROOT / "tooling" / "ventana" / "Portales.swift").read_text(encoding="utf-8"))
    assert pinned and pinned.group(1) == hashlib.sha256(text.encode("utf-8")).hexdigest(), "repin huellaDelGuion in tooling/ventana/Portales.swift"
    owners = [p.relative_to(ROOT).as_posix() for p in (ROOT / "tooling").rglob("*")
              if p.suffix in {".py", ".swift", ".js"} and re.search(r"[\"']entrar_ventana\.js[\"']", p.read_text(encoding="utf-8"))]
    assert sorted(owners) == ["tooling/portales_ui.py"]
    source = inspect.getsource(portales_ui.Views.entrar)
    assert source.count("ENTRAR_JS.read_text") == 1
    assert "ENTRAR_JS" not in inspect.getsource(portales_ui).replace(source, "").replace("ENTRAR_JS = Path", "")
    for path in [*(ROOT / "tooling").rglob("*"), *(ROOT / "extension").rglob("*")]:
        if path.suffix in {".js", ".swift", ".html"} and path.name != "entrar_ventana.js":
            assert "HunterEntrar" not in path.read_text(encoding="utf-8"), path
