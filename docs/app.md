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

## Pantallas

La navegación sigue los momentos de la búsqueda: cuatro pestañas, **Cómo va ·
Decidir · En curso · Biblioteca**. En el escritorio van en una barra lateral con
**＋ Mandar vacante** arriba y **⚙︎ Ajustes** abajo; en el teléfono, abajo, con
＋ y ⚙︎ en la barra de arriba. ＋ abre una hoja con el formulario de Mandar
vacante (sin JavaScript, abre su pantalla). Cada pantalla vive dentro de un
momento (`ui_base.SECTION`): Mi embudo en Cómo va, Entrevistas en En curso, Por
completar en Decidir como pestaña «Sin descripción», Mi banco, Documentos y Mis
contactos en Biblioteca (Historias · CV · Contactos), y Mi perfil, Fuentes y Mis
datos para postular en Ajustes.

| Pantalla | Qué hace |
|---|---|
| **Cómo va** | El inicio cuenta cómo va la búsqueda, no una lista de pendientes: una frase de tu semana (lo que mandaste y quién te llamó, sin contar lo que la app cerró o devolvió sola, `workflow.AUTOMATIC`); la **próxima entrevista** de los siete días siguientes con su hora relativa y «Preparar» como único botón lleno (en los dos días después, si falta el resumen, «¿Cómo te fue?»); dos paneles a un lado (debajo en el teléfono, `panels_html.py`), que solo muestran cuentas que ya existen: **Hoy, Hunter** (vacantes nuevas desde ayer, un número sin títulos que llega a cero al decidir, `ui_base.is_new`; y las que la app cerró sola desde ayer, solo si hay) y **En curso** (las que pasaron su plazo, las que esperan a tiempo y la hora de la próxima entrevista, de `workflow.clock`); y una cifra en una frase, «14 de 44 llegan a primera llamada (32 %)», con ocho semanas por semana en que postulaste (`funnel_metrics.screen_by_week`) y el enlace a Mi embudo. El domingo, la carta llega al inicio. Debajo, **Tu copiloto**: tarjetas sin modelo (por decidir, referencias confirmadas, atoradas, entrevistas próximas) y una línea para preguntar con un sobre sin nombres de personas (`docs/copiloto.md`). |
| **Decidir** | Cuatro pestañas: **Nuevas** (llegaron desde ayer, la vista por omisión), **Todas**, **Mapa** y **Sin descripción** (ver «Decidir por empresa y el mapa»); Nuevas y Todas van de mayor a menor puntaje, sin límite diario, y las que mandaste tú y no pasan esperan en su propio grupo al final. Cada vacante es una **tarjeta corta**: puntaje, título, una línea de por qué encaja (y el «Ojo» más flojo), a quién conoces y botones teñidos. El título abre **el caso completo** (`?caso=`): una hoja en el teléfono y el panel de detalle junto a la lista en el escritorio (Esc o Cerrar vuelven), con el desglose, la variante, los contactos y el único botón lleno. La lista termina con calma: «Viste las N nuevas. Lo demás puede esperar.» *Postular* → `To Apply` y abre la vacante: solo al confirmar **¿La enviaste? → Sí, hoy** queda `Applied`. Entre 60 y 74 puntos el botón es **Pedir referencia**; con la referencia confirmada, *Postular con referencia* se hace desde el caso con una razón de una línea, que sale en la carta del domingo; los descalificadores duros nunca se saltan. *En 7 días* → `Hold`: regresa a la semana; una segunda pausa se archiva al vencer. *Descartar* → `Skipped`, con razón opcional en el caso. |
| **En curso** | Etapas con un toque: Postulada → Primera llamada → Técnica → Final → Oferta → Cerrada. Cada etapa registra su fecha sin cambiar la fecha de descubrimiento. Una página autenticada actualiza los relojes bajo el candado de la app: plazo de 10 días hábiles para la postulación, 5 días naturales por ronda de entrevista y oferta, 2 para preparar. Después del plazo aparece «Toca un empujón». Una entrevista agendada en Preparar (`prep.agenda`) para la ronda actual reinicia el reloj en su fecha: antes de ella y durante los 5 días siguientes nunca está atorada, y en la vacante el botón principal es «Preparar entrevista» antes de la hora y «¿Cómo te fue?» después («Pasé a…» y Cerrar quedan en un menú). Tras postular, la vacante ya no abre con el puntaje. A los 30 días naturales en la misma etapa (o desde la entrevista agendada), las postuladas y entrevistas pasan a `Ghosted`; las ofertas y los borradores no se cierran solos. No detecta respuestas del correo. La lista muestra solo lo vivo, con «Próximas entrevistas» primero (las agendadas, de la más cercana a la más lejana); «En pausa» y «Cerradas» quedan plegadas al final, una línea por vacante. Las transcripciones por evaluar aparecen arriba como aviso plegado. |
| **Decidir · Sin descripción** | Vacantes sin descripción (`/por-completar` redirige aquí). *Abrir en LinkedIn ↗* la abre en **tu** navegador; pegas la descripción y se califica en ese momento. Caducan a los cinco días sin descripción al visitar la app. La app nunca abre LinkedIn por su cuenta. |
| **Vacante** | Puntaje, perfil ganador, CV por perfil/carril y bitácora. El puntaje de reglas, el ajuste del segundo lector (Claude) y sus razones, cada una con su cita de la vacante, se ven por separado (`docs/rubric.md`). *Postular* prepara una carpeta privada con la variante y la nota desde plantilla. Descargas los archivos, completas la nota y pulsas *Abrir página oficial* para enviarla tú. Si falta el CV, indica cuál agregar; volver a preparar conserva tus ediciones. Detalles: `docs/cv-variants.md`. |
| **Mis datos** | Desde Ajustes → Mis datos: nombre, contacto, enlaces, autorización de trabajo y preaviso, las preguntas que el prellenado te dejó y tus respuestas guardadas, la caja *En tus CV* (cada marcador como `[phone]` de `data/cv` y si tiene dato; Hunter lo cambia por tu dato al imprimir el PDF y el Word, sin tocar tus archivos; con dato vacío quita el marcador y su separador; un marcador desconocido como `[N]` se queda y se avisa con archivo y línea; al guardar se reimprimen solo los PDF cuyo dato cambió) y el emparejamiento de la extensión de Chrome que llena formularios de Greenhouse, Lever y Ashby sin pulsar Enviar (`docs/prellenado.md`). Tras **Sí, hoy**, la vacante ofrece guardar como copia enviada el PDF que subió. |
| **Mandar vacante** | Pegado de enlace/texto, marcador del navegador y correos de ti para ti con asunto «Vacante». Siempre visibles aparte con su chip; respetan la compuerta para postular. |
| **Documentos** | Por vacante (solo las que tienen postulación preparada o PDFs enviados; las cerradas, plegadas aparte), variantes y maestro. Una línea por documento con **Abrir PDF** primero, luego el editable; marca PDFs desactualizados con **Regenerar PDF**. Previsualiza texto y abre Finder. Guarda copias de los PDFs enviados sin sobrescribir versiones; compara el editable con su variante. |
| **Mis contactos** | El mapa de referidos: una fila por empresa con vacante abierta, quién conoces ahí (CSV más tu lista manual), a quién pedir la intro, en qué quedó cada petición y el botón *Pedir intro*. La memoria («ya le pediste hace N días», «te refirió antes») usa una huella irreversible del contacto; los nombres nunca se guardan. Sin metas ni contadores. Las cuentas viven en `tooling/referrals.py`. |
| **Mi embudo** | Carta del domingo con tasas por carril y semana, con referencia confirmada al postular o sin ella, razones de descarte, las razones de las postulaciones bajo el umbral con referencia y una sugerencia. Permite elegir un domingo anterior. Debajo está el estado actual del embudo. Las cuentas viven en `tooling/funnel_metrics.py`. |
| **Lo que busco** | `/perfil`: una página corta con un solo Guardar. Títulos, habilidades, ubicaciones y sueldo; los demás criterios se despliegan en Afinar la calificación. Conserva una copia anterior al guardar. **Crea tu perfil de valor con IA**: una caja que abre la página con su estado (solo reglas, o encaje encendido con N lecturas) y una línea en Cómo va mientras el encaje esté apagado o ningún perfil tenga listas (`survey.value_state`). Tres pasos: 1 Encuesta (`/perfil/encuesta`), 2 Borrador (`/perfil/borrador`), 3 La IA lee tus vacantes (`/perfil/valor`, el mismo interruptor del encaje y «Revisar K vacantes» con su pantalla de permiso; releer tras cambiar listas siempre pregunta). «Escribir las listas yo» sigue en la caja y en el paso 3. Pasos 1 y 2: siete preguntas guardadas en `data/encuesta.json` (privado, solo en la Mac) y un borrador armado por código local (sin modelo ni red, salvo que la persona pida «Armar mis listas con IA»): las cuatro listas de encaje, el % de novedad y cambios propuestos a lugar, sueldo mínimo y nivel, cada uno con su casilla. En el paso 2, «Armar mis listas con IA» (junto a «Escribirlas yo») abre «Revisar antes de enviar» y, tras confirmar, un trabajo de `llm_jobs` propone las listas desde las respuestas 1 a 5 (`survey_ai.py`, uso `perfil` en Claude y gastos; ver `docs/llm-safety.md`); llenan el Borrador y no se guarda nada hasta *Guardar en mis perfiles*. *Guardar en mis perfiles* escribe solo en los perfiles marcados y conserva la copia anterior en `.backups/`. |
| **Claude y gastos** | Ajustes → Claude y gastos: segundo lector, presupuesto diario en centavos de dólar, gasto estimado, opciones por uso y claves en el Llavero. Cada opción dice qué empresa recibe los datos. |
| **Laboratorio** | Oculto por defecto; Opciones de prueba en Ajustes permite mostrarlo sin cambiar el interruptor de encaje. Solo enlaza a Comparar (el interruptor, las listas y «Revisar vacantes» están en Lo que busco › Encaje por rol). Comparar muestra 12 vacantes por página, con filas legibles en el teléfono; solo su botón de lectura consulta vacantes ya decididas. |
| **Fuentes** | Empresas objetivo, conexión de Gmail, conexiones y alertas pegadas. *Agregar una empresa* recibe el enlace de su página de empleo, reconoce el sistema y muestra cuántas vacantes traería con tus filtros antes de guardar; si no la puede leer, lo dice y ofrece *Mandar vacante*. Cada empresa muestra su última lectura, cuántas vacantes trajo o su falla en palabras simples, y abre sus filtros (ciudades, puestos que sí y que no, otros nombres) y *Quitar* (`docs/discovery.md`, «Adding a source by link»). *Buscar ahora* ejecuta el ciclo completo. El interruptor **Buscar cada mañana a las 6:30** instala y activa un horario de launchd solo cuando lo pulsas; apagarlo descarga el horario y elimina su plist. Si launchd falla, la app muestra el error y conserva un estado recuperable. |
| **Ajustes** | Lo que busco · Claude y gastos · Mis datos · Fuentes y conexiones · Teléfono · Laboratorio (solo cuando se muestra). **Apagar Hunter** aparece solo en la Mac, pide confirmación y recibe 403 desde el teléfono. |

