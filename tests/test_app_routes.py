"""Route table and per-route answers of the local app.

Intent: app.py is split by screen without changing behavior,
so every route must keep existing and answer the same way. EXPECTED was observed on
the unsplit app.py (one authenticated session, synthetic data), not computed here.
"""
import re
import urllib.parse

import pytest

from tooling import actualizaciones, bank, survey
from tests.test_app import _db, running  # noqa: F401 (fixture)
from tests.test_discover import env  # noqa: F401 (fixture)

# GET answers: status and, for pages, the first <h1>; for redirects, the Location.
GET_EXPECTED = {
    '/': (200, 'Cómo va'),
    '/?k': (200, 'Cómo va'),
    '/ajustes': (200, 'Ajustes'),
    '/ajustes?k': (200, 'Ajustes'),
    '/ajustes/claude': (200, 'Claude y gastos'),
    '/ajustes/claude?k': (200, 'Claude y gastos'),
    '/ajustes/laboratorio': (303, '/ajustes'),
    '/ajustes/laboratorio?k': (303, '/ajustes'),
    '/ajustes/telefono': (200, 'Teléfono'),
    '/ajustes/telefono?k': (200, 'Teléfono'),
    '/banco': (200, 'Historias'),
    '/banco?k': (200, 'Historias'),
    '/biblioteca': (200, 'Biblioteca'),
    '/biblioteca?k': (200, 'Biblioteca'),
    '/bienvenida': (200, 'Agregar un perfil'),
    '/bienvenida?k': (200, 'Agregar un perfil'),
    '/borrador': (404, None),
    '/borrador?k': (200, 'Postulación · Senior Program Manager, Operations'),
    '/capturar': (200, 'Mandar una vacante'),
    '/capturar?k': (200, 'Mandar una vacante'),
    '/claude': (303, '/'),
    '/claude?k': (303, '/'),
    '/comparar': (303, '/ajustes'),
    '/comparar?k': (303, '/ajustes'),
    '/contactos': (200, 'Contactos'),
    '/contactos?k': (200, 'Contactos'),
    '/decidir': (200, 'Decidir'),
    '/decidir?k': (200, 'Decidir'),
    '/documentos': (200, 'Documentos'),
    '/documentos?k': (200, 'Documentos'),
    '/documentos/archivo': (404, None),
    '/documentos/archivo?k': (404, None),
    '/documentos/comparar': (404, None),
    '/documentos/comparar?k': (200, 'Comparar con la variante'),
    '/embudo': (200, 'Tu semana'),
    '/embudo?k': (200, 'Tu semana'),
    '/en-curso': (200, 'En curso'),
    '/en-curso?k': (200, 'En curso'),
    '/entrevistas': (303, '/en-curso'),
    '/entrevistas?k': (303, '/en-curso'),
    '/fuentes': (200, 'Fuentes'),
    '/fuentes?k': (200, 'Fuentes'),
    '/fuentes/empresa': (303, '/fuentes'),
    '/fuentes/empresa?k': (303, '/fuentes'),
    '/fuentes/nueva': (303, '/fuentes'),
    '/fuentes/nueva?k': (303, '/fuentes'),
    '/gmail/conectar': (303, '/fuentes'),
    '/gmail/conectar?k': (303, '/fuentes'),
    '/gmail/guia': (200, 'Conectar Gmail, paso a paso'),
    '/gmail/guia?k': (200, 'Conectar Gmail, paso a paso'),
    '/grabaciones': (404, None),
    '/grabaciones?k': (200, 'Grabaciones y comentarios'),
    '/grabaciones/audio': (404, None),
    '/grabaciones/audio?k': (404, None),
    '/mensaje': (404, None),
    '/mensaje?k': (400, None),
    '/perfil': (200, 'Lo que busco'),
    '/perfil?k': (200, 'Lo que busco'),
    '/perfil/borrador': (303, '/perfil/encuesta'),
    '/perfil/borrador?k': (303, '/perfil/encuesta'),
    '/perfil/encuesta': (200, 'Encuesta'),
    '/perfil/encuesta?k': (200, 'Encuesta'),
    '/por-completar': (303, '/decidir?vista=sin-descripcion'),
    '/por-completar?k': (303, '/decidir?vista=sin-descripcion'),
    '/postulacion/archivo': (404, None),
    '/postulacion/archivo?k': (404, None),
    '/prellenado': (200, 'Mis datos'),
    '/prellenado?k': (200, 'Mis datos'),
    '/preparar': (404, None),
    '/preparar?k': (200, 'Sin fecha todavía'),
    '/resumen': (404, None),
    '/resumen?k': (400, None),
    '/telefono': (400, None),
    '/telefono?k': (400, None),
    '/vacante': (404, None),
    '/vacante?k': (200, 'Senior Program Manager, Operations'),
}

