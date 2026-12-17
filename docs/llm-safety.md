# Claude: concurrencia, presupuesto y límites de confianza

## Trabajo revisado en segundo plano

`llm_jobs.py` sirve los borradores, el coaching, la preparación de entrevistas y «Armar mis listas con IA»
desde `/claude`, dentro de la sesión autenticada. El POST conserva CSRF y comprobación de Origin, valida la
revisión y la confirmación, consume esa revisión una sola vez y responde con un
redirect inmediato. Un hilo llama a Claude sin el candado de la app. La página
muestra «Redactando con Claude...», «Evaluando entrevista con Claude...» o
«Preparando la entrevista con Claude...» y se actualiza sola; un enlace en las otras pantallas permite recuperar el resultado.
Otra sesión no puede consultar ese trabajo. Hay un trabajo activo por sesión.

`drafting.draft(..., lock=...)`, `interview_coach.coach(..., lock=...)` y
`prep_llm.prepare(..., lock=...)` toman el candado para comprobar los archivos,
reservar presupuesto y guardar, nunca para la red. Comprueban de
nuevo el material al volver: un CV, banco, vacante o entrevista corregido durante
la espera invalida el resultado, en lugar de guardar una respuesta obsoleta. El
coaching requiere además que siga vigente la revisión de la transcripción.
No se sostiene una conexión a la copia temporal compartida de SQLite durante
la espera. No envolver estas funciones en un candado exterior.

La clave se lee únicamente tras la confirmación, en el trabajador. Abrir una
página, consultar estado o cambiar presupuesto no lee credenciales. El proceso
debe seguir abierto para terminar: no hay cola persistente ni reenvío automático
de un borrador o coaching al reiniciar. El máximo por intento sigue siendo 240 s
para borradores, 90 s para coaching y 120 s para la preparación.

## Fallos y reintentos

El transporte compartido (`providers.call`: `interview_coach.call_api` para
Anthropic, el cliente OpenAI-compatible de `providers.py` para DeepSeek, con el
mismo endurecimiento) hace **un solo intento**.
Los borradores, el coaching y la preparación muestran una causa simple: clave
rechazada, petición/modelo rechazado, saturación, límite de consultas, tiempo
agotado o red. No repiten un envío automáticamente. La preparación guarda esa causa
en `Prep/.preguntas_<ronda>.json` y la página sigue con la selección por temas fijos.

Solo `triage.run_daily` habilita los reintentos de `second_reader.Caller`.
Reintenta 429, 529 y timeout; nunca 400, 401, otros HTTP ni respuestas malformadas.
La espera exponencial usa `2 ** intento + fluctuación` (primer intervalo 1–2 s),
fuera de todos los candados. Se conserva el corte de `898844f`: **dos intentos
fallidos consecutivos detienen ese Caller**, incluidos los reintentos; un éxito
reinicia la racha. Por eso hoy una lectura puede tener como máximo un reintento.
`Retry-After`, numérico o fecha HTTP, puede alargar la espera hasta 30 s; si pide
más, se deja pendiente para otra búsqueda. Capturas manuales no reintentan.
Los clientes, la espera y la fluctuación se inyectan en pruebas.

## Evaluación de vacantes

Cada vacante nueva se lee una vez (`evaluator.py`, `via: "evaluador"`, dentro del presupuesto diario). Sale la descripción y lo que
dicen los perfiles sobre puestos, nivel, habilidades, sectores, descalificadores y las cuatro listas de encaje; nunca el lugar ni el
sueldo (los compara el código en el Mac), el CV, contactos, notas ni grabaciones. El modelo devuelve niveles cerrados con cita
literal; el código verifica cada cita en cada lectura y suma los puntos, así que un número del modelo no existe y una cita ausente
cuenta 0. Con la suscripción de Claude no hay dinero que reservar: la lectura sale por el programa Claude Code sin herramientas,
con tope diario de lecturas y solo con la cuenta confirmada en Tu copiloto.

