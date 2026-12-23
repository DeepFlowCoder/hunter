"""Settings navigation and laboratory visibility never perform credential reads."""
from tooling import role_fit, second_reader
from tooling import ui_base
from tests.test_app import running  # noqa: F401
from tests.test_discover import env  # noqa: F401


def test_laboratory_is_opt_in_and_independent_of_scoring(running, stub_credential_store):
    b = running.browser
    assert not second_reader.laboratory() and role_fit.enabled()
    page = b.get('/ajustes')[2]
    assert 'href=/ajustes/laboratorio' not in page
    for url in ('/comparar', '/ajustes/laboratorio'):
        assert b.get(url)[1]['Location'] == '/ajustes'
    token = b.csrf('/ajustes')
    assert b.post('/ajustes/laboratorio/mostrar', {'estado': 'on'})[0] == 403
    b.post('/ajustes/laboratorio/mostrar', {'csrf': token, 'estado': 'on'})
    assert second_reader.laboratory() and role_fit.enabled()
    assert 'href=/comparar' in b.get('/ajustes')[2]
    assert b.get('/ajustes/laboratorio')[1]['Location'] == '/comparar'  # the one-box page is folded into Comparar
    page = b.get('/comparar')[2]
    assert b.get('/comparar')[0] == 200 and 'href=/perfil#encaje>Lo que busco › Encaje por rol' in page
    b.post('/ajustes/laboratorio/mostrar', {'csrf': token, 'estado': 'off'})
    assert role_fit.enabled()  # Hiding the tools never changes the scoring switch.
    assert b.get('/comparar')[1]['Location'] == '/ajustes'


def test_settings_sections_and_short_profile(running):
    b = running.browser
    page = b.get('/ajustes')[2]
    for text in ('Lo que busco', 'Claude y gastos', 'Mis datos', 'Fuentes y conexiones', 'Teléfono'):
        assert text in page
    profile = b.get('/perfil')[2]
    assert '<button class=p>' not in profile[:profile.index('</main>')]  # every «Editar» form saves with a quiet button; none competes
    assert 'action=/perfil/modelo' not in profile and 'action=/perfil/encaje/listas' in profile  # the lists form is always there; the one switch is in Claude y gastos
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
    for step, label in [('1', 'Listo, abrir la vacante'), ('2', 'Abrir página oficial'), ('3', 'Sí, hoy')]:
        body = _main(b.get(base + '&paso=' + step)[2])
        assert label in body
        assert len(re.findall(r'class=(?:p\b|"btn p")', body)) == 1
        assert ('value=Applied' in body) == (step == '3')
        assert _db(running, 'SELECT status FROM opportunities WHERE key=?', (key,)) == [('To Apply',)]
    assert not re.search(r'class=(?:p\b|"btn p")', _main(b.get('/decidir?vista=sin-descripcion')[2]))
    assert len(re.findall(r'class=(?:p\b|"btn p")', _main(b.get('/?carril=curso')[2]))) <= 1  # the open case fills only its first
    from tooling import bank
    rec = bank.candidate('story', 'Cierre', 'Situación · Acción · Resultado')
    bank.accept([rec], {rec['id']})
    assert 'class=cover' in b.get('/banco')[2]  # the coverage is one line of theme chips, not a table
