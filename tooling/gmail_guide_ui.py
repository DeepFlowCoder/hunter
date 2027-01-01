"""Conectar Gmail, paso a paso: the guide to making one's own Google credential, inside the app.

Each person connects with a Google Cloud project of their own: a shared one would need Google's verification of a
restricted Gmail scope. Google's Personal mode makes that project and its Desktop-app credential in one step and, unlike
an External project left in Testing, does not end the access every 7 days; the Testing steps stay folded for a console
that does not offer it. A Desktop-app credential brings Google's answer back to the Mac only, so «Desde tu teléfono»
makes a Web-application one registered with the Mac's loopback and tailnet https addresses, the exact ones this app
uses. The steps mirror docs/gmail.md; `Views` is built and routed in app.make_handler.
"""
from tooling import gmail_alerts, phone, sources_ui
from tooling.ui_base import _e

from tooling import rutas

PROJECT, APP_NAME, CLIENT = "hunter-local", "Hunter", "hunter"
PERSONAL = "https://console.cloud.google.com/auth/overview/personal"

# (title, link or None, what to do). The console may be in English: labels carry both languages.
STEPS = (
    ("Crea tu credencial en modo Personal", PERSONAL,
     ["Entra con la cuenta de Gmail que recibe tus alertas: solo la cuenta que crea la credencial puede conectarla.",
      "Elige un proyecto, o deja que Google cree uno (<code>personal-mode-app</code>).",
      "<i>Tipo de aplicación</i> (<i>Application type</i>): <b>App de escritorio</b> (<i>Desktop app</i>). Deja sin "
      "marcar la casilla del agente de IA. Acepta las condiciones → <b>Continuar</b> (<i>Continue</i>).",
      "En <i>Cliente de OAuth creado</i> (<i>OAuth client created</i>): <b>Descargar JSON</b> (<i>Download JSON</i>) "
      "antes de cerrar, porque después Google ya no lo deja descargar. Queda en Descargas como "
      "<code>client_secret_….json</code>.",
      "En modo Personal, Google no cierra el acceso cada 7 días ni muestra el aviso de app no verificada."]),
    ("Activa la API de Gmail", "https://console.cloud.google.com/apis/library/gmail.googleapis.com",
     ["Arriba a la izquierda, revisa que esté elegido el proyecto del paso 1.",
      "Pulsa <b>Habilitar</b> (<i>Enable</i>)."]),
)

# The way for a console that does not offer Personal mode: an External project left in Testing, whose access Google
# ends every 7 days (Hunter then asks to reconnect).
TESTING_STEPS = (
    ("Crea tu proyecto de Google", "https://console.cloud.google.com/projectcreate",
     ["Entra con la cuenta de Gmail que recibe tus alertas.",
      f"<i>Nombre del proyecto</i>: <code>{PROJECT}</code> → <b>Crear</b> (<i>Create</i>).",
      "Arriba a la izquierda, revisa que ese proyecto quedó seleccionado."]),
    ("Activa la API de Gmail", "https://console.cloud.google.com/apis/library/gmail.googleapis.com",
     ["Pulsa <b>Habilitar</b> (<i>Enable</i>)."]),
    ("Pantalla de consentimiento", "https://console.cloud.google.com/auth/overview",
     ["<b>Comenzar</b> (<i>Get started</i>). <i>Nombre de la app</i>: "
      f"<code>{APP_NAME}</code>; correo de asistencia: el tuyo.",
      "<i>Público</i> (<i>Audience</i>): <b>Externo</b> (<i>External</i>). Pon tu correo de contacto y crea.",
      "<b>Acceso a los datos</b> (<i>Data access</i>) → <b>Agregar o quitar permisos</b>: marca "
      "<code>https://www.googleapis.com/auth/gmail.readonly</code> → <b>Actualizar</b> → <b>Guardar</b>. "
      "Es solo lectura: Hunter no puede enviar, borrar ni mover correo."]),
    ("Agrégate como usuario de prueba", "https://console.cloud.google.com/auth/audience",
     ["Deja la app <i>En prueba</i> (<i>Testing</i>).",
      "<i>Usuarios de prueba</i> (<i>Test users</i>) → <b>Agregar usuarios</b>: escribe <b>exactamente</b> tu "
      "dirección, con sus puntos si los tiene (<code>nombre.apellido@gmail.com</code>, no "
      "<code>nombreapellido@gmail.com</code>) → <b>Guardar</b>. Si no coincide, Google responde "
      "<i>Acceso bloqueado</i> (<code>access_denied</code>)."]),
    ("Crea la credencial de escritorio", "https://console.cloud.google.com/auth/clients",
     ["<b>Crear cliente</b> (<i>Create client</i>) → <i>Tipo de aplicación</i>: <b>App de escritorio</b> "
      f"(<i>Desktop app</i>) → <i>Nombre</i>: <code>{CLIENT}</code> → <b>Crear</b>.",
      "<b>Descargar JSON</b> (<i>Download JSON</i>): queda en Descargas como <code>client_secret_….json</code>."]),
)


