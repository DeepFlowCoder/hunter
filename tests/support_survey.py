"""Helpers and fixtures of test_survey.py that other test files share; imported from here, never from the test file."""
import html.parser


FORM = {
    "q_do": "* análisis de datos para decisiones\nmejora de procesos\n* análisis de datos para decisiones",
    "q_avoid": "ventas en frío",
    "q_strengths": "* SQL\nPython\ncoordinación de equipos",
    "q_learn": "aprendizaje automático aplicado",
    "q_new": "40",
    "q_level": "senior\nlead",
    "q_salary": "480,000",
    "q_currency": "MXN",
    "q_mode": "hibrido",
    "q_places": "CDMX\nremote mexico",
}


def _post(b, path, form):
    return b.post(path, {"csrf": b.csrf("/perfil"), **form})


class _Form(html.parser.HTMLParser):
    """A screen as the person meets it: what the form posting to `action` would send if pressed now (`sends`, plus
    its hidden fields but the token in `hidden`), each of its fields' attributes, the order of fields and notes, and
    the words of each note with an id."""

    def __init__(self, action):
        super().__init__()
        self.action, self.inside = action, False
        self.sends, self.hidden, self.attrs, self.notes, self.order, self.text = {}, {}, {}, {}, [], ""
        self.textarea = self.select = self.note = None
        self.options = []

    @classmethod
    def read(cls, page, action):
        form = cls(action)
        form.feed(page)
        return form

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        name = a.get("name")
        if tag == "form":
            self.inside = a.get("action") == self.action
        elif tag == "input" and name and self.inside and a.get("type") == "hidden":
            if name != "csrf":
                self.hidden[name] = a.get("value", "")
        elif tag in ("input", "textarea", "select") and name and self.inside:
            self.attrs[name] = a
            self.order.append(name)
            if tag == "textarea":
                self.textarea, self.sends[name] = name, ""
            elif tag == "select":
                self.select, self.options = name, []
            elif a.get("type") != "checkbox" or "checked" in a:  # a box travels only when ticked
                self.sends[name] = a.get("value", "")
        elif tag == "option" and self.select:
            self.options.append({"value": a.get("value"), "selected": "selected" in a, "text": ""})
        elif tag == "p" and a.get("id"):
            self.note = a["id"]
            self.notes[self.note] = ""
            self.order.append(self.note)

    def handle_endtag(self, tag):
        if tag == "form":
            self.inside = False
        elif tag == "textarea":
            self.textarea = None
        elif tag == "select" and self.select:
            # The selected option, else the first; an option without a value sends its words.
            chosen = next((o for o in self.options if o["selected"]), self.options[0])
            self.sends[self.select] = chosen["text"] if chosen["value"] is None else chosen["value"]
            self.select = None
        elif tag == "p":
            self.note = None

    def handle_data(self, data):
        self.text += data
        if self.textarea:
            self.sends[self.textarea] += data
        if self.select and self.options:
            self.options[-1]["text"] += data
        if self.note:
            self.notes[self.note] += data