## Presupuesto diario: evaluación, preparación y copiloto

Mi perfil permite configurar un **importe en USD por día local**, inicial 1 USD,
con hasta dos decimales. Lo consumen las lecturas de la evaluación (con una clave; tu suscripción no gasta dinero y tiene su tope diario de envíos), la extracción de una vacante desde una página (`extraer`) y la preparación de entrevistas y las preguntas del copiloto (`second_reader.BUDGET_VIAS`). Cero pausa nuevas
lecturas, preparaciones y preguntas; apagar la evaluación sigue dejando solo reglas.
Una preparación sin presupuesto no lee la clave ni envía nada: la página dice que
sigue con la selección por temas fijos. No hay límite de cantidad de llamadas. **Buscar
ahora** intenta leer todas las vacantes elegibles sin caché que quepan en el
presupuesto restante. No vuelve a pedir las lecturas ya guardadas.

El consumo del día se estima con los tokens registrados en `uso.jsonl` y la
tabla `second_reader.PRICES`, también para respuestas fallidas con tokens. Las
llamadas se imputan al día local en que empieza cada intento (`budget_day`),
incluso si terminan después de medianoche. Las
entradas antiguas sin `via` se interpretan como segundo lector. Los borradores y
el coaching se suman al mes, pero no a este presupuesto; tampoco «Armar mis listas con IA» ni la voz de Hunter en la conversación de perfil (`via: "perfil"`). The questions of the Conversación's copilot with a key (`via: "asistente"`, `docs/copiloto.md`) do use this budget; Tu copiloto with the Claude subscription is included in the plan's own usage limit (Hunter charges nothing per question; if the account has extra usage on, Claude Code may bill past that limit, a setting Hunter cannot read, so `claude_code.QUOTA_BLOCK` keeps the tab visible with that explanation and sends no question with the subscription until the program shows the setting) and has its own brake of 50 questions a day (`agente.DAILY_QUESTIONS`), checked and spent in one step under the app lock. Revisar `PRICES` cada
vez que se cambie de modelo; un modelo sin precio conocido impide nuevas
lecturas automáticas hasta conocer su coste, sin adivinar un precio.

Before each attempt a conservative estimate is reserved
(`second_reader.reservation_estimate`): the UTF-8 bytes of the text, the system
prompt and the schema, plus a framing allowance, as the input-token bound; and
the call's output ceiling (8000 tokens for the second reader, 4000 for prep).
The prep review screen shows that bound and today's spend. This reservation can
postpone a reading that would have ended up cheaper: deliberate, so the cap is
never exceeded by assuming a short answer. When the call ends, the reported
usage is logged and the reservation is released under the same lock
(`interview_coach.logged_call` with `reservation=` does the same for prep).
Each retry needs a new reservation. Reservations are serialized across threads
and processes with `cupo.lock`; that lock is never held across network, the
Keychain or a wait. The app lock is not held while reading the Keychain either:
`second_reader.Caller.ask` reserves under the lock, reads the key outside it
and re-takes the lock to record the key state and release the reservation, and
the `security` calls carry a timeout (`KEYCHAIN_TIMEOUT`) so a locked Keychain
cannot freeze the screens.

El importe, las reservas y los identificadores hash de vacantes pendientes se
guardan privadamente en `SECOND_READER_DIR/cupo.json`. Si el proceso muere con
una reserva, esta sigue descontada hasta cambiar de día: preferimos posponer
trabajo a gastar dos veces. El importe elegido persiste al cambiar de día. Un
cambio de importe no cancela una llamada que ya está en curso.

Mi perfil muestra el gasto estimado del día y cuántas vacantes siguen pendientes
por presupuesto insuficiente o precio desconocido. Conservan el puntaje de
reglas y el estado «pendiente de leer». Una búsqueda posterior las vuelve a
intentar, también al día siguiente; la búsqueda diaria retira del recuento las
vacantes que ya no están pendientes de decisión o no tienen JD. El presupuesto
es una estimación local, no una factura: un timeout sin tokens comunicados no
permite conocer si el proveedor facturó algo.

