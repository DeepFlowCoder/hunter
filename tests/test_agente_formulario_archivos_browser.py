"""The form window's file hand-off in real headless Chrome, with the native side stood in for.

Intent (the form agent keeps the person's immediate control and the PDF's visible name; a field the person acted on is never
rewritten): the window hands Hunter's PDF to the file field through WebKit's picker, and the page must tell that delivery from
a file or a key of the person. Synthetic page; WebKit itself is checked on the Mac, not here.
"""
import json

import pytest

from tests.chrome_pipe import FIXTURES, needs_chrome
from tests.support_agente_puente import BRIDGE_JS, FORM_JS, HOSTILE, OPEN_PANEL, PANEL_TEXT, PDF_B64, STUB, press_key, workday_page

pytestmark = needs_chrome

# The file field's own inline outline, and its priority: Hunter's pending mark is orange and important.
# The outline a person sees (computed): the window draws its marks from a style rule of its own, which wins over the page's inline outline
# while the mark stands and leaves that outline as it was once the mark is taken off.
FILE_OUTLINE = "(s => [s.outlineStyle, s.outlineWidth, s.outlineColor].join(' '))(getComputedStyle(document.querySelector('input[type=file]')))"
PENDING_OUTLINE = "solid 3px rgb(196, 127, 0)"
PAGE_OUTLINE = "dotted 1px rgb(0, 0, 255)"


@pytest.mark.parametrize("who", ["window", "window-site-empties", "key", "other-file", "dropped"],
                         ids=["no-intervention", "site-empties-the-field", "key-on-the-field", "other-file-chosen", "same-name-dropped"])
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
    pressed = not who.startswith("window")
    page = bridge_chrome.open((FIXTURES / HOSTILE).resolve().as_uri())
    try:
        page.eval(OPEN_PANEL)
        page.eval(STUB)
        page.eval("""
          const send = window.webkit.messageHandlers.hunter.postMessage;
          window.webkit.messageHandlers.hunter.postMessage = (m) => m.type === "attach"
            ? (window.sent.push(m), new Promise((resolve) => { window.releaseFile = () => resolve({handed: true}); }))
            : send(m);
          // A site that uploads the delivered file and empties the field in its own input handler, registered before the bridge exists.
          document.querySelector('input[type=file]').addEventListener('input', (e) => { if (%s) e.target.value = ''; });""" % ("true" if who == "window-site-empties" else "false"))
        page.eval(FORM_JS)
        page.eval(BRIDGE_JS)
        page.wait("window.sent.some((m) => m.type === 'attach')")
        root = page.chrome.send("DOM.getDocument", {}, page.session)["root"]["nodeId"]
        node = page.chrome.send("DOM.querySelector", {"nodeId": root, "selector": "input[type=file]"}, page.session)["nodeId"]
        if who == "key":
            page.eval("document.querySelector('input[type=file]').focus()")
            press_key(page)  # the person's own key on that very field, while the hand-off is pending
        page.eval("window.changes = 0; document.addEventListener('change', () => { window.changes += 1; }, true)")
        if who in ("window", "window-site-empties", "key"):  # the window's call reaches the page first, as it does for WebKit's own delivery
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
            assert page.eval("window.changes") == 1  # the delivery is recognised before the site empties the field: no second copy
            if who == "window":
                # Intent (a click by the person is measured against what Hunter wrote): the CV that came through the window's picker is
                # known to the reading, so it is neither a moved answer nor a correction.
                read = page.eval("MiBusquedaForm.verify()")
                assert (read["moved"], read["changed"]) == (0, 0)
    finally:
        page.close()


