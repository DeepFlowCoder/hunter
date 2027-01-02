# Prellenado de formularios: la extensión de Chrome

En el formulario de postulación abierto de **Greenhouse, Lever, Ashby,
Workable, Workday, Teamtailor, BambooHR o Eightfold**, pulsas el icono «Hunter» y luego **Llenar**. La extensión escribe tus
datos, sube tu CV en PDF y pega tu nota aprobada. Después marca en verde lo que
llenó y en amarillo lo que te toca, con un panel que lo lista. **Nunca pulsa
Enviar**: revisas, resuelves el captcha y envías tú. Al volver, la app te
pregunta lo de siempre: **¿La enviaste? → Sí, hoy**.

Solo responde para vacantes que ya pasaron tu puntaje mínimo y pulsaste *Postular*
(etapa «Preparando»). (On a known system's form whose address matches no role, the popup offers a picker of your preparing roles and fills that system in full with the one you pick; on any other page you pick the role too, see «Cualquier otra página».) Si la vacante ya está en *Postulada*,
el icono y el panel avisan **«Parece que ya enviaste esta postulación»**; no te
lo impide (tú decides), solo te pide revisar que no sea un duplicado.

## Instalar (una vez, unos 5 minutos)

En Hunter, **Mis datos** trae esta guía con el botón **Abrir Chrome** (abre
`chrome://extensions`), **Mostrar la carpeta de la extensión** y el estado de la
carpeta y del emparejamiento. Estos son los mismos pasos a mano:

1. En Chrome, escribe `chrome://extensions` en la barra de direcciones.
2. Enciende **Modo de desarrollador** (interruptor arriba a la derecha).
3. Pulsa **Cargar descomprimida** y elige la carpeta `extension` de tu copia
   del repositorio, la que está junto a `tooling/`.
   - Si usas el paquete `Hunter.app`, abre primero Hunter → **Ajustes** →
     **Mis datos** → **Mostrar la carpeta de la extensión**: el Finder abre
     `Extensión de Chrome`, una copia en tu carpeta de datos que Hunter
     actualiza en cada arranque (si cambia, recarga la extensión en Chrome).
     Elígela en el selector.
4. Fija el icono: pieza de rompecabezas en la barra de Chrome → chincheta junto
   a **Hunter**.
5. Abre la app desde su icono → **Ajustes** → **Mis datos**. Llena tus datos y pulsa **Guardar**.
6. En esa misma pantalla, pulsa **Emparejar este navegador**. Aparece un código
   como `ABCD-EFGH`. Sirve **una sola vez** y vence en **cinco minutos**.
7. Pulsa el icono de la extensión, escribe el código y pulsa **Emparejar**.
   En la app, «Tu navegador» dice ahora «✓ Extensión emparejada».

## Usarla en cada postulación

1. En **Decidir** pulsa **Postular**. La app prepara la carpeta.
2. En la vacante, pulsa **Abrir página oficial ↗**. En Lever, entra a la página
   de **Apply**; en Ashby, a la pestaña **Application**; en Workable, Workday,
   Teamtailor, BambooHR y Eightfold, abre el formulario de postulación (el
   paso donde ya ves los campos).
3. Pulsa el icono de la extensión. Verás «Empresa · Puesto». Si no es la
   vacante correcta, no sigas.
4. Pulsa **Llenar**. Verde = llenado. Amarillo = te toca. El panel de abajo a la
   derecha dice por qué, y al tocar un renglón te lleva al campo.
   - **Desde ＋ en la ventana de Hunter:** pega el enlace de la solicitud (también el de Workday que termina en
     `/apply/autofillWithResume`, `/apply/applyManually` o `/apply/useMyLastApplication`). Si el veredicto es
     Postular y la vacante tiene descripción, la hoja ofrece **Postular y llenar en Hunter**: guarda la decisión con
     la misma puerta de Decidir (incluida la confirmación de la misma empresa) y abre el formulario como **Llenar en
     Hunter**. Bajo tu puntaje mínimo la hoja sigue con **Abrir la vacante**, donde **Postular de todos modos**
     pide su razón. Fuera de la ventana la hoja no cambia.
   - **Workday** shows one step at a time and Hunter fills the step you see. In Hunter's window, once the step is
     complete and is the chosen vacancy's own application (every required control answered, nothing flagged by the page,
     no captcha, password or code field, nothing left for you, and you have not touched the page in that step), Hunter
     presses **Save and Continue** once per step and fills the next one. It never presses on the **Review** step or with a
     Submit or Create Account control on the page; a step that does not change after the press stops with one line and is
     never retried, and any click, key or typing of yours in that step stops it. In the Chrome extension you press it
     yourself and the next Workday step fills when it appears (or press **Llenar** again). No other system advances or
     fills a later step by itself.
     (Solo el envío final, y solo con el permiso de una vacante: ver «Permiso para enviar».)
5. Revisa todo, completa lo amarillo, resuelve el captcha y **pulsa Enviar tú**.
6. En la app: **¿La enviaste? → Sí, hoy**. Si el prellenado subió un PDF, la
   vacante ofrece **Guardar como copia enviada el PDF que subió el prellenado**.
   Guarda exactamente ese archivo, y solo si no cambió desde que se subió.

## Cualquier otra página (la página de empleo de una empresa)

Si la pestaña no es de un sistema conocido, el icono lo dice y **no inyecta
nada**. Si es una página `https` (nunca LinkedIn), la ventana muestra la
vacante a la que corresponde y un botón **Llenar esta página**:

1. Si la dirección de la página es la de una vacante tuya en *Preparando*, la
   ventana muestra solo esa (aunque ya la hayas enviado: avisa) y no hay lista que
   cambiar. Si ninguna coincide, lista tus vacantes en *Preparando* y eliges tú.
2. Al pulsar el icono, Chrome deja a la extensión leer la dirección de esa
   pestaña (permiso `activeTab`); con ella la ventana pregunta a tu app qué
   vacante es. La extensión no carga nada en la página hasta que pulsas
   **Llenar esta página**: entonces carga `form.js` en ella (`scripting`).
   Otra pestaña, o la misma sin pulsar, no recibe nada.
3. Ahí **solo llena** nombre, email, teléfono, ciudad, enlaces (LinkedIn,
   portafolio, GitHub), el CV en PDF, la nota aprobada y tus respuestas
   guardadas a **la misma pregunta**. Todo lo demás (autorización de trabajo,
   preaviso, sueldo, demografía, consentimientos, elegibilidad, otros
   archivos) queda en amarillo para ti.
4. Pasa lo de siempre: nunca pulsa Enviar y el recibo guarda solo etiquetas
   (sistema `pagina`).

Si recargas o navegas a otra dirección, la pestaña deja de estar autorizada:
vuelve a pulsar el icono.

## Qué llena, qué sube y qué te deja

| | Qué | De dónde |
|---|---|---|
| **Llena** | Nombre (legal, completo o preferido), email, teléfono, ciudad, LinkedIn (solo como texto), portafolio, GitHub | Mis datos |
| **Llena** | Autorización de trabajo y preaviso, solo en campos de texto o en listas que los piden por su nombre (en una lista, solo si una opción dice exactamente lo mismo) | Mis datos |
| **Llena** | Tu nota de presentación en «Cover letter» (Greenhouse, como texto) o «Additional information» (Lever) | La última nota **aprobada** en *Redactar con Claude*, verificada otra vez contra tu CV maestro al llenar. Una nota con ⚠ no se llena. |
| **Llena** | Preguntas que ya respondiste en «Preguntas que te tocan» | Solo si la pregunta es **la misma** y, si es de opciones, tu respuesta está entre ellas |
| **Elige** | Listas desplegables hechas a medida (react-select de Greenhouse, de Ashby…) y botones Sí/No | La opción cuyo texto es **exactamente** tu dato en Mis datos (ciudad, autorización) o tu respuesta guardada para **esa misma pregunta**. Si la lista no tiene esa opción, no elige nada |
| **Sube** | La nota aprobada como PDF `CoverLetter_<Nombre>_<Apellido>.pdf`, donde el formulario pide una carta como **archivo** | La última nota aprobada, verificada otra vez contra tu CV maestro y impresa en ese momento (con Mis datos). Sin nota aprobada o con ⚠, no sube nada |
| **Sube** | Un solo PDF de tu CV, con nombre `CV_<Nombre>_<Apellido>.pdf` | El PDF más reciente en la carpeta `CV/` de la vacante que no sea más viejo que su editable (si todos lo son, pide **Regenerar PDF** y no sube nada); si no hay, `data/cv/variantes/<variante>.pdf`. Si no hay PDF, avisa y **no sube nada** (nunca DOCX ni Markdown). |
| **Te deja** | Preguntas demográficas voluntarias (género, etnia, discapacidad, veterano, pronombres) | Siempre, aunque guardes una respuesta |
| **Te deja** | Sueldo esperado o compensación | Siempre: es una jugada de negociación |
| **Te deja** | Consentimientos de marketing, SMS, WhatsApp, privacidad o términos | Siempre |
| **Te deja** | «¿Usaste IA?» | Siempre; respóndela tú, con honestidad |
| **Te deja** | Preguntas Sí/No de elegibilidad nuevas (visa, patrocinio, autorización, años de experiencia…) | Hasta que guardes tu respuesta para esa misma pregunta |
| **Te deja** | Other files, captchas, and the Yes/No lists or buttons for demographics, salary, consents, «¿Usaste IA?» and eligibility without a saved answer | Always in the extension; the window fills only what you saved in Mis respuestas fijas |
| **Nunca toca** | Los botones Enviar, Apply, Next, Continue, Save (y sus versiones en español), «Apply with LinkedIn», linkedin.com | La extensión no corre en linkedin.com; el único código que pulsa algo es `press()` y la prueba revisa que lo rechaza |