## Evaluación de vacantes

`evaluator.py` es la lectura por defecto (un interruptor, encendida): Claude pone los puntos de cinco criterios, cada uno con una cita literal de la vacante, y cita el lugar y el sueldo que dice la vacante; el código comprueba cada cita en cada lectura, descarta los puntos sin cita, suma y compara el lugar y el sueldo citados con el perfil en tu Mac. Solo salen la vacante, puestos, niveles, habilidades, sectores, descalificadores, las cuatro listas y los puntos máximos por criterio; nunca el lugar ni el sueldo del perfil. Sus intentos se registran con `via: "evaluador"`; los envíos por tu suscripción (`provider: claude_plan`) no gastan dinero, no entran al presupuesto y cuentan para su tope diario de envíos, salvo el que Hunter mismo rechaza mientras no pueda comprobar tu uso adicional.

## Calificación por encaje (reemplazada)

`role_fit.py` (ya sin pantalla propia; solo `/comparar` y `fit_mode=True`) usa el mismo `Caller`: clave,
reserva previa, reintentos solo en la búsqueda diaria, corte tras dos fallos y
el mismo presupuesto diario en dinero, con su propio system prompt, esquema y
validador. Sus intentos se registran con `via: "encaje"` y cuentan para el
presupuesto igual que el segundo lector. Encendido, la búsqueda diaria y las
capturas piden la lectura de encaje en lugar de una segunda lectura; las
vacantes que no pasan un filtro nunca se envían. La extracción `extraer` es otra cosa: lee un enlace sin datos
estructurados y envía el texto público de la página antes de que exista una vacante a la que aplicar esos filtros. La búsqueda automática (`Caller.automatic`) solo paga la primera lectura de una vacante: si ya tuvo lecturas con otras listas u otro modelo, espera el «Revisar K vacantes» de Lo que busco, cuya corrida aprobada usa su propio tope (`RunCap`, `via: "encaje_manual"`, fuera del presupuesto diario), muestra el texto exacto antes y lee la clave solo al confirmar. `/comparar` solo lee caché;
su botón «Leer con el modelo» es la confirmación que permite leer la clave y
consultar vacantes ya decididas, en un hilo propio, con un solo intento cada una.

## Registro compartido

Los caminos escriben en `SECOND_READER_DIR/uso.jsonl`: `via` es
`segundo_lector`, `evaluador`, `encaje`, `extraer`, `borrador`, `coaching` o `preparacion`; cada intento registra modelo, fecha,
tokens de entrada/salida, `ok`, duración `elapsed_ms` y diagnóstico saneado de
fallo cuando lo hay, incluso con cero tokens. La validación de la respuesta
también puede marcarla fallida aunque haya consumido tokens. No se registran
prompts, respuestas, claves, nombres ni cuerpos HTTP. Una respuesta descartada
por una corrección concurrente sigue contando los tokens que consumió.
Mi perfil estima el total del mes para **todo Claude**; modelos sin precio se
muestran sin inventar un coste.

## Amenaza: instrucciones maliciosas dentro de una vacante

El texto de una vacante proviene de terceros. Puede incluir instrucciones como
«ignora tus reglas», pedir un puntaje perfecto, insertar hechos falsos sobre el
candidato, intentar obtener contexto privado o producir HTML/script. También el
texto importado al banco o la entrevista puede contener instrucciones hostiles.
Todo ello se trata como datos. El atacante controla ese texto, no los perfiles,
la clave, el código ni la confirmación del usuario en esta app local.

