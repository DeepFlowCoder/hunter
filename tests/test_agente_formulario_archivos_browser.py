"""The form window's file hand-off in real headless Chrome, with the native side stood in for.

Intent (the form agent keeps the person's immediate control and the PDF's visible name; a field the person acted on is never
rewritten): the window hands Hunter's PDF to the file field through WebKit's picker, and the page must tell that delivery from
a file or a key of the person. Synthetic page; WebKit itself is checked on the Mac, not here.
"""
import json

import pytest

from tests.chrome_pipe import FIXTURES, needs_chrome
from tests.support_agente_puente import BRIDGE_JS, FORM_JS, HOSTILE, OPEN_PANEL, PANEL_TEXT, STUB, press_key

pytestmark = needs_chrome


@pytest.mark.parametrize("who", ["window", "key", "other-file", "dropped"], ids=["no-intervention", "key-on-the-field", "other-file-chosen", "same-name-dropped"])
def test_the_pdf_the_window_hands_to_the_file_field_is_not_the_person_taking_the_page_back(bridge_chrome, tmp_path, who):
    # Intent (the form agent keeps the person's immediate control and the PDF's visible name): WebKit's own delivery of the
    # document fires a trusted input event on the field; it must not end the turn before the agent asks the model.
    pdf = tmp_path / "CV.pdf"
    pdf.write_bytes(b"%PDF-1.4 synthetic cv for tests\n")
    other = tmp_path / "Otro.pdf"
    other.write_bytes(b"%PDF-1.4 another synthetic file\n")
    same_name = tmp_path / "elsewhere" / "CV.pdf"
    same_name.parent.mkdir()
    same_name.write_bytes(b"%PDF-1.4 the person's own CV, not Hunter's\n")
    pressed = who != "window"
    page = bridge_chrome.open((FIXTURES / HOSTILE).resolve().as_uri())
    try:
        page.eval(OPEN_PANEL)
        page.eval(STUB)
        page.eval("""
          const send = window.webkit.messageHandlers.hunter.postMessage;
          window.webkit.messageHandlers.hunter.postMessage = (m) => m.type === "attach"
            ? (window.sent.push(m), new Promise((resolve) => { window.releaseFile = () => resolve({handed: true}); }))
            : send(m);""")
        page.eval(FORM_JS)
        page.eval(BRIDGE_JS)
        page.wait("window.sent.some((m) => m.type === 'attach')")
        root = page.chrome.send("DOM.getDocument", {}, page.session)["root"]["nodeId"]
        node = page.chrome.send("DOM.querySelector", {"nodeId": root, "selector": "input[type=file]"}, page.session)["nodeId"]
        if who == "key":
            page.eval("document.querySelector('input[type=file]').focus()")
            press_key(page)  # the person's own key on that very field, while the hand-off is pending
        page.eval("window.changes = 0; document.addEventListener('change', () => { window.changes += 1; }, true)")
        if who in ("window", "key"):  # the window's call reaches the page first, as it does for WebKit's own delivery
            page.eval("HTMLInputElement.prototype.showPicker = function () {}; window.HunterEntrega(window.sent.find((m) => m.type === 'attach').token)")
        if who == "dropped":
            box = page.eval("(() => { const r = document.querySelector('input[type=file]').getBoundingClientRect(); return {x: r.x + r.width / 2, y: r.y + r.height / 2}; })()")
            drag = {"items": [], "files": [str(same_name)], "dragOperationsMask": 1}
            for kind in ("dragEnter", "dragOver", "drop"):
                page.chrome.send("Input.dispatchDragEvent", {"type": kind, "x": box["x"], "y": box["y"], "data": drag}, page.session)
        else:
            page.chrome.send("DOM.setFileInputFiles", {"files": [str(other if who == "other-file" else pdf)], "nodeId": node}, page.session)  # trusted input and change
        page.eval("window.releaseFile()")
        if pressed:
            page.wait(f"({PANEL_TEXT}).includes('Tomaste el control')")
            assert not page.eval("window.sent.some((m) => m.type === 'agent')")
            if who != "key":  # the person's file stays, and the page is told once, not again by a fallback copy of Hunter's
                kept = page.eval("(async () => { const f = document.querySelector('input[type=file]').files; return [f.length, f[0] && f[0].name, f[0] && await f[0].text()]; })()", wait=True)
                assert kept == [1, (other if who == "other-file" else same_name).name, (other if who == "other-file" else same_name).read_text()]
                assert page.eval("window.changes") == 1
                panel = page.eval(PANEL_TEXT)
                assert "Elegiste tú el archivo" in panel  # said apart: not Hunter's attachment, not a question left for the person
                assert "No pude llenarlo" not in panel
        else:
            page.wait("window.sent.some((m) => m.type === 'agent' && !m.stop)")
            page.eval("window.agentReply = {ok: true, helps: [], fields: []}; window.release()")
            page.wait(f"({PANEL_TEXT}).includes('llenó')")
            assert "Tomaste el control" not in page.eval(PANEL_TEXT)
            assert not page.eval("window.sent.some((m) => m.stop === true)")
    finally:
        page.close()