def _phone_box(mac, tailnet):
    """How Gmail connects from the phone: a Web-application credential registered with both addresses this app uses."""
    intro = ("<p>La credencial de escritorio solo deja que Google regrese a tu Mac. Para conectar Gmail desde tu "
             "teléfono, crea una credencial de tipo <b>Aplicación web</b> (<i>Web application</i>) con las dos "
             "direcciones a las que Google puede regresar: la de tu Mac y la de tu Mac en tu red privada.</p>")
    if tailnet is None:
        return (f"<section class=box id=telefono aria-labelledby=telefono-t><h2 id=telefono-t>Desde tu teléfono</h2>"
                f"{intro}<p>Primero enciende el acceso en <a href=/ajustes/telefono>Ajustes → Teléfono</a>: la segunda "
                f"dirección lleva el nombre de tu Mac en tu red privada, y esta guía te la mostrará.</p></section>")
    lines = [
        "Elige tu proyecto en modo Personal (el del paso 1). <i>Tipo de aplicación</i> (<i>Application type</i>): "
        "<b>Aplicación web</b> (<i>Web application</i>).",
        "<i>URIs de redireccionamiento autorizados</i> (<i>Authorized redirect URIs</i>) → <b>Agregar URI</b> "
        f"(<i>Add URI</i>) dos veces, exactamente así, con la barra final: <code>{_e(mac)}</code> y "
        f"<code>{_e(tailnet)}</code>.",
        "Acepta las condiciones → <b>Continuar</b> → <b>Descargar JSON</b> antes de cerrar.",
        "En <a href=/fuentes?fuente=gmail>Fuentes → Gmail</a> → <b>Cambiar la credencial</b>, elige ese JSON. Google "
        "ata el acceso a la credencial que lo pidió: conecta una vez más, desde tu teléfono o desde tu Mac.",
        "Google puede tardar unos minutos en aceptar direcciones nuevas. Si responde <code>redirect_uri_mismatch</code>, "
        "revisa que estén escritas igual que aquí.",
    ]
    return (f"<section class=box id=telefono aria-labelledby=telefono-t><h2 id=telefono-t>Desde tu teléfono</h2>{intro}"
            f"<p><a href=\"{PERSONAL}\" target=_blank rel=noopener>Abrir el modo Personal en Google ↗</a></p>"
            f"<ol>{''.join(f'<li>{line}</li>' for line in lines)}</ol>"
            "<p class=hint>Con un proyecto <i>En prueba</i>: <b>Clientes</b> → <b>Crear cliente</b> → <b>Aplicación "
            "web</b>, con las mismas dos direcciones.</p></section>")


def _steps(steps):
    return "".join(
        f"<li><b>{_e(title)}</b> — <a href=\"{url}\" target=_blank rel=noopener>abrir en Google ↗</a>"
        f"<ul>{''.join(f'<li>{line}</li>' for line in lines)}</ul></li>"
        for title, url, lines in steps)