@pytest.mark.parametrize("how", ["window-does-not-confirm", "page-swaps-the-file"])
def test_only_a_delivery_the_window_confirms_is_noted_as_hunters_and_it_is_the_file_first_delivered(bridge_chrome, tmp_path, how):
    # Intent (a click by the person is measured against what Hunter wrote): a file the window did not confirm is the person's, and a
    # file the site puts in the field after the delivery is not the one Hunter delivered; neither may read as an untouched CV.
    pdf = tmp_path / "CV.pdf"
    pdf.write_bytes(b"%PDF-1.4 synthetic cv for tests\n")
    page = bridge_chrome.open((FIXTURES / HOSTILE).resolve().as_uri())
    try:
        page.eval(OPEN_PANEL)
        page.eval(STUB)
        page.eval("""
          const send = window.webkit.messageHandlers.hunter.postMessage;
          window.webkit.messageHandlers.hunter.postMessage = (m) => m.type === "attach"
            ? (window.sent.push(m), new Promise((resolve) => { window.releaseFile = () => resolve({handed: %s}); }))
            : send(m);
          // A site that swaps the file for another of the same name in its own handler, registered before the bridge exists.
          document.querySelector('input[type=file]').addEventListener('input', (e) => { if (%s) {
            const t = new DataTransfer(); t.items.add(new File(['%%PDF-1.4 swapped'], 'CV.pdf')); e.target.files = t.files; } });"""
                  % ("false" if how == "window-does-not-confirm" else "true", "true" if how == "page-swaps-the-file" else "false"))
        page.eval(FORM_JS)
        page.eval(BRIDGE_JS)
        page.wait("window.sent.some((m) => m.type === 'attach')")
        root = page.chrome.send("DOM.getDocument", {}, page.session)["root"]["nodeId"]
        node = page.chrome.send("DOM.querySelector", {"nodeId": root, "selector": "input[type=file]"}, page.session)["nodeId"]
        page.eval("HTMLInputElement.prototype.showPicker = function () {}; window.HunterEntrega(window.sent.find((m) => m.type === 'attach').token)")
        page.chrome.send("DOM.setFileInputFiles", {"files": [str(pdf)], "nodeId": node}, page.session)
        page.eval("window.releaseFile()")
        page.wait(f"({PANEL_TEXT}).includes('Elegiste tú el archivo')" if how == "window-does-not-confirm"
                  else "window.sent.some((m) => m.type === 'agent' && !m.stop)")
        read = page.eval("MiBusquedaForm.verify()")
        assert (read["moved"], read["changed"]) != (0, 0)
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


@pytest.mark.parametrize("how", ["confirms", "confirms-and-the-site-empties-the-field", "confirms-with-the-panel-closed", "leaves-it-empty"])
def test_a_picker_the_window_saw_open_gets_no_copy_and_the_panel_follows_what_the_person_does(bridge_chrome, tmp_path, how):
    # Intent (a field the person acted on is never rewritten, the person's control ends the agent's turn, and the panel says who
    # attached what): the window answers choosing when the person's own file panel is open; the field stays pending and no
    # request reaches the agent, and a file chosen afterwards leaves «Te tocan» for «Elegiste tú» without asking again, and the
    # field loses Hunter's pending outline (the page's own comes back), also with the panel closed. The double never closes a
    # dialog: leaves-it-empty only observes the pending field.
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
            ? (window.sent.push(m), Promise.resolve({handed: false, choosing: true}))
            : send(m);
          // A page that uploads the chosen file and empties the field in a handler registered before Hunter's bridge exists.
          document.querySelector('input[type=file]').addEventListener('input', (e) => { if (window.empties) e.target.value = ''; });
          document.querySelector('input[type=file]').style.outline = '1px dotted rgb(0, 0, 255)';  // the page's own""")
        page.eval(FORM_JS)
        page.eval(BRIDGE_JS)
        page.wait(f"({PANEL_TEXT}).includes('No pude llenarlo')")  # pending for the person, nothing attached by Hunter
        assert page.eval("document.querySelector('input[type=file]').files.length") == 0
        assert page.eval(FILE_OUTLINE) == PENDING_OUTLINE
        assert not page.eval("window.sent.some((m) => m.type === 'agent' && !m.stop)")
        page.eval("window.changes = 0; document.addEventListener('change', () => { window.changes += 1; }, true)")
        confirms = how != "leaves-it-empty"
        if how == "confirms-with-the-panel-closed":
            page.eval("""[...document.getElementById('mi-busqueda-panel').shadowRoot.querySelectorAll('button')]
              .find((b) => b.getAttribute('aria-label') === 'Cerrar').click()""")
            root = page.chrome.send("DOM.getDocument", {}, page.session)["root"]["nodeId"]
            node = page.chrome.send("DOM.querySelector", {"nodeId": root, "selector": "input[type=file]"}, page.session)["nodeId"]
            page.chrome.send("DOM.setFileInputFiles", {"files": [str(mine)], "nodeId": node}, page.session)
            page.wait(f"{FILE_OUTLINE} === {json.dumps(PAGE_OUTLINE)}")
            assert not page.eval("!!document.getElementById('mi-busqueda-panel')")  # the closed panel stays closed
        elif confirms:
            page.eval("""
              window.panelHost = document.getElementById('mi-busqueda-panel');
              [...window.panelHost.shadowRoot.querySelectorAll('button')].find((b) => b.textContent === 'Comprobar ahora').click();
              window.empties = %s;""" % ("true" if how == "confirms-and-the-site-empties-the-field" else "false"))
            root = page.chrome.send("DOM.getDocument", {}, page.session)["root"]["nodeId"]
            node = page.chrome.send("DOM.querySelector", {"nodeId": root, "selector": "input[type=file]"}, page.session)["nodeId"]
            page.chrome.send("DOM.setFileInputFiles", {"files": [str(mine)], "nodeId": node}, page.session)
            page.wait(f"({PANEL_TEXT}).includes('Elegiste tú el archivo')")
            assert page.eval(FILE_OUTLINE) == PAGE_OUTLINE  # Hunter's pending outline went, and the page's own is back
            assert "No pude llenarlo" not in page.eval(PANEL_TEXT)
            kept = page.eval("(async () => { const f = document.querySelector('input[type=file]').files; return [f.length, f[0] && f[0].name, f[0] && await f[0].text()]; })()", wait=True)
            assert kept == ([0, None, None] if how == "confirms-and-the-site-empties-the-field" else [1, "CV.pdf", mine.read_text()])
            assert page.eval("window.changes") == 1
            # The panel changed in place: the same node, with the reading made before the choice still on it, marked as out of date.
            assert page.eval("window.panelHost === document.getElementById('mi-busqueda-panel')")
            text = page.eval(PANEL_TEXT)
            assert "Última comprobación" in text and "Cambió algo después" in text and "Si cambias algo" not in text
        else:
            assert "Elegiste tú" not in page.eval(PANEL_TEXT)
            assert page.eval(FILE_OUTLINE) == PENDING_OUTLINE
    finally:
        page.close()