La vacante en preparación guía **Postular en 3 pasos**: CV listo → Abre y llena → ¿La enviaste? Solo Sí, hoy registra el envío. La extensión forma parte del segundo paso; la persona revisa y envía. Las reglas por palabras clave, la descripción, los documentos y el historial se despliegan sin competir con la acción de la etapa. Medición antes/después y procedimiento: [UX review 2](ux-review-2.md).

## Decidir por empresa y el mapa

`tooling/grouping.py` y `tooling/quadrant.py` (2026-12-02). Solo cambian cómo se
presenta la lista; ningún puntaje ni compuerta cambia.

- **Nuevas** nunca muestra dos vacantes seguidas de la misma empresa: va de mayor
  a menor puntaje tomando cada vez la mejor de otra empresa; cuando solo queda una
  empresa, el resto se dobla en «Más de <empresa> · N».
- **Todas** tiene un solo control, «Agrupar por»: **Empresa** (por omisión; una
  tarjeta con la mejor vacante arriba, «<empresa> · N vacantes · la mejor: …», y
  «Ver N otras» para el resto), Tipo de puesto (el perfil ganador), Remoto o ciudad,
  Nivel (por palabras del título) y Fuente.
- **Misma empresa.** Una empresa cuenta como «ya postulaste» si tienes ahí una
  vacante preparándose o en curso, o una enviada dentro de la ventana de Ajustes
  (90 días por omisión; 0 = solo las que siguen en curso; guardada en
  `data/misma_empresa.json`, `SAME_COMPANY_STATE`). Sus otras vacantes esperan
  dobladas en «Misma empresa donde ya postulaste», con la etiqueta «Ya postulaste
  aquí: <rol>, <fecha>» («Ya elegiste postular aquí» mientras se prepara). Antes
  de *Postular* a una de ellas, el caso y la vacante dicen cuál fue la otra y piden
  marcar «Sí, postular también a esta»; el servidor lo vuelve a comprobar. Es un
  aviso, nunca un bloqueo. Las empresas se comparan por nombre normalizado
  (mayúsculas, acentos, puntuación y sufijos legales como Inc. o S.A. de C.V.), no
  por parecido: «Amazon Web Services» y «Amazon» son dos empresas.
