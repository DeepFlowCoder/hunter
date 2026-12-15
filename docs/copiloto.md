# Tu copiloto

It lives in the **Conversación** (`/`), with no tab of its own, and has two parts: the situation the decision
cards are drawn from, which uses no model, and the composer: what the local rules do not understand offers
«¿Pregunto al copiloto?», which opens the review below. The copilot **copies, opens or proposes; it never sends
anything for you**.

## The situation behind the cards (no model)

`copiloto.situation` gathers what the app's own rules already know; `decision_cards.build` turns it, with the mail
states and this Mac's import record, into the cards of the Conversación, and `decision_cards_html` draws them. The
cards, their buttons and the gate each button goes through are in `docs/app.md`, «Decision cards in the
Conversación». The same situation fills the envelope of a question.

| Part of the situation | Where it comes from |
|---|---|
| `apply` | Undecided roles with recommendation APPLY (`triage`, each profile's threshold). |
| `referral` | CONSIDER roles (never SKIP) with a confirmed referral (`outreach.referral_state`). Each line of the envelope names its rule: the score is below the profile's apply threshold, or the profile caps a related role (`ui_text.related_cap`). |
| `stuck` | Roles whose stage passed its deadline (`workflow.clock`, state `stuck`; it can be Preparando, an interview or Oferta, not only an application), most overdue first. |
| `interviews` | The ones booked in the next 7 days, with the stories `prep` chose for that round. |
| `search` | The last finished search (the `AAAA-MM-DD-discovery.json` report `discover.py run` writes) and the daily schedule's state (`daily_schedule`). No network, no model. |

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

Las tarjetas siguen igual. La pregunta vuelve a la Conversación con el motivo (falta la clave, el presupuesto del día no alcanza,
el modelo no tiene precio) y no sale ningún texto.

## Pruebas

`tests/test_copiloto.py` usa una búsqueda sintética, transportes falsos y el Llavero de prueba; ninguna prueba abre
los datos privados ni el CV.