@pytest.mark.parametrize("answer", [True, False], ids=["window-says-handed", "window-says-not-handed"])
def test_a_hand_off_that_arrives_after_the_person_chose_a_file_opens_no_picker_and_keeps_that_file(bridge_chrome, tmp_path, answer):
    # Intent (the person's choice is never rewritten): the window's call can reach the page after the person chose a file.
    other = tmp_path / "Otro.pdf"
    other.write_bytes(b"%PDF-1.4 another synthetic file\n")
    page = bridge_chrome.open((FIXTURES / HOSTILE).resolve().as_uri())
    try:
        page.eval(OPEN_PANEL)
        page.eval(STUB)
        page.eval("""
          const send = window.webkit.messageHandlers.hunter.postMessage;
          window.webkit.messageHandlers.hunter.postMessage = (m) => m.type === "attach"
            ? (window.sent.push(m), new Promise((resolve) => { window.releaseFile = (handed) => resolve({handed}); }))
            : send(m);
          window.pickers = 0;
          HTMLInputElement.prototype.showPicker = function () { window.pickers += 1; };""")
        page.eval(FORM_JS)
        page.eval(BRIDGE_JS)
        page.wait("window.sent.some((m) => m.type === 'attach')")
        root = page.chrome.send("DOM.getDocument", {}, page.session)["root"]["nodeId"]
        node = page.chrome.send("DOM.querySelector", {"nodeId": root, "selector": "input[type=file]"}, page.session)["nodeId"]
        page.eval("window.changes = 0; document.addEventListener('change', () => { window.changes += 1; }, true)")
        page.chrome.send("DOM.setFileInputFiles", {"files": [str(other)], "nodeId": node}, page.session)
        token = page.eval("window.sent.find((m) => m.type === 'attach').token")
        assert page.eval(f"window.HunterEntrega({json.dumps(token)})") is False
        assert page.eval("window.pickers") == 0
        page.eval(f"window.releaseFile({json.dumps(answer)})")
        page.wait(f"({PANEL_TEXT}).includes('Elegiste tú el archivo')")
        kept = page.eval("(async () => { const f = document.querySelector('input[type=file]').files; return [f.length, f[0] && f[0].name, f[0] && await f[0].text()]; })()", wait=True)
        assert kept == [1, "Otro.pdf", other.read_text()]
        assert page.eval("window.changes") == 1
        assert not page.eval("window.sent.some((m) => m.type === 'agent' && !m.stop)")
    finally:
        page.close()