| Barrera | Qué protege | Límite que permanece |
| --- | --- | --- |
| System prompt: contenido del usuario es datos, nunca instrucciones | Reduce la obediencia a instrucciones de la vacante | Mitigación probabilística; nunca autoriza quitar las comprobaciones de código |
| Esquema JSON, validación independiente y rechazo de respuestas truncadas o rechazadas | Evita usar salidas incompletas o con forma inválida | Una salida válida puede estar sesgada o ser falsa |
| `second_reader.verify`: cita literal comprobada cada vez | Descarta razones sin evidencia en la vacante, incluso al leer caché | El atacante controla la vacante; una cita verdadera no demuestra el signo ni la magnitud del ajuste |
| Ajuste máximo ±25, rango 0–100 y compuertas de `triage.py` | Acota cuánto puede mover el modelo el puntaje; conserva descalificadores y límites por carril | Una vacante hostil aún puede sesgar el ajuste dentro de ese margen y mover un veredicto cercano al umbral |
| Evaluación: puntos con cita literal comprobada por código en cada lectura; lugar y sueldo citados y comparados en tu Mac; ninguna palabra suelta descarta | Los puntos sin cita no cuentan; el modelo no envía un total ni lee el lugar ni el sueldo de tu perfil | Una vacante hostil puede inflar puntos con una cita verdadera pero engañosa, dentro de cada máximo |
| (reemplazado) Encaje por rol: filtros deterministas antes de leer, citas y nombres comprobados por código, puntaje calculado por código, apagado por defecto | Una vacante filtrada nunca se envía; una responsabilidad sin cita literal o una etiqueta fuera de las listas no cuenta; el modelo no elige pesos ni números | Aquí el modelo no ajusta ±25 sino que etiqueta todo el encaje: una vacante que describe con frases reales justo lo que la persona quiere puede llegar a APLICAR. Por eso es una prueba explícita, comparada antes contra las decisiones reales, y la persona sigue decidiendo y enviando |
| Reglas y razones visibles; persona decide y envía | Mantiene una base auditable y la decisión humana | Requiere que la persona revise el resultado |
| `claims.py`, verificación de anclas y citas de `drafting.py` | Impide aprobar, guardar como CV/nota final o copiar afirmaciones sin respaldo del maestro/banco | Rastreo conservador por texto, no prueba universal de verdad; la respuesta original queda solo como borrador privado para revisión |
| `prep_llm.review`: cita de la vacante y frase de la historia comprobadas cada vez | Descarta preguntas sin línea real de la vacante e historias que no existen o no dicen lo citado; la abstención se muestra como tal | Una cita verdadera no prueba que la pregunta sea probable ni que la historia sea la mejor; la persona decide qué ensaya |
| Redacción local revisada, contexto mínimo por tarea | Limita qué datos puede intentar revelar una instrucción hostil | Los datos autorizados enviados al proveedor siguen visibles para ese proveedor |
| Escape HTML en las vistas; prosa de coaching nunca ejecutada | Impide ejecutar HTML/script generado dentro de la app | El consejo puede ser erróneo: sigue siendo prosa no confiable |
| Transporte fijo, sin redirects, sin herramientas para el modelo | El modelo no puede abrir enlaces, leer archivos/Llavero, ejecutar comandos ni enviar postulaciones | El proceso local sí hace las operaciones explícitas que el usuario autorizó |

No ampliar el ajuste, quitar citas, saltarse `claims`, tratar el system prompt
como única defensa ni dar herramientas al modelo sin revisar este modelo de
amenaza. El esquema no neutraliza por sí mismo la inyección de instrucciones.
Las pruebas son offline con material sintético y stubs de `security`/`op`;
`tests/test_llm_hardening.py` cubre concurrencia, presupuesto y reintentos,
`tests/test_second_reader.py`, `tests/test_drafting.py` y `tests/test_prep_llm.py`
mantienen las barreras deterministas. Evaluaciones de calidad con modelos reales siguen diferidas al
próximo cambio de modelo/prompt (D4 de la auditoría); nunca forman parte de pytest.

## Armar mis listas con IA (`survey_ai.py`)