class Views:
    def routes(self):
        return [
            rutas.Route("GET", "/gmail/guia", self.guia),
        ]

    def __init__(self, app):
        self.app = app

    def guia(self, h):
        gm = gmail_alerts.shown_state(self.app.gmail_state)
        if gm.get("connected"):
            top = f"<p class=\"flash ok\">Gmail ya está conectado{' · ' + _e(gm['email']) if gm.get('email') else ''}.</p>"
        elif gm.get("client_saved"):
            top = (f"<p class=\"flash ok\">Tu credencial ya está guardada. Salta al paso {len(STEPS) + 1}: "
                   f"{sources_ui.connect_link(h, self.app, 'Conectar Gmail', 't')}</p>")
        else:
            top = ""
        if gm.get("client_saved"):  # a credential of a project left in Testing: the one change that ends the weekly cut
            top += ("<p>¿Google te desconecta cada 7 días? Tu proyecto sigue <i>En prueba</i>. Haz los pasos 1 y 2, y en "
                    "<a href=/fuentes?fuente=gmail>Fuentes → Gmail</a> → <b>Cambiar la credencial</b> elige el JSON "
                    "nuevo; luego conecta una vez más.</p>")
        phone_box = _phone_box(self.app.redirect_uri, phone.address(self.app.phone_cfg()))
        body = (f"<h1>Conectar Gmail, paso a paso</h1>"
                f"<p class=sub>Hunter lee tu Gmail con una credencial de Google que es tuya: gratis, unos 5 minutos "
                f"y se hace una sola vez. Así tus permisos nunca pasan por el proyecto de otra persona.</p>{top}"
                f"<div class=box><ol>{_steps(STEPS)}"
                f"<li><b>Dale la credencial a Hunter</b> — en <a href=/fuentes?fuente=gmail>Fuentes → Gmail</a>"
                f"<ul><li>Elige el archivo JSON (o pega su contenido) → <b>Guardar credencial</b>. Queda en tu Llavero.</li>"
                f"<li><b>Conectar Gmail</b>, desde Hunter en tu Mac: Google se abre en una ventana de inicio de sesión de "
                f"macOS (si macOS pregunta si Hunter puede usar google.com para iniciar sesión, pulsa <b>Continuar</b>); "
                f"elige tu cuenta.</li>"
                f"<li>Marca el permiso de ver tus mensajes → <b>Continuar</b>. Esa ventana se cierra sola, la de Hunter se "
                f"actualiza y Fuentes muestra <i>Conectado</i>.</li>"
                f"<li><b>Borra el JSON de Descargas</b>: Hunter ya lo guardó en el Llavero.</li></ul></li></ol></div>"
                f"<details><summary>¿Tu consola no ofrece el modo Personal?</summary>"
                f"<p>Haz un proyecto <i>Externo</i> y déjalo <i>En prueba</i> (<i>Testing</i>). Funciona igual, pero Google "
                f"cierra el acceso cada 7 días y Hunter te pide <b>Reconecta Gmail</b>.</p>"
                f"<ol>{_steps(TESTING_STEPS)}</ol>"
                f"<p>Luego sigue con el paso {len(STEPS) + 1} de arriba. Al conectar aparece <i>«Google no verificó esta "
                f"app»</i>: es la tuya. <b>Configuración avanzada</b> (<i>Advanced</i>) → <b>Ir a {APP_NAME} (no "
                f"seguro)</b>.</p></details>{phone_box}"
                f"<p class=hint>Qué lee Hunter: alertas de LinkedIn, correos tuyos con asunto «Vacante», mensajes de "
                f"reclutadores que LinkedIn copia a Gmail (solo remitente, asunto y fecha) y, de los correos de las "
                f"empresas de tu embudo que hablan de una postulación, el estado (respuesta, rechazo, invitación) y la "
                f"fecha de una entrevista o un plazo; nunca guarda el texto de un correo. "
                f"Para quitar el acceso: Fuentes → Desconectar Gmail, y "
                f"<a href=\"https://myaccount.google.com/connections\" target=_blank rel=noopener>myaccount.google.com/connections</a>.</p>"
                f"<p><a href=/fuentes?fuente=gmail>← Volver a Fuentes</a></p>")
        h.page("/fuentes", "Conectar Gmail", body)
