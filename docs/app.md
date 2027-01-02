# La app local

Todo el ciclo diario en el navegador, sin terminal. Es una página servida por
`tooling/app.py` en **127.0.0.1** (solo tu Mac). Usa los mismos módulos que la
línea de comandos (`discover`, `linkedin_alerts`, `gmail_alerts`, `triage`,
`pipeline_db`), así que los puntajes son los mismos.

**Buscar ahora** registra los fallos por fuente y continúa con las demás hasta
calificar las vacantes. La página muestra una línea breve; la traza completa
(incluidas excepciones encadenadas, sin variables locales) queda en el archivo
privado `data/search-errors.log`, junto a `pipeline.sqlite` si `PIPELINE_DB`
apunta a otra ubicación. Tiene permisos `0600` y conserva los últimos 256 KiB;
una traza individual que exceda ese límite se recorta con una marca explícita.
El archivo está bajo los datos gitignorados y nunca se sirve al navegador.

The same file keeps every unexpected failure (`failures.record`). A screen that fails answers the "Algo falló" page with status 500 and the server keeps serving; a background job or a thread that dies leaves its traceback before the screen shows its sentence, and so does a model send that fails in Hunter's own code before an answer arrives (source `model call <via>`), whose screen goes on as after any failed send. A request entry names only the method and path, and a worker, thread or search entry names its fixed source; never the query, body, model prompt or a key. `app.log` (Ayuda > Ver el registro) gets one line per failure naming the source and this file; when Hunter is opened again it is trimmed in place to its last 256 KiB, never emptied.

## Pantallas

Navigation has three moments: **Oportunidades · Historial · Biblioteca**. On the desktop they sit in a sidebar,
each with a line icon, under Hunter's mark and **Mandar vacante** and above the Gmail state and **Ajustes**; the
moment you are in lists its views under it, with no counts beside the lanes. Above the Gmail state the sidebar
says when the last search ended («Última búsqueda: hoy, 06:31», the daily one included; see «After a search») or
«Buscando…» while one runs. On the phone the moments are at the
bottom with their icons over the labels, ＋ and ⚙︎ sit in the top bar beside the mark (or, on a page with a parent,
a back link such as «‹ Todas» or «‹ En curso» and the page title when it fits), and the moment's views are one
segmented control at the top of the screen, on one row that scrolls sideways with the current view brought into
sight (`app.VIEWS_SCRIPT`); a page with a parent hides that strip. ＋ opens a sheet with the Mandar
vacante form (without JavaScript it opens its screen). Every screen lives inside a moment (`ui_base.SECTION`): the
lanes Panorama, Por decidir, En curso and Después, Todas (Decidir, with by company, the map and Sin descripción) and Por enviar
in Oportunidades (views Panorama · Por decidir · En curso · Después · Todas), Historial and Tu semana in Historial (views
Historial · Tu semana, `ui_base.SUBVIEWS`), Mi banco, Documentos and Mis contactos in Biblioteca (Historias ·
Documentos · Contactos · Tu perfil público), and Mi perfil, Fuentes and Mis datos para postular in Ajustes. The old routes keep
answering: `/decidir` is Todas, `/decidir?vista=nuevas` redirects to Por decidir, and `/proceso`, `/en-curso` and
`/entrevistas` redirect to En curso. The look is warm paper and forest green, with a
warm-ink dark theme, on one scale of type, spacing and corners:
`docs/design-language.md`.