- **Mapa.** Las mismas vacantes de Todas en cuatro cuadrantes. X = encaje con el
  rol: las partes rol y fortalezas del encaje por rol, combinadas con los pesos del
  perfil. Y = la parte de aprendizaje. Ambas de 0 a 100, y **solo** de una lectura
  de encaje verificada: las demás no aparecen y la página dice cuántas faltan (con
  el encaje por rol apagado, el mapa lo explica y manda a la lista). Las líneas van
  en **50**, la mitad de cada escala, no en las medianas, para que una vacante no
  cambie de cuadrante cuando llegan o se van otras. Cuadrantes: «Ve por ella»
  (arriba derecha), «Buena, sin crecer», «Apuesta de aprendizaje», «Déjala pasar».
  Tamaño = sueldo publicado (punto medio) entre el mínimo del perfil ganador, como
  lo compara el filtro de sueldo; punto chico si falta. Color = recomendación;
  gris si ya postulaste en esa empresa. Anillo = conoces a alguien ahí o pediste
  referencia. Cada punto es un enlace de 44 px al caso; debajo, la misma lista por
  cuadrante es la alternativa en texto. Solo las tres mejores llevan nombre.

## Mandar una vacante que encontraste tú

En **Mandar vacante** pega un enlace o la descripción, completa puesto y empresa
si faltan y pulsa **Calificar**. El marcador **★ Mandar a Hunter** se
arrastra desde esa pantalla a la barra de marcadores: abre la app con enlace y
título precargados. Requiere que tu navegador tenga su propia sesión: con la ventana de Hunter, pulsa
**Abrir Hunter en mi navegador** en esa misma pantalla (solo en la Mac; es un enlace
de un solo uso, aparte del del icono, y el teléfono emparejado no lo ve). El marcador no
guarda ni califica nada hasta pulsar el botón de la app.

