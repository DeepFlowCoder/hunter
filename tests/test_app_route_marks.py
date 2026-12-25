"""Route marks of the local app, as each screen declares them in tooling/rutas.py.

Intent: the route split of app.py. Every screen declares its own routes with
their marks, and app.make_handler only gathers them: a route declared twice stops the assembly, and a route
keeps the marks it had before the split. The pins mirror the lock, upload ceiling, pre-session and Mac-only
marks each route had in app.py, and the upload ceilings are read from the module that owns each constant.
"""
import pytest

from tooling import apns, datos_zip, ensayo, recordings, rutas, uploads
from tests.test_app import Browser
from tooling import phone

FIELDS = ("lock", "upload", "upload_empty", "mac_only", "before_session", "prefix")

# (method, path) -> the marks that differ from a plain session route, as main's app.py had them.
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
    ("POST", "/capturar"): {"lock": "own"},
    ("POST", "/pegar"): {"lock": "own"},
    ("POST", "/alerta"): {"lock": "own"},
    ("POST", "/fuentes/revisar"): {"lock": "own"},
    ("POST", "/perfil/encuesta"): {"lock": "own"},
    ("POST", "/perfil/publico"): {"lock": "own"},
    ("POST", "/tarjeta/pedir"): {"lock": "own"},
    ("POST", "/oferta/guardar"): {"lock": "own"},
    ("POST", "/oferta/redactar"): {"lock": "own"},
    ("POST", "/oferta/terminos"): {"lock": "own"},
    ("POST", "/oferta/pedir"): {"lock": "own"},
    ("POST", "/oferta/pegar"): {"lock": "own"},
    ("POST", "/ajustes/buscar-version"): {"lock": "own"},
    ("POST", "/ajustes/exportar"): {"lock": "own"},
    ("POST", "/preparar/empresa"): {"lock": "own"},
    ("POST", "/preparar/pdf"): {"lock": "own"},
    ("POST", "/telefono/aviso/probar"): {"lock": "own"},
    ("POST", "/grabaciones/subir"): {"upload": recordings.MAX_AUDIO},
    ("POST", "/bienvenida/cv/subir"): {"upload": uploads.MAX_UPLOAD},
    ("POST", "/documentos/maestro/subir"): {"upload": uploads.MAX_UPLOAD},
    ("POST", "/banco/subir"): {"upload": uploads.MAX_UPLOAD},
    ("POST", "/fuentes/conexiones"): {"upload": uploads.MAX_UPLOAD},
    ("POST", "/gmail/cliente/subir"): {"upload": uploads.MAX_BODY},
    ("POST", "/ajustes/importar/zip"): {"upload": datos_zip.MAX_BYTES},
    ("POST", "/ajustes/importar/archivo"): {"upload": datos_zip.MAX_BYTES, "upload_empty": True},
    ("POST", "/ajustes/importar/empezar"): {"upload": uploads.MAX_BODY, "upload_empty": True},
    ("POST", "/ajustes/importar/listo"): {"upload": uploads.MAX_BODY, "upload_empty": True},
    ("POST", "/preparar/ensayo/subir"): {"upload": ensayo.MAX_AUDIO},
    ("POST", "/telefono/aviso/llave"): {"upload": apns.MAX_KEY},
    ("POST", "/apagar"): {"mac_only": "Hunter solo se apaga desde la Mac."},
    ("POST", "/ajustes/quitar"): {"mac_only": "Hunter solo se quita desde la Mac."},
    ("POST", "/conversacion/pendientes"): {"mac_only": "Esto se marca solo desde la Mac."},
    ("POST", "/capturar/navegador"): {"mac_only": "Esto solo se puede hacer desde la Mac."},
}


def _marks(route):
    default = rutas.Route("GET", "/", route.fn)  # every mark at its default
    return {f: getattr(route, f) for f in FIELDS if getattr(route, f) != getattr(default, f)}


def test_each_route_keeps_the_marks_it_had_on_main(running):
    table = running.app.server.RequestHandlerClass.routes
    declared = {key: m for key, r in table.marks().items() if (m := _marks(r))}
    assert declared == PINNED


def test_a_route_declared_by_two_screens_stops_the_assembly():
    first = [rutas.Route("GET", "/busqueda/estado", lambda h: None)]
    second = [rutas.Route("GET", "/busqueda/estado", lambda h: None)]
    with pytest.raises(ValueError, match="GET /busqueda/estado is declared by inicio_ui and by settings_ui"):
        rutas.Table([("inicio_ui", first), ("settings_ui", second)])


def test_a_dropped_mark_differs_from_the_pin():
    # The pin comparison above is only as strict as this: a screen that declares the route without its
    # ceiling must not produce the pinned marks.
    dropped = rutas.Table([("bank_ui", [rutas.Route("POST", "/banco/subir", lambda h: None)])])
    assert _marks(dropped.marks()[("POST", "/banco/subir")]) != PINNED[("POST", "/banco/subir")]


def test_a_prefix_route_answers_before_the_session_only_under_its_path(running):
    table = running.app.server.RequestHandlerClass.routes
    assert table.before("GET", "/llenar/ventana/abrir").path == "/llenar/ventana/"
    assert table.before("POST", "/llenar/extension").path == "/llenar/"
    assert table.before("GET", "/api/extensiones/frase").path == "/api/"
    assert table.before("GET", "/agente/activar") is None
    assert table.before("POST", "/emparejar").path == "/emparejar"


@pytest.mark.parametrize("path, text", [
    ("/apagar", "Hunter solo se apaga desde la Mac."),
    ("/ajustes/quitar", "Hunter solo se quita desde la Mac."),
    ("/conversacion/pendientes", "Esto se marca solo desde la Mac."),
    ("/capturar/navegador", "Esto solo se puede hacer desde la Mac."),
])
def test_a_phone_session_gets_the_mac_only_refusal(running, monkeypatch, path, text):
    a = running.app
    b = Browser(a.port)
    sid = a.new_session(via="phone")
    b.cookie = f"{a.cookie}={sid}"
    monkeypatch.setattr(phone, "allowed_hosts", lambda cfg, port: {f"127.0.0.1:{port}"})
    status, _, body = b.post(path, {"csrf": a.sessions[sid]["csrf"]})
    assert status == 403 and text in body
