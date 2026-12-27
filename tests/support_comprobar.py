"""Helpers the «Comprobar ahora» journeys share: a read counter installed before the code under test, and the panel reached
through the browser's DOM tree and real mouse events (its shadow root is closed)."""

PANEL = "MiBusquedaForm.panel({company: 'X', title: 'Y', filled: [], left: %s, warnings: [], check: globalThis.check || MiBusquedaForm.inspect})"

WATCH = """(() => {
  globalThis.reads = [];
  globalThis.mark = 0;
  const watched = [[HTMLInputElement, ['value', 'validity', 'checked', 'files']], [HTMLTextAreaElement, ['value', 'validity']],
                   [HTMLSelectElement, ['value', 'validity']], [HTMLFormElement, ['elements']], [Node, ['textContent']]];
  for (const [type, props] of watched) for (const prop of props) {
    const real = Object.getOwnPropertyDescriptor(type.prototype, prop);
    Object.defineProperty(type.prototype, prop, {configurable: true, get() {
      reads.push(this instanceof HTMLFormElement ? 'form:' + this.id : this instanceof Element && prop === 'textContent'
        ? 'text:' + (this.id || this.nodeName) : this.name || this.id); return real.get.call(this); }});
  }
  globalThis.calls = 0;
  globalThis.check = () => { calls += 1; return MiBusquedaForm.inspect(); };
})()"""


def nodes(page):
    """Every element of the page, closed shadow roots included, as the browser's DOM tree lists them."""
    root = page.chrome.send("DOM.getDocument", {"depth": -1, "pierce": True}, page.session)["root"]
    stack = [root]
    while stack:
        node = stack.pop()
        yield node
        stack += node.get("children", []) + node.get("shadowRoots", [])


def panel_node(page, tag, text):
    for node in nodes(page):
        if node.get("nodeName") == tag and "".join(c.get("nodeValue", "") for c in node.get("children", [])) == text:
            return node["backendNodeId"]
    raise AssertionError(f"the panel shows no {tag} reading {text!r}")


def press(page, backend):
    """A trusted left click at the centre of the node, the way a person presses it."""
    box = page.chrome.send("DOM.getBoxModel", {"backendNodeId": backend}, page.session)["model"]["content"]
    x, y = (box[0] + box[4]) / 2, (box[1] + box[5]) / 2
    for kind in ("mousePressed", "mouseReleased"):
        page.chrome.send("Input.dispatchMouseEvent", {"type": kind, "x": x, "y": y, "button": "left", "clickCount": 1}, page.session)


def send_by_hand(page):
    """The person's send: a trusted mouse press on the page's own submit button (the harness counts window.submitted)."""
    for node in nodes(page):
        if node.get("nodeName") == "BUTTON" and node.get("attributes", [])[:2] == ["type", "submit"]:
            return press(page, node["backendNodeId"])
    raise AssertionError("the page shows no submit button")


def shown_sentence(page):
    """What the panel shows under «Comprobar ahora» after pressing it."""
    button = panel_node(page, "BUTTON", "Comprobar ahora")
    press(page, button)
    remote = page.chrome.send("DOM.resolveNode", {"backendNodeId": button}, page.session)["object"]["objectId"]
    return page.chrome.send("Runtime.callFunctionOn", {
        "objectId": remote, "returnByValue": True,
        "functionDeclaration": "function () { return this.nextElementSibling.textContent; }"}, page.session)["result"]["value"]


def panel_texts(page):
    return ["".join(c.get("nodeValue", "") for c in node.get("children", [])) for node in nodes(page) if node.get("nodeName") == "P"]


def panel_texts_after(page, context, pressed):
    page.eval(PANEL % "[]", context)
    if pressed:
        shown_sentence(page)
    return panel_texts(page)


def panel_sentence(page, context, before=""):
    page.eval(PANEL % "[]", context)
    if before:
        page.eval(before)
    return shown_sentence(page)

# Edits after the fill that keep the CV selected while the browser would leave it out of the send (or send its name only).
UPLOAD_LOSSES = (
    "document.querySelector('form').removeAttribute('enctype');",
    "document.querySelector('form').enctype = 'text/plain';",
    "document.querySelector('input[type=file]').disabled = true;",
    "document.querySelector('input[type=file]').removeAttribute('name');",
    "const f = document.querySelector('input[type=file]'), fs = document.createElement('fieldset'); fs.disabled = true; f.before(fs); fs.append(f);",
)
