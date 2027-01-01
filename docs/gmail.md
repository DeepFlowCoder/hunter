# Conectar Gmail (solo lectura) — se hace una vez

La app lee cuatro cosas, y nada más:

1. **Las alertas de empleo** que LinkedIn te manda
   (`jobalerts-noreply@linkedin.com`); nunca entra a linkedin.com.
2. **Los correos de ti para ti** cuyo asunto empieza por **Vacante** (captura
   aprobada en D6; detalles en `docs/app.md`).
3. **Los correos de las empresas de tu embudo y de las bolsas (ATS:**
   Greenhouse, Lever, Ashby) **que hablan de una postulación**: detecta
   respuestas, rechazos e invitaciones y guarda **solo el estado, su fecha y
   la de una entrevista o un plazo que el correo nombre** («rechazo · 1 dic»,
   «entrevista el jue 3 dic, 10:00 CST»), nunca el texto del correo, con una
   excepción que tú decides: si uno parece una oferta, Hunter guarda solo su id
   y, únicamente si dices que sí, guarda ese texto cifrado en este Mac (ver
   `docs/interview-recordings.md`). Los rechazos cierran la vacante y las
   invitaciones abren la etapa de screen por sí solos; una respuesta solo se
   anota. Compartir el dominio de la empresa no basta: un recibo, un boletín, una
   promoción o el correo de alguien que trabaja ahí sin hablar de tu postulación
   no se anotan. La excepción es una empresa que sigues (por ejemplo, desde un
   mensaje de reclutador): su correo de una persona o una invitación de
   calendario cuenta sin palabras de postulación, pero sus recibos, boletines,
   promociones y correos automáticos sin calendario siguen sin contar. En
   **Fuentes**, **Dejar de leer correos de empresas** apaga este punto; las
   alertas y tus correos «Vacante» se siguen leyendo. Con el uso de
   modelo «correo», que está apagado hasta que lo enciendas en **Fuentes** (la
   empresa y el modelo los eliges en Ajustes → Claude y gastos), un
   modelo que tú eliges puede leer esos correos de proceso solo para nombrar
   empresa, puesto, etapa y fecha; el código guarda un dato solo si una frase del
   correo lo demuestra, y el correo nunca se guarda. Al encenderlo, la primera
   lectura en que el modelo puede leer relee una sola vez con él los correos de proceso que ya tenías guardados.

4. **Los mensajes de reclutadores** que LinkedIn te copia a Gmail (remitente
   `inmail-hit-reply@linkedin.com` y direcciones `inmail…` de LinkedIn, nunca
   las alertas de empleo): no se clasifican como respuesta, rechazo ni
   invitación; se proponen en Oportunidades como **«¿Es una oportunidad?»**,
   con el asunto del mensaje y la empresa que se pueda leer del asunto en un
   campo que puedes corregir. Hunter solo pide al servidor el remitente, el
   asunto y la fecha (metadatos); nunca descarga ni guarda el cuerpo del
   mensaje, no abre LinkedIn y no sigue ningún enlace. Mientras la pregunta
   espera, guarda el id, la fecha, el estado, el asunto y la empresa propuesta;
   al pulsar **Seguir** crea una vacante capturada con `app_core.capture_one`
   (para que pegues su descripción y se puntúe como las demás), empieza a
   seguir el correo del dominio de esa empresa cuando su nombre lo permite y
   borra el asunto. Desde entonces el correo de una persona de ese dominio y
   sus invitaciones de calendario se leen como correo de proceso, con las
   exclusiones de recibos, boletines y promociones de arriba; una invitación
   toma la etapa y la fecha de su parte de calendario. **No me interesa** borra
   el asunto y no vuelve a preguntar por ese mensaje. En **Fuentes**, **Dejar
   de leer mensajes de reclutadores** apaga este punto; al encenderlo, lee los
   recientes.

El permiso que pide es `gmail.readonly`: puede leer correo, pero no enviar,
borrar, mover ni etiquetar. Si Google devolviera un permiso más amplio, la
app lo rechaza y no guarda nada.

El token queda en **tu Llavero de macOS** (servicio
`job-search-as-a-process.gmail`). No va a ningún archivo ni al repo, y los
correos se procesan en memoria: no se guardan en disco. Solo los ids de las
capturas procesadas quedan en la base privada para no duplicarlas; nunca se
marca, mueve, borra ni etiqueta un mensaje. La etiqueta opcional de abajo
limita las alertas de LinkedIn; la captura de correos a ti mismo usa su propia
búsqueda estrecha de los últimos 30 días.

The app carries this same guide in **Fuentes → Gmail → Guía paso a paso** (`tooling/gmail_guide_ui.py`). You need a
Google Cloud project of your own: a shared one would need Google to verify the app, and everyone's permissions would go
through it. It is free and takes about 5 minutes. The console may show its labels in Spanish or in English; both are
given here.

## 1. Create the credential in Personal mode