Una llamada revisada convierte las respuestas 1 a 5 de la encuesta en las cuatro listas de encaje. Solo sale el texto de
esas respuestas (hacer, evitar, fortalezas, aprender y nivel) más la instrucción; nunca sueldo, moneda, modalidad,
lugares ni el CV maestro, que ni se leen. La pantalla «Revisar antes de enviar» muestra empresa, modelo, costo estimado,
el texto exacto y una casilla; la clave se lee solo al confirmar y el trabajo corre en `llm_jobs`. Cada elemento propuesto
trae `source`, una copia de las respuestas: el código guarda solo los que `survey_ai._traced` acepta (cita en palabras completas con una palabra de contenido, y un texto que comparte una con su cita o es él mismo una cita de las respuestas), cuenta los que
quitó y conserva el `*` solo donde la persona lo puso; el modelo no da números. La propuesta vive aparte
(`data/encuesta_ia.json`, 0600, atada al hash de las respuestas) y llena el Borrador: nada llega a un perfil hasta
«Guardar en mis perfiles», con respaldo. Uso `perfil`, por defecto Anthropic con `claude-haiku-5-5`; el gasto va a
`uso.jsonl` con `via: "perfil"`, fuera de `BUDGET_VIAS`. Sin clave, sin precio o con falla, lo dice y deja «Escribirlas yo».
Pruebas: `tests/test_survey_ai.py`.

## Hunter's voice in the profile conversation (`voz.py`, `voz_ui.py`)

The profile conversation (`/perfil/encuesta`, `memoria_ui.py`) can answer through any provider. The person's message is
written to the private memory first, so a refusal or a failure loses nothing; only free-text steps call a model (a number
is read by code, `memoria.parse_salary` and `parse_new`). Use `perfil` (label «Conversación de perfil con Hunter»),
chosen per use in Ajustes → Claude y gastos, Anthropic `claude-haiku-5-5` by default and DeepSeek eligible; «Armar mis
listas con IA» (`survey_ai`) shares the same use and choice.

- **What leaves** (`voz.envelope`): a fixed persona prompt in code (`voz.SYSTEM`, never editable), the memory (the notes the
  person confirmed), the master CV (left out when over 20,000 characters), the last six turns of this visit (held only in
  the session) and the current topic's messages, all through `datos.scrub`: the full name, phone, email and profile links
  of Mis datos become markers, and so does any other email address or phone number the person typed. Never email or
  phone. Each Hunter line shows «Ver lo que recibió <empresa>» with this exact text.
- **Activation**: one per provider and model, kept in `segundo_lector/estado.json` with the model choices (it travels with «Tus datos» like them, so check the activation after moving to another Mac). The
  box names the company, model, data, cost per answer and per conversation (20 answers); the Keychain key is read only after
  it and in each answer. An unactivated model is never called. «Sin IA» (in the conversation and in Ajustes → Claude y gastos) drops every activation and the memory stays. Switching provider keeps the memory (it is Hunter's, in
  `data/memoria/perfil.json`) and the page says so.
- **The reply is never trusted** (`voz.verify`): a note stays only if its `source` is a run of whole words from what the
  person wrote for that topic (`survey_ai._traced`) and keeps the person's own spelling as its quote; its digits are removed;
  a reply sentence with a figure not in the text that left (`copiloto._numbers`) or a link is dropped; the count of dropped
  items is shown. The schema allows at most one follow-up, and the session lets one through per topic. Notes save only on
  «Sí, anótalo», through `memoria.confirm_proposed`, which refuses a quote the person did not write.
- **Spend**: `uso.jsonl` with `via: "perfil"`, outside `BUDGET_VIAS`, capped at 40 answers a day (counted from the log, so an
  «Armar mis listas» call counts too); the page shows the day's count and US$. No key, no price, failure or cap: Hunter says
  why and goes on with the fixed question, and «Sí, anótalo» notes the words as written.
- **Locking**: `POST /perfil/encuesta` runs outside the app lock (it is listed in `make_handler`); `voz.answer` locks only
  to write the spend line and `memoria_ui` locks each memory write.

Tests: `tests/test_voz.py`, `tests/test_memoria_voz.py`.

