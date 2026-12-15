"""Settings navigation and laboratory visibility never perform credential reads."""
from tooling import role_fit, second_reader
from tooling import ui_base
from tests.test_app import running  # noqa: F401
from tests.test_discover import env  # noqa: F401


def test_laboratory_is_opt_in_and_independent_of_scoring(running, stub_credential_store):
    b = running.browser
    assert not second_reader.laboratory() and not role_fit.enabled()
    page = b.get('/ajustes')[2]
    assert 'href=/ajustes/laboratorio' not in page
    for url in ('/comparar', '/ajustes/laboratorio'):
        assert b.get(url)[1]['Location'] == '/ajustes'
    token = b.csrf('/ajustes')
    assert b.post('/ajustes/laboratorio/mostrar', {'estado': 'on'})[0] == 403
    b.post('/perfil/encaje', {'csrf': token, 'estado': 'on'})
    assert not role_fit.enabled()
    b.post('/ajustes/laboratorio/mostrar', {'csrf': token, 'estado': 'on'})
    assert second_reader.laboratory() and not role_fit.enabled()
    assert 'href=/ajustes/laboratorio' in b.get('/ajustes')[2]
    assert 'Encaje por rol' in b.get('/ajustes/laboratorio')[2]
    assert b.get('/comparar')[0] == 200
    b.post('/perfil/encaje', {'csrf': token, 'estado': 'on', 'centavos': '100'})
    b.post('/ajustes/laboratorio/mostrar', {'csrf': token, 'estado': 'off'})
    assert role_fit.enabled()  # Hiding the tools never changes the scoring switch.
    assert b.get('/comparar')[1]['Location'] == '/ajustes'


def test_settings_sections_and_short_profile(running):
    b = running.browser
    page = b.get('/ajustes')[2]
    for text in ('Lo que busco', 'Claude y gastos', 'Mis datos', 'Fuentes y conexiones', 'Teléfono'):
        assert text in page
    profile = b.get('/perfil')[2]
    assert profile.count('<button class=p>Guardar</button>') == 1
    assert 'action=/perfil/modelo' not in profile and 'action=/perfil/encaje' in profile  # the fit switch lives in Lo que busco, its lists only once it is on
    assert 'action=/perfil/clave' in b.get('/ajustes/claude')[2]
    assert 'action=/fuentes/revisar' in b.get('/fuentes')[2]
    assert 'action=/telefono/activar' not in b.get('/fuentes')[2]
    assert 'action=/telefono/activar' in b.get('/ajustes/telefono')[2]
    assert ui_base.SECTION['/comparar'] == '/ajustes'


def _main(body):
    return body.split('<main', 1)[1].split('</main>', 1)[0]


def test_list_actions_are_tinted_and_application_has_three_distinct_steps(running):
    import re
    import urllib.parse
    from tests.test_app import _key, _db
    b = running.browser
    key = _key(running, 'Senior Program Manager, Operations')
    b.post('/disposicion', {'csrf': b.csrf(), 'k': key, 'd': 'aplicar'})
    base = '/vacante?k=' + urllib.parse.quote(key, safe='')
    for step, label in [('1', 'CV listo, continuar'), ('2', 'Abrir página oficial'), ('3', 'Sí, hoy')]:
        body = _main(b.get(base + '&paso=' + step)[2])
        assert label in body
        assert len(re.findall(r'class=(?:p\b|"btn p")', body)) == 1
        assert ('value=Applied' in body) == (step == '3')
        assert _db(running, 'SELECT status FROM opportunities WHERE key=?', (key,)) == [('To Apply',)]
    assert not re.search(r'class=(?:p\b|"btn p")', _main(b.get('/decidir?vista=sin-descripcion')[2]))
    assert len(re.findall(r'class=(?:p\b|"btn p")', _main(b.get('/proceso')[2]))) <= 1  # Te toca fills only its first
    assert 'class=review-table' in b.get('/banco')[2]
    assert 'data-label="Historias"' in b.get('/banco')[2]
