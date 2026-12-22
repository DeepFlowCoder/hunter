# Mi banco y preparación por vacante

En **Mi banco** guarda preguntas, historias STAR y casos. Son privados:
`data/banco/preguntas.yaml`, un Markdown por historia en `historias/`, y
un Markdown por caso en `casos/`. Las historias siguen `templates/story.md`
con front matter para temas, perfiles, fuente, cifras verificadas y usos.
Puedes editar los Markdown en tu Mac. Los importados conservan las cifras
como pendientes: revisa evidencia y marcadores `‹PH›` antes de ensayar.

Material added with **Agregar material** keeps exactly the themes the person types
(`bank.named_themes`); Hunter guesses themes from the text (`bank.themes`) only for
imported material, where a keyword can misfire («errores» reads as *fracaso*). Every
saved story, case and question opens **Editar o borrar** (`/banco/editar`): editing
replaces the title, text, hint and themes and keeps the id, source, uses and the
pending-figures mark, so citations still resolve and a repeated import neither
duplicates nor overwrites it; deleting asks for a confirmation and cannot be undone.

**Importar tu material** recibe un archivo que eliges con el selector de archivos de
tu Mac (o arrastras a la página); viaja solo a Hunter en `127.0.0.1`, se lee y se borra, y no
se guarda nada hasta que aceptas. No busca en otras carpetas, abre bóvedas ni consulta servicios.
Admite HTML del DrillBank (preguntas visibles), CSV/Markdown exportado de
Notion, TXT, DOCX y PDF con texto. En CSV reconoce Name/Nombre/Question/Pregunta,
Tipo/Type, Competencia/Competency y Pista/Hint; los casos conservan su pista.
No ejecuta scripts del HTML. Si el exportador deja preguntas solo en JavaScript,
expórtalas a HTML visible o CSV. Para un PDF escaneado, haz OCR local primero.

Primero verás los cortes para revisarlos uno por uno y desmarcar errores.
Aceptar guarda solamente los seleccionados. Se deduplican por texto normalizado
(acentos, espacios y puntuación) y tipo, dentro de la importación y contra el
banco. Repetir una importación conserva las ediciones humanas. Los originales
no se modifican, mueven ni borran y cada entrada registra su ruta de origen.
El importador determinista separa historias por encabezados y marcadores
Situation/Action/Result o Situación/Acción/Resultado. Para un one-pager sin
encabezados elige Historia y revisa el bloque antes de aceptarlo.

La extracción de PDF usa **pdftotext** si está instalado; si no, el lector de PDF
del propio Mac a través del programa de la ventana (`busqueda --texto`, sin ventana), así que
no hace falta instalar nada en Hunter.app. Fuera de la app, sin ventana, exporta a TXT/Markdown. No se añade ninguna dependencia para
HTML, Notion CSV o DOCX.

En cada vacante, **Preparar entrevista con mi banco** abre el **modo entrevista**: a
pantalla completa, sin la navegación general, con **Cerrar** (vuelve a la vacante) y
un menú **⋯** con la ronda (Screen, Técnica, Final), **Cambiar fecha**, **Guardar copia
en la carpeta**, grabaciones y Mi banco. Tiene tres vistas y un solo botón lleno por
pantalla. La base es determinista: con los mismos datos sale la misma página, con la
selección por temas fijos (`prep.py`; vistas en `prep_ui.py`).

- **Plan** (el día antes): arriba la fecha relativa («Mañana · 10:00», en tu hora; debajo
  la de la invitación). Después **una sola lista** de pregunta → historia: cada tema que
  pide la JD (con la línea citada tal cual), las preguntas de tu banco para ensayar
  (primero las que esa empresa ya te hizo) y las preguntas probables de un borrador
  verificado, cada una con una historia elegida que la cubre o «sin historia que encaje»
  en ámbar. A un lado, **Prepara esto** (la dimensión preparable más floja del puntaje si
  queda bajo el 60 %, los temas sin historia, la lección de tu último resumen de cinco
  toques y «Para la próxima» de tu última grabación evaluada) y **Para preguntarles**. La
  procedencia (temas fijos o Claude) va al pie.
- **Practicar una por una:** una pregunta por pantalla, con la línea de la vacante que la
  motiva, tu historia sugerida, su cifra y la historia completa plegada.
- **Repaso** (la hora antes): una pantalla con la cuenta regresiva, «Abre con esto (30 s)»
  (el párrafo de resumen de tu CV maestro, recortado a unas 75 palabras; sin resumen, una
  guía de tres frases), tus 3 historias con su cifra, la lección de tu última ronda y qué
  preguntarles. Se ofrece sola: desde 2 horas antes de la hora guardada hasta que empieza,
  abrir la preparación lleva al Repaso. Se arma con lo ya preparado y **nunca llama a
  Claude** ni lee el Llavero.

