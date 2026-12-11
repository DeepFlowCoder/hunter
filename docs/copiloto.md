# Tu copiloto

Una sección de **Cómo va**, sin pestaña nueva. Tiene dos partes: tarjetas que no usan ningún modelo y una línea para
preguntar. El copiloto **copia, abre o propone; nunca envía nada por ti**. Cada botón es un enlace a la pantalla y a la
puerta de siempre (`/decidir`, `/en-curso`, `/vacante`, `/preparar`).

## Tarjetas (sin modelo)

`copiloto.situation` las arma de reglas que la app ya tiene; `copiloto.cards` las dibuja. No hay tarjeta vacía.

| Tarjeta | De dónde sale | Botón |
|---|---|---|
| Por decidir | Las vacantes sin decidir con recomendación APPLY (`triage`, el umbral de cada perfil). Solo un número: Decidir tiene la lista. | `/decidir` |
| Referencia confirmada | Las que quedan debajo del umbral (CONSIDER, nunca SKIP) con referencia confirmada (`outreach.referral_state`). | `/decidir` y cada vacante |
| Atoradas | Las vacantes cuya etapa pasó su plazo (`workflow.clock`, estado `stuck`; puede ser Preparando, una entrevista u Oferta, no solo una postulación), de más a menos días de retraso. | `/en-curso` y cada vacante |
| Entrevistas próximas | Las agendadas en los siguientes 7 días, con las historias que `prep` eligió para esa ronda. | `/en-curso` y `/preparar` en cada una |

## Preguntar (séptimo envío de la visión)

1. La persona escribe una pregunta o toca una sugerida. **Nada sale todavía**: `/copiloto/revisar` muestra el texto
   exacto, la empresa que lo recibe y el costo máximo.
2. Al confirmar (`/copiloto/preguntar`) se lee la clave del Llavero, se reserva el presupuesto diario y se llama a
   `providers.call` con el uso **`asistente`** (Ajustes → Claude y gastos; Anthropic por omisión con
   `claude-haiku-5-5`, DeepSeek elegible).
3. La respuesta se dibuja una vez y no se guarda. La bitácora (`uso.jsonl`, `via: "asistente"`) guarda uso y costo, nunca
   contenido.

**El sobre** (`copiloto.envelope`) lleva conteos, etapas, días, puntajes, perfiles y, de cada vacante, su título y el
nombre de su empresa, que es público y ya sale en la calificación, los borradores y la preparación. Cada vacante lleva
además una etiqueta («vacante A», «vacante B»…) que sirve para los enlaces y para revisar las cifras, y cada contacto es
«persona 1»…; nunca van nombres de personas, notas, CV, correos ni sueldo. **La pregunta sale como la escribes**, sin
reemplazos: la pantalla de revisión pide que no lleve nombres de personas. Las historias van como conteo, no por título.

**La respuesta** tiene un esquema fijo (`oraciones` y `vacantes`). `copiloto.verify` descarta cada oración que traiga una
cifra, una «vacante X» o una «persona N» que no esté en lo que se envió, y las que traigan enlaces o marcas HTML; cuenta
las descartadas y lo dice. Al dibujar la pantalla, cada etiqueta se cambia por la empresa y el título (`copiloto_ui.Views.answer`).
El código no puede saber si una oración inventa un hecho sin cifra ni etiqueta: por eso las tarjetas son la parte fiable
y la respuesta es una ayuda para leerlas.

## Sin clave, sin presupuesto o sin precio

Las tarjetas siguen igual. La pregunta vuelve a Cómo va con el motivo (falta la clave, el presupuesto del día no alcanza,
el modelo no tiene precio) y no sale ningún texto.

## Pruebas

`tests/test_copiloto.py` usa una búsqueda sintética, transportes falsos y el Llavero de prueba; ninguna prueba abre
los datos privados ni el CV.