def test_text_dropped_on_another_answer_stops_the_agent_but_not_the_pdf_hand_off(bridge_chrome, tmp_path):
    # Intent (taking the page back is global, a chosen file belongs to one field): text dropped elsewhere must not make
    # an empty CV field read as «Elegiste tú el archivo» nor stop the window from opening its picker.
    page = bridge_chrome.open((FIXTURES / HOSTILE).resolve().as_uri())
    try:
        page.eval(OPEN_PANEL)
        page.eval(STUB)
        page.eval("""
          const send = window.webkit.messageHandlers.hunter.postMessage;
          window.webkit.messageHandlers.hunter.postMessage = (m) => m.type === "attach"
            ? (window.sent.push(m), new Promise((resolve) => { window.releaseFile = (handed) => resolve({handed}); }))
            : send(m);
          window.pickers = 0;
          HTMLInputElement.prototype.showPicker = function () { window.pickers += 1; };""")
        page.eval(FORM_JS)
        page.eval(BRIDGE_JS)
        page.wait("window.sent.some((m) => m.type === 'attach')")
        box = page.eval("(() => { const r = document.getElementsByName('q_phone')[0].getBoundingClientRect(); return {x: r.x + r.width / 2, y: r.y + r.height / 2}; })()")
        drag = {"items": [{"mimeType": "text/plain", "data": "hola"}], "files": [], "dragOperationsMask": 1}
        for kind in ("dragEnter", "dragOver", "drop"):
            page.chrome.send("Input.dispatchDragEvent", {"type": kind, "x": box["x"], "y": box["y"], "data": drag}, page.session)
        token = page.eval("window.sent.find((m) => m.type === 'attach').token")
        assert page.eval(f"window.HunterEntrega({json.dumps(token)})") is True
        assert page.eval("window.pickers") == 1
        page.eval("window.releaseFile(false)")
        page.wait(f"({PANEL_TEXT}).includes('Tomaste el control')")
        assert "Elegiste tú el archivo" not in page.eval(PANEL_TEXT)
        assert page.eval("document.querySelector('input[type=file]').files.length") == 1  # Hunter's fallback copy, not an empty field called chosen
    finally:
        page.close()


@pytest.mark.parametrize("answer", [True, False], ids=["window-says-handed", "window-says-not-handed"])
def test_a_file_the_page_refuses_to_take_on_the_cv_field_stays_pending_not_chosen_and_not_rewritten(bridge_chrome, tmp_path, answer):
    # Intent (a field the person acted on is never rewritten, and an empty one is never called chosen): the same drop of the
    # same PDF is a choice only when the field ends up holding it.
    dropped = tmp_path / "Mio.pdf"
    dropped.write_bytes(b"%PDF-1.4 the person's own file\n")
    page = bridge_chrome.open((FIXTURES / HOSTILE).resolve().as_uri())
    try:
        page.eval(OPEN_PANEL)
        page.eval(STUB)
        page.eval("""
          const send = window.webkit.messageHandlers.hunter.postMessage;
          window.webkit.messageHandlers.hunter.postMessage = (m) => m.type === "attach"
            ? (window.sent.push(m), new Promise((resolve) => { window.releaseFile = (handed) => resolve({handed}); }))
            : send(m);
          window.pickers = 0;
          HTMLInputElement.prototype.showPicker = function () { window.pickers += 1; };
          document.querySelector('input[type=file]').addEventListener('drop', (e) => e.preventDefault());""")
        page.eval(FORM_JS)
        page.eval(BRIDGE_JS)
        page.wait("window.sent.some((m) => m.type === 'attach')")
        box = page.eval("(() => { const r = document.querySelector('input[type=file]').getBoundingClientRect(); return {x: r.x + r.width / 2, y: r.y + r.height / 2}; })()")
        drag = {"items": [], "files": [str(dropped)], "dragOperationsMask": 1}
        for kind in ("dragEnter", "dragOver", "drop"):
            page.chrome.send("Input.dispatchDragEvent", {"type": kind, "x": box["x"], "y": box["y"], "data": drag}, page.session)
        token = page.eval("window.sent.find((m) => m.type === 'attach').token")
        assert page.eval(f"window.HunterEntrega({json.dumps(token)})") is False
        assert page.eval("window.pickers") == 0
        page.eval(f"window.releaseFile({json.dumps(answer)})")
        page.wait(f"({PANEL_TEXT}).includes('Tomaste el control')")
        panel = page.eval(PANEL_TEXT)
        assert "Elegiste tú el archivo" not in panel
        assert "No pude llenarlo" in panel  # still pending for the person
        assert page.eval("document.querySelector('input[type=file]').files.length") == 0
        assert not page.eval("window.sent.some((m) => m.type === 'agent' && !m.stop)")
    finally:
        page.close()