Google's Personal mode makes the project and its OAuth client in one step. Only the Google account that creates it can
connect with it; it needs no verification, shows no unverified-app screen and is not subject to the 7-day expiry of a
project left in Testing (Google's help: [Get started with the Google Auth
Platform](https://support.google.com/cloud/answer/15544987), [Manage App
Audience](https://support.google.com/cloud/answer/15549945)).

1. Open <https://console.cloud.google.com/auth/overview/personal> with the Gmail account that receives the alerts.
2. Pick a project, or let Google create one (`personal-mode-app`).
3. *Tipo de aplicación* (*Application type*): **App de escritorio** (*Desktop app*). Leave the AI-agent box unticked.
   Accept the terms → **Continuar** (*Continue*).
4. In *Cliente de OAuth creado* (*OAuth client created*): **Descargar JSON** (*Download JSON*) before closing it;
   Google does not offer the secret again. It lands in Downloads as `client_secret_….json`.

## 2. Enable the Gmail API

1. Open <https://console.cloud.google.com/apis/library/gmail.googleapis.com> and check, top left, that the project of
   step 1 is selected.
2. **Habilitar** (*Enable*).

## 3. Connect from the app, on the Mac

1. Open the app → **Fuentes** → *Gmail* → pick the JSON file (or paste its content) → **Guardar credencial**.
2. **Conectar Gmail** → in Hunter's window, Google opens in macOS's own sign-in window (it shares your browser's Google
   sign-in; if macOS first asks whether Hunter may use google.com to sign in, **Continuar**); with Hunter in a browser,
   in the same tab → pick your account.
3. Tick *Ver tus mensajes de correo electrónico y la configuración* (*View your email messages and settings*) →
   **Continuar**.
4. Google comes back to Hunter, which finishes the connection. In the window, the sign-in window then closes by itself:
   the server answers with a `hunter-gmail:` address, the one that window waits for
   (`tooling/ventana/AccesoDeGoogle.swift`). Hunter's window, which stayed on its page, asks `GET /gmail/estado` after
   the press and whenever you come back to it, and reloads itself with the result once Google answered; **Fuentes**
   shows *Conectado*. In a browser, the page says whether it connected and leads back with «Volver a la app». **Delete
   the JSON from Downloads**: the app keeps it in the Keychain.

Google sends its answer to `127.0.0.1`, the Mac Hunter runs on: a Desktop-app credential allows no other address. On
the phone, Hunter says to connect from the Mac instead of starting a sign-in that would end on an address the phone
cannot reach, and links to the way below.

### From the phone: a Web-application credential

A *Web application* credential sends Google's answer to the exact addresses registered with it (Google's rules: [Manage
OAuth Clients](https://support.google.com/cloud/answer/15549257); `https` except for loopback, a host under the public
suffix list, which includes `ts.net`). Registered with the Mac's tailnet address, the answer reaches the phone's browser
through `tailscale serve`, and the Mac exchanges the code as before. It needs phone access on (`docs/telefono.md`).
**Fuentes → Gmail → Guía paso a paso → Desde tu teléfono** shows both addresses as this Hunter uses them.

1. Open <https://console.cloud.google.com/auth/overview/personal>, pick the Personal-mode project of step 1, and
   choose *Tipo de aplicación* (*Application type*) **Aplicación web** (*Web application*).
2. *URIs de redireccionamiento autorizados* (*Authorized redirect URIs*) → **Agregar URI** (*Add URI*) twice:
   `http://127.0.0.1:18094/` (the Mac; Hunter's port) and `https://<your Mac's tailnet name>/` (the phone), each with
   its final slash.
3. Accept the terms → **Continuar** → **Descargar JSON** before closing it.
4. **Fuentes → Gmail → Cambiar la credencial**: pick that JSON. Google ties the refresh token to the client that got it,
   so Gmail waits to be connected once more, from the phone or from the Mac.

With this credential, **Conectar Gmail** on the phone sends Google back to `https://<tailnet name>/`, and on the Mac to
`http://127.0.0.1:18094/`; the state's `client_kind` (`web`) tells the app which credential it keeps without reading the
Keychain. Google may take minutes to apply a new address: until then, or with an address typed differently, it answers
`redirect_uri_mismatch`. With a project in Testing: **Clientes** → **Crear cliente** → **Aplicación web**, with the same
two addresses.

### Already connected with a project in Testing

If Google disconnects you every 7 days, your project is *En prueba* (*Testing*). Do steps 1 and 2, then in **Fuentes →
Gmail → Cambiar la credencial** pick the new JSON and connect once more. Google ties a refresh token to the client that
got it, so saving a different credential also forgets the old token, and Gmail waits to be connected.

### If the console does not offer Personal mode: a project in Testing

1. Create a project at <https://console.cloud.google.com/projectcreate> (*Nombre del proyecto*: `job-search-local`)
   and check, top left, that it is selected.
2. Enable the Gmail API (step 2 above).
3. <https://console.cloud.google.com/auth/overview> → **Comenzar** (*Get started*): *Nombre de la app* `Job search
   local`, your support and contact email, *Público* (*Audience*) **Externo** (*External*) → **Crear**. Then **Acceso a
   los datos** (*Data access*) → **Agregar o quitar permisos** (*Add or remove scopes*): tick
   `https://www.googleapis.com/auth/gmail.readonly` → **Actualizar** → **Guardar**.
4. Leave the app *En prueba* (*Testing*). **Público** (*Audience*) → *Usuarios de prueba* (*Test users*) → **Agregar
   usuarios** (*Add users*): type **exactly** the address you will sign in with, as Gmail shows it top right, dots
   included (`nombre.apellido@gmail.com`, not `nombreapellido@gmail.com`) → **Guardar**. If it does not match, Google
   answers *Acceso bloqueado* (*Access blocked*, `access_denied`) when connecting.
5. **Clientes** (*Clients*) → **Crear cliente** (*Create client*) → **App de escritorio** (*Desktop app*), *Nombre*
   `job-search` → **Crear** → **Descargar JSON** (*Download JSON*).
6. Connect as in step 3 above. Google shows *"Google no verificó esta app"*: it is your own app. **Configuración
   avanzada** (*Advanced*) → **Ir a Job search local (no seguro)**.

While the project stays in Testing, Google revokes the permission every 7 days. The app detects it and shows
**Reconecta Gmail** in *Oportunidades* and in **Fuentes**; one click and you repeat the sign-in (the credential stays in
the Keychain, there is no JSON to upload again). Meanwhile the daily search goes on with the other sources and notes
that Gmail needs reconnecting.

### If the app does not connect: from the terminal

Same result, without the app's form, for a Desktop-app credential (a Web-application one accepts only its registered
addresses, so it connects from the app):

```sh
python3 -m tooling.gmail_alerts connect --client-json ~/Downloads/client_secret_….json
```

It keeps the credential in the Keychain, opens Google in the browser (steps 3.2 and 3.3) and listens for the answer on
`127.0.0.1`. When done it prints `connected: …`; the app shows it in **Fuentes** without a restart. To reconnect later,
`python3 -m tooling.gmail_alerts connect` is enough (no `--client-json`: the credential is already kept).
`gmail_alerts.py status` shows the state, `needs_reconnect` included.

## Opcional: una etiqueta para las alertas

En Gmail, crea un filtro `from:jobalerts-noreply@linkedin.com` que aplique la
etiqueta `LinkedIn/Alertas`. Luego escribe esa etiqueta en **Fuentes** (o
`gmail_alerts.py sync --label "LinkedIn/Alertas"`). Así la primera lectura de
alertas revisa solo esa etiqueta. La etiqueta no limita el permiso (ningún
permiso de Gmail se limita a una etiqueta): el límite real es
`gmail.readonly` más el filtro por remitente que aplica el código. La
detección de respuestas es incremental y no usa la etiqueta, para no perderse
un correo de una empresa por un filtro mal puesto.

## Qué hace cada día

`tooling/daily.sh` (y el botón *Buscar ahora* de la app) corre
`python3 -m tooling.mail_sync sync --if-connected --replies` (`gmail_alerts.py` con el lector del modelo «correo»). La primera vez lee las
alertas de los últimos 14 días y revisa los correos recientes de empresas de
tu embudo y los mensajes de reclutadores. Después lee solo los correos nuevos
desde la última vez (historial de Gmail). Por cada correo nuevo revisa primero
el remitente y solo descarga el cuerpo si es de LinkedIn, tuyo con asunto
«Vacante», de una empresa de tu embudo o de un ATS; el cuerpo se clasifica en
memoria y se descarta. De los mensajes de reclutadores solo se piden como
metadatos el remitente, el asunto y la fecha; solo con el modelo «correo» encendido se
descarga además el cuerpo de cada mensaje, en memoria, y se envía al modelo un extracto sin datos de contacto,
enlaces ni códigos. Con los correos de empresas apagados, no
descarga ninguno de esos cuerpos; al volver a encenderlos lee los que lleguen
desde entonces. Con los mensajes de reclutadores apagados, no los lee; al
encenderlos, vuelve a mirar el correo reciente una vez. Si Google revocó el
permiso, el paso anota *reconectar* en el estado, lo dice en una línea y
termina sin error; las demás fuentes corren igual.

## Desconectar

**Fuentes** → **Desconectar Gmail** (o `gmail_alerts.py disconnect`) borra el
token del Llavero. Para revocarlo también del lado de Google:
<https://myaccount.google.com/connections> → *Job search local* → **Eliminar acceso**.

If Google revokes the access (every 7 days while a project stays in Testing), *Oportunidades* and **Fuentes** show
**Reconecta Gmail**: one click, pick your account and grant the permission again. From the phone, reconnect from the
Mac.