Un enlace que no es de LinkedIn se lee completo: sigue hasta 3 redirecciones públicas, usa el lector
de Greenhouse, Lever, Ashby, Amazon, Google, Microsoft, Workday, Teamtailor, BambooHR o Eightfold si
el enlace es de uno, o los datos estructurados de la página. Sin ellos, el modelo de calificación
señala puesto, empresa, lugar y el inicio y el fin de la descripción (`page_extract.py`) y Hunter
solo acepta lo que está tal cual en la página. Si falta algo, el formulario se reabre con lo que sí
encontró; una página que solo existe con JavaScript pide pegar la descripción. Leer el enlace, la
extracción y la lectura del modelo corren en segundo plano: el formulario responde al instante. La
extracción envía al modelo el texto visible de esa página pública y gasta del presupuesto diario.

**Bienvenida en tres pasos.** 1) Tu CV o un ejemplo: «Elegir mi CV…» abre el selector de archivos
de la Mac (también se arrastra); el archivo (PDF, DOCX, Markdown o TXT, hasta 8 MB) viaja solo a
Hunter en `127.0.0.1`, se lee y se borra. 2) Dónde buscas. 3) Revisa la propuesta y «Crear perfil y
buscar», que corre la primera búsqueda y lleva a Cómo va. Hunter propone puestos, habilidades y
país/ciudad con reglas fijas y sin ninguna IA; no se guarda nada hasta «Crear perfil» y tu CV
maestro (`data/cv/maestro.md`) no se toca. Un PDF se lee con `pdftotext` si está, y si no con el
lector de la propia Mac. Durante la Bienvenida no se ven las cuatro secciones de navegación.
Lo que busco usa las mismas palabras (puestos con su importancia, rango y sueldo mínimo, palabras
que descartan una vacante) y deja los pesos finos en «Afinar la calificación».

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

