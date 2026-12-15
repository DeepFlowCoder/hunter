# Tu copiloto

It has two homes. The **Conversación** (`/`) holds the situation the decision cards are drawn from, which uses no
model, and, with a key provider chosen for the use «asistente», the composer: what the local rules do not understand
offers «¿Pregunto al copiloto?», which opens the review below. The tab **Tu copiloto** (`/copiloto`, fifth navigation
entry) is the chat with the person's own Claude plan, described in the next section. The copilot **copies, opens or proposes; it never sends
anything for you**.

## The tab «Tu copiloto» (Claude plan)

`providers.PROVIDERS["claude_plan"]` is the person's own Claude subscription: no Keychain key, models `sonnet`, `opus`
and `haiku` (never Fable, which `claude -p` can bill as credits), accepted only by uses listed in its `uses`, today
`asistente`. It is chosen on Ajustes → Claude y gastos like any provider; the tab has no engine or model picker, it names
the provider and model in use and links there. Everything in this paragraph about activation and sending applies once the quota block is lifted (see «While the quota block stands» below); until then the tab only explains. Activation happens once (`agente.activated`), only with the person's checked confirmation that their Claude account has extra usage off (Claude Code offers no signal to read it, so without that saved confirmation no send goes and an earlier activation without it asks again). The confirmation is bound to the signed-in account (`claude_code.identity`, a hash of email, plan and sign-in method; a session without an email cannot be confirmed): another account is asked again, an unidentifiable one gets no confirmation and the screen says why, and `claude_code.run` refuses both at launch. This proves who is signed in, never the account's setting; the checkbox is shown only for the Claude subscription, on a screen naming what is
read, who receives it and the provider, with a switch in Ajustes; the default is the plan with `sonnet` whenever the Claude Code program is installed (the tab then guides signing in if
there is no session yet) and Anthropic with `sonnet` and the person's key when it is not; a saved choice is never replaced.

A question launches the person's unmodified `claude -p` (`claude_code.command`: `--tools ""`, `--strict-mcp-config`,
`--setting-sources ""`, `--no-session-persistence`, `--disable-slash-commands`). Hunter never reads or limits the
program's sign-in, but it sends only when `claude auth status` positively says `claude.ai` and Anthropic's own provider, read
again at each launch, and the environment holds no API key, cloud flag or model-alias override. Its only tools are Hunter's own: `claude_code.ToolServer` listens on 127.0.0.1 for the length of the
question, behind a per-question secret that reaches the program through a private 0600 file, never argv. The tools
(`agente.LOOKUPS`, `agente.PROPOSALS`) run inside Hunter's process, at most 8 lookups per question: ten lookups
(roles to decide, one role, roles in progress, search, counts, history, search profile, master CV without name or
contact details, interview stories, contacts). The first shipped step reads structured facts only: `agente.FREE_TEXT` is off,
so the master CV and interview stories are not offered and postings, notes, history reasons and contact positions are never
read; a follow-up turns them on and two proposals (a decision card, a button to a screen), which keep
their own gates; Hunter proposes and never sends.

| Data rule | Where it is enforced |
|---|---|
| Notes and the minimum salary are allowed; the currency is the one the profile itself holds, never matched by amount from another record, else «la moneda no está confirmada» | `agente.Rules`, `agente_ui.Source.floor` |
| A role is «vacante A», a contact «persona 1»; real names return only on screen | `copiloto.Labels` |
| While `FREE_TEXT` is off the typed question never leaves: Hunter sends one of its own sentences for each topic the words name, plus the visit's labels the question uses; a question that names no topic is given back unsent | `agente.request_of`, `agente.needs_rewording` |
| Emails, links, phone numbers, contact names and the person's own name never leave: every lookup and the typed question with the earlier turns go through one scrub; a name nobody saved cannot be found, so every free text (postings, notes, history reasons, the master CV, interview stories, rule explanations) keeps only the fragments whose every word is recognised (`agente.omit_typed`, the closed list of `vocabulario`; the company and title of a role are fields of its own row and never make the same word quotable elsewhere), the rest is a placeholder, the lookup opens with one notice of how many went and says when no free-text detail could be verified, and the answer is partial, built from the structured facts; what the person types and the earlier turns follow the same rule: a sentence with any other word, capitalised or not, is omitted, and the activation screen says so | `agente.scrub`, `agente.name_pattern`, `agente.prompt` |
| The master CV leaves without its header block; a posting is read only from the role's own `JD.md` inside Opportunities | `Source.master`, `Source._own_jd` |
| The cap of 8 is reserved before any data is read, under one lock, and a lookup after the switch is turned off reads nothing | `agente.Tools.call` |
| A billing connection (API key, auth token, cloud provider flags) or an alias override in Claude Code's environment, or a session that is not the claude.ai plan, stops the send; the environment itself is never changed | `claude_code.blocked` |
| The draft a line from the Conversación leaves in the tab waits in the session, never in an address | `Views.borrador` |
| An idle visit is dropped after 60 minutes even if nobody comes back | `agente.expire_threads` |
| Sentences with a figure, label or link absent from what was sent are dropped | `copiloto.verify_free` |
| The thread lives in memory only: six turns, 60 idle minutes | `agente.Thread` |
| 50 questions a day, no money budget | `agente.count_question` |

