# Prellenado de formularios (fase 1): la extensión de Chrome

En el formulario de postulación abierto de **Greenhouse, Lever o Ashby**,
pulsas el icono «Hunter» y luego **Llenar**. La extensión escribe tus
datos, sube tu CV en PDF y pega tu nota aprobada. Después marca en verde lo que
llenó y en amarillo lo que te toca, con un panel que lo lista. **Nunca pulsa
Enviar**: revisas, resuelves el captcha y envías tú. Al volver, la app te
pregunta lo de siempre: **¿La enviaste? → Sí, hoy**.

Solo responde para vacantes que ya pasaron tu compuerta y pulsaste *Postular*
(etapa «Preparando»). Para cualquier otra página dice «Esta vacante no está en
tu lista para postular» y no llena nada.

## Instalar (una vez, unos 5 minutos)

1. En Chrome, escribe `chrome://extensions` en la barra de direcciones.
2. Enciende **Modo de desarrollador** (interruptor arriba a la derecha).
3. Pulsa **Cargar descomprimida** y elige la carpeta `extension` de tu copia
   del repositorio, la que está junto a `tooling/`.
   - Si usas el paquete `Hunter.app`, la carpeta está dentro de él: en el
     selector pulsa **⌘⇧G**, pega
     `/Applications/Hunter.app/Contents/Resources/app/extension` y pulsa
     **Seleccionar** (cambia `/Applications` si guardaste la app en otro lugar).
4. Fija el icono: pieza de rompecabezas en la barra de Chrome → chincheta junto
   a **Hunter · Prellenado**.
5. Abre la app desde su icono → **Ajustes** → **Mis datos**. Llena tus datos y pulsa **Guardar**.
6. En esa misma pantalla, pulsa **Emparejar este navegador**. Aparece un código
   como `ABCD-EFGH`. Sirve **una sola vez** y vence en **cinco minutos**.
7. Pulsa el icono de la extensión, escribe el código y pulsa **Emparejar**.
   En la app, «Tu navegador» dice ahora «✓ Extensión emparejada».

## Usarla en cada postulación

1. En **Decidir** pulsa **Postular**. La app prepara la carpeta.
2. En la vacante, pulsa **Abrir página oficial ↗**. En Lever, entra a la página
   de **Apply**; en Ashby, a la pestaña **Application**.
3. Pulsa el icono de la extensión. Verás «Empresa · Puesto». Si no es la
   vacante correcta, no sigas.
4. Pulsa **Llenar**. Verde = llenado. Amarillo = te toca. El panel de abajo a la
   derecha dice por qué, y al tocar un renglón te lleva al campo.
5. Revisa todo, completa lo amarillo, resuelve el captcha y **pulsa Enviar tú**.
6. En la app: **¿La enviaste? → Sí, hoy**. Si el prellenado subió un PDF, la
   vacante ofrece **Guardar como copia enviada el PDF que subió el prellenado**.
   Guarda exactamente ese archivo, y solo si no cambió desde que se subió.

## Qué llena, qué sube y qué te deja

| | Qué | De dónde |
|---|---|---|
| **Llena** | Nombre (legal, completo o preferido), email, teléfono, ciudad, LinkedIn (solo como texto), portafolio, GitHub | Mis datos |
| **Llena** | Autorización de trabajo y preaviso, solo en campos **de texto** que los piden por su nombre | Mis datos |
| **Llena** | Tu nota de presentación en «Cover letter» (Greenhouse, como texto) o «Additional information» (Lever) | La última nota **aprobada** en *Redactar con Claude*, verificada otra vez contra tu CV maestro al llenar. Una nota con ⚠ no se llena. |
| **Llena** | Preguntas que ya respondiste en «Preguntas que te tocan» | Solo si la pregunta es **la misma** y, si es de opciones, tu respuesta está entre ellas |
| **Sube** | Un solo PDF de tu CV, con nombre `CV_<Nombre>_<Apellido>.pdf` | El PDF más reciente en la carpeta `CV/` de la vacante que no sea más viejo que su editable (si todos lo son, pide **Regenerar PDF** y no sube nada); si no hay, `data/cv/variantes/<variante>.pdf`. Si no hay PDF, avisa y **no sube nada** (nunca DOCX ni Markdown). |
| **Te deja** | Preguntas demográficas voluntarias (género, etnia, discapacidad, veterano, pronombres) | Siempre, aunque guardes una respuesta |
| **Te deja** | Sueldo esperado o compensación | Siempre: es una jugada de negociación |
| **Te deja** | Consentimientos de marketing, SMS, WhatsApp, privacidad o términos | Siempre |
| **Te deja** | «¿Usaste IA?» | Siempre; respóndela tú, con honestidad |
| **Te deja** | Preguntas Sí/No de elegibilidad nuevas (visa, patrocinio, autorización, años de experiencia…) | Hasta que guardes tu respuesta para esa misma pregunta |
| **Te deja** | Carta como archivo, otros archivos, captchas, botones Sí/No y listas desplegables hechas a medida | Siempre en esta fase |
| **Nunca toca** | El botón Enviar, «Apply with LinkedIn», linkedin.com | La extensión no corre en linkedin.com y su código no envía formularios ni pulsa botones (lo revisa una prueba) |

Las respuestas de motivación («¿por qué quieres trabajar aquí?») se guardan
solo para esa vacante; nunca se reutilizan entre empresas.

## Qué datos toca