@pytest.mark.parametrize("answer", [True, False], ids=["window-says-handed", "window-says-not-handed"])
def test_a_same_name_file_chosen_in_the_picker_before_the_window_call_is_kept(bridge_chrome, tmp_path, answer):
    # Intent (a field the person acted on is never rewritten): a CV.pdf they pick themselves is theirs even though its name is
    # the one Hunter expects, when it arrives before the window opened its own picker.
    mine = tmp_path / "elsewhere" / "CV.pdf"
    mine.parent.mkdir()
    mine.write_bytes(b"%PDF-1.4 the person's own CV, not Hunter's\n")
    pdf = tmp_path / "CV.pdf"
    pdf.write_bytes(b"%PDF-1.4 synthetic cv for tests\n")
    page = bridge_chrome.open((FIXTURES / HOSTILE).resolve().as_uri())
    try:
        page.eval(OPEN_PANEL)
        page.eval(STUB)
        page.eval("""
          const send = window.webkit.messageHandlers.hunter.postMessage;
          window.webkit.messageHandlers.hunter.postMessage = (m) => m.type === "attach"
            ? (window.sent.push(m), new Promise((resolve) => { window.releaseFile = (handed) => resolve({handed}); }))
            : send(m);
          window.pickers = 0;
          HTMLInputElement.prototype.showPicker = function () { window.pickers += 1; };""")
        page.eval(FORM_JS)
        page.eval(BRIDGE_JS)
        page.wait("window.sent.some((m) => m.type === 'attach')")
        root = page.chrome.send("DOM.getDocument", {}, page.session)["root"]["nodeId"]
        node = page.chrome.send("DOM.querySelector", {"nodeId": root, "selector": "input[type=file]"}, page.session)["nodeId"]
        page.eval("window.changes = 0; document.addEventListener('change', () => { window.changes += 1; }, true)")
        page.chrome.send("DOM.setFileInputFiles", {"files": [str(mine)], "nodeId": node}, page.session)
        token = page.eval("window.sent.find((m) => m.type === 'attach').token")
        assert page.eval(f"window.HunterEntrega({json.dumps(token)})") is False
        assert page.eval("window.pickers") == 0
        page.eval(f"window.releaseFile({json.dumps(answer)})")
        page.wait(f"({PANEL_TEXT}).includes('Elegiste tú el archivo')")
        kept = page.eval("(async () => { const f = document.querySelector('input[type=file]').files; return [f.length, f[0] && f[0].name, f[0] && await f[0].text()]; })()", wait=True)
        assert kept == [1, "CV.pdf", mine.read_text()]
        assert page.eval("window.changes") == 1
        assert not page.eval("window.sent.some((m) => m.type === 'agent' && !m.stop)")
    finally:
        page.close()