Las respuestas de motivación («¿por qué quieres trabajar aquí?») se guardan
solo para esa vacante; nunca se reutilizan entre empresas.

## Qué datos toca

| Dónde | Qué guarda | Quién lo ve |
|---|---|---|
| `data/postular.yaml` | Mis datos (also the ones Hunter puts in your CVs when printing them, see `docs/opportunity-folder.md`), your saved answers and your standing answers (consents, demographics and per-role salary, window only). File `0600`, ignored by git. | Only your Mac |
| `data/prellenado/navegador.json` | El origen de la extensión (`chrome-extension://…`) y la **huella SHA-256** de su clave; **nunca la clave** | Solo tu Mac |
| `data/prellenado/preguntas.json` | Las preguntas que te tocan: texto y opciones del formulario, empresa y fecha | Solo tu Mac |
| `Opportunities/<vacante>/.prellenado.json` | Un recibo por cada llenado: fecha, dirección del formulario, sistema y **etiquetas** de los campos llenados y dejados (nunca los valores). También el nombre, la huella SHA-256 y el origen del PDF subido. La primera vez de cada día deja una línea en la bitácora del README. | Solo tu Mac |
| El almacenamiento de la extensión en Chrome | Solo la clave de emparejamiento, fuera del alcance de la página del empleador | Solo la extensión |

**Qué viaja y adónde:**

- **De la página a la app**, siempre en tu Mac: la dirección del formulario, más
  las etiquetas, nombres, tipos y opciones de los campos. Nunca lo que ya está
  escrito en la página.
- **De la app a la página**: los valores de arriba y el PDF. Es lo mismo que
  escribirlos tú. Nada sale hacia la empresa hasta que tú pulsas Enviar, o hasta que le das a Hunter permiso para esa vacante en su ventana (ver «Permiso para enviar»); la extensión de Chrome nunca pulsa Enviar.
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
- The extension asks for three permissions: `storage`, and `activeTab` and `scripting`. `activeTab` serves two
  uses on the tab where the person clicks the icon: the worker may inject the fixed scripts for **Llenar esta
  página** (without the click nothing is injected; the app and the extension refuse LinkedIn and anything not
  `https` or with a port, username or IP address), and it may read the address and title of a LinkedIn job tab
  for **Mandar a Hunter** (nothing is injected into LinkedIn). The extension can only talk to
  `http://127.0.0.1:18094`. Its fixed scripts run only on the domains of Greenhouse, Lever, Ashby, Workable
  (`apply.workable.com`), Workday (`*.myworkdayjobs.com`), Teamtailor (`*.teamtailor.com` and the verified domain
  of the sources list), BambooHR (`*.bamboohr.com`) and Eightfold (`*.eightfold.ai` and its verified domain),
  also inside a Greenhouse iframe embedded in a company's site. They are the same systems and domains as
  `tooling/career_sites.py`. Chrome sets the address the extension sends to the app (`sender.url`, or
  `chrome.tabs` for a LinkedIn job); the page never does. A `*.` wildcard never accepts the bare domain or a
  lookalike (`evilbamboohr.com`).
- **Un solo ayudante pulsa:** `press()` en `extension/form.js` es el único lugar
  donde la extensión hace clic. Solo acepta una opción (`role=option`, un radio
  o un botón Sí/No) de una pregunta con etiqueta, o abrir la propia lista de
  esa pregunta. Rechaza todo botón `type=submit` y cualquier texto con
  Submit, Apply, Next, Continue, Save, Finish, Review (o Enviar, Postular,
  Siguiente, Continuar, Guardar…), y cualquier botón fuera de la pregunta.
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
no responde en http://127.0.0.1:18094» con la app abierta. En ese caso, el
cambio sería pasar a native messaging.

## Mantenimiento

- **Al actualizar el repositorio:** `chrome://extensions` → **↻ Recargar** en
  la tarjeta de la extensión. Si la versión instalada no coincide con la del
  repositorio, la extensión te lo avisa al llenar.
- **Si mueves la carpeta del repositorio**, Chrome le asigna otro id a la
  extensión: emparéjala de nuevo.
- **Si venías de una versión con el puerto 8094**, la extensión conserva el permiso
  viejo hasta que la recargues: `chrome://extensions` → **↻ Recargar**, y
  guarda de nuevo el marcador desde Mis datos.
- **Para desvincular:** Mis datos → **Desvincular**. Para quitarla
  del todo: `chrome://extensions` → **Quitar**.
- Usa el puerto fijo 18094 de la app. La extensión es solo para Chrome.

## Respuestas a preguntas abiertas (fase 2)

The open questions the extension leaves in «Preguntas que te tocan» can be drafted with Claude per role, from
**Preparar borradores con Claude (N)** in Por enviar (the `respuestas` step of `tooling/caso.py`) or from `/borrador` → *Preguntas
abiertas del formulario*. The draft kind is `answers` (`drafting.ANSWERS`) and it uses the same material as the
others, after the review screen: the master CV with the Mis datos markers, the variant, up to 12 bank stories and
the description.