Las que mandas tú aparecen en **Decidir**, aunque fallen la compuerta.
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
Compartir desde el teléfono depende del acceso del punto 12. El paso CLI de
correo forma parte de `daily.sh`; junto a la app, ejecútalo exclusivamente por
`scheduled_daily.py`, que mantiene el candado durante todo el ciclo.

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

En **Documentos → vacante**, **Guardar el PDF que enviaste** acepta CV o carta
(hasta 650 KB, requiere JavaScript). El archivo se guarda como copia enviada
(`…_enviado.pdf`, para no chocar con el PDF generado); otra versión recibe
`_v2` y las anteriores quedan intactas. Una repetición
idéntica reutiliza su recibo. Guardar una copia no confirma una postulación ni
envía nada. **Comparar con la variante** muestra diferencias de texto, y tú
registras evidencia y verificación en `CV/cambios.md`. No declara verificadas
afirmaciones del CV.

**Maestro** y **Variantes** leen `data/cv/maestro.md` y `data/cv/variantes/`,
incluidas notas de precisión. `data/cv-variants/` sigue funcionando como fuente
anterior. Maestro lista también `maestro.pdf` con vista en el navegador y
descarga, y avisa cuando un `.md` es más nuevo que su `.pdf`. **Regenerar PDF**
rehace `maestro.pdf` y el PDF de cada variante que tenga `.md` hermano con
Chrome en modo headless, o con el WebKit de la ventana de Hunter si no hay Chrome
(`busqueda --pdf`; Markdown mínimo: encabezados, viñetas, negritas y cursivas;
sin dependencias nuevas); nunca toca un PDF sin su `.md`. Sin ninguno de los
dos, el botón lo explica y no falla. **Abrir en Finder** solo abre la
carpeta elegida, desde un formulario de la sesión. La app no mueve originales
ni grabaciones.

## A quién conoces en cada empresa

En LinkedIn, pide la exportación oficial: **Configuración → Privacidad de datos
→ Obtener una copia de tus datos → Conexiones**. Extrae `Connections.csv` y
elígelo en **Fuentes** o en **Contactos** («Elegir Connections.csv…», o arrástralo): Hunter lo
revisa y lo guarda en `data/linkedin/Connections.csv` dentro de este repo (privado, ignorado por
git); también puedes dejarlo ahí a mano. **Fuentes** muestra cuántas conexiones pudo leer o avisa
si el archivo es inválido. No necesitas reiniciar la app.

Las tarjetas de **Hoy** y la pantalla **Vacante**, incluso sin descripción,
muestran los contactos de esa empresa y sus puestos. Primero se sugiere un
puesto con palabras de la vacante; después, alguien de selección. La petición
propuesta sirve para pedir referencia o contacto con quien lleva la contratación;
la app no envía mensajes ni sabe quién es el hiring manager. Confirma que la
persona siga en la empresa: el CSV es una fotografía de cuando lo exportaste.

El cruce ignora acentos, mayúsculas y formas legales; los **otros nombres de
empresa** en Fuentes (`aliases` en `data/targets.yaml`) cubren otras variantes.
No usa coincidencias parciales y un alias compartido por dos empresas no aporta
contactos. Un contacto disponible activa el ajuste `warm_path_bonus`, sujeto
a su compuerta habitual; no equivale a una referencia confirmada. Los mismos
contactos alimentan ambos perfiles y la calificación diaria.

Solo se conservan en memoria nombre, empresa y puesto para mostrarlos localmente;
correos y URLs de perfil se descartan al leer. Los nombres no se copian a la base,
bitácoras ni reportes. Sustituye el CSV para actualizarlo o retíralo para dejar de
usarlo: el siguiente cálculo ya refleja el cambio. No se consulta LinkedIn.