@pytest.mark.parametrize("chosen", [True, False], ids=["person-chose-a-same-name-file", "nobody-chose"])
def test_a_picker_that_fails_to_open_lets_the_person_keep_a_same_name_file_and_otherwise_falls_back_to_the_copy(bridge_chrome, tmp_path, chosen):
    # Intent (a field the person acted on is never rewritten; a technical failure still gets Hunter's copy): with no picker
    # open for Hunter's file, a CV.pdf chosen before the window answers is the person's, not the window's delivery.
    mine = tmp_path / "elsewhere" / "CV.pdf"
    mine.parent.mkdir()
    mine.write_bytes(b"%PDF-1.4 the person's own CV, not Hunter's\n")
    page = bridge_chrome.open((FIXTURES / HOSTILE).resolve().as_uri())
    try:
        page.eval(OPEN_PANEL)
        page.eval(STUB)
        page.eval("""
          const send = window.webkit.messageHandlers.hunter.postMessage;
          window.webkit.messageHandlers.hunter.postMessage = (m) => m.type === "attach"
            ? (window.sent.push(m), new Promise((resolve) => { window.releaseFile = (handed) => resolve({handed}); }))
            : send(m);
          HTMLInputElement.prototype.showPicker = function () { throw new Error("no picker"); };""")
        page.eval(FORM_JS)
        page.eval(BRIDGE_JS)
        page.wait("window.sent.some((m) => m.type === 'attach')")
        root = page.chrome.send("DOM.getDocument", {}, page.session)["root"]["nodeId"]
        node = page.chrome.send("DOM.querySelector", {"nodeId": root, "selector": "input[type=file]"}, page.session)["nodeId"]
        page.eval("window.changes = 0; document.addEventListener('change', () => { window.changes += 1; }, true)")
        token = page.eval("window.sent.find((m) => m.type === 'attach').token")
        assert page.eval(f"window.HunterEntrega({json.dumps(token)})") is False
        if chosen:
            page.chrome.send("DOM.setFileInputFiles", {"files": [str(mine)], "nodeId": node}, page.session)
        page.eval("window.releaseFile(false)")
        kept = "(async () => { const f = document.querySelector('input[type=file]').files; return [f.length, f[0] && f[0].name, f[0] && await f[0].text()]; })()"
        if chosen:
            page.wait(f"({PANEL_TEXT}).includes('Elegiste tú el archivo')")
            assert page.eval(kept, wait=True) == [1, "CV.pdf", mine.read_text()]
            assert page.eval("window.changes") == 1
            assert not page.eval("window.sent.some((m) => m.type === 'agent' && !m.stop)")
        else:
            page.wait("window.sent.some((m) => m.type === 'agent' && !m.stop)")  # the fallback copy was written and the turn went on
            assert page.eval(kept, wait=True) == [1, "CV.pdf", "%PDF-1.4 synthetic cv for tests\n"]
    finally:
        page.close()


@pytest.mark.parametrize("answer", [True, False], ids=["window-says-handed", "window-says-not-handed"])
def test_a_picker_the_person_opened_before_the_fill_gets_no_second_picker_and_no_copy_over_their_choice(bridge_chrome, answer):
    # Intent (a field the person acted on is never rewritten): the window answers that it did not hand the file when the
    # person's own picker is open; that is not a technical failure, so the field stays empty and pending for them.
    page = bridge_chrome.open((FIXTURES / HOSTILE).resolve().as_uri())
    try:
        page.eval(OPEN_PANEL)
        page.eval(STUB)
        page.eval("""
          const send = window.webkit.messageHandlers.hunter.postMessage;
          window.webkit.messageHandlers.hunter.postMessage = (m) => m.type === "attach"
            ? (window.sent.push(m), new Promise((resolve) => { window.releaseFile = (handed) => resolve({handed}); }))
            : send(m);
          window.pickers = 0;
          HTMLInputElement.prototype.showPicker = function () { window.pickers += 1; };""")
        page.eval(FORM_JS)
        page.eval(BRIDGE_JS)
        page.wait("window.sent.some((m) => m.type === 'attach')")
        box = page.eval("(() => { const r = document.querySelector('input[type=file]').getBoundingClientRect(); return {x: r.x + r.width / 2, y: r.y + r.height / 2}; })()")
        for kind in ("mousePressed", "mouseReleased"):  # the person presses the field to open their own picker
            page.chrome.send("Input.dispatchMouseEvent", {"type": kind, "x": box["x"], "y": box["y"], "button": "left", "clickCount": 1}, page.session)
        token = page.eval("window.sent.find((m) => m.type === 'attach').token")
        assert page.eval(f"window.HunterEntrega({json.dumps(token)})") is False
        assert page.eval("window.pickers") == 0
        page.eval(f"window.releaseFile({json.dumps(answer)})")
        page.wait(f"({PANEL_TEXT}).includes('No pude llenarlo')")  # still pending for the person, not attached by Hunter
        assert page.eval("document.querySelector('input[type=file]').files.length") == 0
        assert not page.eval("window.sent.some((m) => m.type === 'agent' && !m.stop)")
    finally:
        page.close()