| Dónde | Qué guarda | Quién lo ve |
|---|---|---|
| `data/postular.yaml` | Mis datos (también los que Hunter pone en tus CV al imprimirlos, ver `docs/opportunity-folder.md`) y tus respuestas guardadas. Archivo `0600`, ignorado por git. | Solo tu Mac |
| `data/prellenado/navegador.json` | El origen de la extensión (`chrome-extension://…`) y la **huella SHA-256** de su clave; **nunca la clave** | Solo tu Mac |
| `data/prellenado/preguntas.json` | Las preguntas que te tocan: texto y opciones del formulario, empresa y fecha | Solo tu Mac |
| `Opportunities/<vacante>/.prellenado.json` | Un recibo por cada llenado: fecha, dirección del formulario, sistema y **etiquetas** de los campos llenados y dejados (nunca los valores). También el nombre, la huella SHA-256 y el origen del PDF subido. La primera vez de cada día deja una línea en la bitácora del README. | Solo tu Mac |
| El almacenamiento de la extensión en Chrome | Solo la clave de emparejamiento, fuera del alcance de la página del empleador | Solo la extensión |

**Qué viaja y adónde:**

- **De la página a la app**, siempre en tu Mac: la dirección del formulario, más
  las etiquetas, nombres, tipos y opciones de los campos. Nunca lo que ya está
  escrito en la página.
- **De la app a la página**: los valores de arriba y el PDF. Es lo mismo que
  escribirlos tú. Nada sale hacia la empresa hasta que tú pulsas Enviar.
- Ningún modelo de IA participa. La app no lee el Llavero para esto ni abre
  ninguna página de internet.

## Cómo está protegido

- La app recibe la extensión en una sola puerta, `/llenar/*`. Solo responde en
  `127.0.0.1`, nunca por Tailscale. Solo acepta `POST` JSON con el Origin
  `chrome-extension://…` que se emparejó y la clave en una cabecera. Una página
  web no puede usarla: Chrome bloquea que las páginas llamen a `127.0.0.1`
  (Local Network Access), y además le faltarían el Origin y la clave.
- El código de emparejamiento sale solo de tu sesión en la app. Un intento
  equivocado lo gasta, así que adivinar da un solo intento.
- La extensión pide un solo permiso (`storage`) y solo puede hablar con
  `http://127.0.0.1:8094`. Corre únicamente en los dominios de Greenhouse,
  Lever y Ashby, también dentro del iframe de Greenhouse incrustado en el sitio
  de una empresa. La dirección que manda a la app la pone Chrome
  (`sender.url`), no la página.
- Mientras llena, cancela cualquier intento de envío del formulario, incluso
  uno que la propia página dispare al cambiar un campo.

## La prueba de Local Network Access (2026-12-01)

Chrome restringe que las páginas públicas llamen a la red local y a
`127.0.0.1`. Antes de construir la extensión probamos si una extensión con
permiso de host queda exenta. La prueba usó **Chrome 158.0.8127.89**, el mismo
programa que el tuyo, con un perfil temporal y sin tu sesión:

- El service worker de una extensión con permiso para `http://127.0.0.1:<puerto>/*`
  hizo `POST` a la app desde una página pública real (example.com). Respuesta
  **200**, sin aviso de permiso y sin petición previa.
- El control: la misma llamada hecha desde la página quedó **bloqueada** por
  Local Network Access antes de salir del navegador, aunque el servidor
  respondía con todas las cabeceras CORS permisivas.

Por eso se usó la extensión (plan A) y el plan B, *native messaging*, no hizo
falta. Si una versión futura de Chrome lo bloqueara, el síntoma sería «La app
no responde en http://127.0.0.1:8094» con la app abierta. En ese caso, el
cambio sería pasar a native messaging.

## Mantenimiento

- **Al actualizar el repositorio:** `chrome://extensions` → **↻ Recargar** en
  la tarjeta de la extensión. Si la versión instalada no coincide con la del
  repositorio, la extensión te lo avisa al llenar.
- **Si mueves la carpeta del repositorio**, Chrome le asigna otro id a la
  extensión: emparéjala de nuevo.
- **Para desvincular:** Mis datos → **Desvincular**. Para quitarla
  del todo: `chrome://extensions` → **Quitar**.
- Usa el puerto fijo 8094 de la app. La extensión es solo para Chrome.

## Fases siguientes (no incluidas)

- **Fase 2:** respuestas abiertas redactadas con Claude y verificadas con
  `claims.check`. Las preguntas de elegibilidad nunca las responde Claude.
- **Fase 3:** controles hechos a medida (botones Sí/No y listas de Ashby, listas
  de Greenhouse) y el aviso «parece que ya enviaste».

## Para desarrolladores

`tooling/prefill.py` decide cada campo: es determinista, sin red y sin modelo.
`tooling/prefill_ui.py` tiene la pantalla y la puerta `/llenar/*`.
`extension/form.js` lee y llena el DOM: usa el setter nativo más el evento
`input` para React y `DataTransfer` para el archivo. `content.js` y `worker.js`
solo pasan mensajes. Pruebas:

- `tests/test_prefill.py`: reglas, puerta, recibos y revisión estática del
  código de la extensión.
- `tests/test_prefill_extension.py`: Chrome sin interfaz contra páginas
  sintéticas de los tres sistemas en `tests/fixtures/prellenado/`, más una
  prueba de extremo a extremo con la extensión real. Se omite si no hay Chrome.
  Los descriptores `*.fields.json` son la salida grabada de `describe()` sobre
  esas páginas.