**Cuándo es** guarda fecha, hora y zona horaria de la invitación (por ejemplo
`Europe/Madrid`); sin fecha, el Plan la pide en la página. **Guardar copia en la
carpeta** crea `Prep/<fecha>_<ronda>.md` en la carpeta de la vacante una sola vez; si ya
existe, conserva tu versión. Qué historias contaste se registra después, en el
**Resumen de 5 toques** («¿Qué historias contaste?»), con tu respuesta a «¿Cómo te fue?»;
eso ordena las historias de la próxima preparación. La selección es una ayuda, no una
evaluación automática de la veracidad de las historias.

## Preguntas probables con Claude

La selección por temas fijos compara título y descripción contra ocho temas
(liderazgo, conflicto, datos, fracaso, ambigüedad, influencia, cliente,
automatización): una historia escrita con otras palabras o un puesto fuera de esos
temas no aparece, y las preguntas salen genéricas. Por eso la página ofrece
**Revisar lo que se enviará**: Claude (o el proveedor elegido en Mi perfil para
«Preparación de entrevistas») lee **tu banco completo** y la vacante, propone hasta
ocho preguntas, las más probables en esa ronda y en orden, y para cada una elige la
historia (o el caso) que mejor la responde.

**Qué sale del Mac.** Antes verás el texto exacto y qué empresa lo recibe: empresa,
puesto y descripción de la vacante; la ronda; y cada historia, caso y pregunta del
banco con su título, su texto y su pista. No salen los usos (dónde y cuándo contaste
cada historia), temas, fuentes, rutas, notas, resúmenes de cinco toques, grabaciones
ni tu CV. La clave del Llavero se lee solo al pulsar **Enviar y preparar**, después
de marcar que revisaste el texto; si el banco, la vacante o el proveedor cambiaron
desde la revisión, se pide revisar de nuevo. La consulta corre en segundo plano
(«Preparando la entrevista con Claude...»): puedes seguir usando la app.

**Cada cita se verifica en código, cada vez que abres la página** (como
`tooling/claims.py`, nunca el modelo a sí mismo):

- La pregunta cita literalmente, con al menos tres palabras, la línea de la vacante
  que la motiva. Si esa línea no aparece en la vacante, la pregunta se descarta y
  la página dice cuántas se descartaron.
- La historia se cita por su etiqueta (H para historias, C para casos) y con la
  frase que responde la pregunta, copiada de esa historia. Si la etiqueta no está en
  tu banco o la frase ya no aparece en esa historia, se descarta la cita y la
  página lo dice; la pregunta sigue, sin historia.
- Si la pregunta parte de una del banco (Q), se muestra cuál; una etiqueta que no
  existe simplemente no se muestra.
- **Abstenerse es una respuesta válida:** si ninguna historia encaja, Claude deja la
  historia vacía y la página dice «sin historia que encaje: considera preparar una»,
  también en **Prepara esto**. Es mejor que forzar una historia que no responde.

Con una respuesta verificada, la lista del Plan son las preguntas de Claude, de la más
a la menos probable, cada una con la línea de la vacante y la historia (o el caso) que
eligió; Practicar y Repaso usan esas mismas parejas. Las preguntas que esa empresa ya
te hizo, detectadas en tus grabaciones, siguen apareciendo aparte, y las preguntas
probables de un borrador de postulación solo se muestran cuando la ronda no tiene esta
preparación. El pie dice quién eligió («Elegidas por Claude con tu banco el 1 dic»), sin
nombre de modelo; el archivo guardado sí lo conserva. Si después cambias el banco o
la vacante, la página lo avisa y puedes pedir otra versión. **Guardar preparación**
incluye las preguntas, las citas y la historia elegida.

**Respaldo.** Sin clave, sin presupuesto, con un modelo sin precio conocido o si la
consulta falla (incluida una respuesta inválida), no se guarda ninguna respuesta:
la página sigue con la selección por temas fijos y dice por qué. Si ya había una
preparación verificada, se conserva y se avisa que la última petición no se
completó. Hay un solo intento, sin reenvío automático: los reintentos siguen siendo
solo de las lecturas automáticas de la evaluación.

**Gasto.** Cada consulta reserva antes de enviar una cota conservadora del
**presupuesto diario en USD** de Mi perfil, el mismo de la evaluación, y al
terminar cuenta los tokens que informe el proveedor (`via: preparacion` en
`uso.jsonl`, también si falla). Mi perfil muestra el costo estimado por consulta de
cada modelo. Detalles y barreras: [llm-safety.md](llm-safety.md).

La respuesta validada y el motivo del último fallo se guardan en privado en
`Prep/.preguntas_<ronda>.json` de la carpeta de la vacante (`screen`, `tecnica` o
`final`). Un archivo dañado o de otra vacante se ignora. Código:
`tooling/prep_llm.py`; pruebas sin red: `tests/test_prep_llm.py`.

Los escritores se ejecutan bajo el lock de la app; no ejecutes scripts que
escriban el banco simultáneamente. Las pruebas usan archivos sintéticos,
extracción PDF simulada y credenciales falsas.
