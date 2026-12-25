"""Helpers and fixtures of test_decision_cards.py that other test files share; imported from here, never from the test file."""
import html
import html.parser


ROLE = "Senior Program Manager, Operations"  # at Example Co: the one recorded role over the threshold


class _Page(html.parser.HTMLParser):
    """A page's cards (<article data-card>) with their title, text, forms and links, and every form of the page."""

    def __init__(self):
        super().__init__()
        self.cards, self.forms = [], []
        self.card = self.form = self.button = self.link = None
        self.title = False

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "article" and "data-card" in a:
            self.card = {"kind": a["data-card"], "title": "", "text": "", "forms": [], "links": []}
            self.cards.append(self.card)
        elif tag in ("h2", "h3") and self.card is not None:
            self.title = True
        elif tag == "form":
            self.form = {"action": a.get("action"), "method": a.get("method"), "fields": {}, "required": [], "buttons": [],
                         "upload": a.get("data-subida") or a.get("data-carpeta")}  # a picker posts the chosen file from the page's script
            self.forms.append(self.form)
            if self.card is not None:
                self.card["forms"].append(self.form)
        elif tag == "input" and self.form is not None and a.get("name"):
            if a.get("type") != "checkbox":  # a tick travels only when the person makes it
                self.form["fields"][a["name"]] = a.get("value", "")
            if "required" in a:
                self.form["required"].append(a["name"])
        elif tag == "button" and self.form is not None:
            self.button = {"name": a.get("name"), "value": a.get("value", ""), "label": ""}
            self.form["buttons"].append(self.button)
        elif tag == "a" and self.card is not None:
            self.link = {"href": a.get("href"), "label": "", "target": a.get("target"), "rel": a.get("rel")}
            self.card["links"].append(self.link)

    def handle_endtag(self, tag):
        if tag == "article":
            self.card = None
        elif tag in ("h2", "h3"):
            self.title = False
        elif tag == "form":
            self.form = None
        elif tag == "button":
            self.button = None
        elif tag == "a":
            self.link = None

    def handle_data(self, data):
        if self.card is not None:
            self.card["text"] += data
            if self.title:
                self.card["title"] += data
        if self.button is not None:
            self.button["label"] += data
        if self.link is not None:
            self.link["label"] += data


def read(page):
    parser = _Page()
    parser.feed(page)
    return parser


def cards_of(page):
    return read(page).cards


def card(page, title):
    found = [c for c in cards_of(page) if c["title"] == title]
    assert len(found) == 1, [c["title"] for c in cards_of(page)]
    return found[0]


def button(holder, label):
    """(form, button) for the one button with that label among the forms of a card or a page."""
    forms = holder["forms"] if isinstance(holder, dict) else holder.forms
    found = [(f, b) for f in forms for b in f["buttons"] if b["label"] == label]
    assert len(found) == 1, [b["label"] for f in forms for b in f["buttons"]]
    return found[0]


def press(b, holder, label, **typed):
    """What a browser sends on that click: the button's form, with what the person typed or ticked."""
    form, pressed = button(holder, label)
    fields = {**form["fields"], **typed}
    if pressed["name"]:
        fields[pressed["name"]] = pressed["value"]
    assert form["method"] == "post"
    return b.post(form["action"], fields)


def link(c, label):
    found = [a for a in c["links"] if a["label"] == label]
    assert len(found) == 1, [a["label"] for a in c["links"]]
    return found[0]
