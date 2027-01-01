"""Route marks of the local app, as each screen declares them in tooling/rutas.py.

Intent: each screen declares its routes with their marks, and app.make_handler only gathers them. PINNED fixes
every mark that differs from a plain session route, so changing one is a deliberate edit of this file. A route
declared twice, or one a before-session route answers first, stops the assembly. The upload ceilings are read
from the module that owns each constant.
"""
import pytest

from tooling import apns, datos_zip, ensayo, recordings, rutas, uploads
from tests.support_app import Browser
from tooling import phone

FIELDS = ("lock", "upload", "upload_empty", "mac_only", "before_session", "prefix")

# (method, path) -> the marks that differ from a plain session route.
PINNED = {
    ("GET", "/entrar"): {"before_session": True},
    ("ANY", "/emparejar"): {"before_session": True},
    ("ANY", "/emparejar/llave"): {"before_session": True},
    ("ANY", "/emparejar/entrar"): {"before_session": True},
    ("ANY", "/api/"): {"before_session": True, "prefix": True},
    ("ANY", "/llenar/ventana/"): {"before_session": True, "prefix": True},
    ("ANY", "/llenar/"): {"before_session": True, "prefix": True},
    ("GET", "/oferta"): {"lock": "own"},
    ("GET", "/preparar/ensayo/voz"): {"lock": "own"},
    ("GET", "/documentos/archivo"): {"lock": "own"},
    ("GET", "/postulacion/archivo"): {"lock": "own"},
    ("GET", "/grabaciones/audio"): {"lock": "own"},
    ("GET", "/gmail/estado"): {"lock": "own"},
    ("POST", "/capturar"): {"lock": "own"},
    ("POST", "/pegar"): {"lock": "own"},
    ("POST", "/alerta"): {"lock": "own"},
    ("POST", "/fuentes/revisar"): {"lock": "own"},
    ("POST", "/fuentes/agregar"): {"lock": "own"},
    ("POST", "/perfil/encuesta"): {"lock": "own"},
    ("POST", "/perfil/publico"): {"lock": "own"},
    ("POST", "/tarjeta/pedir"): {"lock": "own"},
    ("POST", "/oferta/guardar"): {"lock": "own"},
    ("POST", "/oferta/redactar"): {"lock": "own"},
    ("POST", "/oferta/terminos"): {"lock": "own"},
    ("POST", "/oferta/pedir"): {"lock": "own"},
    ("POST", "/oferta/pegar"): {"lock": "own"},
    ("POST", "/ajustes/buscar-version"): {"lock": "own"},
    ("POST", "/formulario/visita"): {"mac_only": "Llenar en Hunter es solo de la Mac."},
    ("POST", "/ajustes/exportar"): {"lock": "own", "mac_only": "Tus datos se exportan e importan solo desde la Mac."},
    ("POST", "/preparar/empresa"): {"lock": "own"},
    ("POST", "/preparar/pdf"): {"lock": "own"},
    ("POST", "/telefono/aviso/probar"): {"lock": "own"},
    ("POST", "/telefono/apagar"): {"lock": "own"},
    ("POST", "/telefono/desvincular"): {"lock": "own"},
    ("POST", "/grabaciones/subir"): {"upload": recordings.MAX_AUDIO},
    ("POST", "/bienvenida/cv/subir"): {"upload": uploads.MAX_UPLOAD},
    ("POST", "/documentos/maestro/subir"): {"upload": uploads.MAX_UPLOAD},
    ("POST", "/banco/subir"): {"upload": uploads.MAX_UPLOAD},
    ("POST", "/fuentes/conexiones"): {"upload": uploads.MAX_UPLOAD},
    ("POST", "/gmail/cliente/subir"): {"upload": uploads.MAX_BODY},
    ("POST", "/ajustes/importar/zip"): {"upload": datos_zip.MAX_BYTES},
    ("POST", "/ajustes/importar/archivo"): {"upload": datos_zip.MAX_BYTES, "upload_empty": True},
    ("POST", "/ajustes/importar/confirmar"): {"mac_only": "Tus datos se exportan e importan solo desde la Mac."},
    ("POST", "/ajustes/importar/cancelar"): {"mac_only": "Tus datos se exportan e importan solo desde la Mac."},
    ("POST", "/ajustes/importar/empezar"): {"upload": uploads.MAX_BODY, "upload_empty": True},
    ("POST", "/ajustes/importar/listo"): {"upload": uploads.MAX_BODY, "upload_empty": True},
    ("POST", "/preparar/ensayo/subir"): {"upload": ensayo.MAX_AUDIO},
    ("POST", "/telefono/aviso/llave"): {"upload": apns.MAX_KEY},
    ("POST", "/apagar"): {"mac_only": "Hunter solo se apaga desde la Mac."},
    ("POST", "/ajustes/quitar"): {"mac_only": "Hunter solo se quita desde la Mac."},
    ("POST", "/ajustes/quitar/carpeta"): {"mac_only": "Solo desde la Mac."},
    ("POST", "/prellenado/extension"): {"mac_only": "Solo desde la Mac."},
    ("POST", "/prellenado/chrome"): {"mac_only": "Solo desde la Mac."},
    ("POST", "/prellenado/portales/referencia"): {"mac_only": "Mis portales es solo de la Mac."},
    ("POST", "/prellenado/portales/olvidar"): {"mac_only": "Mis portales es solo de la Mac."},
    ("POST", "/prellenado/portales/reanudar"): {"mac_only": "Mis portales es solo de la Mac."},
    ("POST", "/envio/permitir"): {"mac_only": "Solo desde la Mac."},
    ("POST", "/envio/quitar"): {"mac_only": "Solo desde la Mac."},
    ("POST", "/envio/tope"): {"mac_only": "Solo desde la Mac."},
    ("POST", "/conversacion/pendientes"): {"mac_only": "Esto se marca solo desde la Mac."},
    ("POST", "/capturar/navegador"): {"mac_only": "Esto solo se puede hacer desde la Mac."},
}