The tab draws the approved ripples (a dot and four rings, 144 px, 200 px when empty; rest, listening, looking one pass per lookup, done; still under reduced motion, with the state also as text in a live region and a link to see whether the answer arrived when JavaScript is off) naming each lookup, the
whole answer with its lookups and «Ver lo que recibió el modelo», three suggested questions, one line on what leaves and
to whom, and today's use against the cap. Tests use a stand-in `claude` (`tests/claude_standin.py`); an autouse fixture
keeps the real program from ever launching. The key-provider loop that would also serve this tab, and the removal of
`/copiloto/revisar` and `/copiloto/preguntar`, belong to a later part.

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

Quota block and profile values: Claude Code shows no «extra usage» setting, so `claude_code.blocked()` ends in `QUOTA_BLOCK`. The tab stays visible and explains it, `/copiloto/enviar` launches nothing and `claude_code.run` refuses; the account confirmation above stays for the day the setting can be read. A profile's own values (its name, target titles, levels, places) cross as «valor omitido» unless Hunter can tell they hold no person's name (`Tools._value`); thresholds, the validated currency and recognised fields stay.

While the quota block stands the tab opens on its explanation from the first visit: no activation screen, switch, sign-in guidance or account probe (`agente_ui.warm_status` returns at once), `/copiloto/activar` saves no consent and Ajustes and the Conversación offer no way into a chat that cannot answer. Each profile value (name, titles, levels, places, a lane name in the counts) is judged alone, as the original field and before it becomes text, by `Tools._item`; a salary floor carries a currency only when it is one of `vocabulario.CURRENCIES`. A question keeps its recognised sentences and omits the rest; it is refused before it counts or launches only when no recognised word is left (`agente.needs_rewording`, `agente.REFORMULATE`), and the cheap refusals come first, so a source is prepared once. A word that is also a name («abril», «Mayo», «Ruby», «América», in any case) is never recognised, not even after a role with it was shown, so a fragment with it is omitted; a question whose only survivors are courtesy («Gracias por tu ayuda», «Hola de nuevo»; a courtesy followed by a request such as «Por favor, revisa vacantes» is a request) is refused like an empty one, also when the scrub had already masked a saved name that was the request; a sentence the size limit cuts is not counted as verifiable detail, only one delivered whole. A lookup that omitted anything or was cut to the limit opens with one notice that counts the placeholders (including a masked email) of the whole read text before the cut, names the cut, and says when no recognised sentence of the free text lies inside the delivered text, judged where that text sits and not by finding its words elsewhere (the `bare` flag of its receipt entry, which the answer shows beside it); the fixed score breakdown (dimension names, numbers and the rules' reason) is not judged as prose; only the fit reading's caution, which quotes the person's own lists, is judged per value. The notice keeps its own room (`NOTICE_ROOM`), and a label is published only when its own whole row line is in the text, never because another row's quoted title mentions it or because the cut broke its line. The blocked tab names the provider and model selected and points to Ajustes; it mentions the Conversación's reviewed question only for a provider with a key. The receipt header makes no claim about delivery: each block says whether it was delivered, not sent or of unknown delivery.

