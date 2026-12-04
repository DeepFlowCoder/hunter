# Redactar con Claude (D2) · nunca enviar (D4)

En una vacante con carpeta preparada, **Redactar con Claude** abre la pantalla
de postulación. Claude propone:

- **CV ajustado:** hasta seis cambios a la variante elegida por el perfil
  ganador. Cada cambio muestra la línea de la variante (antes), la nueva
  redacción (después), si sube al inicio de su lista, y la línea de la vacante
  que lo motiva.
- **Nota de presentación** de 60 a 120 palabras.
- **Preguntas probables**, cada una con la línea de la vacante y la historia de tu
  banco que mejor la responde. Las rastreadas aparecen también en la página de
  preparación de entrevista mientras esa ronda no tenga sus propias preguntas
  probables con Claude, que eligen entre todo tu banco
  ([interview-bank.md](interview-bank.md)).

En **Revisa tu mensaje** (seguimiento, agradecimiento, petición o recordatorio de
referencia) también puedes pedir el cuerpo del mensaje a Claude. El saludo con el
nombre del contacto se añade en este Mac; los nombres de contactos no se envían.

## Qué sale del Mac y cuándo

Antes de redactar verás **el texto exacto** que saldrá, y a qué empresa (por
defecto Anthropic): la vacante, tu variante, tu CV maestro
(`data/cv/maestro.md`, con números de línea) y hasta doce historias de tu
banco. Tu nombre completo, teléfono, correo, LinkedIn, GitHub y portafolio, si aparecen exactos como los escribiste en Mis datos, salen como marcadores (`[name]`, `[phone]`…); la ciudad no se cambia. No se envían nombres de contactos, rutas, notas, resúmenes de cinco
toques ni grabaciones. La lectura de tu clave ocurre solo al pulsar **Enviar y
redactar**, después de marcar que revisaste el texto, y si el texto cambió
desde la revisión (CV, banco o vacante) se pide revisar de nuevo. Por defecto
usa el mismo cliente, la misma clave del Llavero y el mismo modelo que el
coaching de entrevistas: ver [interview-recordings.md](interview-recordings.md)
(`job-search-as-a-process.anthropic` / `api-key`, `INTERVIEW_COACH_MODEL`). En
Ajustes → Claude y gastos → **Modelos y proveedores** puedes elegir otro proveedor o modelo
solo para borradores (hoy también DeepSeek, con su propia clave del Llavero
guardada desde la app); la pantalla de revisión siempre dice qué empresa
recibe el texto. La respuesta está restringida a JSON validado en código; una
respuesta cortada, rechazada o mal formada no guarda nada. El segundo lector
de la calificación usa el mismo cliente y la misma clave, pero solo envía la
vacante y tus perfiles: ver [rubric.md](rubric.md).

Al confirmar, la app responde de inmediato con **Redactando con Claude...** y
actualiza sola la página al terminar. Puedes seguir usando las otras pantallas.
La red corre sin el candado; antes de guardar se comprueba de nuevo el material.
Solo hay un intento: un error muestra la causa concreta, sin reenvío automático.
Los tokens, incluso de respuestas fallidas, se incluyen en el gasto completo de
Ajustes → Claude y gastos. Detalles y barreras contra instrucciones maliciosas en una vacante:
[llm-safety.md](llm-safety.md).

## Cómo se rastrea cada afirmación

No es Claude quien se verifica a sí mismo. `tooling/claims.py` revisa cada frase
de forma determinista, **cada vez que abres la pantalla**, contra tu CV maestro y
las historias que se enviaron:

- Una línea del CV ajustado siempre es una afirmación. En la nota y los mensajes,
  una frase es afirmación si tiene una cifra, un nombre propio (que no sea la
  empresa o el puesto) o experiencia en primera persona («llevo», «lideré», «I
  led», «years»…).
- Está **rastreada** si un mismo pasaje (una línea, hasta tres líneas seguidas, o
  una línea con su encabezado) contiene todas sus cifras y nombres y al menos la
  mitad de sus palabras de contenido. Se muestra el pasaje que la respalda.
- Una cifra que solo aparece en una historia con `numbers_verified: false` no
  cuenta: verifica la historia en su Markdown y cambia el campo a `true`.
- Además, «antes» debe ser una línea de tu variante y las citas deben aparecer
  en la vacante.

Lo que no se rastrea se marca con ⚠ y su motivo. **Nunca se guarda ni se ofrece
para copiar:** un cambio marcado no se puede incluir, y la nota o el mensaje con
marcas se corrige en el cuadro de edición y se verifica de nuevo. La verificación
es conservadora: una reformulación libre o en otro idioma puede quedar marcada
aunque sea cierta; acércala a la redacción de tu CV maestro.

## Qué se guarda

- `Borradores/<fecha>_<tipo>_<id>.json` en la carpeta de la vacante: la respuesta
  validada y tus ediciones. La clave nunca se guarda.
- **Guardar CV ajustado:** una versión nueva `CV/CV_<Empresa>_<Variante>_v2.md`
  (y `.docx`), aplicando solo los cambios marcados y rastreados a la variante.
  Añade a `CV/cambios.md` cada cambio, su línea de la vacante y su fuente. Tu
  variante y tus archivos anteriores no se tocan.
- **Guardar nota:** `CoverLetter_<Empresa>_v2.md` (o la siguiente versión libre).

Después de guardar la nota: **Copiar la nota y abrir la página oficial** y, al
volver, **¿La enviaste?** Solo ese «Sí, hoy» cambia la etapa a Postulada. En los
mensajes, «Sí, lo envié» registra el envío como siempre. La app nunca envía
nada. Las pruebas usan datos sintéticos, una API simulada y un Llavero de prueba.