**Mis contactos** junta el mapa por empresa: tus objetivos y las empresas del
embudo con vacante abierta, los contactos del CSV más una lista manual opcional
(`data/contactos.yaml`, gente que no está en LinkedIn, con `name`, `company` y
`position` por persona), la mejor persona a quien pedir y el estado de cada
petición. Si el CSV tiene más de 90 días, avisa para que lo vuelvas a exportar.
Para acordarse de a quién pediste sin guardar nombres, cada petición guarda una
**huella** irreversible (un resumen SHA-256 recortado de nombre + empresa,
`referrals.fingerprint`): así el mapa puede decir «ya le pediste hace 3 días» o
«te refirió antes» sin que ningún nombre toque la base.

### Por enviar

`/por-enviar` (En curso → Por enviar, `por_enviar_ui.py`) lista las vacantes en etapas de
`prefill.PREPARING`, es decir, las que ya pasaron la compuerta o tienen una referencia confirmada.
Cada fila dice el estado de los **Borradores** (sin borrador, redactando, por revisar con el número de
afirmaciones sin respaldo, aprobado), del **Formulario** (el sistema y el último recibo de
`.prellenado.json`: cuántos campos llenó y cuántos faltan) y los **Conocidos** (personas del
`Connections.csv` y de `data/contactos.yaml` en esa empresa).

**Redactar las N** abre una sola pantalla de revisión: tu CV maestro y las historias del banco una vez,
la descripción y la variante de cada vacante, la empresa que recibe y el costo estimado
(`providers.USES["borradores"]` × N). Al confirmar se lee el Llavero una vez y los borradores corren uno
tras otro (`llm_jobs.Jobs.start(after=...)`) con `drafting.draft` y un `second_reader.RunCap` igual al
estimado: cada llamada reserva su estimado antes de salir y se liquida con los tokens reales, y un
fallo guarda su causa sin detener a los demás. Una llamada puede costar más que su estimado, de modo
que el tope se respeta entre llamadas, no dentro de una. No hay «aprobar todo»: cada borrador se aprueba
en `/borrador`, con el enlace **Siguiente vacante** (`/por-enviar/siguiente`).

Si una vacante tiene preguntas abiertas pendientes (`prefill.pending`, filtradas por `drafting.open_questions`),
**Redactar las N** suma un segundo trabajo de tipo `answers` por esa vacante (mismo tope y misma revisión;
`docs/prellenado.md`, «Respuestas a preguntas abiertas»), y la fila muestra **Preguntas abiertas**.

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
o tener un contacto disponible no la confirma. **En curso** muestra los recibos
y sus plazos. Cada seguimiento corresponde a la etapa y su fecha, tiene un
plazo de revisión de cinco días y no reinicia el reloj de la postulación ni
retrasa el cierre por silencio. Un formulario de una etapa anterior se rechaza.
Solo se guardan estado y fechas en la base privada, sin nombres, mensajes ni
cambios en las notas usadas para puntuar.

Una referencia **confirmada** abre la única excepción de la compuerta: en una
vacante de 60 a 74 puntos aparece **Postular con referencia**, que exige una
razón de una línea. La razón se guarda en `app_decisions` —nunca en las notas
que alimentan el puntaje— y sale en la carta del domingo. La referencia no
salta los descalificadores duros (por ejemplo, un país donde no puedes
trabajar), solo el puntaje.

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
**En curso → Retro pendiente** (aviso plegado) muestra `retro_watch`: transcripciones listas,
cortas o sin fecha, con enlaces a las vacantes de la misma empresa. Las ya
evaluadas se omiten según las reglas del watcher. No ejecuta transcripciones,
coaching ni evaluaciones; el resumen funciona aunque no hayas grabado.

## La carta del domingo

Se calcula al abrir **Mi embudo**, sin correo, red ni modelo de lenguaje. Usa el
último domingo que ya llegó (incluye el día si hoy es domingo). Puedes elegir
otro domingo para ver el corte de esa semana. Muestra las postulaciones y
razones de descarte de lunes a domingo, las tasas acumuladas por carril hasta
el corte y una tabla por semana de envío × carril × referencia. Cada tasa dice
cuántas llegaron a screen sobre cuántas postulaste; un grupo vacío muestra «—».

La semana sale de la primera transición `Applied`/`Submitted`, nunca del
descubrimiento. Los screens se conservan en el historial aunque luego haya
rechazo o cierre; los posteriores al corte no entran. Las filas sin fecha de
envío se cuentan aparte y se excluyen de tasas históricas. Se usa el carril
registrado en el embudo; las filas antiguas no guardaban historial de carril.