def _marks(route):
    default = rutas.Route("GET", "/", route.fn)  # every mark at its default
    return {f: getattr(route, f) for f in FIELDS if getattr(route, f) != getattr(default, f)}


def test_each_route_declares_its_pinned_marks(running):
    table = running.app.server.RequestHandlerClass.routes
    declared = {key: m for key, r in table.marks().items() if (m := _marks(r))}
    assert declared == PINNED


def test_a_route_declared_by_two_screens_stops_the_assembly():
    first = [rutas.Route("GET", "/busqueda/estado", lambda h: None)]
    second = [rutas.Route("GET", "/busqueda/estado", lambda h: None)]
    with pytest.raises(ValueError, match="GET /busqueda/estado is declared by inicio_ui and by settings_ui"):
        rutas.Table([("inicio_ui", first), ("settings_ui", second)])


UPLOAD_RULE = "an upload takes the app lock and no Mac-only mark"
BEFORE_RULE = "a before-session route takes no lock, upload or Mac-only mark"


@pytest.mark.parametrize("method, kwargs, rule", [
    ("POST", {"upload": 1, "mac_only": "Solo desde la Mac."}, UPLOAD_RULE),
    ("POST", {"upload": 1, "lock": "own"}, UPLOAD_RULE),
    ("GET", {"before_session": True, "lock": "own"}, BEFORE_RULE),
    ("POST", {"before_session": True, "upload": 1}, BEFORE_RULE),
    ("POST", {"before_session": True, "mac_only": "Solo desde la Mac."}, BEFORE_RULE),
])
def test_a_mark_the_dispatch_would_ignore_is_refused(method, kwargs, rule):
    with pytest.raises(ValueError, match=rule):
        rutas.Route(method, "/x", lambda h: None, **kwargs)


def test_a_session_route_hidden_by_a_before_session_route_stops_the_assembly():
    hidden = [rutas.Route("ANY", "/x", lambda h: None, before_session=True)]
    session = [rutas.Route("POST", "/x", lambda h: None)]
    with pytest.raises(ValueError, match="POST /x from settings_ui is answered first by ANY /x, from phones"):
        rutas.Table([("phones", hidden), ("settings_ui", session)])


def test_a_session_route_under_a_prefix_route_stops_the_assembly():
    prefix = [rutas.Route("ANY", "/llenar/", lambda h: None, before_session=True, prefix=True)]
    session = [rutas.Route("POST", "/llenar/x", lambda h: None)]
    with pytest.raises(ValueError, match="POST /llenar/x from prefill_ui is answered first by ANY /llenar/"):
        rutas.Table([("form", prefix), ("prefill_ui", session)])


def test_a_prefix_route_answers_before_the_session_only_under_its_path(running):
    table = running.app.server.RequestHandlerClass.routes
    assert table.before("GET", "/llenar/ventana/abrir").path == "/llenar/ventana/"
    assert table.before("POST", "/llenar/extension").path == "/llenar/"
    assert table.before("GET", "/api/extensiones/frase").path == "/api/"
    assert table.before("GET", "/agente/activar") is None
    assert table.before("POST", "/emparejar").path == "/emparejar"


MAC_ONLY = {path: mark["mac_only"] for (_, path), mark in PINNED.items() if "mac_only" in mark}


@pytest.mark.parametrize("path, text", sorted(MAC_ONLY.items()))
def test_a_phone_session_gets_the_mac_only_refusal(running, monkeypatch, path, text):
    a = running.app
    b = Browser(a.port)
    sid = a.new_session(via="phone")
    b.cookie = f"{a.cookie}={sid}"
    monkeypatch.setattr(phone, "allowed_hosts", lambda cfg, port: {f"127.0.0.1:{port}"})
    status, _, body = b.post(path, {"csrf": a.sessions[sid]["csrf"]})
    assert status == 403 and text in body