# POST answers with a valid CSRF token and an empty form: status and Location.
POST_EXPECTED = {
    '/ajustes/buscar-version': (200, None),
    '/ajustes/buscar-version?k': (200, None),
    '/ajustes/laboratorio/mostrar': (303, '/ajustes'),
    '/ajustes/laboratorio/mostrar?k': (303, '/ajustes'),
    '/ajustes/misma-empresa': (303, '/ajustes'),
    '/ajustes/misma-empresa?k': (303, '/ajustes'),
    '/alerta': (303, '/fuentes'),
    '/alerta?k': (303, '/fuentes'),
    '/banco/aceptar': (400, None),
    '/banco/aceptar?k': (400, None),
    '/banco/agregar': (303, '/banco'),
    '/banco/agregar?k': (303, '/banco'),
    # Changed on purpose since that observation: an empty import path is refused, never scanned.
    '/banco/importar': (303, '/banco'),
    '/banco/importar?k': (303, '/banco'),
    '/banco/uso': (404, None),
    '/banco/uso?k': (303, '/preparar?k=https%3A%2F%2Fjob-boards.greenhouse.io%2Fexampleco%2Fjobs%2F4001001'),
    '/bienvenida': (303, '/bienvenida?base='),
    '/bienvenida?k': (303, '/bienvenida?base='),
    '/borrador/cv': (404, None),
    '/borrador/cv?k': (303, '/borrador?k=https%3A%2F%2Fjob-boards.greenhouse.io%2Fexampleco%2Fjobs%2F4001001'),
    '/borrador/editar': (404, None),
    '/borrador/editar?k': (303, '/borrador?k=https%3A%2F%2Fjob-boards.greenhouse.io%2Fexampleco%2Fjobs%2F4001001'),
    '/borrador/nota': (404, None),
    '/borrador/nota?k': (303, '/borrador?k=https%3A%2F%2Fjob-boards.greenhouse.io%2Fexampleco%2Fjobs%2F4001001'),
    '/borrador/redactar': (404, None),
    '/borrador/redactar?k': (303, '/mensaje?k=https%3A%2F%2Fjob-boards.greenhouse.io%2Fexampleco%2Fjobs%2F4001001&tipo='),
    '/borrador/revisar': (404, None),
    '/borrador/revisar?k': (303, '/vacante?k=https%3A%2F%2Fjob-boards.greenhouse.io%2Fexampleco%2Fjobs%2F4001001'),
    '/buscar': (303, '/'),
    '/buscar?k': (303, '/'),
    '/capturar': (303, '/capturar'),
    '/capturar?k': (303, '/capturar'),
    '/capturar/navegador': (303, '/entrar?t=TOKEN'),
    '/capturar/navegador?k': (303, '/entrar?t=TOKEN'),
    '/comparar/leer': (303, '/ajustes'),
    '/comparar/leer?k': (303, '/ajustes'),
    '/disposicion': (303, '/'),
    '/disposicion?k': (303, '/'),
    '/documentos/finder': (303, '/documentos?k='),
    '/documentos/finder?k': (303, '/documentos?k=https%3A%2F%2Fjob-boards.greenhouse.io%2Fexampleco%2Fjobs%2F4001001'),
    '/documentos/pdf': (303, '/documentos?k='),
    '/documentos/pdf?k': (303, '/documentos?k=https%3A%2F%2Fjob-boards.greenhouse.io%2Fexampleco%2Fjobs%2F4001001'),
    '/documentos/regenerar': (303, '/documentos?seccion=maestro'),
    '/documentos/regenerar?k': (303, '/documentos?k=https%3A%2F%2Fjob-boards.greenhouse.io%2Fexampleco%2Fjobs%2F4001001'),
    '/etapa': (303, '/vacante?k='),
    '/etapa?k': (303, '/vacante?k=https%3A%2F%2Fjob-boards.greenhouse.io%2Fexampleco%2Fjobs%2F4001001'),
    '/fuentes/agregar': (303, '/fuentes'),
    '/fuentes/agregar?k': (303, '/fuentes'),
    '/fuentes/empresa': (303, '/fuentes/empresa?c='),
    '/fuentes/empresa?k': (303, '/fuentes/empresa?c='),
    '/fuentes/horario': (303, '/fuentes'),
    '/fuentes/horario?k': (303, '/fuentes'),
    '/fuentes/quitar': (303, '/fuentes'),
    '/fuentes/quitar?k': (303, '/fuentes'),
    '/fuentes/revisar': (303, '/fuentes/nueva'),
    '/fuentes/revisar?k': (303, '/fuentes/nueva'),
    '/gmail/cliente': (303, '/fuentes'),
    '/gmail/cliente?k': (303, '/fuentes'),
    '/gmail/desconectar': (303, '/fuentes'),
    '/gmail/desconectar?k': (303, '/fuentes'),
    '/gmail/etiqueta': (303, '/fuentes'),
    '/gmail/etiqueta?k': (303, '/fuentes'),
    '/grabaciones/adjuntar': (303, '/grabaciones?k=&sesion='),
    '/grabaciones/adjuntar?k': (303, '/grabaciones?k=https%3A%2F%2Fjob-boards.greenhouse.io%2Fexampleco%2Fjobs%2F4001001&sesion='),
    '/grabaciones/coaching': (303, '/grabaciones?k=&sesion='),
    '/grabaciones/coaching?k': (303, '/grabaciones?k=https%3A%2F%2Fjob-boards.greenhouse.io%2Fexampleco%2Fjobs%2F4001001&sesion='),
    '/grabaciones/evaluar': (303, '/grabaciones?k=&sesion='),
    '/grabaciones/evaluar?k': (303, '/grabaciones?k=https%3A%2F%2Fjob-boards.greenhouse.io%2Fexampleco%2Fjobs%2F4001001&sesion='),
    '/grabaciones/privacidad': (303, '/grabaciones?k=&sesion='),
    '/grabaciones/privacidad?k': (303, '/grabaciones?k=https%3A%2F%2Fjob-boards.greenhouse.io%2Fexampleco%2Fjobs%2F4001001&sesion='),
    '/grabaciones/revisar': (303, '/grabaciones?k=&sesion='),
    '/grabaciones/revisar?k': (303, '/grabaciones?k=https%3A%2F%2Fjob-boards.greenhouse.io%2Fexampleco%2Fjobs%2F4001001&sesion='),
    '/grabaciones/subir': (403, None),
    '/grabaciones/subir?k': (403, None),
    '/grabaciones/texto': (303, '/grabaciones?k=&sesion='),
    '/grabaciones/texto?k': (303, '/grabaciones?k=https%3A%2F%2Fjob-boards.greenhouse.io%2Fexampleco%2Fjobs%2F4001001&sesion='),
    '/grabaciones/transcribir': (303, '/grabaciones?k=&sesion='),
    '/grabaciones/transcribir?k': (303, '/grabaciones?k=https%3A%2F%2Fjob-boards.greenhouse.io%2Fexampleco%2Fjobs%2F4001001&sesion='),
    '/mensaje/confirmar': (303, '/vacante?k='),
    '/mensaje/confirmar?k': (303, '/vacante?k=https%3A%2F%2Fjob-boards.greenhouse.io%2Fexampleco%2Fjobs%2F4001001'),
    '/pegar': (303, '/decidir?vista=sin-descripcion'),
    '/pegar?k': (303, '/decidir?vista=sin-descripcion'),
    '/perfil': (303, '/perfil'),
    '/perfil?k': (303, '/perfil'),
    '/perfil/borrador': (303, '/perfil/borrador'),
    '/perfil/borrador?k': (303, '/perfil/borrador'),
    '/perfil/clave': (303, '/ajustes/claude'),
    '/perfil/clave?k': (303, '/ajustes/claude'),
    '/perfil/encaje': (303, '/perfil'),
    '/perfil/encaje?k': (303, '/perfil'),
    '/perfil/encuesta': (303, '/perfil/encuesta'),
    '/perfil/encuesta?k': (303, '/perfil/encuesta'),
    '/perfil/encaje/detener': (303, '/perfil'),
    '/perfil/encaje/detener?k': (303, '/perfil'),
    '/perfil/encaje/leer': (303, '/perfil'),
    '/perfil/encaje/leer?k': (303, '/perfil'),
    '/perfil/encaje/revisar': (303, '/perfil'),
    '/perfil/encaje/revisar?k': (303, '/perfil'),
    '/perfil/encaje/listas': (303, '/perfil'),
    '/perfil/encaje/listas?k': (303, '/perfil'),
    '/perfil/modelo': (303, '/ajustes/claude'),
    '/perfil/ubicacion': (303, '/perfil'),
    '/perfil/ubicacion?k': (303, '/perfil'),
    '/perfil/modelo?k': (303, '/ajustes/claude'),
    '/perfil/presupuesto': (303, '/ajustes/claude'),
    '/perfil/presupuesto?k': (303, '/ajustes/claude'),
    '/perfil/segundo-lector': (303, '/ajustes/claude'),
    '/perfil/segundo-lector?k': (303, '/ajustes/claude'),
    '/postulacion': (303, '/vacante?k='),
    '/postulacion?k': (303, '/vacante?k=https%3A%2F%2Fjob-boards.greenhouse.io%2Fexampleco%2Fjobs%2F4001001'),
    '/prellenado/congelar': (404, None),
    '/prellenado/congelar?k': (303, '/vacante?k=https%3A%2F%2Fjob-boards.greenhouse.io%2Fexampleco%2Fjobs%2F4001001'),
    '/prellenado/datos': (303, '/prellenado'),
    '/prellenado/datos?k': (303, '/prellenado'),
    '/prellenado/desvincular': (303, '/prellenado'),
    '/prellenado/desvincular?k': (303, '/prellenado'),
    '/prellenado/emparejar': (303, '/prellenado'),
    '/prellenado/emparejar?k': (303, '/prellenado'),
    '/prellenado/olvidar': (303, '/prellenado'),
    '/prellenado/olvidar?k': (303, '/prellenado'),
    '/prellenado/respuesta': (303, '/prellenado'),
    '/prellenado/respuesta?k': (303, '/prellenado'),
    '/prellenado/respuesta/borrar': (303, '/prellenado'),
    '/prellenado/respuesta/borrar?k': (303, '/prellenado'),
    '/preparar/agenda': (404, None),
    '/preparar/agenda?k': (303, '/preparar?k=https%3A%2F%2Fjob-boards.greenhouse.io%2Fexampleco%2Fjobs%2F4001001&ronda=Phone+Screen'),
    '/preparar/claude': (404, None),
    '/preparar/claude?k': (303, '/preparar?k=https%3A%2F%2Fjob-boards.greenhouse.io%2Fexampleco%2Fjobs%2F4001001&ronda=Phone+Screen'),
    '/preparar/guardar': (404, None),
    '/preparar/guardar?k': (303, '/preparar?k=https%3A%2F%2Fjob-boards.greenhouse.io%2Fexampleco%2Fjobs%2F4001001&ronda=Phone+Screen'),
    '/preparar/revisar': (404, None),
    '/preparar/revisar?k': (200, None),
    '/resumen': (303, '/vacante?k='),
    '/resumen?k': (303, '/vacante?k=https%3A%2F%2Fjob-boards.greenhouse.io%2Fexampleco%2Fjobs%2F4001001'),
    '/telefono/activar': (303, '/ajustes/telefono'),
    '/telefono/activar?k': (303, '/ajustes/telefono'),
    '/telefono/apagar': (303, '/ajustes/telefono'),
    '/telefono/apagar?k': (303, '/ajustes/telefono'),
    '/telefono/desvincular': (303, '/ajustes/telefono'),
    '/telefono/desvincular?k': (303, '/ajustes/telefono'),
    '/telefono/emparejar': (303, '/ajustes/telefono'),
    '/telefono/emparejar?k': (303, '/ajustes/telefono'),
}