«Con referencia» significa confirmada **a más tardar al postular**. Contactos
disponibles, peticiones sin respuesta y confirmaciones posteriores no entran
en ese grupo. La comparación es descriptiva y no prueba causalidad. Se señalan
las muestras pequeñas; solo con al menos cinco postulaciones por grupo se
sugiere favorecer un carril o probar la vía de referencia. Si no hay esa
evidencia, se sugiere revisar una razón de descarte frecuente o mantener los
criterios una semana más. Siempre hay una sola sugerencia y nunca cambia el
perfil automáticamente.

Al final, **Postuladas bajo el umbral con referencia** lista cada excepción de
la semana con su fecha, empresa y la razón de una línea que diste al postular,
para que la excepción quede a la vista cada domingo.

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
- Acceso desde el teléfono (apagado por defecto): tú corres `tailscale serve`
  una vez (`docs/telefono.md`) y activas el acceso en Fuentes con el nombre
  exacto de tu Mac en la tailnet. Solo entonces la app acepta ese `Host`
  además de 127.0.0.1, y el teléfono entra con un enlace de emparejamiento de
  un solo uso (QR, 5 minutos) que solo se crea desde una sesión ya abierta.
- Las lecturas y escrituras de la base pasan por un solo candado reentrante
  entre hilos y procesos. El horario usa `tooling/scheduled_daily.py`: sostiene
  ese candado durante el ciclo y usa su propio TMPDIR, sin competir por el
  archivo temporal de otra instalación. Mientras corre, la app espera para
  leer o guardar. La búsqueda de la app lee la red fuera del candado.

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
descripción, sus datos, tus perfiles y el estado del segundo lector para ella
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

**Un solo icono, de una sola fuente.** `tooling/icono.py` dibuja la H con mira en la retícula de Apple y de
ahí salen todos los tamaños: el `.icns` de la app, el icono de pestaña (`/assets/icono/pestana-32.png`), el de la
pantalla de inicio del teléfono y su manifiesto (`/manifest.webmanifest`), los de la extensión y el de la página.
Los PNG que viven en el repo (`tooling/iconos`, `extension/icons`, `sitio/icono`) se regeneran con
`python3 tooling/icono.py --todo`; `tests/test_icono.py` falla si se desvían de esa fuente.
No usa Automator, no se firma y no instala nada. Si la tiras a la papelera, no
queda rastro.

- **La primera vez** macOS la bloquea porque no está firmada. En macOS
  Sequoia (15): doble clic, **Listo**, y *Ajustes del Sistema → Privacidad y
  seguridad → Seguridad → Abrir igualmente* (con la contraseña de la Mac);
  «clic derecho → Abrir» ya no funciona ahí, pero sí en macOS 12 a 14.
  Después abre con doble clic.
- **Para el Dock**: con la app abierta, clic derecho en su icono del Dock →
  *Opciones → Mantener en el Dock*. O arrastra `Hunter.app` al Dock.
- **Hunter abre en su propia ventana**, con el WebKit de la Mac y las mismas
  páginas que ve el teléfono. Cerrar la ventana la esconde: Hunter sigue en el
  Dock y encendido; un clic en el Dock la trae de vuelta. Los enlaces a otros
  sitios (vacantes, páginas de empresas) abren en tu navegador; los adjuntos
  (CV, exportaciones) piden dónde guardarlos. La barra de título trae las flechas
  Atrás y Adelante (se apagan cuando no hay a dónde ir; su ayuda muestra el atajo del menú Ver, ⌘[ y ⌘] según tu teclado, y queda el gesto).
- **Dos doble clic no levantan dos servidores ni dos ventanas**: macOS trae al
  frente la que está abierta, y `tooling/app.sh abrir` reconoce la app encendida.
