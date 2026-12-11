import re
from tooling import ui_text
from tests.test_app import running  # noqa: F401
from tests.test_discover import env  # noqa: F401


def test_display_formatting_keeps_dates_and_estimates_readable():
    assert ui_text.date('2026-12-02T10:30:00') == '2 dic 2026'
    assert ui_text.date(None) == 'sin fecha'
    assert ui_text.money(0.001) == '1 centavo de dólar'
    assert ui_text.money(0.10) == '10 centavos de dólar'
    assert ui_text.money(None) == 'precio no disponible'
    assert ui_text.lane('ai-adjacent') == 'Tecnología aplicada'
    assert ui_text.document('variantes/Program-Regulated.pdf') == 'CV para programas y operaciones · PDF'
    assert ui_text.document('mis-notas/Historia personal.md') == 'Historia personal.md'


def test_settings_text_hides_implementation_names(running):
    b = running.browser
    for url in ('/ajustes', '/perfil', '/ajustes/claude', '/ajustes/telefono'):
        body = b.get(url)[2].split('<main', 1)[1].split('</main>', 1)[0]
        # User-edited profile keywords retain their exact meaning and spelling.
        body = re.sub(r'<textarea\b.*?</textarea>|<script\b.*?</script>', '', body, flags=re.S)
        visible = re.sub(r'<[^>]*>', ' ', body)
        assert not re.search(r'claude-(?:haiku|sonnet|opus)|deepseek-v\d|data/|docs/|\b\d{4}-\d{2}-\d{2}\b|\b(?:Mi|Mis)\b(?! datos)', visible), (url, visible)