# Shutting the server down mid-test would end the fixture; /apagar has its own tests.
SKIP_POST = {"/apagar"}


def _first_h1(text):
    m = re.search(r"<h1[^>]*>(.*?)</h1>", text, re.S)
    return re.sub(r"<[^>]+>", "", m.group(1)).strip() if m else None


def _key(env):
    return _db(env, "SELECT key FROM opportunities WHERE title=?", ("Senior Program Manager, Operations",))[0][0]


def _get_answers(env, key):
    out = {}
    for path in sorted(env.app.server.RequestHandlerClass.GET):
        for label, query in (("", ""), ("?k", "?k=" + urllib.parse.quote(key, safe=""))):
            status, hdrs, text = env.browser.get(path + query)
            out[path + label] = (status, hdrs.get("Location") if status in (301, 302, 303) else _first_h1(text))
    return out


def _post_answers(env, key):
    out = {}
    for path in sorted(env.app.server.RequestHandlerClass.POST):
        if path in SKIP_POST:
            continue
        for label, extra in (("", {}), ("?k", {"k": key})):
            form = {"csrf": env.browser.csrf(), **extra}
            status, hdrs, _ = env.browser.post(path, form)
            # A one-time entry link differs on every run; the route's answer is that it redirects to one.
            out[path + label] = (status, re.sub(r"t=[\w-]+", "t=TOKEN", hdrs.get("Location") or "") or None)
    return out


@pytest.fixture(autouse=True)
def isolated_from_repo_folders(tmp_path, monkeypatch):
    # EXPECTED was observed with no data/ folder. Run from an empty folder so an empty import path
    # that slipped past the refusal would scan nothing and answer 200, not the checkout (over 500
    # files also answers 303); the bank reads data/banco, so pin it to an empty folder too.
    work = tmp_path / "empty-cwd"
    work.mkdir()
    monkeypatch.chdir(work)
    monkeypatch.setattr(bank, "ROOT", tmp_path / "no-banco")
    monkeypatch.setattr(survey, "PATH", str(tmp_path / "no-encuesta.json"))
    monkeypatch.setattr(actualizaciones, "_open", lambda url, timeout: (404, b""))  # the update check never reaches GitHub


def test_route_table_and_answers_stay_as_observed(running):
    key = _key(running)
    got_get, got_post = _get_answers(running, key), _post_answers(running, key)
    assert got_get == GET_EXPECTED
    assert got_post == POST_EXPECTED