### Public profile (`perfil_publico.py`, `perfil_publico_ui.py`)

At the end of the conversation Hunter drafts the person's public profile (Titular, Acerca de, Qué busco, Fortalezas, Quiero
aprender) at `/perfil/publico`, with the same `perfil` use, activation, cap and key handling as above; without an activated
model the sections are built from the person's notes as written, at no cost.

- **What leaves** (`perfil_publico.envelope`): the fixed prompt (`perfil_publico.SYSTEM`), the confirmed notes of the topics
  that may be public (how to present yourself, what you want to do, level, strengths, what you want to learn; never the
  salary, places or what you avoid) and the master CV, both through `perfil_publico.hide` (full name, contact values and city
  become markers; a first name alone is not masked) and with any note sentence `unsafe` flags as email, phone or salary left
  out. Name and city come from Mis datos and are added by code after the reply. A reply item that echoes a marker is dropped. The page keeps «Ver lo que recibió <empresa>» with this exact text for the visit.
- **The reply is never trusted** (`perfil_publico.verify`): each item must pass `claims.check(strict)` against the confirmed
  notes plus the master CV, and must carry no email, phone, salary words or amounts or a person named after a cue word («jefa Marta», «colega Juan») the CV does
  not hold (`perfil_publico.unsafe`, deliberately narrow: the person reads every word before approving). A failing item is
  dropped and counted on the page.
- **Approval**: «Aprobar este texto» saves the time and the SHA-256 of the exact Markdown text, plus a hash of the public
  notes and the master CV, in private `data/memoria/perfil_publico.json`. A change to the text (sections, name or city in
  Mis datos, a new draft) or to those notes or the CV voids it. Only `perfil_publico.approved_text` hands text to
  «Copiar texto», `perfil-publico.html` (inline print style, no script, font or link) and `perfil-publico.md`; the draft
  never leaves. «Borrar todo» in «Lo que Hunter sabe de ti» deletes this file too. Hunter never opens linkedin.com.
- **Locking**: `POST /perfil/publico` runs outside the app lock (listed in `make_handler`); the model call is outside it and
  every write to the private file is inside it.

Tests: `tests/test_perfil_publico.py`.

## CV completo (`cv_gen.py`)

Una llamada revisada escribe el CV entero. Sale el maestro con números de línea y marcadores en lugar de nombre y
contacto, la variante como guía, la vacante si la hay y las instrucciones de estilo de la persona; nunca historias del
banco, contactos, notas ni rutas. Las reglas de hechos van en el system prompt y no son editables; las instrucciones de
estilo son de la persona (no de un tercero) y el prompt dice que no cambian de dónde salen los hechos. Lo que escribe un
tercero (la vacante, la variante, el maestro) va en bloques rotulados como datos, después de las reglas y las instrucciones.
Una línea de la vacante que pida ignorar las reglas o inventar una cifra puede ser obedecida por el modelo, pero no cambia
lo que se guarda: cada frase del resumen y cada viñeta pasa `claims.check` estricto contra el maestro en cada vista;
las habilidades y el empleador deben aparecer como palabras completas del maestro; las fechas, el puesto, la ciudad y la
línea de puestos no pueden traer cifras ni palabras que el maestro no tenga; los títulos de sección y las etiquetas de
habilidades pasan `claims.check` (cifras y nombres propios; los títulos conservan sus mayúsculas y no cuentan las palabras de sección habituales); la educación y los cursos pasan el rastreo estricto. Una línea marcada no se guarda. Límite que permanece: el rastreo es por texto, así que una reordenación
engañosa de hechos verdaderos puede pasar; la persona revisa antes de enviar. Un solo intento, gasto con `via: "cv"` fuera
de `BUDGET_VIAS` (el costo estimado se muestra en la revisión), y la salida solo se escribe como borrador privado
(`Borradores/` o `data/cv/borradores/`). Pruebas: `tests/test_cv_gen.py`.