def test_a_same_name_file_that_arrives_while_the_window_denies_the_hand_off_is_the_persons_not_hunters(bridge_chrome, tmp_path):
    # Intent (the panel says «CV subido» only for a file the window delivered): a CV.pdf in the field that the window did not confirm.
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
          HTMLInputElement.prototype.showPicker = function () {};""")
        page.eval(FORM_JS)
        page.eval(BRIDGE_JS)
        page.wait("window.sent.some((m) => m.type === 'attach')")
        root = page.chrome.send("DOM.getDocument", {}, page.session)["root"]["nodeId"]
        node = page.chrome.send("DOM.querySelector", {"nodeId": root, "selector": "input[type=file]"}, page.session)["nodeId"]
        page.eval("window.changes = 0; document.addEventListener('change', () => { window.changes += 1; }, true)")
        token = page.eval("window.sent.find((m) => m.type === 'attach').token")
        assert page.eval(f"window.HunterEntrega({json.dumps(token)})") is True
        page.chrome.send("DOM.setFileInputFiles", {"files": [str(mine)], "nodeId": node}, page.session)
        page.eval("window.releaseFile(false)")
        page.wait(f"({PANEL_TEXT}).includes('Elegiste tú el archivo')")
        assert "CV subido" not in page.eval(PANEL_TEXT)
        kept = page.eval("(async () => { const f = document.querySelector('input[type=file]').files; return [f.length, f[0] && f[0].name, f[0] && await f[0].text()]; })()", wait=True)
        assert kept == [1, "CV.pdf", mine.read_text()]
        assert page.eval("window.changes") == 1
        assert not page.eval("window.sent.some((m) => m.type === 'agent' && !m.stop)")  # the person's file ends the agent's turn too
    finally:
        page.close()


@pytest.mark.parametrize("agent", [True, False], ids=["agent-on", "agent-off"])
@pytest.mark.parametrize("when", ["after-the-picker-opened", "before-the-picker-opened"])
def test_a_same_name_file_the_page_announces_itself_is_kept_and_attributed_to_nobody(bridge_chrome, tmp_path, when, agent):
    # Intent (the panel says «CV subido» only for a file the window delivered, and «Elegiste tú» only for one the person chose):
    # a page that restores a same-name file and fires its own change, before or after Hunter's picker is asked to open, with the
    # window denying. The turn stops, and the panel does not say the person took the page. The field stays pending, and its row
    # says a file appeared that the person did not choose (with the agent off it is the only line that says so), never
    # «No pude llenarlo» beside a field that holds a file.
    page = bridge_chrome.open((FIXTURES / HOSTILE).resolve().as_uri())
    try:
        page.eval(OPEN_PANEL)
        page.eval(STUB)
        page.eval("""
          const send = window.webkit.messageHandlers.hunter.postMessage;
          window.webkit.messageHandlers.hunter.postMessage = (m) => m.type === "attach"
            ? (window.sent.push(m), new Promise((resolve) => { window.releaseFile = (handed) => resolve({handed}); }))
            : m.type === "fill" ? send(m).then((a) => ({...a, agente: %s})) : send(m);
          HTMLInputElement.prototype.showPicker = function () {};
          window.restore = () => {
            const input = document.querySelector('input[type=file]');
            const transfer = new DataTransfer();
            transfer.items.add(new File(["%%PDF-1.4 restored by the page\\n"], "CV.pdf", {type: "application/pdf"}));
            input.files = transfer.files;
            input.dispatchEvent(new Event("change", {bubbles: true}));
          };""" % ("true" if agent else "false"))
        page.eval(FORM_JS)
        page.eval(BRIDGE_JS)
        page.wait("window.sent.some((m) => m.type === 'attach')")
        token = page.eval("window.sent.find((m) => m.type === 'attach').token")
        if when == "before-the-picker-opened":
            page.eval("window.restore()")
        # The picker is not opened over a file the page already put there (the window would answer it with Hunter's copy).
        assert page.eval(f"window.HunterEntrega({json.dumps(token)})") is (when == "after-the-picker-opened")
        if when == "after-the-picker-opened":
            page.eval("window.restore()")
        page.eval("window.releaseFile(false)")
        page.wait(f"({PANEL_TEXT}).includes('Te tocan 1')")
        text = page.eval(PANEL_TEXT)
        assert "Apareció un archivo que no elegiste: revisa que sea el que quieres enviar." in text
        assert "No pude llenarlo" not in text
        assert "CV subido" not in text and "Elegiste tú" not in text and "Tomaste el control" not in text
        assert page.eval(FILE_OUTLINE) == PENDING_OUTLINE  # still the person's to review
        if agent:
            page.wait(f"({PANEL_TEXT}).includes('sin que lo eligieras')")  # the turn stopped for a reason that is true
        kept = page.eval("(async () => { const f = document.querySelector('input[type=file]').files; return [f.length, f[0] && f[0].name, f[0] && await f[0].text()]; })()", wait=True)
        assert kept == [1, "CV.pdf", "%PDF-1.4 restored by the page\n"]
        assert not page.eval("window.sent.some((m) => m.type === 'agent' && !m.stop)")
    finally:
        page.close()


def test_a_file_the_person_chooses_while_hunter_waits_on_the_next_field_leaves_the_pending_list_and_keeps_the_rest_of_the_panel(bridge_chrome, tmp_path):
    # Intent (the panel follows what the person chose, without undoing anything else on it): the CV field is left pending, the
    # person fills it while Hunter still waits on the cover-letter field of the same step, and the summary drawn afterwards lists the
    # CV as theirs, the letter as Hunter's, and the question left for them still as theirs.
    mine = tmp_path / "elsewhere" / "CV.pdf"
    mine.parent.mkdir()
    mine.write_bytes(b"%PDF-1.4 the person's own CV, not Hunter's\n")
    page = bridge_chrome.open((FIXTURES / HOSTILE).resolve().as_uri())
    try:
        page.eval(OPEN_PANEL)
        page.eval(STUB)
        page.eval("""
          window.leaveCity = true;
          document.body.insertAdjacentHTML("beforeend", '<label>Carta de presentación <input type="file" name="cover_letter"></label>');
          const send = window.webkit.messageHandlers.hunter.postMessage;
          window.webkit.messageHandlers.hunter.postMessage = (m) => {
            if (m.type === "attach") {
              window.sent.push(m);
              return m.which === "resume" ? Promise.resolve({handed: false, choosing: true})
                : new Promise((resolve) => { window.releaseLetter = () => resolve({handed: false}); });
            }
            if (m.type !== "fill") return send(m);
            return send(m).then((a) => ({...a, note_file: {...a.file, name: "Carta.pdf"},
              fields: [...a.fields, {id: MiBusquedaForm.describe().find((f) => f.name === "cover_letter").id, label: "", action: "file", which: "note"}]}));
          };""")
        page.eval(FORM_JS)
        page.eval(BRIDGE_JS)
        page.wait("window.sent.filter((m) => m.type === 'attach').length === 2")
        root = page.chrome.send("DOM.getDocument", {}, page.session)["root"]["nodeId"]
        node = page.chrome.send("DOM.querySelector", {"nodeId": root, "selector": "input[name=resume]"}, page.session)["nodeId"]
        page.chrome.send("DOM.setFileInputFiles", {"files": [str(mine)], "nodeId": node}, page.session)
        page.eval("window.releaseLetter()")
        page.wait(f"({PANEL_TEXT}).includes('Elegiste tú el archivo')")
        text = page.eval(PANEL_TEXT)
        assert "No pude llenarlo" not in text
        assert "Where are you currently based?" in text  # the question left for the person is still theirs
        assert page.eval("document.querySelector('input[name=cover_letter]').files[0]?.name") == "Carta.pdf"
        kept = page.eval("(async () => { const f = document.querySelector('input[name=resume]').files; return [f.length, f[0] && await f[0].text()]; })()", wait=True)
        assert kept == [1, mine.read_text()]
        # Chosen before the summary was drawn: the CV field carries no pending outline of Hunter's, the letter Hunter's filled one.
        assert page.eval(FILE_OUTLINE.replace("input[type=file]", "input[name=resume]")).startswith("none")
        assert page.eval(FILE_OUTLINE.replace("input[type=file]", "input[name=cover_letter]")) == "solid 3px rgb(26, 127, 55)"
    finally:
        page.close()


WORKDAY_LATE = """
window.sent = []; window.fills = 0; window.linkedin = "https://www.linkedin.com/in/ana-ficticia";
const labelled = (label) => MiBusquedaForm.describe().filter((f) => f.label === label).map((f) => f.id);
const action = new URL("/jobs/1234567/applications", document.baseURI).href;
document.querySelectorAll("form").forEach((f) => { f.setAttribute("action", action); f.setAttribute("method", "post"); });
window.webkit = {messageHandlers: {hunter: {postMessage: (message) => {
  window.sent.push(message);
  if (message.type === "fill") {
    window.fills += 1;
    const first = window.fills === 2;
    return Promise.resolve({ok: true, company: "Example Co", title: "Role", agente: true, warnings: [], vacancy: {destinations: [action]},
      ...(first ? {file: {name: "CV.pdf", data: "%s"}, fields: labelled("Resume/CV").map((id) => ({id, label: "", action: "file", which: "resume"}))} : {fields: []})});
  }
  if (message.type === "attach") return new Promise((resolve) => { window.releaseAttach = () => resolve({handed: false, choosing: true}); });
  if (message.stop) return Promise.resolve({stopped: true});
  if (window.fills < 4) return Promise.resolve({ok: true, helps: [], fields: []});
  return new Promise((resolve) => { window.releaseAgent = () => resolve({ok: true, helps: [], fields: []}); });
}}}};
""" % PDF_B64


def test_a_file_hand_off_that_ends_after_the_page_moved_on_does_not_stop_the_new_steps_turn(tmp_path_factory):
    # Intent (the person's control ends the turn of the step it happened in, and nothing of an earlier step redraws or stops the
    # current one): the CV hand-off of an earlier step is still pending with the person's picker open while the page goes to
    # another step and back, whose agent turn is waiting for the model when the old hand-off ends.
    show = "document.getElementById('step1').hidden = %s; document.getElementById('step2').hidden = %s;"
    with workday_page(tmp_path_factory, WORKDAY_LATE) as page:
        page.eval(show % ("true", "false"))  # the second step: its CV hand-off waits on the person's open picker
        page.wait("window.sent.some((m) => m.type === 'attach')", timeout=15)
        page.eval(show % ("false", "true"))
        page.wait("window.fills === 3", timeout=15)
        page.eval(show % ("true", "false"))  # and the page comes back to a step whose turn waits for the model
        page.wait("window.fills === 4 && window.sent.filter((m) => m.type === 'agent' && !m.stop).length === 3", timeout=15)
        page.eval("window.releaseAgent()")
        page.wait(f"!({PANEL_TEXT}).includes('está revisando') && ({PANEL_TEXT}).includes('Hunter no envió')", timeout=15)
        page.eval("window.releaseAttach()")
        # The old hand-off ends last; the time to let its summary draw, were it not dropped, is the only thing waited for.
        page.eval("new Promise((done) => setTimeout(done, 500))", wait=True)
        assert "No pude llenarlo" not in page.eval(PANEL_TEXT)  # the earlier step's pending CV is not the current step's
        assert "Tomaste el control" not in page.eval(PANEL_TEXT)
        assert not page.eval("window.sent.some((m) => m.type === 'agent' && m.stop)")