| Pantalla | Qué hace |
|---|---|
| **Oportunidades** | `/` (`inicio_ui.py`). The eyebrow with today's date, then (on every lane but Panorama) one sentence about this week, Monday to today (the applications you sent and the calls you had, counted by role and not counting what the app closed or returned on its own, `workflow.AUTOMATIC`: the same numbers Historial gives for «Esta semana», both from `workflow.news`), which links to Tu semana, and «Llegan a primera llamada: X de Y (Z %)» once something was sent; on a first start the sentence is Hunter's greeting and no number shows. Then at most one card above the lane: the first search while it runs and for 30 minutes after, «Empecemos» before a profile of your own, the sources the last search could not read, by name, with «Ver fuentes» (the app's own search or the daily one, see «After a search»), or «Buscar vacantes nuevas» when no search ran for days. On Panorama the eyebrow and title share a row with «Vista», and that card, Gmail's reconnect, the example-profile warning and the mail's questions fold into one line under them that names each one and opens with a tap (open while the funnel is empty), so the funnel starts on the first screen of a phone. Then the chosen lane (`?carril=`), by default Panorama (see «Panorama»; with «Al abrir Hunter» set to the deck, Por decidir when it holds roles, else En curso). On Panorama the week's sentence and rate close the page as a folded «Tu semana»; on the other lanes they lead it. While `survey.value_state` says the profile still needs its lists or the evaluation is off, one quiet offer row «Crea tu perfil de valor con IA» follows the lane; nothing else. No counters of pending items and no streaks (Vision: the home is not a to-do list). **Por decidir** is the deck (see «Por decidir como mazo») over every role that waits for a decision, the new ones first; its end links «Ver todas» and «Preparar varias en tanda» and says how many roles are in motion and when the next paused one comes back. **En curso** is Decidir's list beside one open case: groups named by the next step (`proceso_ui.groups`), in this order and only when they have rows: **Una oferta** (the Offer stage; its row says «Responde antes del <day>» only for the reply-by day the person confirmed), **Entrevistas**, **Un empujón** (sent applications past their deadline with no answer), **Por confirmar** (a CV to review or an application ready to confirm as sent), **Por preparar** as ONE row («N postulaciones esperan su CV y su nota · la más antigua desde <day>») whose case holds the one filled «Preparar en orden» (`/por-enviar`) and a fold «Ver las N», and **Esperando respuesta**, folded, its summary giving the count and the nearest deadline; each row its answer first and company · title below; a late row says so with the caution chip and its words («Plazo vencido hace N días»), never colour alone, and deadlines read relative to today with the date in a `title`. The case (`?carril=curso&k=`; without one the first row's, so it is never empty) opens with the stage chip and its dates, then what the role asks for (see «The card home») with the screen's one filled button, else the next step of `flow_html.next_step`; then the folds «Documentos» (the CV and note PDFs), «Por qué la elegiste» and «Otros pasos» (the next stage and Cerrar through `/etapa`), and «Abrir la vacante completa». The result of a press in the case shows inside the case. Interview transcripts waiting for their evaluation lead the lane as a folded notice; while roles are being prepared, «N postulaciones por preparar · Preparar en orden» follows it and opens Por enviar. **Después** lists the paused roles with their return day; the case offers «Decidir ahora» (`POST /decidir/ahora`, `workflow.resume_hold`: the pause ends with its history row and the role is dealt on its own in Por decidir, never archived) and «Abrir la vacante». On the phone En curso and Después are rows that open each role's page, only the first row's step filled. Closed roles live in Historial. |
| **Historial** | `/historial` (`historial_ui.py`): what happened. On top, «Esta semana», Monday to today: applications, calls, discards and roles left for later, the numbers of the home's sentence. By vacante (`vistas.historial_agrupar`, the default) with the filters Todo · Postulaciones · Descartes · Para después (`?filtro=`): one row per role with its dated path (Decidiste postular → Postulada → Primera llamada…) and where it stands now; the pager right under the role rows, then the discards of the last 30 days as one row per reason («Sueldo · 3», `app_decisions.reason`) with a link to each role, and the paused roles as one row with their return days. A role still being prepared never shows «Plazo vencido»; lateness is written as En curso writes it (`proceso_ui`, from `workflow.clock`). By week (the event book): a header per week («Esta semana», «Semana del 16 al 22 nov») and one line per event, newest first, the day in the margin and a link to its role (“1 dic · Te llamaron de Aurora Logística · Chief of Staff”, “24 nov · Descartaste 3 · sueldo, ubicación”). A switch in the head, **Por vacante · Por semana** (`?vista=`), shows the other view for that page; without it Ajustes' choice stands. Everything is read from `app_decisions`, `status_history` and `interview_debriefs`. Its second view, **Tu semana** (`/embudo`), is the Sunday letter below. |
| **Todas** | `/decidir`, three tabs: **Todas** (the default), **Mapa** and **Sin descripción** (see «Decidir por empresa y el mapa»); the deck is the home's Por decidir lane (see «Por decidir como mazo»). Todas goes from the highest score down, with no daily limit; the roles you sent yourself that do not pass wait in their own group at the end. In Todas each role is **one row**: its score, title, company, city, the reason it fits and the weakest point («Ojo»). The row opens **its case** (`?caso=`, which always opens Todas): on the desktop a pane beside the list, which shows the first row's case until you choose another; on the phone a sheet over the list (Esc or Cerrar go back). The case holds the score with its verdict and the ruler with your two thresholds, each criterion with its points out of its maximum, whether the score comes from rules or from a fit reading, who you know there, the three choices, and two folds: the posting, and «Referencias y seguimiento». Decisions are made in the case, never in a row, and choosing a row or setting a role aside keeps the list where it was. The case in Todas and the role page (Vacante) build their choices from the deck's gate and notice: a decision waits 8 seconds with «Deshacer» and the optional reason is asked after, and *Postular* prepares the role and offers «Abrir ahora» without leaving the page. *Postular* → `To Apply` and offers «Abrir ahora». Only **¿La enviaste? → Sí, hoy** makes it `Applied`. A **CONSIDER** verdict requires a confirmed referral and a one-line reason to apply (see the referral exception below); under a SKIP or CONSIDER verdict without that referral, the fold «Postular de todos modos» applies anyway with a one-line reason (see below). *En 7 días* → `Hold`: it comes back within the week; a second pause is archived when it ends. *Descartar* → `Skipped`, with an optional reason. |
| **Etapas y relojes** | Each role in motion has a stage clock (the day it started and the day it is due; a role still to decide has no deadline) and a next step, shown in En curso: «Continuar postulación» while you prepare it, «Preparar entrevista» before an interview and «¿Cómo te fue?» after it, «Dar seguimiento» once per stage, else «Ver siguiente paso». The referral ask stays as a quiet link; every other move of a stage (Postulada → Primera llamada → Técnica → Final → Oferta → Cerrada, each recording its date without changing the discovery date) is on the role's page. An authenticated page view updates the clocks under the app's lock: 10 business days for an application, 5 calendar days per interview round and offer, 2 to prepare. An interview booked in Preparar (`prep.agenda`) for the current round restarts the clock at its date: before it and for the 5 days after, the role is never stuck, and on the role's page the main button is «Preparar entrevista» before the hour and «¿Cómo te fue?» after («Pasé a…» and Cerrar wait in a menu). After 30 calendar days in the same stage (or since the booked interview), applications and interviews become `Ghosted`; offers and drafts are never closed on their own. It does not detect replies by mail. En curso lists what is alive by urgency (see **Oportunidades**); closed roles are in Historial, and transcripts waiting for their evaluation lead En curso as a folded notice. |
| **Decidir · Sin descripción** | Vacantes sin descripción (`/por-completar` redirige aquí). Una fila compacta por vacante (título, empresa, fuente y *Abrir ↗*, que la abre en **tu** navegador) con la instrucción una sola vez en la cabecera; la fila elegida (`?caso=`, por defecto la primera) abre su hoja de pegado: pegas la descripción, *Calificar* o *Descartar sin leer*, y la pantalla pasa a la siguiente fila. Caducan a los cinco días sin descripción al visitar la app. La app nunca abre LinkedIn por su cuenta. |
| **Vacante** | Opens with the same verdict header as the role's case in Decidir (`cards_html.verdict_html`): the score, its verdict, the ruler with your two thresholds, each criterion's points out of its maximum and any adjustment on top of them. Once Postular is chosen or the application is sent the page opens with the stage's action instead and everything else hangs from one panel with thin lines between its folds (`vacante_html`, sheet `vacante_css`): the first fold's summary reads «68 · Considerar · Por qué la elegiste · Ojo: geografía · por reglas» and, open, holds the verdict header, the fit reading under «Cómo salió el puntaje», «Leer con el modelo» and the table of «Reglas por palabras clave»; then Descripción del puesto, Referencias y seguimiento and Documentos e historial. On the Oferta stage the next step says «Responde antes del <fecha>, en N días» beside the filled «Abrir la oferta»; «Preparar entrevista con tus historias» appears only while an interview is ahead (`flow_html.interview_ahead`). Then the winning profile, the CV by profile and lane, and the log. The evaluation's criteria, each with its verified quote from the posting, and the keyword-rules score are shown apart (`docs/rubric.md`). *Postular* prepares a private folder with the variant and the note from a template. You download the files, complete the note and press *Abrir página oficial* to send it yourself. If the CV is missing, it says which one to add; preparing again keeps your edits. Details: `docs/cv-variants.md`. |
| **Mis datos** | Desde Ajustes → Mis datos: nombre, contacto, enlaces, autorización de trabajo y preaviso, las preguntas que el prellenado te dejó y tus respuestas guardadas, la caja *En tus CV* (cada marcador como `[phone]` de `data/cv` y si tiene dato; Hunter lo cambia por tu dato al imprimir el PDF y el Word, sin tocar tus archivos; con dato vacío quita el marcador y su separador; un marcador desconocido como `[N]` se queda y se avisa con archivo y línea; al guardar se reimprimen solo los PDF cuyo dato cambió) y el emparejamiento de la extensión de Chrome que llena formularios de Greenhouse, Lever y Ashby sin pulsar Enviar (`docs/prellenado.md`). Tras **Sí, hoy**, la vacante ofrece guardar como copia enviada el PDF que subió. |
| **Mandar vacante** | Pegado de enlace/texto, marcador del navegador y correos de ti para ti con asunto «Vacante». Siempre visibles aparte con su chip; respetan tu puntaje mínimo para postular. |
| **Documentos** | By role (only roles with a prepared application or sent PDFs; closed ones folded apart), variants and the master. One line per document with **Abrir PDF** first, then the editable; marks out-of-date PDFs with **Regenerar PDF**. Previews text and opens Finder. Keeps copies of sent PDFs without overwriting versions; compares the editable with its variant. Creates and edits the master CV (**Crea tu CV maestro**, **Editar tu CV maestro**). |
| **Mis contactos** | El mapa de referidos: una fila de unos 68 px por empresa con vacante abierta (empresa, su mejor rol con puntaje y «y N más», la persona sugerida, un chip de estado y la acción al final), en grupos «Pide una intro», «Esperando respuesta» (con «te lo recordamos el 29 nov»), «Referencia confirmada» y «Sin contactos» plegado; el filtro «Buscar empresa o persona» y, al abrir una fila, sus contactos (CSV más tu lista manual) y todos sus roles. El aviso de que la sugerencia sale del puesto de la persona y no confirma la vacante se dice una vez, en la cabecera. Las fechas se leen «24 nov». La memoria («ya le pediste hace N días», «te refirió antes») usa una huella irreversible del contacto; los nombres nunca se guardan. Sin metas ni contadores. Las cuentas viven en `tooling/referrals.py`. |
| **Mi embudo** | The Sunday letter («Carta del domingo»): rates by lane and week, with or without a referral confirmed by the day of applying, discard reasons, the one-line reasons for applications that needed a confirmed referral and for those made against the verdict, and one suggestion. A week stepper in the head («‹ 9–15 nov · 16–22 nov · ›», links to `?domingo=`, forward off on the latest Sunday) chooses an earlier Sunday. It opens on one figure («1 de 3 llegaron a primera llamada») with its basis and eight columns by week, then the letter as three short sentences without years, «Por tipo de puesto» as rows with a `.bar`, and the week table (stacked rows on the phone). The «Con referencia» column and comparison appear only once a referral was confirmed by the day of applying; until then one line says so. Every method note is folded in one «Cómo se cuenta». The funnel's current state sits below. The counts live in `tooling/funnel_metrics.py`. |
| **Lo que busco** | `/perfil` (`profile_ui.py`, `profile_summary_ui.py`): a readable card that leads the page, one row per thing in the person's words (Puestos, Lo que quieres hacer, Tus fortalezas, Lo que quieres evitar, Lo que quieres aprender, Dónde, Sueldo mínimo; a «*» item shows as a «principal» chip), each with its own small «Editar» form that posts to the routes the page always had (`/perfil`, `/perfil/encaje/listas`, `/perfil/ubicacion`) and carries the fields it does not show as hidden ones, so the profile file does not change. «＋ Agregar perfil» is a link at the end of the header. Keywords, the range, the words that rule a role out, the fine criteria and, last, the weights and the ideal share of new work are under Afinar la calificación. Saving keeps the previous copy. Under the card, **Crea tu perfil de valor con IA**: a box, with «Hablar con Hunter» as the one way in, that shows its state (rules only, Claude reading with your lists, or that no model reads the roles and why: the chosen provider's key a call found missing or unreadable, or the paused Claude plan; `second_reader.unavailable`, which never reads the Keychain). Three steps: 1 Conversación con Hunter (`/perfil/encuesta`), 2 Borrador (`/perfil/borrador`), 3 La IA lee tus vacantes (`/perfil/valor`, which says where the evaluation is turned on; the roles are read again on their own in the next search, within the daily cap). Lists and weights are always saved from Lo que busco, and when a profile was left without lists that an earlier copy had, «Restaurar mis listas» is offered. The lists are written in the card's own rows, and «Escribir las listas yo» stays in step 3. Paso 1 (full screen via `Handler.focus`, `memoria_ui.py`, titled «Paso 1 de 3 · Habla con Hunter»; without an activated model it runs on code alone): Hunter's lines are plain text on the page and the person's answers are right-hand bubbles (`.said`); the composer sits under the last line with «Saltar por ahora» as a quiet button in its row; on screens of 760 px or less the bar's centred title goes. Hunter asks eight topics one question at a time (do, avoid, strengths, learn plus how new, level and titles, minimum salary, modality and places, how to present yourself publicly). Each answer is written to the private `data/memoria/perfil.json` (`memoria.py`, 0600, atomic, `MEMORIA_PATH`; it travels in «Tus datos» with `data/`) before Hunter replies; the person's words become a note only on «Sí, anótalo» (exact words kept), «Corregir» asks again and «Saltar por ahora» leaves the topic pending until the next visit. Numbers come only from code: «45 mil al mes» is read as a yearly amount with its currency (MXN when unsaid), how new as 5 to 95 (the question offers «Casi todo conocido / Mitad y mitad / Mucho nuevo», which code maps to 20, 50 and 80 through `memoria.NEW_CHOICES`; «Otro número» takes any other); otherwise Hunter says the rule, keeps the text in the field and says nothing was lost. Hunter's own lines are never stored. The side panel «Lo que Hunter recuerda» shows N de 8 temas, each note as a list of lines; «Lo que Hunter sabe de ti» (`/perfil/memoria`, linked from Lo que busco) lists the notes by topic with their date, «Corregir» opens the text area in place and «Borrar» is a quiet link that asks in the same row (no script); it reads, corrects and erases each note, each unnoted message, or all of it together with `data/encuesta.json` and the public profile. The old `data/encuesta.json` is imported once and mentioned at the start. With «Que Hunter te conteste con IA» activated for the provider and model chosen for the `perfil` use, each free-text answer also gets Hunter's voice: a short reflection, at most one follow-up per topic and proposed notes, each with the person's own words, saved only on «Sí, anótalo»; every line has «Ver lo que recibió <empresa>» with the exact text sent; with no key, no price, a failure or 40 answers already today, Hunter continues with the fixed question and says why (`voz.py`, `voz_ui.py`, `docs/llm-safety.md`). «Pasar a mis perfiles» writes the notes as the survey answers (`memoria.answers`) and opens the Borrador. **Tu perfil público** (`/perfil/publico`, `perfil_publico.py` + `perfil_publico_ui.py`, linked from the conversation and from «Lo que Hunter sabe de ti»): Hunter drafts Titular, Acerca de, Qué busco, Fortalezas and Quiero aprender from the notes and the master CV, with name and city from Mis datos, either from the notes as written (no model) or with one reviewed call of use `perfil`; every sentence is traced (`claims.check` strict) and none may carry salary, email, phone or a person named after a cue word such as «jefa Marta». The screen shows the exact text with one checkbox per section; «Aprobar este texto» saves its time and hash in private `data/memoria/perfil_publico.json`, any change to the text, the notes or the CV voids it, and only an approved text can be copied, downloaded as `perfil-publico.html` or `perfil-publico.md` (`docs/llm-safety.md`). Paso 2: `data/encuesta.json` holds those answers and a draft built by local code (no model or network unless the person asks for «Armar mis listas con IA»): the four fit lists, the % new and proposed changes to place, minimum salary and level, each with its own box, unticked until the person ticks it, since a ticked change replaces that whole filter. Places and levels are proposed one item per line from the person's words (`memoria.answers` splits at commas and slashes, levels also at «o» and places also at «o»/«y», and drops the way of working: «Híbrido en CDMX o remoto desde México» proposes CDMX and México), because the rules look for each item inside a posting. A list the answers bring empty starts from the one the profiles already hold, marked «de tu perfil» (`survey.profile_lists`); a list two profiles hold differently starts empty and says each keeps its own. In step 2, «Armar mis listas con IA» (beside «Escribirlas yo») opens «Revisar antes de enviar» and, once confirmed, an `llm_jobs` job proposes the lists from answers 1 to 5 (`survey_ai.py`, use `perfil` in Claude y gastos; see `docs/llm-safety.md`); they fill the Borrador and nothing is saved until *Guardar en mis perfiles*. *Guardar en mis perfiles* writes only into the ticked profiles and keeps the previous copy in `.backups/`. An empty list never replaces a profile's filled one unless the person emptied a list that showed the profile's own (`survey.save`'s `cleared`). |
| **Claude y gastos** | Ajustes → Claude y gastos: la evaluación de vacantes (un solo interruptor), a table of consent with one row per use: the use, the company, a line that is always visible with what it reads, its cost and a chip «Encendido» or «Apagado» («Solo si lo pides» for a use that sends only at its own button). «Encender» is a link to the screen where that use is switched on, with its own confirmation (`consent_ui.py`); «Apagar» is one click. The daily cap is set once, here, in dollars (US$0.50, 1, 2, 5 or «Otro»); every other screen shows it read-only as «Tope diario: US$1.00 · Cambiar en Claude y gastos». Also the estimated spend, options per use and keys in the Keychain. |
| **Laboratorio** | Oculto por defecto; Opciones de prueba en Ajustes permite mostrarlo sin cambiar el interruptor de la evaluación. Su antigua página de un cuadro ahora vive dentro de Comparar (`/ajustes/laboratorio` redirige a `/comparar`), que enlaza a «Lo que busco › Encaje por rol» (`/perfil#encaje`) y a Claude y gastos y mide la evaluación de Claude contra tus decisiones de Decidir. Comparar muestra 12 vacantes por página, con filas legibles en el teléfono, los diagnósticos de los filtros dichos en palabras («CDMX no está entre los lugares de este perfil») y las celdas de decisión sin partir palabras; solo su botón de lectura consulta vacantes ya decididas. |
| **Fuentes** | The header carries the last search and *Buscar ahora*; then *Tus empresas*, then *Más fuentes* as rows (name, a line, a «Conectado» or «Sin conectar» chip, ›) that each open their own page at `/fuentes?fuente=<id>` with «‹ Fuentes» above (Gmail, Get on Board, LinkedIn connections, a pasted alert; `sources_rows_ui.py`, one filled button per page); a source's actions come back to its own page. Gmail's credential is picked with «Elegir el archivo de Google…» (`/gmail/cliente/subir`, stored in the Keychain; pasting is folded in «¿No puedes elegir el archivo?»), and once saved it can be changed from every Gmail state («Cambiar la credencial»; a different one forgets the old token, `docs/gmail.md`). **Teléfono** has an in-app guide of three steps (`/telefono/guia`, `phone_guide_ui.py`, modelled on Gmail's). Target companies, the Gmail connection, connections and pasted alerts. *Agregar una empresa* takes the link of its careers page, recognizes the system and previews the matches before saving. An unfinished count still lets you add the company without a total; an unreadable page offers *Mandar vacante*. Each company shows its last read, how many roles it brought or its failure in plain words, and opens its filters (cities, titles to keep and to skip, other names) and *Quitar* (`docs/discovery.md`, «Adding a source by link»). *Agregar Get on Board* (one button, needs your country from Lo que busco) adds its public API as a source: it asks only for category and country, and each role says it comes from Get on Board and links to its posting (`docs/discovery.md`). *Buscar ahora* runs the whole cycle. With Gmail connected, the switch **Leer correos de empresas** (`/gmail/empresas`, kept in the Gmail state) turns off the reading of company and ATS mail; alerts and «Vacante» mail are still read, and turning it back on reads what arrives from then on (`docs/gmail.md`). The switch **Leer mensajes de reclutadores** (`/gmail/reclutadores`) turns off the reading of LinkedIn recruiter messages copied to Gmail; turning it back on reads recent mail once (`docs/gmail.md`). The switch **Leer con un modelo** (`/gmail/modelo`, the «correo» use, off until pressed) names the company, the model, what it reads and its cost; the model is chosen in Claude y gastos (`docs/llm-safety.md`). The switch **Buscar cada mañana a las 6:30** installs and starts a launchd schedule only when you press it; turning it off unloads the schedule and removes its plist. If launchd fails, the app shows the error and keeps a recoverable state. |
| **Ajustes** | Lo que busco · Claude y gastos · **El caso, listo** (`/ajustes/caso-listo`: la activación de una vez, el momento y el tope diario; `docs/drafting.md`, «Preparing a case on its own») · Mis datos · Fuentes y conexiones · Teléfono · Laboratorio (solo cuando se muestra). **Apagar Hunter** aparece solo en la Mac, pide confirmación y recibe 403 desde el teléfono. |

In the code: the lanes are `ui_base.LANES` (`?carril=decidir|curso|despues`), and the phone's En curso and Después rows
are `proceso_ui.row_html`. ＋ opens a `<dialog>` sheet. A screen that already holds a number for its sidebar sets
`h.counts`. `vistas.historial_agrupar` lives in the file of `grouping.STATE_PATH`, which `grouping.write_state` merges,
never overwrites. Laboratory visibility (`second_reader.laboratory`, off by default) gates `/comparar` and
`/ajustes/laboratorio` independently of the evaluation's switch.

La vacante en preparación abre con **Postular en 3 pasos**: Revisa tu CV → Abre y llena → Confírmala (tab and heading share the name; a done step carries ✓; each link lands on `#postular`; «Preparar carpeta y CV» is the filled button until the packet exists; Revisa tu CV is done only once the packet has a CV, and then «Listo, abrir la vacante» is the filled button; until then its warning names the missing variant and links to Documentos → Variantes, and «Volver a preparar» stays filled). Once Postular is chosen the verdict shrinks to the first fold's summary line of the page's panel; the verdict header still opens an undecided role's page and the case in Decidir. Solo Sí, hoy registra el envío. La extensión forma parte del segundo paso; la persona revisa y envía. Las reglas por palabras clave, la descripción, los documentos y el historial se despliegan sin competir con la acción de la etapa. Medición antes/después y procedimiento: [UX review 2](ux-review-2.md).

## The card home

Every decision Hunter asks for about a role in motion is drawn in that role's case in En curso, and an ask can do
nothing its own screen refuses: `decision_cards.build` decides which asks exist (rules only, no model) and
`decision_cards_html` draws each one with buttons that are forms or links to the route that screen already uses.
Nothing is sent for you: Hunter copies, opens or records, and you send. A role that waits for a decision is not asked
here: it is a card of the Por decidir deck. Todas and each role's screen keep working as before.

A request box sits under the asks of each case in En curso, Después and Todas (not the Por decidir deck or the phone's rows): the agent of `docs/copiloto.md` answers a typed request about that role and proposes steps as buttons to the screens above, saving nothing itself. It stays off until activated once per provider and model (`/agente/activar`).

| Ask | When it appears, and where | Buttons and the gate each one goes through |
|---|---|---|
| **¿Enviaste tu postulación a …?** | In the case of a role you chose to apply to and have not marked as sent. | **Sí, la envié** → `POST /etapa` to `Applied`; **Continuar postulación** opens the role; **Ya no voy a postular** → `POST /etapa` to `Withdrawn`. |
| **Ya no está publicada: …** | In the case of a role you chose to apply to, not marked as sent, whose own site no longer publishes it (`tooling/expiry.py`, `docs/discovery.md` «When a posting expires»); it takes the place of «¿Enviaste tu postulación…?». | **Cerrar** → `POST /etapa` to `Withdrawn`; **Sí, la envié** → `POST /etapa` to `Applied`; **Abrir la vacante** opens the role. |
| **\<empresa\> respondió \<día\>** | In the case of a role with a mail `mail_replies` classified (reply, invitation or rejection) in the last 14 days that you have not dealt with; its newest mail. Only the company, the kind and the day: Hunter never stores the mail's text. | **Escribir respuesta** → `/mensaje?tipo=reply`: the review screen of every message, with a template or a draft that passed the claims gate, to copy and paste in Gmail; «Sí, lo envié» marks the mail as answered. **Abrir Gmail** opens that mail in your own Gmail (the inbox when its id is not a Gmail one); Hunter never requests it. **Ya respondí** → `POST /conversacion/correo`. An invitation adds **Preparar entrevista** (`/preparar`). A rejection offers **Cerrar** (the same route) and Abrir Gmail. |
| **¿Es tu proceso? \<empresa\> te escribió sobre \<puesto\>** | Above the lane (not in a case): a role that is undecided, To Apply, on hold or expired and whose company wrote a reply or an invitation in the last 60 days (unless the newest mail is a rejection). The company, the role, what the mail says, its day and the interview's day when it named one. | **Sí, es mi proceso** → `POST /correo/proceso`: the apply gate (below the threshold the apply-anyway path, reason «Postulé fuera de Hunter el …»), then Applied or Phone Screen with the mail's days and the interview in the agenda; **No es mío** is remembered on those mails. See `docs/discovery.md` «What Hunter asks when mail shows a process it does not have in motion». |
| **¿De qué vacante es? \<empresa\> te escribió** | Above the lane: mail of a company that names none of its roles, once per company. | One button per role of that company (in motion first, then the best scored) → `POST /correo/asignar`; **No es mío**; with no role, **Añadir la vacante desde ＋**. |
| **¿Es una oportunidad?** | Above the lane: a LinkedIn recruiter message copied to Gmail, with its subject line and the company prefilled from the subject (editable). Only the id, date, state, subject and hints are kept while it waits; no body or link is stored or fetched, and linkedin.com is never requested. | **Seguir** → `POST /correo/oportunidad`: `app_core.capture_one` creates a captured opportunity with the corrected company (no description yet, so it is scored when its description is pasted) and follows the company's domain mail; the subject and hints are dropped. **No me interesa** remembers the answer and drops the subject. **Abrir Gmail** opens the message in the person's own Gmail. The company's following person mail and calendar invitation are read as process mail; the invitation carries its calendar date. See `docs/gmail.md`. |
| **Siguiente paso: entrevista con …** | In the case of a role with an interview booked in the next seven days. | **Preparar entrevista** → `/preparar`; **Practicar** → `/preparar?vista=practicar`. |
| **Siguiente paso: \<empresa\> lleva N días en \<etapa\>** | In the case of a role past its stage's deadline (`workflow.clock`), unless a mail of that role waits or a follow-up was sent less than five days ago. | **Dar seguimiento** → `/mensaje?tipo=followup` (once per stage; after it, «Abrir la vacante»); **Cerrar** → `POST /etapa` to `Withdrawn`. |
| **Empecemos** | Above the lane on a first start on a Mac: no profile of your own yet. | **Crear mi perfil** (the screen's filled button) → `/bienvenida`; the fold «¿Ya usabas Hunter? Trae tus datos» holds the import's two pickers («Elegir un .zip…», «Elegir una carpeta…»). |
| **Lo que falta** | In Ajustes on the Mac, after an import, until you say it is in place. | Links to each thing a Mac sets up for itself (AI key, Gmail, extension, daily search, phone) and **Ya quedó** → `POST /conversacion/pendientes`. |
| **Buscar vacantes nuevas** | Above the lane once you have a profile, when the last finished search is more than two days old or the daily search is off. | **Ir a Fuentes y conexiones**. |

**Order.** A role in progress has one ask at a time, the first in the case holds the screen's one filled button, and
without an ask the case offers the role's next step. No number of pending items is shown.

**What a button does that its screen did not do before.**

- *Deciding a paused role now.* `POST /decidir/ahora` (`k`) ends the pause through `workflow.resume_hold`, which
  writes its history row and never archives the role (a second pause that runs out still does, in
  `workflow.return_holds`), and deals the role on its own in Por decidir (`/?carril=decidir&k=`). A role no longer
  paused is refused.
- *Answering a mail.* `reply` is one more message kind of `/mensaje`, allowed only while a reply or an invitation of
  that role waits (`mail_replies.waiting`). It leaves no row in `outreach`: its receipt is the mail's handled mark.
- *Dates from mail.* Mail that is about an application (`mail_replies.about_an_application`; a receipt, a newsletter
  or a colleague's note from the company's domain records nothing) may name an interview or a deadline.
  `mail_replies.read_date` reads an interview day only from the mail's calendar part (`DTSTART`) or from a sentence
  about the interview itself, never from a day that merely stands in the text and never from one that offers or
  thanks for availability; a deadline is a day with a deadline word before it. Both count from the mail's own day on,
  with the hour and zone as written, and are kept in the mail's event. The case's head and the role's page say
  «del correo: entrevista el jue 3 dic, 10:00 CST»
  while the day is ahead and the role is still open (`mail_replies.dates_for`; a rejected, withdrawn or closed role
  announces nothing), and the daily notice names the ones in the coming week.
- *The handled mark.* `mail_replies.settle` adds `handled` (the day) and `how` (`answered` or `closed`) to the mail's
  event in the private events file; the text of the mail is never read or stored. `POST /conversacion/correo`
  (`id`, `que=respondido|cerrar`, `actual`) refuses a mail it does not know and «cerrar» on anything but a
  rejection; closing a rejection whose role is still open withdraws it through the role screen's own stage change,
  so a stale ask is refused like a stale form there.
- *The first start.* The entry link always lands on Oportunidades. Without a profile the Mac shows Hunter's greeting
  as the sentence and «Empecemos» above the lane; the phone never shows it (the import is Mac only). An import you
  cancel from that card comes back to Oportunidades.
- *The first search.* «Crear perfil y buscar» starts the search with `Search.start(first=True)`; while it runs, and for
  30 minutes after, the home shows the card «Tu primera búsqueda» above the lane: one line per finished source from
  `Search.status["lines"]`, then «Encontré N vacantes; M pasan tu filtro» with «Ver las que pasan» (tinted when the
  deck below holds the filled button). Sources that did not answer are named in the open under it («Esta búsqueda no
  pudo leer …», with «Ver fuentes»), by the same rule as the notice above the lane after any other search
  (`inicio_ui.failed_clause`; a search that stopped on its own error says «se detuvo por un error»). When no source
  answered (`Search.status` counts `read` and `unread` sources) the card says «Ninguna de tus fuentes respondió» and
  leads to Fuentes, never to «Lo que busco». A page that did not answer reads in `sources.plain_failure` words,
  without its address, on this card and in Decidir's search box; the raw reason stays in the private search log. The
  page's script asks `GET /busqueda/estado` ({running, html}) every two seconds and swaps the card in place; the
  page's `<meta http-equiv=refresh>` stays inside `<noscript>` as the fallback.
- *After a search.* The sidebar's «Última búsqueda: hoy, 06:31», Decidir's search box and the home all speak of the
  newest search that is over (`Search.last`, `sources.last_search`). The app's own search keeps a line per source in
  `Search.status`. The 06:30 search runs in its own process and leaves only the boards' report
  `data/reports/<day>-discovery.json` (its `time` is when the boards were read), which is also all that stays of the
  app's own search after a restart; from it come a line per failed board and the boards' count, led by Gmail's while
  Gmail's state says it needs reconnecting. The app's own search drops its Gmail line asking to reconnect once that
  state no longer asks for it. The report speaks when it was written after the app's search ended
  (`finished_at`; that search's own report is written before its end). Decidir's box lists every line under «Búsqueda
  de las 06:31»; the home names only the sources the search could not read: «La búsqueda de las 06:31 no pudo leer
  Gmail, Bolsa · …» with «Ver fuentes» (worded by `inicio_ui.failed_clause`). A search of an earlier day names it
  («de ayer a las 06:31», «del lunes a las 06:31»: `decision_cards_html.search_when`; the sidebar says «ayer, 06:31»);
  on the home a report older than `decision_cards.STALE_DAYS` names nothing, and «Buscar vacantes nuevas» takes its
  place.
- *After an import.* The importer writes `data/import_record.json` (`datos_zip.record_import`: the day it happened),
  which belongs to this Mac: it is left out of an export and kept in place by an import. «Ya quedó» writes its
  `done_on` (`datos_zip.finish_setup`) and the card leaves; a phone session gets 403.

**What stays of a choice.** An ask leaves the case because the record it was drawn from changed, and the choice reads
as a line of Historial, derived from records that already exist (`app_decisions`, `status_history`, the mail marks,
follow-up receipts, the import record): no chat log is kept.

Tests: `tests/test_decision_cards.py` presses every button through the running app and checks the same refusals
its screen gives (a forged reply confirmation, a stale stage); `tests/test_inicio.py` covers the lanes' own routes and
lines; `tests/test_datos_http.py` covers the two set-up cards.

## Revisión de cada vacante

`tooling/revision.py` reads the records Hunter already keeps for the role whose case is open and returns notices, each with its stage (Evaluación, Paquete, Portal, Correo), a sentence and a button to the screen that owns the step; `decision_cards.build` draws them as one card, «Revisión de …», after the role's own asks, with no counter and no block. It calls no model and reads no key. Evaluación: a posting with no verified reading, or a doubtful one (low confidence, a criterion lost for a quote that is not in the posting, or a score under 5 points below the cutoffs of the profile that won the role); it is drawn in the case and, for every role with a posting, on its Vacante screen, undecided ones included. Paquete (only while the role is in Preparando): the approved CV or note was written by a model other than today's choice (`modelo_borrador.check`, read as built, never a second rule; the button goes to Preparando's redo) or against another master CV or posting (each new draft keeps a digest of both as `sources`, so only the master and the posting are compared, never the style instructions or Hunter's own task text; drafts saved before have none and get no such notice; the button opens the draft to write it again). Portal: the PDF `prefill.choose_pdf` would upload (in Preparando), or the last filled form's, is not the approved CV's, and a press of Enviar nobody answered. Correo: a receipt that moved the stage, one no click could be tied to, none two days after a press (only in Preparando or Postulada while Gmail is connected, current and reading company mail), and, with Gmail to reconnect, since when nothing follows the role.

A receipt (`mail_replies._CONFIRMATION`) tied to a role of the company in Preparando whose send is unconfirmed (`envio_auto`), when it is the company's only such role and the receipt arrived on or after the day of the click, moves the role to Postulada with its line in the history (`workflow.apply_ack`, `acuse.settle`). It never marks the send confirmed and never counts toward `envio_auto.unlock_progress`. A receipt with no role, or with no pending send, gets no mark; one it cannot tie (an earlier click, or another role of the company also waiting) is stored as `acuse: dudoso` and the case asks. When a role becomes Postulada, `envio_modelo` keeps the model and effort of the approved CV and note (`workflow.SENT_HOOKS`).

## Decidir por empresa y el mapa

`tooling/grouping.py` y `tooling/quadrant.py` (2026-12-02). Solo cambian cómo se
presenta la lista; ningún puntaje ni umbral cambia.

- **Por decidir** (the deck) never deals two roles of the same company in a row: it goes from the
  highest score down, taking each time the best role of another company; when only one
  company is left its remaining roles follow as ordinary cards, and the roles of a company
  already applied to come after the rest. Its fold lives only in Todas.
- **Todas** has one control, «Agrupar por»: **Empresa** (the default; a heading
  «<empresa> · N vacantes» over the best role's row, and «Ver N otras» for the
  rest), Tipo de puesto (the winning profile), Remoto o ciudad,
  Nivel (by words of the title) and Fuente; on the phone it folds into one
  «Agrupar: Empresa ▾» control. A folded group opens on its own when it holds the
  role whose case is shown.
- **Same company.** A company counts as «ya postulaste» if you have a role there being
  prepared or in progress, or one sent within the window set in Ajustes (90 days by default;
  0 = only those still in progress; stored in `data/misma_empresa.json`,
  `SAME_COMPANY_STATE`). Its other roles wait folded in «Misma empresa donde ya postulaste»
  in Todas, and come after the rest as ordinary cards in the deck, labelled «Ya postulaste
  aquí: <role>, <date>» («Ya elegiste postular aquí» while it is being prepared). Before
  *Postular* to one of them, the case or card names the other role and asks to tick «Sí,
  postular también a esta»; the server checks it again (`misma_empresa=1`, re-checked in `disposicion`). It is a
  notice, never a block.
  Companies are compared by normalized name (case, accents, punctuation and legal suffixes
  such as Inc. or S.A. de C.V.), never by resemblance: «Amazon Web Services» and «Amazon»
  are two companies.
- **Mapa.** Only the best of «Ve por ella» (the farthest into that corner) carry a name. A quadrant is a link (`?cuadrante=tr|br|tl|bl`, «Ve por ella» by default) that chooses it and shows only its list beside the plot (ten rows, the rest in «Ver N más»); with the page script (`quadrant.SCRIPT`) a click chooses it in place and the quadrants become buttons. A click or tap on a dot marks it, chooses its quadrant, highlights its row and opens a small card (name, role, role fit, learning, «Abrir el caso»; a decided square says «Abrir la vacante») instead of leaving; Esc or «Cerrar» closes it. Pointing at or focusing a dot shows its name, and every dot has 44 px to touch. Without script the dots are links to the case. Decided squares are dimmed and «Mostrar decididas» hides them (CSS only). The legend sits beside the plot. The roles of Todas still to decide and the ones you already decided, in four quadrants, so the
  map stays once nothing is left to decide. X = role fit: the evaluation's role and strengths points
  over their maxima (which carry the profile's weights). Y = the learning points over their maximum. Both from 0 to 100, and **only** from a
  verified evaluation (`fit.status == "ok"`), never from rules scores: the rest stay off and the page says how many are missing (with the evaluation off,
  the map says so and points to the list). The lines sit at **50**, the middle of each scale, not at the
  medians, so a role does not change quadrant when others arrive or leave. Quadrants: «Ve por ella» (top
  right), «Buena, sin crecer», «Apuesta de aprendizaje», «Déjala pasar». A role still to decide is a
  **circle** coloured by its recommendation (grey if you already applied at that company) and opens its
  case. A decided one is a **square** coloured by your decision («Decidiste postular» for every stage from
  Postular on, closed ones included; «En pausa»; «Descartada») and opens the role's own page; a role the app
  closed before you decided (Caducada) is not on the map (`quadrant.decision`). Size = published salary
  (midpoint) over the winning profile's minimum, as the salary filter compares it; a small dot without
  one. Ring = you know someone there or asked for a referral. Each point is a 44 px link; below, the same
  roles by quadrant, each decided one with its decision, are the text alternative. Only the three best
  still to decide carry a name, or the three best decided once none is left.

## Mandar una vacante que encontraste tú

En **Mandar vacante** (la página y la hoja de ＋) hay un solo campo: pega el enlace o el texto de la vacante y
pulsa **Mandar a Hunter**. Puesto, Empresa, Ubicación y Descripción aparecen, dentro de la misma hoja y bajo
«Completa lo que falta», solo cuando Hunter no pudo leer lo suficiente: vienen con lo leído y cada razón va bajo su
campo. La frase de LinkedIn se ve solo si se pegó un enlace de LinkedIn. Con JavaScript la hoja espera dentro de sí
(el botón dice «Leyendo el enlace…») y muestra el resultado: puntaje, puesto · empresa, veredicto y **Abrir la
vacante** (`intake_assets.SCRIPT` envía el mismo formulario a `POST /capturar` con `hoja=1`, que contesta JSON, y
consulta `GET /capturar?estado=1`); sin JavaScript la redirección es la de siempre. In Hunter's Mac window only (`data-solo-ventana`), a role whose verdict is Postular and that has a description also gets «Postular y llenar en Hunter»: the script decides it through `POST /disposicion` (`decision.decide`, same-company confirmation included) and then asks `/formulario/visita` and opens the form like «Llenar en Hunter»; below the score the sheet keeps «Abrir la vacante». En el teléfono la página dice
«Desde tu Mac: arrastra ★ Mandar a Hunter a tus marcadores»; con Gmail sin conectar, «Por correo» lleva a
Fuentes y conexiones. El marcador **★ Mandar a Hunter** se
arrastra desde esa pantalla a la barra de marcadores: abre la app con enlace y
título precargados. Requiere que tu navegador tenga su propia sesión: con la ventana de Hunter, pulsa
**Abrir Hunter en mi navegador** en esa misma pantalla (solo en la Mac; es un enlace
de un solo uso, aparte del del icono, y el teléfono emparejado no lo ve). El marcador no
guarda ni califica nada hasta pulsar el botón de la app.

A link that is not LinkedIn is read in full: it follows up to 3 public redirects, uses the Greenhouse,
Lever, Ashby, Amazon, Google, Microsoft, Workday, Teamtailor, BambooHR or Eightfold reader when the
link is one of theirs, or else the page's structured data. Without them, the scoring model points at
the title, company, place and the start and end of the description (`page_extract.py`), and Hunter
keeps only what is on the page as written. If something is missing, the form reopens with what was
found; a page that exists only with JavaScript asks for the description to be pasted. When the model
gave no answer, the form says why (`second_reader.Caller.unanswered`): the provider's key is missing
or unreadable, the day's budget or the plan's daily readings are used up, the Claude plan is paused,
the model has no known price, or the call failed and how. When no reading gives the title or the
company (the model gave no answer or is off), the page's own `<title>` fills them when it holds exactly
two parts, such as «Analista de Operaciones - Empresa Inventada» (`capture.title_fields`; the part that
names the site is the company, otherwise the first part is the title). They only fill the form, which
says so, and nothing is saved until the person presses **Calificar** again. Reading the link, the
extraction and the model's reading run in the background: the form answers at once. The extraction
sends the visible text of that public page to the model and spends from the daily budget.

**Bienvenida in three steps.** 1) «Tu CV o un ejemplo»: «Elegir mi CV…» opens the Mac's file picker (a drop works too); the file (PDF, DOCX, Markdown or TXT, up to 8 MB) travels only to Hunter on `127.0.0.1`, is read and is deleted. 2) «Dónde buscas». 3) «Revisa la propuesta» and «Crear perfil y buscar», which runs the first search and leads to Oportunidades. Step 3 asks in everyday words (`profile_ui._step3_fields`): one row per title with «Lo que más busco» / «También me sirve» / «Solo si encaja muy bien» (stored as 25, 18 and 10, `profile_edit.WEIGHTS`), skills as pills, one «Sueldo mínimo al año» with its currency (`geography.CURRENCY`) and the profile as text under «Afinar». If the person edits that text it wins over the rows (`profile_edit.from_plain`). The profile file keeps its format apart from `label`, the words typed as its name (`name` stays the file's slug). Hunter proposes titles, skills and country/city with fixed rules and no AI (`cv_profile.draft`; the place comes from the CV's first lines, a long contact line read piece by piece between `|`, `·` and `•`); nothing is saved until «Crear perfil». A CV's profile starts from the shipped example whose titles, lane keywords, skills and sectors its text shares most (`profile_edit.example_words`, plus the Spanish words of `profile_edit.EXAMPLE_WORDS_ES`), or from the blank template when none or a tie wins, so no sample levels or sectors of an unrelated field are scored. Step 3 says which one it started from and links to the others, keeping the CV's titles, skills and place. While there is no master CV, step 3 also offers «Guardar el texto de mi CV como mi CV maestro», ticked, with the text under «Ver el texto»; left ticked, «Crear perfil» writes it as `data/cv/maestro.md` (`cv_master.markdown`). An existing master is never touched. A PDF is read with `pdftotext` if present, else with the Mac's own reader. The four navigation sections are hidden during Bienvenida. Lo que busco uses the same words (titles with their weight, range and minimum salary, words that rule a role out) and keeps the fine weights under «Afinar la calificación».
In the code, Bienvenida is full screen through `Handler.focus`, and the draft lives in the session until «Crear perfil», which starts the first search (`Search.start(first=True)`) that the home shows as a card fed by `/busqueda/estado`. `bank.extract` reads a PDF with `pdftotext` if present, else with the window program's windowless `--texto` mode (`documents._ventana`). The typed profile name shows through `profile_edit.profile_label` and `ui_text.profile`. Lo que busco hides the fit lists while `role_fit` is off.

Greenhouse, Lever y Ashby se leen desde su API pública y se selecciona el id
exacto de la URL; Amazon, Google y Microsoft pasan por los lectores existentes
(buscan en tu país, el que elegiste en la Bienvenida). Otra página recibe una sola lectura,
con hasta 3 redirecciones públicas solo para la página que mandas (las consultas a bolsas y ATS no
siguen ninguna), con límite de tamaño, y se extrae su `JobPosting`; sin él, el modelo señala los datos
como se explica arriba. La conexión usa la misma dirección pública que se comprobó, sin proxy.
Si no publica esos datos o el lector no encuentra el id, completa los campos y
pega la descripción. Un enlace de LinkedIn nunca se lee: se eliminan los tokens
de la URL y `resolve_pending` busca coincidencia única de título/ubicación en
la bolsa oficial. Una coincidencia ambigua permanece en **Decidir · Sin descripción**.

Las que mandas tú aparecen en **Decidir**, aunque no pasen tu puntaje mínimo.
El chip dice **la mandaste tú**. Si no pasan, ves puntaje, motivos y **Descartar / Ajustar mi
perfil**, sin opción de postular. Una empresa desconocida ofrece **¿Seguirla?**
para completar su bolsa en Fuentes. Se conservan la deduplicación y las etapas.

Con Gmail conectado también puedes mandarte enlaces a ti mismo con asunto
**Vacante Puesto at Empresa**. **Buscar ahora** y la búsqueda diaria leen solo
mensajes cuya dirección From y destinatario To son los de la cuenta conectada,
y cuyo asunto comienza con `Vacante` (sin distinguir mayúsculas). Se verifican
las cabeceras antes de leer el cuerpo. Cada enlace pasa por el mismo resolver y
todos los perfiles; una descripción sin enlace también puede entrar usando el
puesto y empresa del asunto. HTML y texto se admiten. Se revisan hasta 200
mensajes de los últimos 30 días por ciclo; los ids procesados quedan en la base
privada, sin guardar cuerpos. Los mensajes que fallen se reintentan; si faltan
puesto/empresa, usa el pegado de escritorio. No se etiqueta, marca, mueve ni
borra correo, y no se amplía el permiso de solo lectura.

`capture.resolve` y `app_core.capture_one` son la entrada para futuros adaptadores.
Compartir desde el teléfono depende del acceso del punto 12. The mail CLI step
is part of `daily.sh`; like every step there, it takes the app's lock only around
its own database and state reads and writes, so it runs beside the app.

## Documentos por postulación

Cada **Postular / Volver a preparar** completa la estructura de
`docs/opportunity-folder.md`: editable en `CV/`, `CoverLetter_<Empresa>.md`,
`CV/cambios.md`, `Prep/` y `Entrevistas/`. Conserva los paquetes previos y las
ediciones humanas. Con solo PDF, la app te dice que falta el editable;
puedes seguir usando el PDF sin inventar contenido ni convertirlo a ciegas.

**Cada documento que Hunter genera sale también en PDF, listo para enviar** (tú
lo envías; Hunter nunca): el CV de la vacante al preparar, el CV ajustado y la
nota que apruebas con Claude, y cada hoja de **Guardar preparación**. El PDF se
imprime junto a su editable (`.md`, y su `.docx` cuando existe) con
`documents.render_pdf`: Chrome headless si está instalado y, si no, el WebKit
de la Mac a través de la ventana de Hunter (`busqueda --pdf`; el empaquetado
exporta `BUSQUEDA_VENTANA`), con una sola hoja de estilo de impresión,
página carta con márgenes que también caben en A4, sin encabezado ni pie del
navegador y con texto seleccionable. La nota de plantilla («Nota por
completar») no se imprime hasta que la terminas. Donde aparece un documento
(paso 1 de Postular, Documentos, el borrador con Claude) la acción principal es
**Abrir PDF** / **Descargar PDF**; el editable queda como opción secundaria. Si
editas el `.md` o el `.docx` después, la app marca el PDF como desactualizado y
ofrece **Regenerar PDF** en un toque; si el motor falla o falta, se conserva el
PDF anterior y la app dice por qué (motivo en el privado `.pdfs.json`). Un PDF
guardado como enviado nunca se vuelve a imprimir. El prellenado no sube un PDF
más viejo que su editable.

Opening or downloading a document (`/documentos/archivo`), a prepared application's
file (`/postulacion/archivo`) or a recording's audio (`/grabaciones/audio`, byte
ranges included) takes the app lock only to find the role and read the file: a PDF,
Word file, note or audio is copied into a nameless private scratch file
(`uploads.snapshot`), a text shown on screen is read whole. The answer goes out with
the lock released, so a save panel left open or an audio element that stops reading
keeps no other screen waiting, and a change to the file meanwhile never reaches it.

En **Documentos → vacante**, **Guardar el PDF que enviaste** acepta CV o carta
(hasta 650 KB, requiere JavaScript). El archivo se guarda como copia enviada
(`…_enviado.pdf`, para no chocar con el PDF generado); otra versión recibe
`_v2` y las anteriores quedan intactas. Una repetición
idéntica reutiliza su recibo. Guardar una copia no confirma una postulación ni
envía nada. **Comparar con la variante** muestra diferencias de texto, y tú
registras evidencia y verificación en `CV/cambios.md`. No declara verificadas
afirmaciones del CV.

**Maestro** and **Variantes** read `data/cv/maestro.md` and `data/cv/variantes/`,
accuracy notes included. `data/cv-variants/` still works as an older source.
Maestro also lists `maestro.pdf` with an in-browser view and download, and warns
when a `.md` is newer than its `.pdf`. With no master it shows **Crea tu CV
maestro**: «Elegir mi CV…» (PDF, DOCX, Markdown or TXT, read on the Mac with no
AI, as in Bienvenida) or «Escribirlo aquí» open the editor at
`/documentos/maestro`, which **Editar tu CV maestro** also opens. Nothing is
written until **Guardar CV maestro** (`cv_master.py`). A CV that is read gets
structure only: its first line becomes the `# ` title, known section names `## `
and bullet lines `- `; a text that already has a `#` heading stays as written.
Saving keeps the master it replaces as `data/cv/anteriores/maestro_<date>.md`.
**Regenerar PDF** rebuilds `maestro.pdf` and the PDF of each variant with a
sibling `.md` with headless Chrome, or with the WebKit of Hunter's window when
Chrome is absent (`busqueda --pdf`; minimal Markdown: headings, bullets, bold and
italics; no new dependencies); it never touches a PDF without its `.md`. With
neither, the button explains instead of failing. **Variantes** says where a
variant goes and what it is called: each name of `pipeline_db.CV_VARIANTS` as
`<name>.docx` (or `.md`, `.pdf`) beside its label, the only files preparation
copies a role's CV from. Its button, **Abrir la carpeta variantes**, opens
`applications.VARIANTS_DIR`; elsewhere **Abrir en Finder** opens the CV folder or
the role's folder. Either only opens the chosen folder, from a session form, and
comes back to the tab it was pressed in; the CV folder and the variants folder
are created, private, when they do not exist yet. The app moves no originals or
recordings.

## A quién conoces en cada empresa

En LinkedIn, pide la exportación oficial: **Configuración → Privacidad de datos
→ Obtener una copia de tus datos → Conexiones**. Extrae `Connections.csv` y
elígelo en **Fuentes** o en **Contactos** («Elegir Connections.csv…», o arrástralo): Hunter lo
revisa y lo guarda en `data/linkedin/Connections.csv` dentro de este repo (privado, ignorado por
git); también puedes dejarlo ahí a mano. **Fuentes** muestra cuántas conexiones pudo leer o avisa
si el archivo es inválido. No necesitas reiniciar la app.

A role's case in **Decidir** and the **Vacante** screen (the latter even without
a description) show your contacts at that company and their positions. A contact
whose position shares words with the role is suggested first; then someone in
recruiting. The proposed request serves to ask for a referral or for a word with
whoever runs the hiring; the app sends no messages and does not know who the
hiring manager is. Confirm that the person is still at the company: the CSV is a
snapshot of the day you exported it.

El cruce ignora acentos, mayúsculas y formas legales; los **otros nombres de
empresa** en Fuentes (`aliases` en `data/targets.yaml`) cubren otras variantes.
No usa coincidencias parciales y un alias compartido por dos empresas no aporta
contactos. Un contacto disponible activa el ajuste `warm_path_bonus`, sujeto
a su puntaje mínimo habitual; no equivale a una referencia confirmada. Los mismos
contactos alimentan ambos perfiles y la calificación diaria.

Solo se conservan en memoria nombre, empresa y puesto para mostrarlos localmente;
correos y URLs de perfil se descartan al leer. Los nombres no se copian a la base,
bitácoras ni reportes. Sustituye el CSV para actualizarlo o retíralo para dejar de
usarlo: el siguiente cálculo ya refleja el cambio. No se consulta LinkedIn.

**Contactos** (Biblioteca → Contactos) gathers the map by company: your targets
and the pipeline companies with an open role, the contacts of the CSV plus an
optional manual list (`data/contactos.yaml`, people who are not on LinkedIn, with
`name`, `company` and `position` per person), the best person to ask and the state
of each request, its dates in words («24 nov 2026»). If the CSV is more than 90
days old, it asks you to export it again. While a request waits for an answer, the
company's line says on which day its reminder falls due, or that it already is and
since when, counting the same five calendar days as the role's page
(`outreach.answer_by`); once you send the reminder, it says so. With several
requests waiting, the oldest one not yet reminded leads. To remember whom you
asked without keeping names, each request keeps an irreversible **fingerprint** (a
trimmed SHA-256 digest of name + company, `referrals.fingerprint`), so the map can
say «ya le pediste hace 3 días» or «te refirió antes» without any name reaching the
database.

### Por enviar

`/por-enviar` (Oportunidades → Por enviar, `por_enviar_ui.py`) lists the roles in `prefill.PREPARING` stages: those past
your minimum score or with a confirmed referral. Each is a row of Decidir's pattern: the score square, the title, a quiet line («Falta: CV · borrador · formulario a mano · 2 conocidos») and one quiet button for its next step («Preparar CV», «Escribir a un conocido» or «Abrir y llenar»); the batch action sits in the head. Under each row, «Ver el estado de cada paso» gives the state of the **CV para la vacante** (the tailored
CV of `cv_gen`), the **Borradores** (the note and the changes to the variant: none, being prepared, to review with
the count of unbacked claims, approved),
the **Preguntas abiertas** when the form left some, the **Formulario** (the system and the last receipt of
`.prellenado.json`: how many fields it filled and how many are left) and the **Conocidos** (people in
`Connections.csv` and `data/contactos.yaml` at that company).

**Preparar borradores con Claude (N)** opens one review screen: your master CV and the bank stories once, then per role its
description, its variant (or a line saying the master stands in for it, while it is missing) and the exact text of
each request (CV, note and, with open questions, their answers), the
company that receives them, the estimated cost (`providers.USES` per step), what each role sets aside from the daily
budget and what is left of it today. On confirming, the roles run one after another (`llm_jobs.Jobs.start(after=...)`)
through the case harness, `tooling/caso.py` ([drafting.md](drafting.md), «Preparing a role's case»): the Keychain is
read once for the whole batch, each role reserves its worst case before the key is read, and a step its gate refuses
or that fails says why on its row without stopping the rest. There is no «approve all»: each draft is approved in
`/borrador` or `/cv`, with the **Siguiente vacante** link (`/por-enviar/siguiente`), and the role page shows how each
run went («Cómo la preparó Hunter»). Without the master CV the page says so once, in place of the form and without
its path (`drafting.NO_MASTER`), since every draft is checked against it. A missing variant stops nothing: the
master stands in for it ([drafting.md](drafting.md), «Without a CV variant»).

**Preparar varias en tanda** (`/por-enviar?elegir=1`, also linked from the end of the deck) prepares several roles
at once and leaves sending to the person:

1. *Choose.* It lists the undecided roles the score sends to Postular (APPLY) with their posting saved; CONSIDER needs
   its own reason and a confirmed referral and SKIP never goes, so neither is listed. Each row shows the score and,
   only when a verified reading counts the `learning` criterion (its quote is in the posting), «Aprendizaje x de y»
   against the profile's maximum.
   Nothing comes ticked; **Marcar las de poco aprendizaje** (`&marcar=poco`) ticks the ones whose verified learning is
   under half its maximum, so the roles that teach the most are left to do by hand. A role at a company you already
   chose shows `grouping.warning` and its own «Sí, postular también a esta» box.
2. *Apply.* `POST /por-enviar/postular` runs `decision.decide` with `d=aplicar` for each ticked role, in the order
   listed, so each one meets every gate of Postular in Decidir (of two roles at one company, the second needs its box)
   and the batch box says which went in and why the others did not. The roles that went in are the session's batch
   (`tanda`).
3. *Prepare.* While the batch has roles being prepared, the page's only preparing form is the batch's
   (**Preparar N vacantes de la tanda**, `tanda=1`): the review and the case harness cover only those roles, never
   the ones being prepared by hand.
4. *Approve.* One by one, as always: the note and the changes to the variant (or to the master standing in for it) on
   `/borrador`, the tailored CV on `/cv`; the batch box links the first of each still to review.
5. *Send.* **Siguiente formulario** names the first batch role whose note and CV changes are approved, and which CV
   those changes edited; while its tailored CV is still to review it says so with its `/cv` link, without holding the
   form back. On the Mac in Hunter's window it opens that company's form (`ui_base.fill_here_html`, one pass per role,
   only when `prefill.apply_url` finds one); everywhere it links the role's Borrador, whose copy panel copies the note
   and opens the official page. Pressing Submit stays yours: a permit saved for a role (`/envio`, docs/prellenado.md «Permiso para enviar») only lets Hunter send once it can withdraw it up to the press, and Hunter never moves on by itself: only **Sí, la envié**
   (`POST /etapa`, to Applied) or a receipt tied to that role's own click (docs/app.md «Revisión de cada vacante») does, and the next approved role takes its place. **Cerrar la tanda**
   (`/por-enviar/cerrar-tanda`) forgets the grouping; the roles stay in Por enviar.

**Readiness.** `Views.split_states` is the one reading of a role's readiness (ready with its system, drafts waiting, no official page); the walk and Panorama's Preparando groups both call it, and `scope` (`preparadas=1`) narrows the review to the roles «Preparar N» took.

**Llenar las que elegí** (`/por-enviar/recorrido`, shown only in Hunter's Mac window; `por_enviar_ui.walk`) walks every
Por enviar role, in Por enviar's order and whether or not it came in a batch, whose note and changes to the CV are
approved and for which `prefill.apply_url` finds a page. It shows one role at a time with the same panel as step 5 (one
pass, «Llenar en Hunter») plus one line from the fill's own receipt: «Lista para tu Submit.» or «Se detuvo: N campos por
llenar tú…». Only **Sí, la envié** (`POST /etapa`, back to the walk) or **Saltar esta** (`POST /por-enviar/saltar`, kept
in the session) opens the next; Hunter never presses Submit, never marks Applied itself and leaves the send permit as it
is. Apart, with why: roles whose draft still waits for approval, and approved roles with no verified official page
(Hunter never guesses an address nor opens linkedin.com). The form window of each role signs in to a portal saved in Mis
portales and advances Workday's steps as any «Llenar en Hunter» window does (`docs/prellenado.md`).

**Adelantar sin ti hasta Revisión** (a section of the walk, in Hunter's window only; `por_enviar_ui.ahead_html`,
`tooling/adelanto.py`) lists the walk's next Workday roles after the one on screen, at most five, with one line each of how far
its window got. One press (`POST /por-enviar/adelantar`) puts the ones no window holds in the run; the walk's page then asks the
window to work, and the window asks its server for one role at a time (`/llenar/ventana/adelanto`), so the page never names a
role. Each opens behind the person's windows at the posting's own `/apply/applyManually` (`paso_workday.first_step`), signs in,
fills and presses «Save and Continue» as above, and stops on Review; the window reports one word (on Review, stopped at a
sign-in, questions left, stopped elsewhere, taken by the person, closed) and the next role opens. Only Workday keeps an
application's steps in the person's account, so this walk takes Workday roles only (Preparando's «Abrir y llenar» also fills single-page forms behind). When the role comes
up on the walk, «Llenar en Hunter» brings its window forward; Submit, «Sí, la envié» and the send permit stay as they are. The
run lives in memory, as the windows do.

**Conocidos** (`/por-enviar/conocidos`) da un mensaje por persona: «Hola {nombre},» se agrega en la Mac y el
cuerpo es el de `outreach.draft` o un borrador de referencia de Claude ya trazado, sin nombres. **Copiar**
no abre nada (la app nunca abre linkedin.com) y **¿Lo enviaste?** llama a `outreach.confirm` con la huella
de la persona. `outreach` guarda una sola fila de referencia por vacante; las demás personas quedan en
`outreach_contacts (key, fp, sent_on)`, solo huellas.

### Referencias y seguimientos

En **Vacante** puedes pedir referencia, incluso a alguien que no esté en el CSV.
**Revisa tu mensaje** muestra una plantilla: *Copiar y abrir LinkedIn/correo*
solo copia y abre tu navegador o cliente de correo. Eliges el destinatario y
envías tú. Si no se permite copiar, selecciona el texto y usa *Abrir sin copiar*.
Solo **¿Lo enviaste? → Sí, lo envié** registra la petición o el seguimiento.
*Todavía no* no cambia nada. La app nunca envía ni pide permiso para enviar.

La petición tiene un plazo de cinco días naturales; al vencer aparece un
recordatorio. **Sí, me refiere** confirma la referencia; enviar la petición
o tener un contacto disponible no la confirma. La página de la vacante muestra los recibos
y sus plazos. Cada seguimiento corresponde a la etapa y su fecha, tiene un
plazo de revisión de cinco días y no reinicia el reloj de la postulación ni
retrasa el cierre por silencio. Un formulario de una etapa anterior se rechaza.
Solo se guardan estado y fechas en la base privada, sin nombres, mensajes ni
cambios en las notas usadas para puntuar.

A **CONSIDER** role needs a confirmed referral to apply. The job page, its
case in Todas, its card in the Por decidir deck and a rejected application explain
which rule led to that verdict, before and after the referral is confirmed
(`ui_text.referral_reason`): the score fell below the profile’s apply
threshold, or the profile capped a related role that otherwise qualified, so
a related role is never called below the threshold. Once the referral is
confirmed, **Postular con referencia** requires a one-line reason. Hunter
saves it in `app_decisions`, not in the notes used for scoring, and includes
it in the Sunday letter. A referral never overrides a hard disqualifier.

The person can still apply against the verdict. Under a **SKIP** verdict, or a
**CONSIDER** one without a confirmed referral, the case and the role's page
offer the fold **Postular de todos modos**: a one-line reason (required) and
its own button, never filled; a right swipe on such a card springs back with
the same reason and button. `decision.decide` takes it
only with `contra=1` from Decidir's form (the extension and Por enviar's batch
never send it), saves the reason in `app_decisions.reason` and the verdict it
went against in `app_decisions.against`, notes it in the role's decision log,
and the Sunday letter lists it apart, under «Postulaciones contra la
recomendación». After that the role is prepared like any Postular.

## Resumen y retro de entrevistas

En Screen, Técnica y Final, **Resumen de 5 toques** pregunta cómo te fue, qué
te preguntaron, qué quedó flojo, el siguiente paso y si esperas respuesta en
tres, cinco o siete días. Con JavaScript el quinto toque guarda; *Revisar las
cinco respuestas* permite volver a verlas. Sin JavaScript, responde todo y pulsa
*Guardar resumen*. El resumen guarda la ronda original y el siguiente estado
y plazo en una sola operación. Un rechazo o cierre queda cerrado; esperar o
avanzar pone un reloj nuevo. Un reenvío del formulario no duplica el resumen.

La vacante conserva la lección de la ronda anterior y ofrece una plantilla de
agradecimiento para copiar y abrir; solo se marca enviada cuando tú lo confirmas.
**En curso → Retro pendiente** (a folded notice) muestra `retro_watch`: transcripciones listas,
cortas o sin fecha, con enlaces a las vacantes de la misma empresa. Las ya
evaluadas se omiten según las reglas del watcher. No ejecuta transcripciones,
coaching ni evaluaciones; el resumen funciona aunque no hayas grabado.

## La carta del domingo

Se calcula al abrir **Mi embudo**, sin correo, red ni modelo de lenguaje. Usa el
último domingo que ya llegó (incluye el día si hoy es domingo). Puedes elegir
otro domingo para ver el corte de esa semana. Muestra las postulaciones y
razones de descarte de lunes a domingo, las tasas acumuladas por tipo de puesto hasta
el corte y una tabla por semana de envío × tipo de puesto × referencia. Cada tasa dice
cuántas llegaron a screen sobre cuántas postulaste; un grupo vacío muestra «—».

La semana sale de la primera transición `Applied`/`Submitted`, nunca del
descubrimiento. Los screens se conservan en el historial aunque luego haya
rechazo o cierre; los posteriores al corte no entran. Las filas sin fecha de
envío se cuentan aparte y se excluyen de tasas históricas. Se usa el tipo de puesto
registrado en el embudo; las filas antiguas no guardaban ese historial.

«Con referencia» significa confirmada **a más tardar al postular**. Contactos
disponibles, peticiones sin respuesta y confirmaciones posteriores no entran
en ese grupo. La comparación es descriptiva y no prueba causalidad. Se señalan
las muestras pequeñas; solo con al menos cinco postulaciones por grupo se
sugiere favorecer un tipo de puesto o probar la vía de referencia. Si no hay esa
evidencia, se sugiere revisar una razón de descarte frecuente o mantener los
criterios una semana más. Siempre hay una sola sugerencia y nunca cambia el
perfil automáticamente.

At the end, **Postulaciones que necesitaron una referencia confirmada** lists each
exception of the week with its date, company and the one-line reason given
when applying, so the exception stays in view every Sunday. A role needs the
referral when its score is below the profile's apply threshold or the profile
caps it as a related role. `app_decisions` keeps no verdict, so the letter names
both rules instead of one per role.

## Seguridad

- Escucha solo en `127.0.0.1` y rechaza cualquier otro encabezado `Host`.
- Ninguna ruta responde sin la cookie de sesión. La cookie solo la deja un
  enlace de entrada de **un solo uso**: el servidor lo crea al arrancar (y otra
  vez con `SIGUSR2`), lo escribe en un archivo `0600` dentro de un directorio
  `0700` tuyo y vence a los 2 minutos. El lanzador lo lee, borra el archivo y abre el navegador
  con él. Mientras existe, el enlace está en ese archivo privado (escrito vía un temporal
  `entrada.tmp`); no se imprime en ninguna terminal ni queda en el log. Con la ventana, el lanzador
  lo pasa por su salida estándar (un canal privado hacia la ventana, que no es el log), y el log
  (`app.log`) guarda únicamente el error del servidor, con el enlace tapado. Cada apertura mantiene
  su enlace hasta que lo canjea. Solo se canjea en `127.0.0.1`, nunca por el
  nombre del teléfono emparejado.
- Cada formulario lleva un token CSRF de la sesión. Las páginas no cargan nada
  externo (CSP `default-src 'none'`) y no mandan `Referer` a otros sitios.
- La única ruta sin cookie es la vuelta de Google al conectar Gmail, y se
  acepta solo con el `state` de un solo uso que emitió este servidor.
- Phone access (off by default): you run `tailscale serve` once
  (`docs/telefono.md`) and turn access on in Ajustes → Teléfono with your Mac's
  exact tailnet name. Only then does the app accept that `Host` besides 127.0.0.1.
  The phone joins with a single-use pairing link (QR, 5 minutes) or the
  8-digit code beside it (5 tries), both created only from an open session.
  The phone's browser then makes its own signing key, which it cannot export:
  the Mac stores only the public half, and after a restart the phone signs a
  single-use challenge of the running Hunter for a fresh session on the
  tailnet `Host`, so nothing it sent earlier opens one. The iPhone app gets two
  keys instead, kept in the Mac's Keychain: it checks that the Mac holds them
  before it sends anything and signs every request, so no credential it could
  repeat travels (`docs/telefono.md`, «The iPhone app» and «Another account on
  the same Mac»). A device unused for 90 days expires. An iPhone app that
  allowed notices keeps its push address (`apns_token`) in its device record;
  with the person's own APNs key in the Keychain the weekday notice reaches it
  through Apple (`docs/telefono.md`, «iPhone notices»), carrying nothing of the
  search.
- Files the person picks or drags (the CV, a bank import, `Connections.csv`, an import
  of Tus datos) are raw-body POSTs declared with `upload=` in their screen's `routes()` (`tooling/rutas.py`), with the CSRF token in a header and
  the Origin allow-list. The body is spooled to a scratch file (that route's ceiling)
  before the app lock, so a stalled upload freezes nothing; the
  handler reads that file unchanged and it is removed after. No screen takes a typed
  path. Every door parses the length through `uploads.read_length`: a non-numeric or
  negative `Content-Length` is a 400, never a read to the end of the stream, and a door
  reads a body only after it. `_dispatch` ends every request with
  `uploads.discard_unread`, which drains (bounded) a body no `read_length` took, so a
  refusal answered before the body still reaches the client instead of a connection
  reset.
  `Handler.timeout` (30 s on request reads, lifted while a file answer streams) ends
  stalled connections, and `send_error` answers through `_plain`, so the standard
  library's 400 and 501 pages carry the same security headers. `ProcessLock.owner`
  names the thread that holds the lock, and the `running` test fixture fails any test
  whose fetch happens under `app.lock`.
- Database reads and writes go through one reentrant lock across threads and
  processes (`pipeline_db.lock`). The schedule uses `tooling/scheduled_daily.py`,
  which gives the run its own TMPDIR and holds no lock: each step of `daily.sh`
  takes it only around its database, state and cache reads and writes, so the
  app keeps answering while the run reads boards, mail or a model. The app's
  search reads the network outside the lock too.

## Abrirla

Desde la terminal, una línea:

```sh
sh tooling/app.sh abrir     # enciende y abre el navegador ya dentro (o reusa la encendida)
sh tooling/app.sh estado
sh tooling/app.sh cerrar
```

Si ya está encendida, `abrir` no levanta un segundo servidor: pide un enlace
nuevo y solo abre el navegador. Si el puerto (18094; `BUSQUEDA_PUERTO` lo
cambia) lo tiene otro programa, se niega y dice cuál. El 8094, el puerto de
versiones anteriores, es de finco: si ahí encuentra a esta misma app, `abrir` la
apaga y enciende en el 18094; un proceso ajeno en el 8094 nunca se toca.

En un Mac con Apple Silicon, `abrir` arranca python nativo (`arch -arm64`)
aunque el guion corra bajo Rosetta, como pasa al abrirla desde el icono; si ese
python no tiene parte arm64, o en un Mac Intel, arranca como siempre. El
mensaje de inicio dice «Python nativo arm64» cuando aplica.

### Rapidez

Cada pantalla vuelve a leer la base, pero no vuelve a calcular lo que no
cambió: el puntaje de cada vacante se reutiliza mientras sean idénticos su
descripción, sus datos, tus perfiles y el estado de la evaluación para ella
(`app_core.score_row`); la exportación de conexiones y los YAML se vuelven a leer
solo si cambian sus bytes (`linkedin_connections.load`, `yaml_cache`). La
primera pantalla tras encender, o tras editar un perfil, califica todo una vez.
Para medir con datos sintéticos del tamaño de una búsqueda real, sin tocar los
tuyos: `python3 tests/bench_screens.py` (`--profile` añade cProfile).

## El icono del Escritorio (lo instalas tú, una vez)

```sh
cd ~/ruta/a/hunter
sh tooling/instalar-icono.sh          # pone «Hunter.app» en el Escritorio
sh tooling/instalar-icono.sh quitar   # lo saca
```

**Reinstalar tras el cambio de nombre a Hunter** (una línea, desde la carpeta del repo):
`sh tooling/instalar-icono.sh` — pone `Hunter.app` y saca el viejo `Mi búsqueda.app` si es el nuestro.

**Escritorio de iCloud.** Si el Escritorio se sincroniza con iCloud Drive, iCloud puede bajar a la nube el contenido de `Hunter.app` y macOS dibuja la plantilla en blanco en vez del icono. El instalador marca entonces el paquete con `com.apple.fileprovider.ignore#P` (excluido de la sincronización; solo vale en esta Mac, porque el paquete lleva sus rutas) y lo dice al terminar. Se comprueba con `fileproviderctl evaluate`.

Este instalador y el interruptor de búsqueda diaria escriben fuera del repo;
ambos requieren que tú los actives. Construye una carpeta `.app` mínima: la
ventana de Hunter (`tooling/ventana/`, un programa Swift de unos 180 KB que
compila `swiftc`, de las Xcode Command Line Tools: `xcode-select --install`),
un guion `servidor`, un `Info.plist` y un icono que se dibuja con
`tooling/icono.py`.

**One icon, from one source.** `tooling/icono.py` draws a deck of two cards, an H cut through the front one, on
Apple's grid, and every size comes from it: the app's `.icns`, the tab icon (`/assets/icono/pestana-32.png`), the
phone home-screen icon and its manifest (`/manifest.webmanifest`), the iPhone app's icon (`ios/Hunter/Assets.xcassets`,
without an alpha channel), the extension's and the page's. The PNGs kept in the repository (`tooling/iconos`, `extension/icons`, `sitio/icono`,
`ios/Hunter/Assets.xcassets`) are redrawn with `python3 -m tooling.icono --todo`; `tests/test_icono.py` fails when they
drift from that source. The page's share picture (`sitio/img/compartir.png`) is a picture of the download page, so it
shows the icon too: retake it when the drawing changes.
No usa Automator, no se firma y no instala nada. Si la tiras a la papelera, no
queda rastro.

- **La primera vez** macOS la bloquea porque no está firmada. En macOS
  Sequoia (15): doble clic, **Listo**, y *Ajustes del Sistema → Privacidad y
  seguridad → Seguridad → Abrir igualmente* (con la contraseña de la Mac);
  «clic derecho → Abrir» ya no funciona ahí, pero sí en macOS 12 a 14.
  Después abre con doble clic.
- **Para el Dock**: con la app abierta, clic derecho en su icono del Dock →
  *Opciones → Mantener en el Dock*. O arrastra `Hunter.app` al Dock.
- **Hunter opens in its own window**, with the Mac's WebKit and the same pages the phone sees. Closing the
  window hides it: Hunter stays in the Dock and on; a click in the Dock brings it back. Links to other sites
  (vacancies, company pages) open in your browser; attachments (CVs, exports) ask where to save them. The title
  bar is transparent and shows no title: the page reaches the top edge and the sidebar starts below the window's
  three buttons. The Back and Forward arrows stay at the top (they dim when there is nowhere to go; their help
  shows the View menu shortcut, ⌘[ and ⌘], for your keyboard, and the gesture still works); that strip drags
  the window.
- **Dos doble clic no levantan dos servidores ni dos ventanas**: macOS trae al
  frente la que está abierta, y `tooling/app.sh abrir` reconoce la app encendida.
- **Cerrar la ventana o salir con Cmd+Q solo cierra la ventana**: la ventana solo muestra
  Hunter y no apaga el servidor ni lo vigila (salvo cuando una actualización ya descargada espera instalarse: «Instalar y reiniciar» y también salir con Cmd+Q la instalan, y antes apagan el servidor). La primera vez que sales con Cmd+Q, una nota dice que
  Hunter sigue encendido y dónde se apaga. Para apagarlo usa **Hunter ▸ Apagar Hunter** (pide
  confirmar y envía el formulario de Apagar de Ajustes: la misma ruta que su botón, solo en la Mac)
  o `sh tooling/app.sh cerrar`. Tras Apagar la misma ventana dice «Hunter está apagado» y ofrece
  **Encender de nuevo**. Con `app.sh cerrar` desde la terminal la ventana conserva su última página;
  si luego falla una carga porque el servidor ya no responde, dice el motivo y ofrece **Reintentar**.
- **On opening** the window draws «Abriendo Hunter…» at once in the app's colors (light and dark);
  if the server does not start, the same window says why (the app's last lines, with the entry link
  hidden) and offers **Reintentar** and **Ver el registro**. Those three pages are local HTML from
  `tooling/ventana/Estados.swift`; only they can press their buttons. Each one opens with nothing behind it,
  so Atrás, ⌘[, Delete and the swipe never bring back a page of a server that was turned off or stopped
  answering, and the first page after **Encender de nuevo** or **Reintentar** cannot lead back to one either.
- **Menús en español, 33 órdenes** (`tooling/ventana/Menu.swift`): Hunter (Acerca de, Buscar versión nueva…,
  Ajustes… ⌘,, Ocultar, Ocultar otros, Mostrar todo, Apagar Hunter, Salir), Archivo (Mandar vacante ⌘N,
  Cerrar ventana ⌘W), Edición (con Rehacer, Buscar… ⌘F, Buscar siguiente ⌘G), Ver (Atrás, Adelante,
  Recargar, Tamaño real ⌘0, Acercar ⌘+, Alejar ⌘−, Pantalla completa), Ir (Oportunidades ⌘1, Historial ⌘2,
  Biblioteca ⌘3), Ventana y Ayuda (Guía de Hunter, Ver el registro). «Buscar versión nueva…»
  abre el diálogo de actualización de Sparkle, igual que el botón de Ajustes (en la instalación desde el proyecto
  envía el formulario de Ajustes). El tamaño del texto se recuerda
  entre aperturas y la ventana no baja de 480 por 600. `servidor --log` imprime la ruta del registro.
- **El aviso diario** lo manda el programa de la ventana (`busqueda --aviso "texto"`, con el nombre y el
  icono de Hunter); tocarlo abre Hunter en Decidir. La búsqueda diaria guarda `BUSQUEDA_VENTANA` en su
  agente para encontrarlo (hay que volver a encender la búsqueda diaria una vez); si el programa falta o
  no puede avisar, sale el aviso de siempre (AppleScript).
- **La ruta del repo y el python3 quedan grabados** en el icono al instalarlo
  (ese python3 necesita PyYAML: `python3 -m pip install -r requirements.txt`).
  Si mueves el repo o cambias de python, el icono te lo avisa. Vuelve a correr
  el instalador.

### Hunter's window, in the code

- `busqueda` (`tooling/ventana/`, compiled by `empaquetar.sh` and `instalar-icono.sh`) is the Dock icon. It runs the
  generated `servidor` script (the body of `tooling/ventana/servidor.sh` plus each packager's header) and reads the
  one-time entry link from its stdout. The server leaves that link for a moment in a private file (`entrada`, written
  through `entrada.tmp`, mode 0600 in a 0700 folder of the user's); `app.sh` reads it, deletes it and hands it to the
  window over the launcher's stdout pipe, which is not the log (`BUSQUEDA_ABRIR=salida`: the shell's own printf, never
  another program's argument).
- The window never watches or owns the server. The only times it stops it are «Instalar y reiniciar» and a Cmd+Q while
  a downloaded update waits («Instalar al salir»), through `servidor --apagar` (the same as `app.sh cerrar`), before
  Sparkle replaces the app.
- Sparkle 2 is linked by `swiftc` alone (`tooling/ventana/Actualizador.swift`); `BUSQUEDA_SIN_ACTUALIZADOR=1` builds
  without it, as the packaging tests do, with no network. The signed per-chip lists are in `docs/compartir.md`.
- `busqueda --pdf in.html out.pdf` prints without a window: `documents._motor` uses it through `BUSQUEDA_VENTANA` only
  when Chrome is absent.
- «Conectar Gmail» runs Google's sign-in in macOS's own sign-in window (`ASWebAuthenticationSession`,
  `tooling/ventana/AccesoDeGoogle.swift`), because no page can close the browser tab a handed-off sign-in leaves open.
  Only the consent page whose answer comes back to this server qualifies (`Destino.esAccesoDeGmail`); every other
  Google page goes to the browser. The window's requests carry `HunterVentana` in their User-Agent, so the server ends
  that sign-in with `hunter-gmail://listo` (`sources_ui.WINDOW_RETURN`), which closes the sign-in window, and the page
  that asked reloads itself (`docs/gmail.md`).
- `tooling/ventana/Destino.swift` (the link policy) is pure, so `tests/test_ventana.py` compiles it alone.
  `tests/ventana_harness` runs the real `Ventana` class in a real WKWebView window, placed off every display while a
  scenario runs and under the accessory policy, so it has no Dock icon. It is never activated (`traerAlFrente` is
  replaced): an active window would take the keyboard of whoever uses the Mac, and their Delete would go back a page.
  Each run asserts that `enPantalla` and `pidioFoco` are 0. The browser opener, panels and alerts are replaced by
  recorders, so no test opens a browser or needs a click, and the tests end every launcher double a scenario started.

## Tus datos: exportar e importar

`datos_zip.py` (package, rejections, journaled swap) and `datos_ui.py` (screens and the one staged import the app holds). Ajustes → Tus datos has «Exportar mis datos» (POST with CSRF; answers a streamed `Hunter-datos-AAAA-MM-DD.zip` attachment; the data is copied under the app lock, and the .zip is built from that copy and streamed outside it, so other screens answer while the save panel is open) and «Importar una carpeta o un .zip». The upload routes (`/ajustes/importar/zip`, `/empezar`, `/archivo`, `/listo`) are declared with an `upload` ceiling in `datos_ui.Views.routes()` (CSRF header and allowed Origin), write to a private temp folder, and nothing touches `data/` until `POST /ajustes/importar/confirmar`. `App.data_root` is `HUNTER_DATOS` or the project root; `main()` runs `datos_zip.recuperar` on it once at start. Everything is Mac only: a phone session gets 403 on the pages and 400 on the upload routes. The window (`tooling/ventana/Ventana.swift`) owns the iCloud warning for `Hunter-datos-*` downloads and refuses chosen folders that hold links. Details and limits: `docs/compartir.md`. Tests: `tests/test_datos_zip.py`, `tests/test_datos_http.py`.

## Banco y preparación

**Mi banco** (Historias) reúne tus preguntas, historias STAR y casos, con importación revisable.
Empieza por el buscador y las filas (título, chips de tema, «sin cifra» o «cifra por verificar» y «contada 2 veces»); la cobertura es una línea de chips de tema, y un tema sin historia es un chip tenue que abre el formulario con ese tema escrito. «Agregar historia» (lleno) e «Importar» (plano) abren sus formularios como hoja. **Preparar entrevista con mi banco** está en cada vacante y abre
el modo entrevista, a pantalla completa (`Handler.focus`, sin la navegación general):
**Plan** (la cabecera es la entrevista, «Primera llamada · Empresa», con la fecha debajo o, sin fecha, «¿Cuándo es?» en una fila compacta; una sola lista pregunta → historia donde cada hueco se dice una vez, y «Preparar una historia» abre el formulario de `/banco/agregar` como hoja y regresa al plan), **Practicar una
por una** (cada tema fijo es una pregunta hablada con redacción fija en `prep.SPOKEN`, la historia queda tras «Ver mi historia» y un temporizador silencioso de 2:00 empieza con «Empezar» o la barra espaciadora; → o Intro avanzan, ← vuelve, sin modelo y sin calificar) y **Repaso**, que se ofrece solo desde 2 horas antes y no llama a ningún
modelo. Junta banco, resúmenes de cinco toques, «Para la próxima» de tus grabaciones y
el puntaje, sin modelo de lenguaje.
Si lo pides, y después de revisar lo que sale, Claude lee tu banco completo y la
vacante y propone las preguntas más probables de la ronda con la historia que mejor
responde cada una, o dice que ninguna encaja; cada cita se verifica y, sin clave,
presupuesto o con un fallo, la página sigue con la selección por temas fijos y lo dice.
Formatos, privacidad y dependencia PDF opcional: [interview-bank.md](interview-bank.md).

**Redactar con Claude** (en la postulación preparada y en cada mensaje) propone CV
ajustado, nota, preguntas probables y recordatorios con tu clave del Llavero.
Antes ves lo que se enviará; cada afirmación se rastrea a tu CV maestro o tu banco
y lo no rastreado se marca y no se puede guardar ni copiar. Nunca envía:
[drafting.md](drafting.md).

**Grabaciones y feedback** está en cada vacante. Audio local, confirmación de voces,
evaluación y coaching con texto sin nombres: [interview-recordings.md](interview-recordings.md).
mlx-audio y el modelo Cohere son opcionales y necesitan autorización para instalarse; la app no descarga nada.

## La lectura del modelo, a la vista

A role's case in Decidir and its own page say where the score came from (`fit_ui.chip`): «Leída por Claude · 3 dic» (or «en tu Mac», «por DeepSeek»), «Leída por Claude · descartada por «nombre»» or «… · no pasa tu lugar o tu sueldo» (a verified quote of Claude zeroed the role) or «Reglas · sin lectura · motivo» (no description, no reading yet, no key, no budget left for the day, no price for the chosen model, a description that is too long, no verified quote, the evaluation off, your plan not usable yet). A row of Decidir carries no such chip: its line gives the reason and the caution. On a role that was read, «Cómo leyó la vacante» (each criterion with its level, points and quote) stands open under the score, followed by «Por qué no encaja del todo»; «Cómo salió el puntaje» and «Reglas por palabras clave» stay closed (on a role already chosen, the stage and its action come first and the reading waits in the first fold of the page's panel), and the description marks the verified quotes with `<mark>` (`fit_ui.mark_quotes`, with the same normalization as `claims.quoted`).

«Por qué no encaja del todo» lo arma el código con la misma lectura, sin otra consulta (`fit_ui.against`): criterios con nivel bajo (con su cita), criterios cuya cita no se verificó (cuentan 0), una lectura que el modelo dijo poco segura y filtros que no pasan o están «sin confirmar». Sin nada en contra lo dice; sin lectura usa la dimensión de reglas más débil y avisa que es de reglas. La frase de la tarjeta suma la razón más fuerte.

«Leer con el modelo» (`POST /vacante/leer`, only with the evaluation on, a reading pending and a model that can read) and sending a link or pasting a description first save the rules score and then read in the background through `llm_jobs.Jobs.read_role`, with the provider's normal timeout; the role says «Leyendo la descripción… ≈N s» (the median of `uso.jsonl`) and refreshes itself. When no model can read (`second_reader.unavailable`: the key a call found missing or unreadable, or the paused Claude plan), the role says «Ninguna IA lee esta vacante» with that reason and offers no button. Captures by mail and the daily search already run outside a screen and read inline (`capture_one(read=True)`).

## Panorama

Panorama (`/?carril=panorama`, the first lane of Oportunidades) draws every opportunity as one point on a vertical funnel
of seven stages: Por decidir, Preparando, Postulada, Primera llamada, Técnica, Final, Oferta. `panorama.py` holds the data
and geometry (no HTML, no scoring), `panorama_ui.py` the server-drawn SVG, and `inicio_ui._panorama_points` reads the
points from what the home already has: the deck's roles (`core.queues`) and `proceso_ui.items`, each with the triage
result `core.score_row` gives it. Panorama adds no scoring of its own and sends nothing or asks no model; the triage result comes from the memoized `core.score_row` (a cold read of a role's description still runs it once); paused roles wait in Por decidir as «En pausa».

- **Mac notice when the fill stops** (`aviso_fila.py`, `docs/prellenado.md` «Working ahead»): when the fill run has no work it can do
  alone (`Adelanto.stopped`: nothing queued, or `adelanto.MAX` windows open with roles waiting) or a «Preparar N» batch ends, and no
  focused poll of Preparando (`parcial=1&foco=1`, `document.hasFocus()`) arrived in the last 10 s, Hunter posts one notice through the
  window program (`busqueda --aviso <text> --ir preparando`; no AppleScript fallback): counts only, never a company or a role. A tap
  opens Preparando: the window takes the destination from the fixed table `Aviso.destinos` (`decidir`, `preparando`) and exits 1 on
  any other; the daily notice keeps `/decidir`. Ajustes → «Avisos en la Mac» turns it off (`vistas.aviso_fila`). No iPhone push, badge or counter.
- **Preparando in groups** (`preparando_ui.py`, drawn by `panorama_ui._rows`): with stage 1 open its list is up to five groups by the
  next step, in this order and only those that hold a role: «Abiertas», «Listas para abrir», «Por aprobar», «Sin preparar» and
  «Sin página oficial» («En marcha» already names a point's state). `Views.panel` reads each role once per page
  (`por_enviar_ui.split_states`, Por enviar's own readiness) and sets its group; a row keeps the link to its case and has one
  control more: a checkbox («Listas para abrir», «Sin preparar»), «Revisar», or in «Abiertas» what its window's word says («Ver su
  ventana», «Abrir y llenar» for a role the run does not take, «¿La enviaste?»). «Listas para abrir» has a select-all and the one
  filled button «Abrir y llenar N»: `POST /por-enviar/elegidas` with `accion=abrir` (Hunter's window only) appends the ticked roles to
  the session's `elegidas` and starts `adelanto.start` for those `adelanto.takes` accepts (a Workday role, or a role whose verified page is a Greenhouse form: `adelanto.SINGLE_PAGE`), at most `adelanto.MAX` windows open
  at once; «Detener la fila» (`accion=detener`) drops the queued ones and leaves open windows alone. «Sin preparar» has «Preparar N»
  (`accion=preparar`, its keys kept in the session's `preparadas`), which opens the existing review over those roles only.
  Nothing arrives ticked and no button is disabled: a press with nothing ticked says what to tick. On the phone «Sin preparar» works as on the Mac (boxes, the same review, the same case harness; the key is still read on the Mac in the worker, and while the Keychain waits on its dialog, `caso.Keys.reading`, the writing row says so); «Listas para
  abrir» has no boxes and says its forms open in Hunter's window on the Mac.
  **Waiting.** While a role is queued or filling, «Abiertas» opens with a run line and a `<progress>` (`Adelanto.summary`: roles
  done, the one filling, the ones waiting, the median seconds to a fill's first word; never a remaining time), each row adds
  «lleva N min» or «hace N min», and the page asks `/?carril=panorama&etapa=1&parcial=1` (the same drawing, groups alone) every 3 s
  only while something is live, paused while hidden, during an undo wait or with a pointer down in the panel, and swaps only
  «Abiertas» and «Por aprobar» (and «Sin preparar» while this session's batch runs). A `role=status` line says the end of a run once
  («Hunter terminó de llenar: 4 esperan tu Submit y 1 tiene preguntas para ti.»); without a script the page shows its last load and an
  «Actualizar» link. «Preparar N» waits the same way from the batch in `h.sess['lote']`.
  **Asking «¿La enviaste?»** (`pregunta_envio.asks`, the signal the role's own case shares): the person pressed the send button in
  Hunter's window (`envio_auto.uncertain`, recorded by `envio_ui.medida`) or, for a system Hunter does not measure, opened its form from
  their own press; opening or closing a window never asks by itself. «Sí, la envié» posts `/etapa` to Applied with an 8 s «Deshacer»;
  «Todavía no» (`accion=todavia`) returns the role to its group. Closing a form window loads the role's case at `paso=3`: for a
  chosen role that does not ask, Panorama says so and the role returns to «Listas para abrir» (`Views.closed`).
  **Which model wrote it** (`modelo_borrador.check`): a role is ready only when its approved CV («CV completo») and note come from the
  model `second_reader.selection` gives today for each use; a draft of another model, or none saved, adds a line to its row («CV con
  Haiku 5.5; hoy usas Opus 5.5»). Only the saved model is compared (no price, no `successor`), so today's own choice is never
  lesser; the person's own PDF is never flagged and a role whose upload would be the variant's PDF reads «Va el CV de tu variante, sin
  ajustar». With `preparando_ui.MODELO_MENOR = "rehacer"` such a role returns to «Sin preparar» and «Preparar N» redoes only the
  differing steps (`caso.run(..., redo=)`); the earlier draft and its PDF stay until the new one is approved. With `"avisar"` it
  stays in «Listas para abrir» with its line.
- **State** is `proceso_ui.classify`'s group and step, never lateness read alone: a ring for «Te toca» (a late preparation or
  interview stays «Te toca»), hollow only for the step `empujon` («Sin respuesta»), «En marcha» for the rest of the waiting
  roles, «Sin decidir» for the deck, «En pausa» with a pause mark. **Fit** is the triage recommendation as it stands
  (Postular, Considerar, No pasa, or «Sin lectura» when there is none), with no cut-off of Panorama's own.
- **Shape and size**: origin (circle board or site, diamond confirmed referral, square brought by the person, triangle
  recruiter), job type or none; the size is the score. A trail (`estela`, `meteoro` or `chispa`, saved as `panorama_cometa`)
  marks a change in the last six days and fades by day. **Vista**, one menu beside the title, holds the sentence that
  explains the drawing, «Pausar giro», the legend of colours and of shapes, and the four saved choices color, shape,
  grouping and label (`vistas.PANORAMA_VER`,
  `panorama_ver` in the private settings file Historial's choice lives in, so Tus datos carries it); Ajustes → «Al abrir
  Hunter» saves `panorama_abre`: Panorama (the default, also when there is nothing to show: seven empty stages) or the deck.
- **Órbitas**: each stage is an ellipse as wide as its share of the roles that reached it (`panorama.reached`: at that
  stage or past it), never under 12 % nor narrower than its points need to stand `panorama.SPACING` apart
  (`panorama.widths`); each band after the first says «N de M llegaron», the roles that reached it of those that reached
  the one before. Up to 11 points one track, to 48 two tracks turning opposite ways (outer turn 45 s, inner 25.7 s), from
  49 two spiral arms. Por decidir is the large band instead: one cluster of rings per recommendation (Postular,
  Considerar, No pasa, Sin lectura) side by side, each slot as wide as the square root of its count and never under a
  fifth, with its count under it (`panorama.place_groups`). Points are spread by equal arc length.
  The page script (`panorama_ui.SCRIPT`) is the one clock: it moves points inside their own stage by elapsed time, slows to
  10 % when the pointer nears one (0.11 s to slow, 0.23 s to speed up), stops (and sleeps, drawing nothing) while a point, a stage link, a row or the search
  field has the focus, dims points toward the back of their ellipse by the same clock, when a stage is open or searched, off screen, and on «Pausar giro» in Vista; reduced motion draws one
  still picture and hides the button. The light of a «Te toca» ring beats every 3.2 s on the same clock.
- **Choosing by name**: a stage's band is one link (the whole strip, 56 px) to `?etapa=N`: its list of company and position, ten
  rows and a fold «Ver N más» (`panorama.LISTED`, like `quadrant.LISTED`), searched over the whole stage without accents
  (`?q=`). A row is a link to the role's case by key (`/?carril=decidir|curso|despues&k=…&desde=panorama`), so no role is chosen
  by how near a finger lands. The case then replaces only the stage list: the funnel with its seven stages and every point stays, the role's own point is lit, and the case (the lane's own, with its actions and gates; `inicio_ui._only_case` picks the role of `k`, and `panorama_ui.lane(..., case=)` draws it) sits where the list was, on any session, under Panorama's own tab and frame (the week stays at the foot, the funnel is still, and the stage marked is where the role stands now, not the stage the link came from). A Por decidir case drawn there is the deck with `embedded`: its keys act only while the focus is in it, its bar stays in its place, and Escape in it goes back to the stage by pressing the strip's own «‹ Panorama» (it first closes an open question, and with a decision still being saved it waits for Hunter's answer like the link does), and once Hunter confirms a decision the page loads again with the funnel as it now is and Hunter's answer, still with its «Abrir ahora» (after a Postular) or «Retomar la preparación» (saved but not prepared) link to that role; Hunter's answer travels as its own receipt: the page reloads (or the held «‹ Panorama» link goes) with `dijo`, the decision's send id, and the server says that receipt once, in the destination's side column, with «Abrir ahora» or «Retomar la preparación»; nothing is copied into the browser, so it needs no tab storage, and another page (Ajustes, a later case) never shows it. If Hunter refuses, the person stays in the case with Hunter's reason. A later search's own five-second reload waits while a decision can still be undone (`window.hunterBusy`). The first-search card keeps a tinted button, also in its own refresh, while a case holds the filled one. The row's link ends in `#caso-lugar` so the case is in view on arrival. It starts with «‹ Panorama», the role's figure and where it stands (stage, place, state, origin, recommendation and score in words), «Cerrar» leads to the same row, and a posting that may be closed keeps its chip; on any session a key that is no longer in the lane's list shows a line with the way back and no role's actions (`_left_the_list`); the link goes back to the same
  stage, search and focused point (`foco`). On a phone the open stage's zoomed disc sits above its list; wider than 56 rem
  the list is beside the funnel. The colour legend's entries, in Vista, are links that highlight (`resalta`), and the closed
  menu names a highlight in force. Vista closes on Escape and on a press outside it, and a saved choice comes back with it closed. Coming back puts the keyboard on the row that was opened (open in the fold when it sits there); arrows move between rows and Escape returns to the stage. Opening a case builds the whole funnel again (every point, with one profile hash and one evaluation key shared by the roles in motion, as `core.queues` does) so that the funnel stays around it. Everything but the motion and these keys works
  without a script. Existing gates, the closure warning and the single filled button are those of the cases it opens (a case in the funnel leaves no other filled button on the page).
- Tests: `tests/test_panorama.py` (geometry, states, list, routes, contrast) and the journey in
  `tests/test_recorridos_browser.py` (140 invented roles, tapping by coordinates, both Lumbre jobs). Speed is measured with
  `tests/bench_screens.py` («Panorama»).

## Por decidir como mazo

Por decidir shows every role that waits for a decision, the new ones first, as a stack of cards
(`tooling/deck_ui.py`). Each card leads with the
title and the 44 px score square, then «empresa · lugar · modalidad · sueldo» as far as the posting gives them, two
lines of what the role does from the posting's own text, the reason with its caution and the chips (among them how long the
posting has been up, a warning from 30 days on or once its own site no longer publishes it: `expiry.status`), and «Ver por qué»
with the ruler, the six criteria, the adjustments and, when «El caso, listo» prepared one, the role's finished case (`caso_ui.block`, without an Aplicar of its own: the deck has Postular). Pay is the posting's published compensation field; failing
that, only one body amount that Hunter's salary reader finds, never several mentions. Drag or flick a card right to
Postular, left to Descartar, up for En 7 días; the three buttons and the arrow keys at page level (while no field has
focus) do the same, as do the letters A (Postular), D (Descartar) and G (guardar, the up swipe); after a pause the notice asks «¿Cuándo vuelve?» (3, 7, 14 or 27 days, sent as the lote's `vuelve` date), and a deck that starts empty says «Al día», and a trackpad's sideways scroll decides nothing. On the Mac each button shows its key; on the
phone a one-time hint replaces the
keyboard sentence. The exit, Deshacer and the card underneath move together, and `prefers-reduced-motion` turns the
movement off. Every decision goes to the existing `/disposicion` route; the deck, the case in Todas and the role page
(Vacante) send their decisions as one ordered list (`lote`, `Accept: application/json`), the server decides them one
after the other and answers with one short result per decision, and it keeps every gate: a role under the threshold
springs back until it has a confirmed referral and a one-line reason, a second role of a company already applied to
asks «Sí, postular también a esta», and a role that does not pass is refused; under either verdict the spring-back
also offers «Postular de todos modos» with its one-line reason. A decision waits 8 seconds: Deshacer (or
Z) brings back the newest waiting one, the notice offers «¿Por qué? (opcional)» with the five discard reasons after the
decision, and leaving the page sends what waits. A link to another page waits until every decision is registered and
stays on a refused one. Closing the page sends every decision not yet answered as one request, in the order chosen: of
two roles of one company, the first chosen is the one prepared, and none is decided twice. Quitting Hunter's own
window (Cmd+Q, with the window open or closed, a stop signal, or «Instalar y reiniciar») closes no page, so the window
asks the page to send them the same way and quits, or stops the server for the update, once the server has answered,
after 5 seconds at most. A failure after a decision is saved shows plain words and goes to the private search log,
never a path on screen. Without JavaScript the top card and the case are plain forms.

In the code: a decision exists from the gesture on (the card is marked `data-leaving` at once), waits the card's
`data-wait` (8 s, read when used) and joins one list, `pending`, of every decision not yet answered, in the order
chosen. Each entry of the `lote` names its role by the card's short `data-ref` (`deck_ui.ref`) and carries an `envio`
id; the list is kept as raw UTF-8, escaping only `%&+;`, so sixty decisions with the longest reason fit keepalive's
64 KiB (`test_closing_with_sixty_decisions_and_the_longest_reasons_fits_one_keepalive_request`). `decidir_ui.disposicion`
answers `{resultados: [{ok, mensaje, aviso}]}`, never a redirect; an `envio` it already answered, bound to the session
and the decision, gets its first answer back. While the page lives, one request at a time (not keepalive) carries the
due decisions from the front of the list; a same-site link makes all of them due. `pagehide` sends every decision not
yet answered, those on their way included, as one keepalive `lote`, and a page restored from the back-forward cache
reloads. A refusal brings the card back: `/?carril=decidir&k=<key>` deals that one card now, read by key and never
carried in the answer (an empty deck there means the role is no longer listed; a failed read says so apart).
`Ventana.deliverWaitingDecisions` calls the page's `hunterBeforeQuit`, which the deck, Todas' case and Vacante share,
before any quit or `apagarElServidor`.
