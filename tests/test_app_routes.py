"""Route table and per-route answers of the local app.

Intent: app.py is split by screen without changing behavior,
so every route must keep existing and answer the same way. EXPECTED was observed on
the unsplit app.py (one authenticated session, synthetic data), not computed here.
"""
import re
import urllib.parse

import pytest

from tooling import app_core, documents, ensayo
from tests.support_app_routes import GET_EXPECTED, _key

pytestmark = pytest.mark.usefixtures("isolated_from_repo_folders")


# POST answers with a valid CSRF token and an empty form: status and Location.
POST_EXPECTED = {
    '/agente/activar': (404, None),
    '/formulario/activar': (303, '/formulario/activar'),
    '/formulario/activar?k': (303, '/formulario/activar'),
    '/agente/activar?k': (303, '/?carril=curso&k=https%3A%2F%2Fjob-boards.greenhouse.io%2Fexampleco%2Fjobs%2F4001001'),
    '/tarjeta/pedir': (404, None),
    '/tarjeta/pedir?k': (303, '/?carril=curso&k=https%3A%2F%2Fjob-boards.greenhouse.io%2Fexampleco%2Fjobs%2F4001001#agente'),
    '/ajustes/buscar-version': (200, None),
    '/ajustes/buscar-version?k': (200, None),
    '/ajustes/exportar': (200, None),
    '/ajustes/exportar?k': (200, None),
    '/ajustes/importar/archivo': (403, None),
    '/ajustes/importar/archivo?k': (403, None),
    '/ajustes/importar/cancelar': (303, '/ajustes'),
    '/ajustes/importar/cancelar?k': (303, '/ajustes'),
    '/ajustes/importar/confirmar': (303, '/ajustes'),
    '/ajustes/importar/confirmar?k': (303, '/ajustes'),
    '/ajustes/importar/empezar': (403, None),
    '/ajustes/importar/empezar?k': (403, None),
    '/ajustes/importar/listo': (403, None),
    '/ajustes/importar/listo?k': (403, None),
    '/ajustes/importar/zip': (403, None),
    '/ajustes/importar/zip?k': (403, None),
    '/ajustes/canal': (403, None),
    '/ajustes/canal?k': (403, None),
    '/ajustes/claude/plan': (303, '/ajustes/claude'),
    '/ajustes/claude/plan?k': (303, '/ajustes/claude'),
    '/ajustes/caso-listo': (303, '/ajustes/caso-listo'),
    '/ajustes/caso-listo?k': (303, '/ajustes/caso-listo'),
    '/ajustes/laboratorio/mostrar': (303, '/ajustes'),
    '/ajustes/laboratorio/mostrar?k': (303, '/ajustes'),
    '/ajustes/misma-empresa': (303, '/ajustes'),
    '/ajustes/misma-empresa?k': (303, '/ajustes'),
    '/ajustes/aviso-fila': (303, '/ajustes'),
    '/ajustes/aviso-fila?k': (303, '/ajustes'),
    '/ajustes/vistas': (303, '/ajustes'),
    '/ajustes/vistas?k': (303, '/ajustes'),
    '/ajustes/quitar': (200, None),
    '/ajustes/quitar?k': (200, None),
    '/ajustes/quitar/carpeta': (303, '/ajustes'),
    '/ajustes/quitar/carpeta?k': (303, '/ajustes'),
    '/alerta': (303, '/fuentes?fuente=alerta'),
    '/alerta?k': (303, '/fuentes?fuente=alerta'),
    '/correo/asignar': (303, '/'),
    '/correo/asignar?k': (303, '/'),
    '/correo/empresa': (303, '/capturar'),
    '/correo/empresa?k': (303, '/capturar'),
    '/correo/oportunidad': (303, '/'),
    '/correo/oportunidad?k': (303, '/'),
    '/correo/proceso': (303, '/'),
    '/correo/proceso?k': (303, '/'),
    '/banco/aceptar': (400, None),
    '/banco/aceptar?k': (400, None),
    '/banco/agregar': (303, '/banco'),
    '/banco/agregar?k': (303, '/banco'),
    '/banco/borrar': (303, '/banco'),
    '/banco/borrar?k': (303, '/banco'),
    '/banco/editar': (303, '/banco'),
    '/banco/editar?k': (303, '/banco'),
    # Changed on purpose since that observation: the browser sends the picked file, never a path to read.
    '/banco/subir': (403, None),
    '/banco/subir?k': (403, None),
    '/banco/uso': (404, None),
    '/banco/uso?k': (303, '/preparar?k=https%3A%2F%2Fjob-boards.greenhouse.io%2Fexampleco%2Fjobs%2F4001001'),
    '/bienvenida': (200, None),  # a refused profile shows the review step again, not a redirect
    '/bienvenida?k': (200, None),
    '/bienvenida/cv/subir': (403, None),
    '/bienvenida/cv/subir?k': (403, None),
    '/borrador/cv': (404, None),
    '/borrador/cv?k': (303, '/borrador?k=https%3A%2F%2Fjob-boards.greenhouse.io%2Fexampleco%2Fjobs%2F4001001'),
    '/borrador/editar': (404, None),
    '/borrador/editar?k': (303, '/borrador?k=https%3A%2F%2Fjob-boards.greenhouse.io%2Fexampleco%2Fjobs%2F4001001'),
    '/borrador/maestro': (404, None),
    '/borrador/maestro?k': (303, '/borrador?k=https%3A%2F%2Fjob-boards.greenhouse.io%2Fexampleco%2Fjobs%2F4001001'),
    '/borrador/nota': (404, None),
    '/borrador/nota?k': (303, '/borrador?k=https%3A%2F%2Fjob-boards.greenhouse.io%2Fexampleco%2Fjobs%2F4001001'),
    '/borrador/quitar': (404, None),
    '/borrador/quitar?k': (303, '/borrador?k=https%3A%2F%2Fjob-boards.greenhouse.io%2Fexampleco%2Fjobs%2F4001001'),
    '/borrador/respuestas': (404, None),
    '/borrador/respuestas?k': (303, '/borrador?k=https%3A%2F%2Fjob-boards.greenhouse.io%2Fexampleco%2Fjobs%2F4001001#respuestas'),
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
    '/comparar/retador': (303, '/ajustes'),
    '/comparar/retador?k': (303, '/ajustes'),
    '/comparar/modelos/elegir': (303, '/ajustes'),
    '/comparar/modelos/elegir?k': (303, '/ajustes'),
    '/comparar/modelos/empezar': (303, '/ajustes'),
    '/comparar/modelos/empezar?k': (303, '/ajustes'),
    '/comparar/modelos/guardar': (303, '/ajustes'),
    '/comparar/modelos/guardar?k': (303, '/ajustes'),
    '/conversacion/correo': (303, '/'),
    '/conversacion/correo?k': (303, '/'),
    '/conversacion/pendientes': (303, '/ajustes'),
    '/conversacion/pendientes?k': (303, '/ajustes'),
    '/cv/editar': (303, '/cv'),
    '/cv/editar?k': (303, '/cv?k=https%3A%2F%2Fjob-boards.greenhouse.io%2Fexampleco%2Fjobs%2F4001001'),
    '/cv/guardar': (303, '/cv'),
    '/cv/guardar?k': (303, '/cv?k=https%3A%2F%2Fjob-boards.greenhouse.io%2Fexampleco%2Fjobs%2F4001001'),
    '/cv/medir': (303, '/cv'),
    '/cv/medir?k': (303, '/cv?k=https%3A%2F%2Fjob-boards.greenhouse.io%2Fexampleco%2Fjobs%2F4001001'),
    '/cv/redactar': (303, '/cv'),
    '/cv/redactar?k': (303, '/cv?k=https%3A%2F%2Fjob-boards.greenhouse.io%2Fexampleco%2Fjobs%2F4001001'),
    '/cv/revisar': (303, '/cv'),
    '/cv/revisar?k': (303, '/cv?k=https%3A%2F%2Fjob-boards.greenhouse.io%2Fexampleco%2Fjobs%2F4001001'),
    '/perfil/cv': (303, '/ajustes/claude'),
    '/perfil/cv?k': (303, '/ajustes/claude'),
    '/decidir/ahora': (303, '/?carril=despues'),
    '/decidir/ahora?k': (303, '/?carril=despues'),
    '/disposicion': (303, '/'),
    '/disposicion?k': (303, '/'),
    '/documentos/finder': (303, '/documentos?k='),
    '/documentos/finder?k': (303, '/documentos?k=https%3A%2F%2Fjob-boards.greenhouse.io%2Fexampleco%2Fjobs%2F4001001'),
    '/documentos/maestro': (200, None),
    '/documentos/maestro/subir': (403, None),
    '/documentos/maestro/subir?k': (403, None),
    '/documentos/maestro?k': (200, None),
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
    '/fuentes/getonboard': (303, '/fuentes?fuente=getonboard'),
    '/fuentes/getonboard?k': (303, '/fuentes?fuente=getonboard'),
    '/fuentes/horario': (303, '/fuentes'),
    '/fuentes/horario?k': (303, '/fuentes'),
    '/fuentes/quitar': (303, '/fuentes'),
    '/fuentes/quitar?k': (303, '/fuentes'),
    '/fuentes/revisar': (303, '/fuentes/nueva'),
    '/fuentes/revisar?k': (303, '/fuentes/nueva'),
    '/gmail/cliente': (303, '/fuentes?fuente=gmail'),
    '/gmail/cliente?k': (303, '/fuentes?fuente=gmail'),
    '/gmail/desconectar': (303, '/fuentes?fuente=gmail'),
    '/gmail/desconectar?k': (303, '/fuentes?fuente=gmail'),
    '/gmail/empresas': (303, '/fuentes?fuente=gmail'),
    '/gmail/empresas?k': (303, '/fuentes?fuente=gmail'),
    '/gmail/etiqueta': (303, '/fuentes?fuente=gmail'),
    '/gmail/etiqueta?k': (303, '/fuentes?fuente=gmail'),
    '/gmail/modelo': (303, '/fuentes?fuente=gmail'),
    '/gmail/modelo?k': (303, '/fuentes?fuente=gmail'),
    '/gmail/reclutadores': (303, '/fuentes?fuente=gmail'),
    '/gmail/reclutadores?k': (303, '/fuentes?fuente=gmail'),
    '/grabaciones/adjuntar': (303, '/grabaciones?k=&sesion='),
    '/grabaciones/adjuntar?k': (303, '/grabaciones?k=https%3A%2F%2Fjob-boards.greenhouse.io%2Fexampleco%2Fjobs%2F4001001&sesion='),
    '/grabaciones/coaching': (303, '/grabaciones?k=&sesion='),
    '/grabaciones/coaching?k': (303, '/grabaciones?k=https%3A%2F%2Fjob-boards.greenhouse.io%2Fexampleco%2Fjobs%2F4001001&sesion='),
    '/grabaciones/evaluar': (303, '/grabaciones?k=&sesion='),
    '/grabaciones/evaluar?k': (303, '/grabaciones?k=https%3A%2F%2Fjob-boards.greenhouse.io%2Fexampleco%2Fjobs%2F4001001&sesion='),
    '/grabaciones/voz': (303, '/grabaciones?k=&sesion='),
    '/grabaciones/voz?k': (303, '/grabaciones?k=https%3A%2F%2Fjob-boards.greenhouse.io%2Fexampleco%2Fjobs%2F4001001&sesion='),
    '/grabaciones/privacidad': (303, '/grabaciones?k=&sesion='),
    '/grabaciones/privacidad?k': (303, '/grabaciones?k=https%3A%2F%2Fjob-boards.greenhouse.io%2Fexampleco%2Fjobs%2F4001001&sesion='),
    '/grabaciones/revisar': (303, '/grabaciones?k=&sesion='),
    '/grabaciones/revisar?k': (303, '/grabaciones?k=https%3A%2F%2Fjob-boards.greenhouse.io%2Fexampleco%2Fjobs%2F4001001&sesion='),
    '/fuentes/conexiones': (403, None),
    '/fuentes/conexiones?k': (403, None),
    '/gmail/cliente/subir': (403, None),
    '/gmail/cliente/subir?k': (403, None),
    '/grabaciones/subir': (403, None),
    '/grabaciones/subir?k': (403, None),
    '/grabaciones/texto': (303, '/grabaciones?k=&sesion='),
    '/grabaciones/texto?k': (303, '/grabaciones?k=https%3A%2F%2Fjob-boards.greenhouse.io%2Fexampleco%2Fjobs%2F4001001&sesion='),
    '/grabaciones/transcribir': (303, '/grabaciones?k=&sesion='),
    '/grabaciones/transcribir?k': (303, '/grabaciones?k=https%3A%2F%2Fjob-boards.greenhouse.io%2Fexampleco%2Fjobs%2F4001001&sesion='),
    '/mensaje/confirmar': (303, '/vacante?k='),
    '/mensaje/confirmar?k': (303, '/vacante?k=https%3A%2F%2Fjob-boards.greenhouse.io%2Fexampleco%2Fjobs%2F4001001'),
    '/pegar': (303, '/decidir?vista=sin-descripcion'),
    '/panorama/ver': (303, '/?carril=panorama'),
    '/panorama/ver?k': (303, '/?carril=panorama'),
    '/pegar?k': (303, '/decidir?vista=sin-descripcion'),
    '/perfil': (303, '/perfil'),
    '/perfil?k': (303, '/perfil'),
    '/perfil/borrador': (303, '/perfil/borrador'),
    '/perfil/borrador?k': (303, '/perfil/borrador'),
    '/perfil/borrador/ia': (303, '/perfil/encuesta'),
    '/perfil/borrador/ia?k': (303, '/perfil/encuesta'),
    '/perfil/borrador/ia-armar': (303, '/perfil/borrador'),
    '/perfil/borrador/ia-armar?k': (303, '/perfil/borrador'),
    '/perfil/clave': (303, '/ajustes/claude'),
    '/perfil/clave?k': (303, '/ajustes/claude'),
    '/perfil/encuesta': (303, '/perfil/encuesta'),
    '/perfil/encuesta?k': (303, '/perfil/encuesta'),
    '/perfil/memoria': (303, '/perfil/memoria'),
    '/perfil/memoria?k': (303, '/perfil/memoria'),
    '/perfil/publico': (303, '/perfil/publico'),
    '/perfil/publico?k': (303, '/perfil/publico'),
    '/perfil/encaje/restaurar': (303, '/perfil'),
    '/perfil/encaje/restaurar?k': (303, '/perfil'),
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
    '/envio/permitir': (404, None),
    '/envio/permitir?k': (404, None),
    '/envio/quitar': (303, '/envio?k='),
    '/envio/quitar?k': (303, '/envio?k=https%3A%2F%2Fjob-boards.greenhouse.io%2Fexampleco%2Fjobs%2F4001001'),
    '/envio/tope': (303, '/envio?k='),
    '/envio/tope?k': (303, '/envio?k=https%3A%2F%2Fjob-boards.greenhouse.io%2Fexampleco%2Fjobs%2F4001001'),
    '/por-enviar/adelantar': (303, '/por-enviar/recorrido'),
    '/por-enviar/adelantar?k': (303, '/por-enviar/recorrido'),
    '/por-enviar/elegidas': (303, '/?carril=panorama&etapa=1'),
    '/por-enviar/elegidas?k': (303, '/?carril=panorama&etapa=1'),
    '/por-enviar/enviado': (303, '/por-enviar/conocidos?k='),
    '/por-enviar/enviado?k': (303, '/por-enviar/conocidos?k=https%3A%2F%2Fjob-boards.greenhouse.io%2Fexampleco%2Fjobs%2F4001001'),
    '/por-enviar/cerrar-tanda': (303, '/por-enviar'),
    '/por-enviar/cerrar-tanda?k': (303, '/por-enviar'),
    '/por-enviar/postular': (303, '/por-enviar?elegir=1'),
    '/por-enviar/postular?k': (303, '/por-enviar?elegir=1'),
    '/por-enviar/redactar': (303, '/por-enviar'),
    '/por-enviar/redactar?k': (303, '/por-enviar'),
    '/por-enviar/saltar': (303, '/por-enviar/recorrido'),
    '/por-enviar/saltar?k': (303, '/por-enviar/recorrido'),
    '/por-enviar/revisar': (303, '/por-enviar'),
    '/por-enviar/revisar?k': (303, '/por-enviar'),
    '/postulacion': (303, '/vacante?k='),
    '/postulacion?k': (303, '/vacante?k=https%3A%2F%2Fjob-boards.greenhouse.io%2Fexampleco%2Fjobs%2F4001001'),
    '/prellenado/congelar': (404, None),
    '/prellenado/congelar?k': (303, '/vacante?k=https%3A%2F%2Fjob-boards.greenhouse.io%2Fexampleco%2Fjobs%2F4001001'),
    '/formulario/visita': (404, None),
    '/formulario/visita?k': (404, None),
    '/prellenado/datos': (303, '/prellenado'),
    '/prellenado/datos?k': (303, '/prellenado'),
    '/prellenado/desvincular': (303, '/prellenado'),
    '/prellenado/desvincular?k': (303, '/prellenado'),
    '/prellenado/emparejar': (303, '/prellenado'),
    '/prellenado/chrome': (303, '/prellenado'),
    '/prellenado/chrome?k': (303, '/prellenado'),
    '/prellenado/extension': (303, '/prellenado'),
    '/prellenado/extension?k': (303, '/prellenado'),
    '/prellenado/emparejar?k': (303, '/prellenado'),
    '/prellenado/olvidar': (303, '/prellenado'),
    '/prellenado/olvidar?k': (303, '/prellenado'),
    '/prellenado/respuesta': (303, '/prellenado'),
    '/prellenado/respuesta?k': (303, '/prellenado'),
    '/prellenado/respuesta/borrar': (303, '/prellenado'),
    '/prellenado/respuesta/borrar?k': (303, '/prellenado'),
    '/prellenado/respuestas': (303, '/prellenado/respuestas'),
    '/prellenado/respuestas?k': (303, '/prellenado/respuestas'),
    '/prellenado/respuestas/elegibilidad': (303, '/prellenado/respuestas'),
    '/prellenado/respuestas/elegibilidad?k': (303, '/prellenado/respuestas'),
    '/prellenado/respuestas/sueldo/borrar': (303, '/prellenado/respuestas'),
    '/prellenado/respuestas/sueldo/borrar?k': (303, '/prellenado/respuestas'),
    '/oferta/borrar': (303, '/oferta'),
    '/oferta/borrar?k': (303, '/oferta'),
    '/oferta/descartar': (303, '/oferta'),
    '/oferta/descartar?k': (303, '/oferta'),
    '/oferta/guardar': (303, '/oferta'),
    '/oferta/guardar?k': (303, '/oferta?k=https%3A%2F%2Fjob-boards.greenhouse.io%2Fexampleco%2Fjobs%2F4001001'),
    '/oferta/pegar': (303, '/oferta'),
    '/oferta/pegar?k': (303, '/oferta?k=https%3A%2F%2Fjob-boards.greenhouse.io%2Fexampleco%2Fjobs%2F4001001'),
    '/oferta/pedir': (303, '/oferta'),
    '/oferta/pedir?k': (303, '/oferta?k=https%3A%2F%2Fjob-boards.greenhouse.io%2Fexampleco%2Fjobs%2F4001001'),
    '/oferta/terminos': (303, '/oferta'),
    '/oferta/terminos?k': (303, '/oferta?k=https%3A%2F%2Fjob-boards.greenhouse.io%2Fexampleco%2Fjobs%2F4001001'),
    '/oferta/redactar': (303, '/oferta'),
    '/oferta/redactar?k': (303, '/oferta?k=https%3A%2F%2Fjob-boards.greenhouse.io%2Fexampleco%2Fjobs%2F4001001'),
    '/oferta/redaccion/encender': (303, '/oferta'),
    '/oferta/redaccion/encender?k': (303, '/oferta?k=https%3A%2F%2Fjob-boards.greenhouse.io%2Fexampleco%2Fjobs%2F4001001'),
    '/preparar/agenda': (404, None),
    '/preparar/ensayo/subir': (403, None),
    '/preparar/ensayo/subir?k': (403, None),
    '/preparar/agenda?k': (303, '/preparar?k=https%3A%2F%2Fjob-boards.greenhouse.io%2Fexampleco%2Fjobs%2F4001001&ronda=Phone+Screen'),
    '/preparar/claude': (404, None),
    '/preparar/claude?k': (303, '/preparar?k=https%3A%2F%2Fjob-boards.greenhouse.io%2Fexampleco%2Fjobs%2F4001001&ronda=Phone+Screen'),
    '/preparar/consejos': (404, None),
    '/preparar/consejos?k': (303, '/preparar?k=https%3A%2F%2Fjob-boards.greenhouse.io%2Fexampleco%2Fjobs%2F4001001&ronda=Phone+Screen'),
    '/preparar/empresa': (404, None),
    '/preparar/empresa?k': (303, '/preparar?k=https%3A%2F%2Fjob-boards.greenhouse.io%2Fexampleco%2Fjobs%2F4001001&ronda=Phone+Screen'),
    '/preparar/guardar': (404, None),
    '/preparar/guardar?k': (303, '/preparar?k=https%3A%2F%2Fjob-boards.greenhouse.io%2Fexampleco%2Fjobs%2F4001001&ronda=Phone+Screen'),
    '/preparar/pdf': (404, None),
    '/preparar/pdf?k': (303, '/preparar?k=https%3A%2F%2Fjob-boards.greenhouse.io%2Fexampleco%2Fjobs%2F4001001&ronda=Phone+Screen'),
    '/preparar/revisar': (404, None),
    '/preparar/revisar?k': (200, None),
    '/vacante/leer': (404, None),
    '/vacante/leer?k': (303, '/vacante?k=https%3A%2F%2Fjob-boards.greenhouse.io%2Fexampleco%2Fjobs%2F4001001'),
    '/resumen': (303, '/vacante?k='),
    '/resumen?k': (303, '/vacante?k=https%3A%2F%2Fjob-boards.greenhouse.io%2Fexampleco%2Fjobs%2F4001001'),
    '/telefono/activar': (303, '/ajustes/telefono'),
    '/telefono/activar?k': (303, '/ajustes/telefono'),
    '/telefono/apagar': (303, '/ajustes/telefono'),
    '/telefono/apagar?k': (303, '/ajustes/telefono'),
    '/telefono/aviso/llave': (403, None),
    '/telefono/aviso/llave?k': (403, None),
    '/telefono/aviso/probar': (303, '/ajustes/telefono'),
    '/telefono/aviso/probar?k': (303, '/ajustes/telefono'),
    '/telefono/aviso/quitar': (303, '/ajustes/telefono'),
    '/telefono/aviso/quitar?k': (303, '/ajustes/telefono'),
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




def test_route_table_and_answers_stay_as_observed(running, monkeypatch):
    # EXPECTED was observed where spoken practice is unavailable (no macOS `say`): its routes answer 403.
    monkeypatch.setattr(ensayo, "available", lambda: False)
    key = _key(running)
    got_get, got_post = _get_answers(running, key), _post_answers(running, key)
    assert got_get == GET_EXPECTED
    assert got_post == POST_EXPECTED


def test_the_finder_route_asks_only_the_recorder(running, stub_credential_store):
    # Intent: open_finder goes through paquete.show's BUSQUEDA_MOSTRAR override, so on a Mac the route
    # test never opens Finder and only conftest's recorder is asked for the folder.
    key = _key(running)
    b = running.browser
    folder = str(documents.role_root(app_core.find_row(key, running.targets)))
    before = list(stub_credential_store.shown())
    status, _, _ = b.post("/documentos/finder", {"csrf": b.csrf(), "k": key})
    assert status == 303
    assert stub_credential_store.shown()[len(before):] == [folder]


def test_tab_icon_route_is_pinned(running):
    # Intent: the plan's "tests/test_app_routes.py fija la ruta del icono de pestaña". Served before the session
    # check, so a tab that has not signed in still shows the icon; tests/test_icono.py owns the bytes.
    from tests.support_local_fonts import fetch
    status, headers, body = fetch(running.app.port, "/assets/icono/pestana-32.png")
    assert (status, headers["Content-Type"], body[:4]) == (200, "image/png", b"\x89PNG")
    for path in ("/", "/decidir", "/ajustes"):
        assert "<link rel=icon type=image/png sizes=32x32 href=/assets/icono/pestana-32.png>" in running.browser.get(path)[2]


def test_the_form_windows_door_is_pinned(running):
    # Intent: the plan's "pin the route in tests/test_app_routes.py". Served before the session check, like /llenar/*:
    # a signed-in session cookie is no credential for it, only the launcher's `&v=` is (tests/test_formulario_ui.py).
    from tests.support_formulario_ui import credential
    from tests.support_formulario_ui import win
    cred = credential(running)
    for path in ("/llenar/ventana/abrir", "/llenar/ventana/llenar"):
        assert win(running.app, path, {}, cred=None)[0] == 401
        assert win(running.app, path, {}, cred=cred, method="GET")[0] == 405
        assert win(running.app, path, {"key": "absent"}, cred=cred)[0] == 404
    assert win(running.app, "/llenar/ventana/otra", {}, cred=cred)[0] == 404
    assert running.browser.post("/llenar/ventana/abrir", {"csrf": running.browser.csrf(), "key": "x"})[0] == 401  # the session cookie opens nothing here