- **Cerrar la ventana o salir con Cmd+Q solo cierra la ventana**: la ventana solo muestra
  Hunter y no apaga el servidor ni lo vigila (salvo cuando una actualización ya descargada espera instalarse: «Instalar y reiniciar» y también salir con Cmd+Q la instalan, y antes apagan el servidor). La primera vez que sales con Cmd+Q, una nota dice que
  Hunter sigue encendido y dónde se apaga. Para apagarlo usa **Hunter ▸ Apagar Hunter** (pide
  confirmar y envía el formulario de Apagar de Ajustes: la misma ruta que su botón, solo en la Mac)
  o `sh tooling/app.sh cerrar`. Tras Apagar la misma ventana dice «Hunter está apagado» y ofrece
  **Encender de nuevo**. Con `app.sh cerrar` desde la terminal la ventana conserva su última página;
  si luego falla una carga porque el servidor ya no responde, dice el motivo y ofrece **Reintentar**.
- **Al abrir** la ventana dibuja al instante «Abriendo Hunter…» con los colores de la app (claro y oscuro);
  si no arranca, la misma ventana dice el motivo (las últimas líneas de la app, con el enlace de entrada
  tapado) y ofrece **Reintentar** y **Ver el registro**. Esas tres pantallas son HTML local de
  `tooling/ventana/Estados.swift`; solo ellas pueden pulsar sus botones.
- **Menús en español, 34 órdenes** (`tooling/ventana/Menu.swift`): Hunter (Acerca de, Buscar versión nueva…,
  Ajustes… ⌘,, Ocultar, Ocultar otros, Mostrar todo, Apagar Hunter, Salir), Archivo (Mandar vacante ⌘N,
  Cerrar ventana ⌘W), Edición (con Rehacer, Buscar… ⌘F, Buscar siguiente ⌘G), Ver (Atrás, Adelante,
  Recargar, Tamaño real ⌘0, Acercar ⌘+, Alejar ⌘−, Pantalla completa), Ir (Cómo va ⌘1, Decidir ⌘2,
  En curso ⌘3, Biblioteca ⌘4), Ventana y Ayuda (Guía de Hunter, Ver el registro). «Buscar versión nueva…»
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

## Banco y preparación

**Mi banco** reúne tus preguntas, historias STAR y casos, con importación revisable
y cobertura por tema. **Preparar entrevista con mi banco** está en cada vacante y abre
el modo entrevista, a pantalla completa (`Handler.focus`, sin la navegación general):
**Plan** (fecha relativa arriba y una sola lista pregunta → historia), **Practicar una
por una** y **Repaso**, que se ofrece solo desde 2 horas antes y no llama a ningún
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

Cada tarjeta de Decidir y cada vacante dicen de dónde sale el puntaje (`fit_ui.chip`): «Leída por Claude · 3 dic» (o «en tu Mac», «por DeepSeek») «Reglas + ajuste de Claude +N · fecha» (sin lectura por encaje, pero el segundo lector sumó su ajuste; la nota «por qué no» lo nombra) o «Solo reglas · motivo» (filtro, sin descripción, sin lectura todavía, sin clave, sin presupuesto del día, sin precio para el modelo elegido, descripción demasiado larga, ninguna cita verificada, encaje por rol apagado). En una vacante leída, «Lo que harías, según la vacante» va abierto bajo el puntaje, seguido de «Por qué no encaja del todo»; «Cómo salió el puntaje» y «Reglas por palabras clave» quedan cerradas (en una vacante ya postulada o en entrevista, la etapa y su acción van antes que la lectura), y la descripción marca con `<mark>` las citas verificadas (`fit_ui.mark_quotes`, con la misma normalización que `claims.quoted`).

«Por qué no encaja del todo» lo arma el código con la misma lectura, sin otra consulta (`fit_ui.against`): responsabilidades que tocan tu lista de evitar (con su cita), centrales que no usan ninguna fortaleza, trabajo nuevo a 20 puntos o más de tu ideal y filtros «sin confirmar». Sin nada en contra lo dice; sin lectura usa la dimensión de reglas más débil y avisa que es de reglas. La frase de la tarjeta suma la razón más fuerte.

«Leer con el modelo» (`POST /vacante/leer`, solo con encaje por rol encendido y lectura pendiente) y el envío de un enlace o una descripción pegada guardan primero el puntaje de reglas y leen en segundo plano con `llm_jobs.Jobs.read_role`, con el tiempo normal del proveedor; la vacante dice «Leyendo la descripción… ≈N s» (mediana de `uso.jsonl`) y se actualiza sola. Las capturas por correo y la búsqueda diaria ya corren fuera de una pantalla y leen en línea (`capture_one(read=True)`).