- **Never sent** (`drafting.open_questions` drops them before the text is built, with `prefill.never`, the consents
  and `prefill`'s eligibility rule): eligibility, visa, sponsorship, salary, demographics, consents and whether you
  used AI. Because the eligibility rule is broad, an open question that mentions «worked», «legal» or «hybrid», for
  example, is not sent either: you answer it yourself.
- El texto del formulario es dato, no instrucción: va en una línea por pregunta (`P1:`, `P2:`…) bajo un
  encabezado que lo dice, y el modelo solo puede devolver respuestas para esos ids.
- Cada respuesta pasa por `claims.check` en cada vista. Una sin respaldo (o vacía) no se puede guardar ni
  ofrecer; puedes editarla y verificarla de nuevo.
- **Guardar las marcadas** llama a `prefill.save_answer` con el alcance de **esa vacante** y la quita de la
  lista de pendientes: el siguiente **Llenar** la escribe. Nunca se guarda para todas las vacantes.

## Sending a LinkedIn job to Hunter

The extension's popup has a second job besides filling forms: on a LinkedIn job tab it sends that job to the
local pipeline (the LinkedIn send exists since Hunter 1.5, extension 1.3.0). Hunter never opens linkedin.com and the extension never reads or injects anything into it; the
person copies the job text and pastes it into the popup.

1. Open the job on LinkedIn (`/jobs/view/<id>`, or the search list whose address carries `currentJobId`).
2. Select the job text, copy it (Cmd+C), click the Hunter icon and paste it (Cmd+V) into the box. The popup shows
   the job id and the word count. Puesto and Empresa are prefilled only when the tab title reads
   `<title> | <company> | LinkedIn`; otherwise type them. Ciudad is optional.
3. Press **Mandar a Hunter**. The popup answers whether the job was saved, got its description added or was already
   known, with the rules score, the verdict and the 60/75 ruler.

With no pasted text only the link is sent: Hunter looks for the job on the company's official board and, if it
finds nothing, leaves it in «Sin descripción». A job that is already known (for example from an alert) takes the
pasted description instead of being duplicated; one that already has a description is left as it is.

How it is built:

- `extension/worker.js` answers `linkedin-tab` and `linkedin-send` only for the popup (`sender.url` under the
  extension's own origin). The address comes from `chrome.tabs`, never from the page or the message, and must be an
  `https` linkedin.com address under `/jobs/` with a job id. Nothing is injected into LinkedIn and filling stays
  refused there (`activeTab` already covers reading the tab's address and title; no permission was added).
- `POST /llenar/capturar` sits behind the same gate as the other `/llenar/*` calls (loopback Host, paired Origin and
  token, POST JSON, `MAX_JSON`). `prefill_ui.Views.capture` takes a LinkedIn job address as described here (public pages are described below), calls
  `app_core.capture_one(read=False)` outside the app lock (never wrapped in it) and, only when the model reading is
  on, starts it in a background thread. The role lands in Decidir with the chip «la mandaste tú»; the score gate is
  unchanged.
- There is deliberately no right-click menu: it would need `contextMenus` and would copy LinkedIn's content from
  the page's selection, which LinkedIn's terms name. Pasting stays the person's own action.
- The popup follows the app's design base (paper and forest green, warm-ink dark through `prefers-color-scheme`,
  Space Grotesk copied to `extension/fonts/`). Version 1.3.0 renames the extension to «Hunter»; reload it in
  `chrome://extensions` after updating.
- Tests: `tests/test_prefill_linkedin.py` (route, gate, duplicates, worker and popup probes under node, manifest).

## From the job on screen to a filled application (extension 1.4.0)

When the popup opens it asks `POST /llenar/pestana` (read-only; same gate as the other `/llenar/*` calls) with the tab's
address from `chrome.tabs`, and shows what fits that tab. Nothing is requested, saved or filled by that lookup, and
**every fill still starts with the person's click**.

| Tab | The popup offers |
|---|---|
| A LinkedIn job | **Mandar a Hunter** (as above), or, when the job is a role you are preparing or already sent, the **copy panel** |
| Any public `https` page outside LinkedIn that is no role of yours | **Mandar a Hunter**: Hunter reads the posting as ＋ does (`capture.resolve` through `app_core.capture_one(read=False)`, outside the app lock). If it cannot, the paste box opens with the message and the fields it did read (`outcome: needs-more`, from `capture.NeedsMore`) |
| A known system's form of one of your roles | **Llenar** (unchanged) |
| A LinkedIn job or public page Hunter already holds (not preparing or sent) and has the description of | its score, verdict, stage and, while undecided, **Postular** (`known` in the `/llenar/pestana` answer), with no new send, so it is not marked «la mandaste tú». A role without a description keeps the send form, where pasting the text completes it. A public page matches by path; a query parameter both addresses carry with another value (`?gh_jid=77` against `78`) is another posting, a tracking parameter is not (`prefill.same_page`, also used by Llenar) |
| A known system's form whose address matches no role | the picker of your preparing roles; the pick travels with the fill (`role`), and the fill is that system's full one, not the restricted page one |
| Any other page | the picker and **Llenar esta página** (unchanged) |

**Postular from the popup.** After a send, the result offers **Postular** only for a role Hunter marks Postular that has
a description. The route `POST /llenar/postular` runs `decision.decide`, the same function Decidir's `/disposicion`
runs, so the same-company confirmation (shown as a checkbox with Decidir's own sentence) and every other gate are
written once. A role that is CONSIDER (it needs a confirmed referral and a reason) or SKIP, or has no description, stays
in Hunter: the result says to decide it in Decidir.

**LinkedIn copy panel.** On the LinkedIn job of a role you are preparing, the popup offers four buttons: download the
role's CV PDF (`prefill.choose_pdf`, named by `prefill.upload_name`), and copy the approved note, Mis datos and the
saved answers for that role. The worker asks `/llenar/pestana` with `copiar` only on the press; the clipboard is
written from the popup's own click (Chrome needs no `clipboardWrite` for that) and never read. The extension does not
fill, click or message the LinkedIn page: filling Easy Apply is automated action, which LinkedIn's terms name.

How it is built: the worker adds `tab-fit`, `copy`, `page-send`, `postular` and `pick-role` for the popup only (its
sender is under the extension's own origin); each takes the address from the tab, never from the message. Permissions
are unchanged (`storage`, `activeTab`, `scripting`), there is no `web_accessible_resources`, and no content script
matches linkedin.com. Tests: `tests/test_prefill_pestana.py` (routes, lookup, public capture through the injected
opener, Postular against Decidir's gate, the picker, the copy panel), `tests/test_prefill_popup.py` (worker and popup
states under node) and `test_the_real_popup_offers_send_on_a_public_page_and_the_picker_on_a_known_form` in
`tests/test_prefill_extension.py` (the real extension in headless Chrome). Reload the extension in `chrome://extensions`
after updating.

## Llenar en Hunter (the form window, Mac only)

Por enviar's **Llenar las que elegí** (`docs/app.md` «Por enviar») chains these same one-pass openings over the approved roles, one at a time: it adds no fill, sign-in or button press, and the send permit stays as built. Its **Adelantar sin ti hasta Revisión** opens the next Workday roles in these same windows, one at a time, behind the person's (see «Working ahead» below).

From a role you are preparing, the role page (step 2, «Abre y llena») and Por enviar show **Llenar en Hunter**, only
inside Hunter's own window (the button is hidden until the window's own message handler answers, so a browser or the phone
never shows it). It opens the role's application page in a second Hunter window (WebKit, its own title bar with Back,
Forward and **Abrir en Chrome**, which hands the page on screen to the default browser) and fills it on load with the same
`extension/form.js` the extension uses. **Submit, captchas and every field prefill leaves stay yours**, except the consents, demographics, salary and eligibility
you saved once under «Mis respuestas fijas» (below, marked as your rule); Hunter presses
Enviar only for a role you gave a permit (see «Permiso para enviar» below), and with the rules alone no model reads the page;
only if the person switched on the form agent (below) does a model they chose receive the questions the rules left, never the
values of Mis datos. The extension never sends anything to a model.

- **Which page opens.** `prefill.apply_url`: Lever `/apply`, Ashby `/application`, Workable `/apply`, Teamtailor
  `/applications/new`, Eightfold `/apply`; Greenhouse, Workday and BambooHR show the form from the posting itself. Any other
  role opens its own page (query kept, fragment dropped) and gets the restricted fill of `prefill.restrict`. The window opens https only:
  linkedin.com (and its subdomains), http, mailto, file and any other scheme open nothing, a download is cancelled and a
  link that leaves for LinkedIn does nothing.
- **The pass.** Pressing the button asks `POST /llenar/ventana/abrir` (`tooling/formulario_ui.py`): the role must still be
  in Preparando, and it gets one pass valid 30 minutes (`prefill.Passes`, in memory). The window's bridge asks
  `/llenar/ventana/llenar` when the page shows a form (and no password field: a sign-in page waits); the server spends the pass for that
  **page load** (the window numbers each load), then runs the same `prefill_ui.fill_plan` as `/llenar/valores`
  (`prefill.plan` unchanged, `prefill.restrict` on an unknown page). A reload, or any later load, needs a new press. The only
  repeat is Workday: its next steps fill, empty controls only, inside the load that took the pass (`watchSteps`).
  A page that belongs to another of your roles is refused before the pass is spent. A page outside the known systems fills
  only from the window's top frame (never a chat widget's or an alert form's frame), and when such a page took the pass, the
  role's own known-system form in the same load (an embedded Greenhouse form) still fills once (`Passes.second`).
  Such a page takes the pass only on the site of the role's own posting or official address (`prefill.sites`: the
  registrable part of the host, `prefill.site`, where a subdomain of a free hosting platform such as `github.io` is a site
  of its own). On any other host the server answers 409 naming it without spending the pass, and the window asks
  «¿Llenar tus datos en <host>?» in its own dialog (`PreguntaDeSitio.swift`), which the page can neither see nor press.
  «No llenar» comes first and takes Return, so a stray key or a page reloading to ask again never says yes; only a click
  on «Llenar aquí» sends the fill again for that very host (`confirm`), and a no leaves the page empty and the pass for
  the role's own form.
  The bridge keeps watching for a form until the pass's 30 minutes end.
- **Comprobar ahora (check on request).** The panel of the fill carries a **Comprobar ahora** button, only in the form
  window's main document (`puente_ventana.js` passes `form.check` to `form.panel` when `window === window.top`; framed
  documents are still filled but get no button, and the extension's panel has none either). Nothing runs on a timer or by
  itself: Hunter reads the page when you press it, shows one sentence headed «Última comprobación» and ending «Si cambias
  algo, vuelve a comprobar», and **presses nothing, writes nothing and sends nothing**; you press Siguiente and Enviar
  yourself (the one exception is a Workday step in the window: see «Advancing steps»). `form.inspect` (`extension/form_window.js`) is code, no model, and returns labels and booleans, never a value or page
  text. It first identifies the application: the form that owns the CV field the fill attached (a CV, never a cover letter) that is also the application form of the chosen vacancy, which only the form's own `action` can show: when the window's address is the chosen role's own posting or application page (a page of another saved role is refused before the pass is spent; a recognised page that matches no saved role, or another page of this role such as a contact path, may still fill as before but identifies nothing and never enables the reading), the app sends the application address it builds for that role (`prefill.vacancy`, from `apply_url`), and the request the form would make must be exactly that address: same scheme, host and path (letter case counts) and the same query pairs compared as (name, value) data, no more and no fewer, so a value holding `&` or `=` is never two pairs. Only a POST is certified, and it keeps its action's query; it must also be encoded as `multipart/form-data`, the only encoding in which a chosen file's bytes leave with the request (any other holds the file's name alone), so a form with another encoding, or a site that uploads the file when it is chosen, gets help ("No puedo comprobar que el CV salga con la solicitud") before anything is read, and Hunter never sends anything to find out. The same help appears when the CV field is disabled (its fieldset too) or has no `name` after the fill, because the browser leaves such a control out of the send even though the PDF stays selected; nothing is read, uploaded or observed to learn this, and a receipt is not promised. A GET only opens the posting with the form's fields in its address, and a `method=dialog` form only closes a dialog, so neither presents the application: both get help before anything of the form is read (a hidden field is never counted). The document's address is the one it had when the plan was asked for (before the app answered), and the app names an address only for a page whose host, path and whole query are the role's own, never for a saved link that is not the exact posting or application page of a system whose whole path shape is known (a Greenhouse, BambooHR, Lever or Workday contact sub-page keeps the job number but is not where the application goes; an unrecognised address grants nothing), and the page the window shows must have that exact shape too, not just equal the saved link or that repeats a query name (two job tokens); if the page changes its address inside the same document the reading ends. If the role's own file cannot be read after the plan was saved, the plan stands and only the address is withheld. Any other path of the same site, a contact form, a longer or shorter id, a form that sends nowhere, an unlisted page or a page with no recognised address gets help, and no number or word is searched anywhere. The label of a CV field may decide which file is attached, but a label alone never identifies the vacancy's application form. A send button whose `formaction` is not that address, that sets `formmethod`, `formtarget`, `formenctype` or `formnovalidate`, that sits in a `method=dialog` form, or that the mouse cannot press (no box, pointer events off, or a pressable child that is hidden or has no surface), also gets help without pressing anything. The form is fixed when the CV is attached, before the page hears of the file, and the check abstains if the field has moved since. It holds only while that field still sits in that form and holds the file and no other shown form has a file field of its own (that rival is looked for before the file is read); the window remembers this only in its main document (`track`; nothing is remembered in Chrome or a frame), and a second form that took a CV stays ambiguous for the rest of the page. With none, two or one the page emptied, or one that is not tied to the vacancy, it asks for help and reads no control, notice, label or file of any form. The reference to that form is weak: nothing of the page is kept. From that form's
  own owner list (`form.elements` of the prototype, so a `form=` control counts, a disabled fieldset does not and a
  control named `elements` hides nothing) it says **Lista para tu clic** only when every required control (natively,
  by `aria-required`, by a `*` in its label, or a Sí/No question by its pressed state; a required menu or question it cannot
  read asks for help and is never opened)
  is answered, no control is rejected by the browser's own validity (hidden ones included) or flagged by the page
  (`aria-invalid` on a field, a group or a widget; a `role=alert` notice is named «un aviso de la página»), and exactly
  one usable submit control reads as a send (Submit, Enviar, Postular…; a reset or plain button, an inert or transparent
  one never does, and another submit control, an image button included, of unrecognised text or of a next-step word asks for your help). Labels
  come only from the field's own label, `aria-label`, legend or the text beside it, with notices and typed values left out at the
  source (`aria-labelledby` is not followed); a doubtful one reads «una pregunta». A label that is itself the page's notice is dropped (the reading says «una pregunta»). Any shown notice of the form (alert, live
  region, error box), wherever it sits, is flagged as «un aviso de la página» without copying it, and a required mark in the field's own labels, options' labels or aria-label counts even when the legend gives the name; a menu counts only by one chosen option that has a value and is enabled, a checkbox that carries its own mark must itself be checked, and a state inside an aria-disabled or inert branch is not an answer; a send button inside an aria-disabled or inert branch is not usable. With only a next-step button it says it is an intermediate step
  and lists what is missing or to correct, with no mention of Enviar. With a password, a visible captcha or challenge
  (reCAPTCHA, Turnstile, a frame titled «captcha») or more than one sending button it asks for your help and never says
  «lista». If the reading itself fails, the old answer is replaced by «No pude comprobar esta página». While the fill
  still blocks submit events (1.5 s after its last write) it says Hunter is still filling. The check itself keeps no receipt; the form window's bridge (not the Chrome extension, which never presses Enviar) measures your own clicks, with or without a permit.
