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

La app trae esta misma guía en **Fuentes → Gmail → Guía paso a paso**. Necesitas un
proyecto propio en Google Cloud (un proyecto compartido exigiría que Google
verificara la app y los permisos de todos pasarían por él). Es gratis y toma unos 10
minutos. Las etiquetas de la consola pueden estar en español o en inglés; aquí
van las dos.

## 1. Crear el proyecto

1. Abre <https://console.cloud.google.com/projectcreate> con la cuenta de Gmail
   que recibe las alertas.
2. *Nombre del proyecto*: `job-search-local` → **Crear** (*Create*).
3. Arriba a la izquierda, comprueba que ese proyecto quedó seleccionado.

## 2. Activar la API de Gmail

1. Abre <https://console.cloud.google.com/apis/library/gmail.googleapis.com>.
2. **Habilitar** (*Enable*).

## 3. Pantalla de consentimiento

1. Abre <https://console.cloud.google.com/auth/overview> → **Comenzar** (*Get started*).
2. *Nombre de la app*: `Job search local`. *Correo de asistencia*: el tuyo → **Siguiente**.
3. *Público* (*Audience*): **Externo** (*External*) → **Siguiente**.
4. *Información de contacto*: tu correo → **Siguiente** → acepta la política → **Crear**.
5. Menú izquierdo **Acceso a los datos** (*Data access*) → **Agregar o quitar permisos**
   (*Add or remove scopes*). Busca `gmail.readonly`, marca
   `https://www.googleapis.com/auth/gmail.readonly` → **Actualizar** → **Guardar**.
6. **Deja la app *En prueba* (*Testing*); no la publiques.** Google ya no deja
   publicar sin una página de inicio y una política de privacidad en un dominio
   propio, y para uso personal no hace falta. Menú izquierdo **Público**
   (*Audience*) → *Usuarios de prueba* (*Test users*) → **Agregar usuarios**
   (*Add users*) → escribe **exactamente** la dirección de la cuenta con la que
   vas a entrar, tal como aparece arriba a la derecha en Gmail, con sus puntos
   si los tiene (`nombre.apellido@gmail.com`, no `nombreapellido@gmail.com`) →
   **Guardar**. Si la dirección no coincide, Google responde *Acceso bloqueado*
   (*Access blocked*, `access_denied`) al conectar.

   Consecuencia de quedarse *En prueba*: Google revoca el permiso cada 7 días.
   La app lo detecta y muestra **Reconecta Gmail** en *Oportunidades* y en
   **Fuentes**; un clic y repites los pasos 5.2 a 5.4 (la credencial sigue en
   el Llavero, no hay que volver a subir el JSON). Mientras tanto la búsqueda
   diaria sigue con las demás fuentes y anota que falta reconectar.

## 4. Crear la credencial de escritorio

1. Menú izquierdo **Clientes** (*Clients*) → **Crear cliente** (*Create client*).
2. *Tipo de aplicación*: **App de escritorio** (*Desktop app*). *Nombre*: `job-search` → **Crear**.
3. En la ventana que aparece: **Descargar JSON** (*Download JSON*). Queda en
   Descargas como `client_secret_….json`.

## 5. Conectar desde la app

1. Abre la app → **Fuentes** → *Gmail* → elige el archivo JSON (o pega su
   contenido) → **Guardar credencial**.
2. **Conectar Gmail** → se abre Google → elige tu cuenta.
3. Aparece *"Google no verificó esta app"*: es tu propia app. Toca
   **Configuración avanzada** (*Advanced*) → **Ir a Job search local (no seguro)**.
4. Marca la casilla de *Ver tus mensajes de correo electrónico y la configuración* → **Continuar**.
5. Google regresa a una página de Hunter que dice si conectó; pulsa **Volver a la app** (o vuelve a la ventana de Hunter y recarga con ⌘R) y **Fuentes** muestra *Conectado*. **Borra el JSON de
   Descargas**: la app ya lo guardó en el Llavero.

### Si la app no conecta: desde la terminal

Mismo resultado, sin pasar por el formulario de la app:

```sh
python3 -m tooling.gmail_alerts connect --client-json ~/Downloads/client_secret_….json
```

Guarda la credencial en el Llavero, abre Google en el navegador (pasos 5.2 a
5.4) y escucha la respuesta en `127.0.0.1`. Al terminar imprime
`connected: …`; la app lo ve en **Fuentes** sin reiniciarse. Para reconectar
cada semana basta `python3 -m tooling.gmail_alerts connect` (sin
`--client-json`: la credencial ya está guardada). `gmail_alerts.py status`
muestra el estado, incluido `needs_reconnect`.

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

Si Google revoca el acceso (cada 7 días mientras la app está *En prueba*),
*Oportunidades* y **Fuentes** muestran **Reconecta Gmail**: un clic, eliges tu
cuenta y das permiso otra vez.
