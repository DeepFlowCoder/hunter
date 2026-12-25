# The data of the cards, and the agent inside each card

The home's cards (`docs/app.md`, «The card home») are drawn from what the app's own rules already know, with no
model. The chat tab «Tu copiloto» (`/copiloto`) is retired. Its successor is the request box inside each opportunity
card (below); what the tab built that other parts reuse stays here.

## The agent in the card (`agente_tarjeta.py`, `agente_tarjeta_ui.py`)

A box in a role's case (the home's En curso and Después, and Decidir's Todas; not the swipe deck or the phone's rows)
takes a request in the person's own words about that role: which story fits leadership, the technical
round. Drafting a document or shortening one happens on its own screen, where the agent only proposes the step. The agent answers and proposes through nine tools only, fixed in code:

| Tool | What it does |
|---|---|
| `leer_vacante`, `leer_cv_maestro`, `leer_banco` | Read: the posting with its company and title, the master CV with Mis datos masked, the bank's stories that fit the role (with a theme, up to four stories of that theme, not ranked against the posting; without a theme, a role whose saved posting file is gone is refused as the missing posting, pointing to a theme pick). Real text, cut at `agente_key.MAX_TEXT` characters. The CV and the bank answer only once the posting was read in the same request (`agente_tarjeta.POSTING_FIRST`; a role with no saved posting is exempt), and within one model step the posting is read first: whatever the agent says about the person's material is about this one vacancy. |
| `proponer_cv`, `proponer_nota`, `proponer_respuestas` | Propose: a button to `/cv`, `/borrador` or its answers section, where the step keeps its own review, its own gate and its own spend line. Refused where a draft already exists (answers: where no open question is left). |
| `proponer_paquete` | Propose: a button to `/preparar` (the study pack of the round). |
| `proponer_fecha` | Propose: a form to `/preparar/agenda` prefilled with a valid, not-past round, date, time and zone (`prep.check_agenda`), its button naming the date as Preparar's heading does (`prep.when`: «Guardar lun 28 dic, 10:30 Madrid»); the date is saved only when the person presses its button, and only when its day, hour and minute (a whole hour needs no minutes) appear in what was sent: the request, earlier turns or a read, never HOY. |
| `proponer_pantalla` | Propose: a link to one of a fixed list of screens (`agente_tarjeta.SCREENS`). |

A proposal never writes: its button opens the route that already owns the step, which asks again. At most eight tool
calls run per request (`MAX_TOOL_CALLS`; the rest come back to the model as refusals), in at most six model calls. The
thread is drawn with Conversación's chat component (the person's words as `.say.me`, the answer in `.say-hunter`, the reads whose text came back as a faint «Consultó: …» line, never a read that failed) and lives in the session only: six turns, forgotten after 60 idle minutes, never on disk. Every answer passes
`copiloto.verify_free` against exactly what was sent, and each answer carries «Ver lo que recibió el modelo» with the
fixed instructions, the request and every text a tool returned.

What leaves goes through `datos.scrub` and `agente.scrub` whole (`agente_tarjeta.clean`): emails, links and phone
numbers, Mis datos values, the names of the person's contacts and their own name. No tool reaches emails, notes about
people or interview recordings. A name nobody saved cannot be recognised: one in the request, the posting or the
stories goes as written, the activation screen says so and the box's hint asks for no names of people; the typed
request is real text, not a closed vocabulary.

**Engine.** The person's own key (Anthropic or DeepSeek) through `providers.call_tools`; the loop's worst case is
reserved by `agente_key.reserve` before the key is read, and each call logs its tokens as use `asistente` (named «Agente
en la tarjeta», in the daily budget). The model is chosen per use in Ajustes → Claude y gastos; one activation per
provider and model (`agente_activaciones` in `segundo_lector/estado.json`) on `/agente/activar`, which opens with three labelled sentences (Lee, Nunca sale, Lo recibe) and folds the mechanism under «Cómo protege Hunter tus textos»; with no saved key its main button is «Guardar mi clave de …» (`/ajustes/claude`) and switching on waits. It names the company,
the model, what it reads and the cost, and «Apagar el agente de las tarjetas» there drops them all. The Claude plan
cannot serve the agent: its program runs with no lookups, so a role's text could never reach it. When it is the chosen
model the card says so and why (adding `claude_code.QUOTA_BLOCK` while it stands, which this change leaves as it was).

`POST /tarjeta/pedir` runs outside the app lock; a failure keeps what was typed in the box. Evals:
`tests/eval_peticiones.py` (`python3 -m tests.eval_caso --live --requests`), replayed by `tests/test_caso_peticiones.py`;
after a request edit, record the replies again with `--live --requests --save tests/fixtures/caso/requests`.