- **A Workday step that has no form.** Once you are signed in, Workday draws each application step («My Information»,
  «Voluntary Disclosures», «Review»…) in the page with no form element and sends it by script, so the form identity above
  never holds there. The window then trusts the page and the frame instead of a form, and only when all of these hold:
  the app named the step for this pass (`tooling/paso_workday.py`: the tenant's exact host with its own `wdN`, https on the
  standard port, the saved posting's own path, a leading language segment aside, followed by `/apply/` and one of Workday's three
  steps, and no other query than tracking tags), the document is the tab's main frame and still at that address (fragment
  aside, and unchanged since the plan was asked for), its host has the shape of a Workday tenant, no password field exists anywhere in the page (the sign-in step
  has one) and no visible control sits inside a form. A pass on such a page applies your standing answers (below) and its
  panel offers **Comprobar ahora**, which reads every control of the page instead of a form's owner list: Workday's own menus
  are named by their question, and a required one counts as missing while it shows «Select One». A step's buttons send by
  script, so they are told apart by their text alone: «Save and Continue» makes it an intermediate step, one «Submit» (the
  Review step) reads «Lista para tu clic», and any other button (Back, the header's language or account buttons) counts as
  neither. Sending keeps the form identity alone: the panel's own check (`check` in `form_window.js`) reads a step, and so does
  the window's automatic advance (`avanzar_ventana.js`, see «Advancing steps»), which then presses only «Save and Continue»;
  `inspect`, the reading the send permit gets, and `finalButton` still need the form, and nothing is sent from there.
- **The CV in the page's file field.** The window hands each PDF the plan attaches through WebKit's own file chooser: the
  bridge marks the field, the window calls into that frame as a user gesture so WebKit asks for the field's files
  (`showPicker`), and `VentanaFormulario` answers that one request, with no panel, with a copy of the PDF Hunter's server
  sent for this page load. The copy is written only when WebKit asks for that request, so a hand-off the bridge declines (a
  field that already holds a file, a hand-off you cancelled, a picker that does not open) leaves no copy. The field then holds a file with a path, so WebKit paints its name beside the button (for a file
  a page script makes, macOS 15's WebKit paints `com.apple.WebKit.WebContent.xpc` instead), and WebKit itself tells the
  page with `input` and `change`, as for a file you pick. WebKit reads a chosen file when the page sends it, so the copies
  stay in a private folder of your temporary folder (`hunter-formulario-<process>-…`, 0700, each copy 0600) until the
  window closes or Hunter quits; a folder whose Hunter ended without closing its windows (a crash) goes the next time a
  copy is made. When the hand-off does not take, `form.js` makes the file in the page, as the extension does (a file in the field that the window did not confirm is never counted as Hunter's). A file you choose or drop in
  that field while the hand-off is pending stays as it is (a drop the page refuses leaves the field empty and pending for you,
  with no picker and no copy of Hunter's; the same when your own file panel is open, which the window itself observes and tells the bridge: it answers `choosing`, and a file you choose afterwards, even while Hunter still waits on another field, moves that field from the questions left to your own choice, changing that row and the counts in place (focus, scroll and the last «Comprobar ahora» reading stay, the reading marked as out of date) and taking Hunter's pending outline off the field, the page's own outline back, also with the panel closed; the window sees your choice before the page's own handlers, which may empty the field; a file only the page announced (before or after Hunter's picker was asked to open) is kept and counted as nobody's, so it stays pending (the window opens no picker over a file already there) with its row saying «Apareció un archivo que no elegiste» instead of «No pude llenarlo», and with the agent on its line says it appeared without your choosing; a hand-off that ends after the page moved to another step touches nothing of that step; in all these cases the agent's turn ends and no request reaches the model): the window opens no picker over it and `form.js` never rewrites it
  with Hunter's. The panel names it apart («Elegiste tú el archivo de …»), not among the attachments Hunter made and not among
  the questions left for you.
- **Closing.** Closing the window shows the role's «¿La enviaste?» step in the main window; it changes no stage.
- **Credentials.** The window's own credential is minted by the server with each entry link and written beside it
  (`entrada-ventana`); `app.sh` adds it to the link as `&v=` only when the Hunter window launched it (`BUSQUEDA_VENTANA`), so a
  browser never gets it. The window keeps it in native code and sends it as `X-Ventana-Clave` from `URLSession`; the door
  refuses any request that has an `Origin` (a web page), a foreign Host or a missing/wrong credential. The extension's token and
  the session cookie open nothing here.
- **Advancing steps (Workday only).** `tooling/avanzar_ventana.js` (beside `enviar_ventana.js`, served in `abrir`'s scripts) holds the one latched press of a step's advance button. `puente_ventana.js` calls `HunterAvanzar.step()` after each fill (and the form agent's one turn) with the step address the server confirmed for that page (`paso_workday.page`), the questions that fill read and the step's effective pending count; without a confirmed step address, a heading for the step, the same questions node for node, or the same page at the press, it never presses. The button comes from a fixed per-system table (`TABLE`: today only Workday, its tenant host, its bottom-navigation control and the exact visible text «Save and Continue»), never by automation id alone, because Next and Review share one. It presses only when the shared step reading of «Comprobar ahora» (`form.check`) finds nothing missing or flagged, plus no one-time-code field, no Workday error box and no typed search text left unchosen, never on a Review heading (seen at any moment, which ends the journey for the page) or with a Submit, Create Account or Sign In control on the page (a secondary Add vetoes nothing), only for a real `type=button` button that a person could press and whose accessible name is the same text, at most once per step (identified by its heading), and stops on the person's trusted input in that step or, for good, on a pressed step whose heading did not change (one line through `HunterPuente.note`, which keeps «Comprobar ahora»; no retry). A system joins the table only with its own fixture, test (`tests/test_avanzar_workday.py`) and exact button text; an unknown page never advances. `tests/test_enviar_estatico.py` allows exactly this one click. The native replica scenario `formulario-cv-avanza` (`tests/ventana_harness`, run from `tests/test_formulario_ventana.py` on a Mac) loads an invented three-step Workday page through `loadSimulatedRequest`, (the replica is required: with none, nothing is loaded and no real address is contacted). It records the file the page received, the two presses, no Submit and a field the person emptied after editing from Review staying empty, plus the abstentions (other posting, page error, unchanged step, ambiguous final action, new question, person's touch, a menu with no saved answer) and a picture of the stop notice beside «Comprobar ahora». The window reads each question as the fill does (`MiBusquedaForm.questionOf`) and, on the confirmed application page only, fills the step again when a question is reworded (`watchSteps` `questions`; the extension passes none); a control the page reused for another question that still holds an answer (a Workday menu that keeps its selection included) is owed to the person (listed in «Te tocan» and holding the press) until they touch it, through every later reading and unless it is this question's own saved answer (a search with a chosen option and a group whose first member left included; a Workday menu that keeps its selection is described again once its question changed, so the saved answer to the new question can settle it; a field the page kept for another question is flagged `reworded` on every reading of the confirmed page only and the door then matches it by what it asks, never by its old name, which stays only for the reserved-question checks (salary, demographics); the panel's rows and the press read one pending count, each owed question once, two controls with the same words counted as two), and nothing is written, handed over or chosen into a control whose question changed while the answer was on its way, the native picker included; the re-reading is scheduled, so a page that keeps changing other text cannot hold it back; a press waits for that new reading and Review ends the journey for good, whatever a late answer says (nor is a CV handed over after it, or after the page or question moved on), and a Review that shows only its summary (the inputs of earlier steps may stay hidden in the page) still gets «Comprobar ahora», read for whose page it is without spending the pass, filling or leaving a receipt (`only` in the fill ask); each fill is heard in the order it came, and a reading that is no longer the newest leaves at once; a control the page redraws with the same words is another reading (the step's questions carry a number for each node), read again before any press; the file's identity and the announcing events stop as soon as the field asks another question. An application step whose questions sit in forms of their own, with no CV certifying their owner (`workday.html`, `workday-menus.html`), is filled but never pressed: the person advances there.
- **Notice when the run stops.** A stop of the work-ahead run or of a «Preparar N» batch posts one Mac notice with counts only, when the
  person is not looking at Preparando and Ajustes' switch is on (`tooling/aviso_fila.py`, `docs/app.md`). It presses nothing and reads no page.
- **Working ahead (Workday and the single-page systems of `adelanto.SINGLE_PAGE`).** A window of «Adelantar sin ti hasta Revisión» (`docs/app.md` «Por enviar») is this same window with
  one more script, `tooling/adelanto_ventana.js`, which presses and writes nothing: every 2 s it reads whether Review showed
  (`HunterAvanzar.reviewed`), whether the person pressed a key or the pointer in the window, or whether the address, step and
  questions stayed the same for 90 s (a password field: a sign-in; `MiBusquedaForm.pending` above zero: questions left; else
  stopped), and tells the window one word, which it passes to `/llenar/ventana/adelanto`. `abrir` serves that script only with
  `adelanto` and only for the role the run is working on, at the posting's `/apply/applyManually`. The window opens with
  `orderBack`, never key, never bringing Hunter forward, and with WebKit's inactive scheduling off (macOS 14 and later) so a
  hidden page keeps its pace; until the person has had it in front it shows no dialog (a page's alert or confirm, the off-site
  question, the create-account offer: each answers no), since one would take the next key they type elsewhere. Touch ID for a
  saved portal is the system's own prompt and still asks. Closing it before then asks nothing in the main window. Tests:
  `tests/test_adelanto.py` (the run, the door, the walk), `tests/test_adelanto_puente.py` (the script, in Chrome) and, on a Mac,
  `formulario-adelanta` of `tests/test_formulario_ventana.py` over the same Workday replica and `formulario-adelanta-pagina` over a single-page replica, started from Preparando's own page with the role queued (so the page's ask to the window is part of what it shows).
  Preparando in Panorama starts the same run from «Abrir y llenar N» (`docs/app.md` «Preparando in groups»): at most `adelanto.MAX` windows stay
  open at once; the press only queues the roles, so Preparando's groups carry `data-ahead` while `adelanto.waiting()` (on the Mac) and its script (`preparando_ui.SCRIPT`) asks the window for the next one on load and after each poll (`adelantar` to the `llenar` handler; the window ignores it while one is working). After the cap the page asks again once the person
  closes or sends one; «Detener la fila» only drops the queued roles. A single-page form (Greenhouse only for now: a real page of it was seen filled behind, though its 30-minute wait is unmeasured; Lever and Ashby have their fixtures and tests but no real page seen at all) joins
  because its fill needs no account progress: the window opens its verified form page (`adelanto.start_page`, the page «Llenar en
  Hunter» opens) behind, and on a page that is not Workday's `adelanto_ventana.js` says `preguntas n` at once when the fill left
  questions for the person (`MiBusquedaForm.pending` above zero, the fill no longer `filling` by `MiBusquedaForm.check`) and the new
  word `lista` when the fill finished and none is left; the row says «Llena: falta tu Submit». Most real forms keep a question Hunter
  never fills (salary, demographics), so `preguntas` is the common word. A page that expired while it waited is not detected: «Ver su ventana» only brings the open window forward, so the person closes it and opens the role again from its row. A system joins only with its own fixture and test (`tests/fixtures/prellenado/<system>-lista.html` and
  `<system>.html`, `tests/test_adelanto_puente.py`); one whose page does not survive waiting, or whose fill cannot be read as finished,
  is not taken by the run: its row says «En fila: se llena cuando la abras» and opens with the person's own press.
- **Isolation.** `form_window.js` (the window's reading and the form agent's scope, which the extension never loads), `form_workday.js` (Workday's own menus), `form.js` and `tooling/puente_ventana.js` run in the named WebKit content world `hunter-llenado`, all frames;
  the message handler exists only in that world, so the page sees no `webkit` object and cannot ask. Hunter's server is told the
  address WebKit reports for the frame, never one the page gave.
- **After the fill.** The receipt `.prellenado.json`, the offer to keep the uploaded PDF as the sent copy and «¿La enviaste?»
  are as for the extension: nothing is inferred from the page, and the stage changes only when you say you sent it.
- **Sign-ins.** The window uses WebKit's persistent store (`~/Library/WebKit/<app>`), so company sign-ins last on this Mac.
  That folder is not Hunter's data folder, so **Tus datos never exports it**. There is no «forget
  sign-ins» button yet. Chrome's sign-ins are separate; **Abrir en Chrome** is for a page that needs them.

### The form agent (`agente_formulario.py`, `agente_formulario_ui.py`; use `formulario`)

A run stops before each request when the pass, the activation or the selected model changed, and a `terminar` call ends its round. A Connections file that exists but cannot be read stops the run: nothing is sent when the contact names cannot be masked. A file question counts as a cover letter only by an unmistakable phrase; consent text in any control, option or saved question is never offered.

After the window's rule fill of a load, and only when the person switched the use on at `/formulario/activar`, one model
turn may answer the leaves the rules kept (an unknown question, an eligibility or choice question; files stay with the rules). The window
asks `POST /llenar/ventana/agente` once per role and page load, for the main frame and the same address, after that
load's fill; the answer is plain `fill` decisions the page applies with `onlyEmpty` (what the person typed stays)
and the same guards as any fill. The panel then says what the agent filled and why (`Agente · de <source>`).

- **Fixed tools** (`agente_formulario.TOOLS`): `leer_formulario` (an outline of labels and options, never a value),
  `llenar(ref, fuente)` with `dato:<key>`, `elegir(ref, fuente)` with `respuesta:<id>` or `dato:<key>` (Hunter resolves the option),
  `pedir_ayuda(motivo)` from a closed list, `terminar`. There is no tool to open a page, type text,
  advance a step or submit. What the model writes beside a call is never applied; it is forwarded in later requests and shown in «Ver lo que recibió el modelo» (its hidden reasoning is neither kept nor shown). Attachments stay with the rules.
- **Guards, in code**: Hunter assigns each control and each source a topic (`TOPICS`, exactly one); a source works only
  for a control of its own topic; the server writes the value; a choice must name an option on the page that agrees with
  the saved answer, reads the same as the page's question word for word, after a short explicit list of paraphrases for work authorization and sponsorship (`agente_formulario.PARAPHRASES`; «now or in the future» and «required» inside a question or after «if» are never dropped, only a closing «(required)», «[optional]» or «*» mark; a question or option in a script Hunter cannot read abstains); any other difference (a place or its order, «or» for «and», another time, a condition, a negation, needing for having) leaves it to the person. A saved answer has no condition after its yes or no (a bare yes or no matches only a bare yes or no); a turn is spent only when some offered choice has exactly one option such an answer fits. A Mis datos field answers a question about the person's own datum only when the label, after one of the request openings of `agente_formulario.REQUEST` («your…», «what is your…», «please enter…»), has nothing beyond that datum's words and the few that mark it as the person's own («School phone», «City of birth», «Phone area code», «Please, do you have a mobile phone?» and a bare «Country code» abstain; only «include country code» still asks for the whole number); work authorization and notice answer only the labels the rules already know as that datum, and «Mexico or Canada» is never «Mexico and Canada». «Name» counts as the person's own words only for the name fields, so «GitHub name» is never the link, and a select that lists an option in a disabled group is not offered. A page whose only offered questions no source can answer spends no turn, and with no visit that can read the receipt no request goes out. A question it would leave anyway (already answered, by the same check the fill uses) is not offered. A question about another person (a reference, an emergency contact, a manager) is never offered. The rules' never-fill categories
  (demographic, salary, consent, «¿usaste IA?»), consent or signature wording in a label or an option, legal terms and controls
  with many options never reach the model. Only the controls the page reports inside the identified application form (by the form's own owner list) and with a label of their own (a label, aria-label or legend, never the text around or a placeholder) are
  described, and on a page nobody listed only the data `prefill.ANY_KEYS` gives and no saved answer. Ceilings: 40 tool calls,
  6 reads, 20 actions, 40 controls, 30 sources, and an outline of whole lines that keeps every source.
- **Taking control**: a trusted click, key or typing outside the panel while the model works drops the turn: the window tells Hunter to stop (so does the page replacing the step inside the document, and closing or leaving the page), which sends no further request, and the page checks before each write; a late answer
  never writes. The agent's menu pick is stricter than the rules' (one identified list, one option the person could press), and a select whose options share a value or a text is never offered to it; the rules' own menu and select fill are unchanged. A page that changes while the model works (checked every 100 ms even on a page that never rests, and once more when the answer arrives, over every question the model was shown) ends the turn with «La página cambió», not with the person's takeover. If the page replaced any asked question, the whole turn is dropped, never part of it. The server hands
  nothing back if the pass, Mis datos, or the role changed meanwhile, and asks the pass before each request. Attaching a CV or a cover letter stays with the rules and «Comprobar ahora»; the agent has no tool for it.
- **What leaves, what it costs**: see `docs/llm-safety.md` «The form agent». No cost figure is shown until the agent's real use is measured (`providers.USES[...]["unmeasured"]`: Ajustes says «sin medir»); the activation screen names the reserved maximum. No `avanzar` tool exists: advancing a Workday step is code
  (`tooling/avanzar_ventana.js`), never a model tool; readiness also stays on «Comprobar ahora».
- **Mac only, unverified here**: the Swift side (`pedir(... espera:)` and the `agent` message) was written on a Linux
  computer and compiles only in CI and on the maker's Mac.

Tests: `tests/test_agente_formulario.py` (outline, guards, replayed replies, budget before key),
`tests/test_formulario_agente_ventana.py` (door, one turn per load, activation screen) and
`tests/test_agente_formulario_browser.py` (a hostile page in Chrome). The replies in `tests/fixtures/formulario/replies/`
are written by hand in Anthropic's wire format; nobody recorded them from a live model.

Tests: `tests/test_comprobar.py` (the check on request, in Chrome), `tests/test_formulario_ui.py` (door, pass, receipt, Workday), `tests/test_formulario_ventana.py` (the real window,
`tests/ventana_harness` scenarios `formulario-*` on `tests/fixtures/prellenado` pages: fills with a pass and not without, one
fill per load, no submit and no click outside `press()`, page world without the bridge, refused links, the off-site
question answered yes and no through the `confirmarSitio` recorder, the question's own buttons with Return on «No llenar»,
the CV field's painted name read back from a picture of it with macOS's text recognition, and the copy's permissions and
removal on close and on quit in `formulario-cv` and `formulario-cv-salir`),
`test_the_form_windows_door_is_pinned` in `tests/test_app_routes.py`, and `tests/test_launcher.py` for `&v=`.

In the code: the window is `VentanaFormulario` (`tooling/ventana/Formulario.swift`), and `DestinoFormulario.permite`
judges every frame's address. `App.mint_entry` writes `entrada-ventana` before the entry link, and the window's
`ServidorDeVentana` keeps the credential in native code. The harness gives the window a `nonPersistent()` store, and its
`urlDelFormulario`, `direccionAlServidor` and `permitir` seams map a loopback fixture onto the employer's address,
`confirmarSitio` answers the off-site question, `temporal` puts the copies in the scenario's folder and `elegirArchivos`
records any panel the person would have seen.

## Mis portales (sign-in to a company's site, the form window only)

Some company portals ask for a sign-in before the application (Workday first). **Mis datos → Mis portales** lists each portal by its
exact host, with **Reemplazar**, **Olvidar** and, after a stop, **Reanudar**; the form to save a password is folded away until asked.
Only a portal that names one company is offered: that company's own Workday, Eightfold, Teamtailor or BambooHR address. A host several
companies share (Greenhouse, Lever, Ashby) cannot tell whose account a password is, so signing in there stays yours.

- **Where the password lives.** The Llavero of the Mac, one item of Hunter's own per host (service `hunter.portal.<host>`, account = the
  email, never another program's item), made by the window's native code with `security -i` and the command on standard input, never in
  argv, a file, a log, a receipt, Tus datos or a model send. The page's field has no `name` and is no part of a POST form: it posts to
  the window's own message handler, which checks it was asked by Mis datos' own origin and path, writes the item, checks it is there (a replacement, after Touch ID, reads the value back), and
  tells Hunter's server only the host, the email and the outcome. A replaced password keeps the old pair until the new one is verified
  and noted, and is restored if it cannot be; Olvidar deletes every Keychain item of the host first (so none is left without an entry) and keeps the entry unless the Keychain confirmed none is left; the same «Olvidar este portal» action, by the host alone and reading no value, recovers a Keychain item that never got an entry. A failed save whose previous value cannot be confirmed back says so for that save alone. A locked
  Keychain is never asked to open: Hunter says so and types nothing. The list is read through the window's credentialed door, so the
  page a browser or the phone loads holds no portal, email or use.
- **Typing it.** Only the window's native code reads it, after the person's fingerprint (`LocalAuthentication`, biometrics only: the Mac's password is never a way in, and with no sensor or a cancelled prompt nothing is read), and passes it as an argument
  of `callAsyncJavaScript` to `tooling/entrar_ventana.js` in a content world of its own (`hunter-entrar`), **top frame** only, whose https
  host equals the saved host exactly and is the host of the role the pass opened. The window runs only the script whose SHA-256 it pins
  (`Portales.huellaDelGuion`, tied to the file by `tests/test_enviar_estatico.py`), so the server cannot choose what receives the value.
  The script types the password into the one usable password field, and only the saved account (never the password) into an empty email field, never a field only robots see (hidden, off-screen,
  transparent or inert ancestors, trap names or labels), and presses the **Sign In of that password's own form**, which sends only to the
  page's own origin. A page that already shows another email is left untouched.
- **Once.** Before the press the window asks the server to reserve it: the host is paused first, so no reload, other window, lost result or
  navigation ever makes a second try; **Reanudar** or replacing the password is the way back. A wrong password, a code, a two-step sign-in,
  a captcha or a page that did not answer ends with one line on the form window. A refused Touch ID types nothing. A refusal the door names as a withdrawal (a password forgotten, replaced or paused since the look) tells the person the password is no longer current. An account that merely differs from the saved one, with nothing changed, is a neutral refusal, and so is a missing answer (an expired pass, a server cut): Hunter says it could not confirm the password. Neither types or presses, and when the result cannot be reported the window shows a fixed line of its own.
  Every wait (Touch ID, Keychain, server) is followed by a check that the window is open, the page is the same load and origin (port included) and the server still agrees;
  the reservation names the operation and the exact saved entry the look saw, and is used once, so a password forgotten, replaced or added meanwhile is never typed.
  A sign-in with no `<form>` that sends by POST to the portal's own origin (the method and address the browser really resolves, button overrides included) stays manual, and the
  email field receives only the saved account; the password goes only into the password field. A first step that only asks for an email ends with the same one line (the ordinary fill of the window also waits for it, for an authentication-code prompt (a postal, area or promotional code is none), for a visible captcha and for a password field, and it tells that first step by its own form and the heading right before it, never by a «Sign in» link elsewhere on the page); when the page navigates, the line is shown on the page the window shows then.
- **Changes to the saved password.** Replacing reads the old item only after Touch ID, takes the previous email from the saved entry (never the page), and says «Guardada» only
  once the old item's removal is verified (a list that shows the portal proves nothing about this save: without Hunter's own yes the line says «Guardado sin confirmar» and points to «Olvidar este portal»); Olvidar keeps the entry unless the Keychain confirmed the item is gone. One change per portal runs at a time (a new account included),
  and the list is the reply to the page's own request (a message handler with a reply), so it can only reach the document that asked.
- **Create Account.** On one create-account form (two new-password fields of the same POST form, its email, no password change) Hunter offers a
  generated password meeting the limits of both fields, only when every condition the page states is one it accounts for: a sentence that states a requirement must be wholly a length, a maximum, one of a kind of character or the allowed symbols; anything else in it (a word like «tilde», a sign like «+», a figure like «24 digits», a prohibition, a count above one) leaves it to the
  person, asks first, checks again for the same email and rules before saving and before typing, **saves it to the Llavero first** (nothing is typed if the save or its
  note fails; if the window closes or the fill fails before any field holds it, the item is removed and checked first and the entry only after that, and when removal cannot be confirmed the line says so; a fill that reached one field only, or whose answer was lost after writing began or whose page changed after both fields were written, keeps both and says so, claiming «one field» only when that was checked; a save whose clean-up cannot be confirmed says so and points to «Olvidar este portal» of that portal) and fills both fields, checking again between the two that they are still the same controls; a paused portal is never given a new password. «Create Account», the terms and the email check stay
  the person's.
- **What is asked.** The window tells the server the host and an outcome word, never the page's path or query.
- **What is recorded.** Each use leaves a line (host, date, outcome) in `data/prellenado/portales_uso.jsonl`, never the value; the hosts are in
  `portales.json`. Both, and the `.corrupt-…` copies of a repaired file, are per-Mac and stay out of Tus datos (`datos_zip`, `Ventana.primerNoRegular`).
- **Where it is built.** `portales.py` (store, lines, offers), `portales_ui.py` (the empty section and the doors `/llenar/ventana/entrar` and
  `/llenar/ventana/portal`), `puente_ventana.js` (asks for each new shape of a sign-in view, at most three looks a load),
  `entrar_ventana.js`, and in `tooling/ventana/` `Portales.swift`, `FormularioEntrar.swift`, `VentanaPortales.swift`.
  Tests: `tests/test_portales.py`, `tests/test_entrar_browser.py` (real Chrome over synthetic pages opened from files, the bridge included),
  `tests/test_enviar_estatico.py` (the one click of the script and its pin) and, on a Mac, the scenarios `entrar-*` and `portales-guardar` of
  `tests/test_formulario_ventana.py` over a fictional Workday company.

## Mis respuestas fijas (the form window only)

Some questions `prefill.plan` always leaves to you: consents, voluntary demographics and expected salary. Under
Mis datos → **Mis respuestas fijas** (`/prellenado/respuestas`, `tooling/respuestas_fijas_ui.py`) you decide once, by type,
what the form window puts there. Nothing is saved for a type you leave on «Sin decidir», and nothing changes for the
extension: `/llenar/valores` never applies them (`fill_plan(standing=False)` is its default; only `formulario_ui.llenar`
passes `standing=True` for a known system's main frame; `fill_plan` then applies them only when `prefill.vacancy` says the page is the role's own posting or application page, the same strict check that gives the window its vacancy, or when `paso_workday.page` says it is one of the role's own Workday application steps, «A Workday step that has no form» above).

- **What you can save.** Required consents (terms, privacy, data processing) and the truth certification: Sí or No.
  Marketing, SMS/WhatsApp and talent-pool opt-ins: No unless you say otherwise. An opt-in is recognised only as one whole statement: an optional lead («I agree to»), the act of receiving, subscribing or joining, what is received (marketing messages, SMS updates about your application, the talent community or job alerts) and at most «from us» or from the vacancy's own company; a question about the past, a second statement, another channel, a job offer inside a marketing or SMS permission, or a partner or affiliate as sender stays for you. A required consent needs the act of accepting besides the policy it names. Each demographic question (gender,
  Hispanic or Latino, race or ethnicity, veteran, disability, sexual orientation, pronouns): «Prefiero no decir» or your own
  wording (its text box is enabled only beside «Esta respuesta», so switching choice never discards or refuses typed text). Expected salary: for **one role** only, deleted with its own Borrar button; a salary for all roles is refused, and a
  hand-edited file cannot widen it. A damaged `standing` block is never overwritten: the screen and the fill say so.
  Eligibility questions (work authorization, sponsorship) go through `prefill.save_answer` for all roles, stored with
  `origin: regla` (a separate answer id, so it never replaces a plain answer to the same question). `prefill.plan`, drafting and the
  LinkedIn copy never read them; the post-pass applies one to the page's same question when exactly one option equals it, and
  Mis datos shows it as «tu regla, solo la ventana».
- **How a leave becomes a fill.** `respuestas_fijas.apply` runs after `prefill.plan` and, for a field left with reason
  `consentimiento`, `demografica` or `sueldo` (or `desconocida` for the truth certification), converts it only when the
  whole label states one saved type (a required consent must be nothing but its own consent words and the control must be
  required: its `required` or `aria-required` attribute, or a trailing `*`; negated, combined, certifying or legal sentences, and a
  demographic or salary question that asks about anything else, stay yours) and the saved answer **equals exactly one of the page's own options** after normalising case, accents and spacing
  («Prefiero no decir» matches the page's own decline option). A salary is chosen only from a menu or radio group's options
  that ask for the expected pay (never «current salary», never typed into free text). A label or option list the page cut
  (500 characters, 100 options of 200) is never converted. Menus (react-select) list their options only when opened, so they stay yours,
  except Workday's own lists (`kind: menu`, `type: listbox`, read only on a Workday page): there the conversion carries `choices`,
  the texts that say the saved answer (the decline wordings for «Prefiero no decir», the agreeing or the declining wordings for a
  consent, the saved text otherwise), and `press()` opens that question's list and chooses the one option whose whole text is one of them, or
  nothing (two such options, or none, leave it yours). The rule's mark stays only while the list's button shows one of those
  texts; once it shows another, the mark and row go, noted as your change when you pressed that list yourself and as the
  page's otherwise (a list opened with an arrow key alone counts as the page's). A Workday prompt (a search box) and any
  other menu never convert.
- **Checkboxes.** A lone checkbox gets `action: tick` for a saved Sí and `action: off` for a saved No (kept off; a box already
  ticked is reported as yours to fix).
- **What never converts.** «¿Usaste IA?» and any label that mentions AI use; a legal text outside the saved types
  (arbitration, background check, non-compete, confidentiality, waivers), in any category; a consent no saved type names; the
  accommodations question when you saved a disability answer; and any page outside the known systems.
- **In the window.** `form.js` writes a rule only when `puente_ventana.js` passes `windowOnly` to `describe()` and `apply()` (the
  extension never does, and its reading, its labels and its menu choice stay as they were), and only into the question
  `describe()` read: the same page, label and options the plan judged, with every real control of the question (each radio,
  each Yes/No button) inside the page's one form. The form must also be the vacancy's own application form: it posts to the
  application address the door sent for that vacancy, by the same rule «Comprobar» uses, so a lone alerts form on the right
  page gets nothing. On a Workday application step that has no form, the question's controls must instead sit in no form at
  all, on the step the app named for this pass («A Workday step that has no form» above). If the described controls sit in
  no form or in more than one, or the form's destination changed since, nothing is written. One reading of the question (`read()` in `form.js`) serves the decision, the check right before each
  write and the question's identity across steps (its text, field name and the form's destination, never its position); a
  button that sends the form elsewhere, or an option that became usable, ends the rule for that question. A group's legend or name counts only when the group holds this question's controls and no others, and a
  radio or checkbox added to its group after the reading (in any form) leaves the question to you. The control and its option
  group are enabled, you never edited it (a change of value on a native menu, box or field, or a press on a Yes/No button after which the pair shows another choice than before (including none), or on a pair that shows no readable choice; merely opening a menu, pressing the radio already chosen, or a press the page ignores or that leaves the same Yes/No choice shown, is no edit, and the rule's mark stays only while that choice is really shown, including when the page itself switches a Yes/No pair after the pass (the window watches only that pair's selection, takes the mark and row off and notes that the page changed it, and never answers again); remembered by question
  so a replaced node changes nothing, apart from Hunter's own writes to that same question), the consent is still marked
  required by its own control or group, the question is still visible to you, and the planned option is still offered (enabled, and not hidden by the page in a menu, by attribute or style), compared by the label the menu shows (its label attribute when it has one). A Yes/No pair that shows its choice only by a class cannot be read back, so it stays with you. A box is only ticked, never unticked. A
  field filled from your rule is outlined dashed green, on the question or its own visible label only (never on a page area that holds other questions), and when a rule's mark goes the page's own outline on that node is untouched; the panel adds a «Con tu regla (n)» list with their labels, and a
  later step's panel keeps the rules that still show the saved option, and an answer that changed loses the outline and is listed among what is left for you, saying you changed it only when the change was a real action of yours (a change a page script made says so instead); the rule's mark is an attribute drawn by one style rule of the window script, never an inline style, so taking it off (including the copy a rebuilt node carries) removes only that attribute and every outline the page drew stays as it set it; the attribute is what is kept or removed, not always what is seen: while the node carries the attribute, an inline `!important` outline of the page still wins on screen, and Hunter never overrides it. Every mark the window draws (the rule's dashed green, solid green for an ordinary fill, amber for what is left to you) is that same attribute with its own look, so a later mark replaces an earlier one and Hunter never writes or removes an inline style of the page; ordinary Chrome keeps its inline marks. A row says «ya no es tu regla» only for an answer a rule actually put there. Hunter still never presses Enviar.
- **The receipt.** `.prellenado.json` keeps, as always, labels and never values, and adds `rules`: each question or consent
  text a rule *proposed*, exactly as the page asked it, with its type (`consent_required`, `certify_truth`, `sms`, `marketing`,
  `talent_pool`, `demografica`, `sueldo`, `elegibilidad`), «keep it off» included. It is a proposal, not a result: only the
  window's panel knows which were written, so Por enviar says «propuestas por comprobar» and never counts them as filled. The
  answer itself, the salary included, is not in the receipt.
- **Where it lives.** A `standing` block of `data/postular.yaml` (its shape and `clean` are in `tooling/respuestas_datos.py`, which `prefill` imports to refuse writing a damaged block; the rules are in `tooling/respuestas_fijas.py`) (so Tus datos exports it with the rest of Mis datos).

Tests: `tests/test_respuestas_fijas.py` (each category on the Greenhouse and Lever fixtures and `greenhouse-reglas`: an unknown
consent stays left, AI use never fills, salary for all roles refused), `tests/test_respuestas_fijas_ui.py` (the screen, the
window's door, the receipt, the extension's door unchanged) and `tests/test_respuestas_fijas_browser.py`, `tests/test_respuestas_fijas_window_browser.py` and `tests/test_respuestas_fijas_marcas_browser.py` (the shipped
`form.js` and `puente_ventana.js` in Chrome); a Workday step with no form: `tests/test_paso_workday.py` and `tests/test_paso_workday_browser.py`.

## Fases siguientes (no incluidas)

- Abrir varias vacantes de una vez (en tanda) en Chrome.

La fase 3 (listas hechas a medida, botones Sí/No, el aviso «parece que ya
enviaste», la carta como archivo y los cinco sistemas nuevos) y las páginas
fuera de la lista (arriba) ya están.

## Límites conocidos

- Las listas hechas a medida solo se eligen si abren al pulsarlas y dibujan
  `role=option` (react-select y parecidas).
- Workday's own menus are buttons with `aria-haspopup=listbox`, and its prompts are search boxes inside a
  `data-automation-id=multiSelectContainer`. They are read only on a Workday tenant's page in the top frame
  (`inWorkday` in `form_workday.js`, which the extension and the window load before `form.js`), as questions with their label (`kind: "menu"`, no options: the list exists only while
  open). Hunter fills one only from a saved answer to that same question (or from a datum of the person's when one
  exists for its label). `press()` opens that question's own list and chooses the single option whose text equals the
  answer exactly (case, accents and edge punctuation aside, so C++ is not C#; ẞ equals ss). Each answer saved for a Workday menu keeps its own record and its own Borrar: the pending entry carries an `exact` mark to the answer saved from it, and both are identified by the question's own text (`respuestas_datos.own`: every symbol kept, so C++ and C#, «< 10» and «> 10», 1.2 and 1-2, Straße and Strasse are separate rows). Every other portal keeps the identity it always had, the cleaned words, so «Preferred shift» and «Preferred shift Required» or «Área preferida» and «Area preferida» stay one answer that is replaced. For a menu, finding the answer still compares with `N`; when two records that comparison reads as one question disagree, none is chosen, the panel says the saved answers do not agree (reason `conflicto`) and the question is not offered again as new. A question listed by an earlier version keeps its entry and id (found by its text, whatever the case), and a new menu question never takes over another's entry; on the other portals a «(required)» mark alone never splits an answer (a Workday menu keeps it as part of its question). A record saved from a Workday menu is read only by Workday menus, the form agent and Preparar respuestas read none of them either, and an ordinary selector never takes a pending row a Workday menu holds nor the reverse (its rows are marked `plain`; when an id is taken it gets one of its own). A menu whose label was cut at 500 characters is left to you before any datum or saved answer is tried (reason `recortada`: Hunter could not read the whole question) and is never listed, since a prefix is not its question. A Workday menu chooses an option only from a list tied to that question (named by its `aria-controls`, `aria-owns` or `aria-labelledby`, or drawn inside the question's own container): an untied new list is not chosen. In a prompt it types only that text into
  the search box and takes it back out when that option does not appear. A menu that already shows an answer, a prompt
  whose box is not empty, two equal options (dotless ı is not i, a circled A is not A), a list the neighbouring menu opened (or one that another control claims by `aria-controls`, `aria-owns` or `aria-labelledby`, whatever else ties it to this question), or
  two lists that appear at once are left to the person; a menu or prompt already answered is not even listed, so it is
  never a pending question. A decision is dropped when the page reuses its control as another kind of field, moves it into a date or
  asks another question, before any write and before taking typed text back; a plan also belongs to the reading that asked for it (`reading` in `apply`), so a later `describe()` that renumbered the controls ends it, even during a wait. Once the person takes a search box over, nothing else of that pass moves the focus or opens a list, whatever kind of control it is, and the extension draws no panel for a pass whose plan lapsed. Dates (their search boxes included) and «Add»
  are theirs, and `press()` refuses any Submit, Save, Next, Continue, Add or Review button. The form agent
  (`agente_formulario`) never sees them (`scopeIds` leaves out both kinds).
- What Workday's application steps look like, as read without values: a menu button's accessible name carries the
  answer («Phone Device Type Mobile Required»), so the question is taken from its label, from the name of its group
  (only when that group holds this one menu) or from the text beside it, never from the accessible name unless that name
  ends in the visible answer and «Required». The questions of «Application Questions» are «Select One Required» buttons
  inside a group that holds the question text. The searches of «Country Phone Code», schools, certifications and skills
  list options only after Enter, and `form.js` never simulates a key: no option appears there, the text is taken back
  out of the box and the question stays the person's. A long list (84 languages) is chosen only by exact text, never by
  position. The `data-automation-id` values of the prompts (`multiSelectContainer`, `searchBox`, `selectedItem`) are not
  in that reading and have not been seen on a real page.
- A field whose label says it is for robots («This input is for robots only») is never filled and never listed as the
  person's to do, whatever kind of control it is: neither `form.js` nor `prefill.descriptors` lets it through (they share
  the words of `respuestas_datos.ROBOTS`, which a test ties). A real question that only mentions robots is kept.
- A Workday step has no native form once the person is signed in (the page sends it by script). The window identifies it by
  its address and frame alone («A Workday step that has no form»), so the standing answers and «Comprobar ahora» reach it
  only in the form window and only on a step of the role's own posting; the extension and the send permit still need a form.
- Workday vuelve a llenar solo al aparecer un paso nuevo (o una pregunta nueva)
  mientras esa pestaña siga abierta desde que pulsaste **Llenar**, y solo
  controles que sigan vacíos: lo que ya escribiste o elegiste no se toca ni se
  vuelve a subir el CV. No recuerda nada al recargar.

## Para desarrolladores

`tooling/prefill.py` decide cada campo: es determinista, sin red y sin modelo.
`tooling/prefill_ui.py` tiene la pantalla y la puerta `/llenar/*`.
`extension/form.js` lee y llena el DOM: usa el setter nativo más el evento
`input` para React y `DataTransfer` para el archivo; las listas y botones Sí/No
se eligen solo con `press()`. `content.js` y `worker.js` solo pasan mensajes.
`prefill.route` reconoce los ocho sistemas: `prefill.HOSTS` trae los hosts exactos
de cuatro y `career_sites.VENDOR_HOSTS` y sus tablas, los de Workday, Teamtailor,
BambooHR y Eightfold; las pruebas comparan el manifiesto con ambos.
Pruebas:

- `tests/test_prefill.py`: reglas, puerta, recibos, revisión estática del
  código de la extensión (todo clic pasa por `press()`), el filtro de hosts
  del service worker y su sonda de la inyección (solo tras pulsar, solo https,
  nunca LinkedIn).
- `tests/test_prefill_workday.py`: Workday's menus and prompts in headless Chrome against `workday-menus.html`.
- `tests/test_paso_workday.py`: which Workday addresses are a role's own application step, the standing answers'
  `choices` for Workday's lists and the window's door; `tests/test_paso_workday_browser.py`: the shipped scripts in
  Chrome on `workday-paso.html`, a formless step under a tenant's address (rule, marks, «Comprobar ahora», refusals).
- `tests/test_prefill_extension.py`: Chrome sin interfaz contra páginas
  sintéticas de los ocho sistemas (más una de Greenhouse con listas
  react-select y botones Sí/No, y un Workday de dos pasos) en
  `tests/fixtures/prellenado/`, más una
  prueba de extremo a extremo con la extensión real, otra con una página de
  empresa que recibe el script solo al pulsar (el permiso `activeTab` no se
  puede conceder desde una prueba: la copia de prueba lista el dominio ficticio
  como permiso de host). Se omite si no hay Chrome.
  The `*.fields.json` descriptors are the recorded output of `describe()` on those
  pages: when a page changes, regenerate them from `describe()`.

## Permiso para enviar (per role, Mac only)

`/envio?k=<role>` (`tooling/envio_ui.py`, linked from «Llenar en Hunter»; the vacancy shows whether the permit is active) lets
you give **one role** a permit for Hunter to press its final button. Nothing is a standing rule and there is no Send button
inside Hunter: the only way to a send is this permit. `tooling/envio_auto.py` owns the rules and its private state
(`data/prellenado/envio/`: `permisos.json`, `intentos.json`, `registro.json`, `ajustes.json`; the first two stay on each Mac).

- **The permit.** The screen shows the whole case (the CV file, your data, the approved note, every saved answer, and the saved standing answers the window fills on this vacancy: the demographic ones and this vacancy's own salary and the saved truth certification, the one consent the window ticks that the send does not stop at; every other consent is not listed because sending never decides one) and binds
  the press to the digest of what it showed (`vista`): a case that changed since is refused. Single use, valid 24 h, tied to
  hashes of the CV, the note and the answers; any change voids it. Giving it opens that role's page in the window. A role
  with an attempt, or whose folder holds a Hunter receipt (it travels with Tus datos), never gets another.
- **When Hunter presses.** The window's bridge asks `/llenar/ventana/enviar` (silence without a live permit, and then the page
  is not read). The first ask of a load leaves with the fill only to learn a click already on record (the server knows a permit only after the fill took the load's pass), and a permit's ask is made again after the fill. A permit given while a window is open resumes that window's load without polling. With a permit, the page's reading comes along (form.js: ready, whether
  the page forbids automated applications, how many fields Hunter filled were changed, how many held a value before the
  fill, the form's fields and what it shows) and `envio_auto.may_send` answers the first condition that fails with one line,
  shown in the panel: still in Preparando; over the apply threshold or with the reason recorded when you chose Postular; a
  known system with its unlock earned; the role's own page; the case as you saw it; no earlier attempt; the daily cap (3, at
  most 10); the page does not forbid automated applications; no AI-use question or consent (the saved truth certification aside, which the permit lists) **in the form on screen
  now**; form.js reads ready; you did not touch the page; nothing changed or preset on it; the attached file is the CV you saw.
- **Unlock per system.** 10 applications on that system and 20 overall that you sent yourself without correcting a field
  Hunter filled. The click is noted with or without a permit (`/llenar/ventana/medida`) and is kept on record as an uncertain send from that moment (a closed window frees nothing): nothing in this version credits it, so no page confirms it and it unlocks nothing yet. A page that looks like a thank-you, even a new page with no fill behind it, is shown in the window as «Resultado desconocido»; no permit is given for that vacancy again, and a permit stored before the click can still be taken back from the vacancy's permit screen; a correction or an unmeasured click ends or never starts the run; a Hunter send in between is ignored (it neither counts nor erases). Straight after the click the window shows «Resultado desconocido» and, with a permit stored, never invites another click. Hunter keeps no content for the person's own click: the registry holds the click, how many corrections it counted and that its result is unknown, never the answers or the CV. A probe in the real window with a local receiver (at the version that still kept a receipt) found that what the page-side observers (`submit`, `formdata`) identify does not settle what leaves: with a route that changed the request after Hunter's reading, Hunter had noted one name and CV while the receiver got another name and another CV of the same file name and size, so the window cannot certify the final answers or the attachment. The probe says nothing about other routes, and no route keeps content for a manual click. The CV's bytes are read only for the reading a live permit asks for, never at every fill. After «Sí, hoy» the vacancy keeps no link and no content of that click. A control whose type, question, name or option structure moved, an unproven file, or a measure that met an answer nobody here wrote is stored as unmeasured (never as corrections, never as a clean sample); a later click never changes the first click's record, which stays one uncertain send. The vacancy's screen shows no «Lo que el formulario tenía al preparar tu envío» for a manual click. What Hunter wrote down before its own press (`.envio.json`), or a copy restored in the role's folder, only blocks a second send and is never offered as content.
- **The click stays yours for now.** Only the form window can ever send, never the Chrome extension, which never presses Enviar; Mis datos says so too. Until the window can withdraw a permit up to the instant of the press (`envio_auto.WITHDRAWAL_PROVEN`, off), `/llenar/ventana/enviar` answers `retirada`, the permit is not spent and the panel says the click is yours. A send button with a name and value, or a hidden field named like an answer, leaves the click to you too: Hunter could not tell what the page would send.
- **The press.** The attempt and its receipt (`.envio.json`: the labels, values and file names of the form as it stood before the press, never
  a password; each file as its name, size and the SHA-256 of the bytes the window read from the field, and only the CV of the
  case may be the one file) are written first; if the receipt cannot be written nothing is pressed. The server returns
  `tooling/enviar_ventana.js`, the only script that clicks a final button, latched to once. Right before the click it asks
  `/llenar/ventana/clic` for the last word (removing the permit until then cancels the attempt; the form must still show the
  receipt's values; it also re-checks the system's unlock, an earlier send or receipt of the role, and the daily cap on the day
  of the click) and checks that you did not touch the page. Each answer Hunter wrote stays bound to the question it answered, its transmitted name, its option value and (for the CV) the very file it attached; a required answer that would not be sent, a renamed or disabled control, a menu option inside a disabled group, or a custom control that appears after the reading leaves the click to you (the press ends as «sin_clic», shown as cancelada). A load filled from an older case than the permit's is left to
  you. The outcome is cancelada when Hunter's own check proves nothing was pressed (the window then shows the stated reason), and desconocida after any press: a thank-you or a cleared field on the page that stayed, or a later load, is never tied to the click, so nothing reads confirmada or rechazada yet; an attempt is never retried. The
  window refuses a reload or Back that would send the POST again. If the window loses the reply to its final check or cannot tell whether the script ran, it shows an unknown result, not an invitation to send again.
- `tests/test_enviar_estatico.py` fails if any script that reaches a company's page, in any language, clicks anywhere else.
