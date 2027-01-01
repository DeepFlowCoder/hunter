"""The extension scripts the way each host loads them, read once for every test that mounts a page: the form window injects
`form_window.js`, `form_workday.js` and `form.js` (form.js reads the first two while it loads); the extension never has `form_window.js`.
The order the window really delivers is asserted on its own in `tests/test_formulario_ui.py`, never derived from here."""
from pathlib import Path

EXTENSION = Path(__file__).resolve().parent.parent / "extension"


def read(*names):
    return "\n".join((EXTENSION / name).read_text(encoding="utf-8") for name in names)


WINDOW_JS = read("form_window.js", "form_workday.js", "form.js")
EXTENSION_JS = read("form_workday.js", "form.js")