## The situation behind the cards (no model)

`copiloto.situation` gathers what the app's own rules already know; `decision_cards.build` turns it, with the mail
states and this Mac's import record, into the cards' content, and `decision_cards_html` draws them. The cards, their
buttons and the gate each button goes through are in `docs/app.md`.

| Part of the situation | Where it comes from |
|---|---|
| `apply` | Undecided roles with recommendation APPLY (`triage`, each profile's threshold). |
| `referral` | CONSIDER roles (never SKIP) with a confirmed referral (`outreach.referral_state`). Its rule is named in the card: the score is below the profile's apply threshold, or the profile caps a related role (`ui_text.related_cap`). |
| `stuck` | Roles whose stage passed its deadline (`workflow.clock`, state `stuck`; it can be Preparando, an interview or Oferta, not only an application), most overdue first. |
| `interviews` | The ones booked in the next 7 days, with the stories `prep` chose for that round. |
| `search` | The last finished search (the `AAAA-MM-DD-discovery.json` report `discover.py run` writes) and the daily schedule's state (`daily_schedule`). No network, no model. |

`copiloto_ui.Views` reads the situation from the person's search for the home; it has no routes.

## Pieces kept for a model that reads the search

| Piece | What it guarantees |
|---|---|
| `copiloto.Labels` | A role is «vacante A», a contact «persona 1»; real names return only on screen. |
| `copiloto.verify_free` | Sentences with a figure, label or link absent from what was sent are dropped. Hunter's voice uses its figure check too. |
| `agente.scrub`, `agente.name_pattern` | Emails, links, phone numbers, contact names and the person's own name never leave. |
| `agente.omit_typed` | A typed fragment crosses only when every word in it is recognised (the closed list of `vocabulario`); no screen uses it since the card agent reads the person's typed request as real text. |
| `facts` | Notes, a decision's reason and a contact's position leave only as catalog labels, whole numbers and Hunter's own wording (`facts.VOCABULARY`, which shares no word with `vocabulario.NAMESAKES`); the posting, CV and bank now go as real text through the agent's read tools, so their catalog facts are gone. `facts.salary` still reads a posting's published pay. |
| `providers.call_tools` | One step of a tool loop in Anthropic's format or the OpenAI-compatible one DeepSeek uses; a reply is handed back untouched on the next step. |
| `agente_key.reserve` | A tool loop's worst case (six calls, each later one carrying every lookup text at its ceiling) is reserved against the daily budget before the key is read. |

The use `asistente` (`copiloto.USE`) is the card agent's: its price, its daily budget (`second_reader.BUDGET_VIAS`) and
its old `uso.jsonl` lines, which the spend readers still count.

## Tu plan de Claude

`providers.PROVIDERS["claude_plan"]` is the person's own Claude subscription, reached only through their unmodified
`claude -p` (`claude_code.py`, `docs/llm-safety.md`). It needs no key (`providers.uses_key` is false) and serves only
the uses in its `uses` list, `asistente`, `perfil` and `calificacion` (`providers.accepts`). Each send launches the program
with every built-in tool off and one MCP server, Hunter's own `ToolServer` on 127.0.0.1 for that send only, listing no
lookup (`claude_code.ask_plain`); its per-send secret goes in a 0600 file, never on the command line. Claude Code shows no «extra usage» setting, so every plan send
needs the person's word that it is off, given once in Ajustes → Claude y gastos, «Tu plan de Claude»
(`settings_ui.plan_html`, `POST /ajustes/claude/plan`). The confirmation is bound to the signed-in account
(`claude_code.identity`): another account is asked again and `claude_code.run` refuses it at launch. It is kept under
the same `copiloto` key of `segundo_lector/estado.json` the tab used (`second_reader.confirmed_account`), so nobody
confirms again after the update. While `claude_code.QUOTA_BLOCK` stands the box only explains the block and the
program is not asked about the account. The block reads as a state wherever a screen shows it; only a send it stops
adds that the question never left the Mac (`claude_code.refused`). `claude_code.claude_status` caches
`claude auth status` for a minute and `app.py` warms it before the app lock on `/ajustes/claude`.

## Pruebas

`tests/test_copiloto.py` uses a synthetic search; `tests/test_agente.py` checks the scrub; `tests/test_agente_tarjeta.py` drives the agent with a scripted model; `tests/test_caso_peticiones.py` replays recorded requests; `tests/test_agente_key.py`
checks both wire formats of `call_tools` with fake openers; `tests/test_claude_plan_confirmation.py` drives «Tu plan de
Claude» with a stand-in `claude` (`tests/claude_standin.py`). No test opens the private data or reaches the network.
