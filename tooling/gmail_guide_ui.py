"""Conectar Gmail, paso a paso: the guide to making one's own Google project, inside the app.

Each person connects with a Google Cloud project of their own: a shared one would need Google's
verification of a restricted Gmail scope. The steps mirror docs/gmail.md; `Views` is built and
routed in app.make_handler.
"""
try:
    import gmail_alerts
    from ui_base import _e
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling import gmail_alerts
    from tooling.ui_base import _e

try:
    import rutas
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling import rutas

PROJECT, APP_NAME, CLIENT = "hunter-local", "Hunter", "hunter"

# (title, link or None, what to do). The console may be in English: labels carry both languages.
STEPS = (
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
     ["<b>Deja la app <i>En prueba</i> (<i>Testing</i>); no la publiques.</b> Para uso personal no hace falta.",
      "<i>Usuarios de prueba</i> (<i>Test users</i>) → <b>Agregar usuarios</b>: escribe <b>exactamente</b> tu "
      "dirección, con sus puntos si los tiene (<code>nombre.apellido@gmail.com</code>, no "
      "<code>nombreapellido@gmail.com</code>) → <b>Guardar</b>. Si no coincide, Google responde "
      "<i>Acceso bloqueado</i> (<code>access_denied</code>).",
      "Estando <i>En prueba</i>, Google revoca el permiso cada 7 días. Hunter lo detecta y muestra "
      "<b>Reconecta Gmail</b>: un clic y listo."]),
    ("Crea la credencial de escritorio", "https://console.cloud.google.com/auth/clients",
     ["<b>Crear cliente</b> (<i>Create client</i>) → <i>Tipo de aplicación</i>: <b>App de escritorio</b> "
      f"(<i>Desktop app</i>) → <i>Nombre</i>: <code>{CLIENT}</code> → <b>Crear</b>.",
      "<b>Descargar JSON</b> (<i>Download JSON</i>): queda en Descargas como <code>client_secret_….json</code>."]),
)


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
            top = ("<p class=\"flash ok\">Tu credencial ya está guardada. Salta al paso 6: "
                   "<a class=\"btn t\" href=/gmail/conectar>Conectar Gmail</a></p>")
        else:
            top = ""
        steps = "".join(
            f"<li><b>{_e(title)}</b> — <a href=\"{url}\" target=_blank rel=noopener>abrir en Google ↗</a>"
            f"<ul>{''.join(f'<li>{line}</li>' for line in lines)}</ul></li>"
            for title, url, lines in STEPS)
        body = (f"<h1>Conectar Gmail, paso a paso</h1>"
                f"<p class=sub>Hunter lee tu Gmail con un proyecto de Google que es tuyo: gratis, unos 10 minutos "
                f"y se hace una sola vez. Así tus permisos nunca pasan por el proyecto de otra persona.</p>{top}"
                f"<div class=box><ol>{steps}"
                f"<li><b>Dale la credencial a Hunter</b> — en <a href=/fuentes?fuente=gmail>Fuentes → Gmail</a>"
                f"<ul><li>Elige el archivo JSON (o pega su contenido) → <b>Guardar credencial</b>. Queda en tu Llavero.</li>"
                f"<li><b>Conectar Gmail</b>: se abre Google; elige tu cuenta.</li>"
                f"<li>Aparece <i>«Google no verificó esta app»</i>: es la tuya. <b>Configuración avanzada</b> "
                f"(<i>Advanced</i>) → <b>Ir a {APP_NAME} (no seguro)</b>.</li>"
                f"<li>Marca el permiso de ver tus mensajes → <b>Continuar</b>. Google regresa a una página de Hunter: pulsa <b>Volver a la app</b> (o vuelve a la ventana de Hunter y recarga con ⌘R) y Fuentes muestra <i>Conectado</i>.</li>"
                f"<li><b>Borra el JSON de Descargas</b>: Hunter ya lo guardó en el Llavero.</li></ul></li></ol></div>"
                f"<p class=hint>Qué lee Hunter: alertas de LinkedIn, correos tuyos con asunto «Vacante» y, de los "
                f"correos de las empresas de tu embudo que hablan de una postulación, el estado (respuesta, rechazo, "
                f"invitación) y la fecha de una entrevista o un plazo; nunca guarda el texto de un correo. "
                f"Para quitar el acceso: Fuentes → Desconectar Gmail, y "
                f"<a href=\"https://myaccount.google.com/connections\" target=_blank rel=noopener>myaccount.google.com/connections</a>.</p>"
                f"<p><a href=/fuentes?fuente=gmail>← Volver a Fuentes</a></p>")
        h.page("/fuentes", "Conectar Gmail", body)
