# Tu copiloto

It has two homes. The **Conversación** (`/`) holds the situation the decision cards are drawn from, which uses no
model; what its local rules do not understand offers «Preguntarle a Tu copiloto», which opens the tab with the line
already written and sends nothing. The tab **Tu copiloto** (`/copiloto`, second navigation entry) is the chat, with the
person's own Claude plan or with a key (Anthropic or DeepSeek), as the engine chosen for the use `asistente` in Ajustes →
Claude y gastos. The copilot **copies, opens or proposes; it never sends anything for you**.

## The tab «Tu copiloto»

`providers.PROVIDERS["claude_plan"]` is the person's own Claude subscription: no Keychain key, models `sonnet`, `opus`
and `haiku` (never Fable, which `claude -p` can bill as credits), accepted only by uses listed in its `uses`, today
`asistente` and `perfil` (Hunter's voice in the profile conversation, «Armar mis listas» and the public profile, all through `llm_send.send`: the same reviewed text, an MCP server that lists no tool, the account confirmed in the tab, and the same quota block). It is chosen on Ajustes → Claude y gastos like any provider; the tab has no engine or model picker, it names
the provider and model in use and links there. Everything in this paragraph about activation and sending applies once the quota block is lifted (see «While the quota block stands» below); until then the tab only explains. Activation happens once (`agente.activated`), only with the person's checked confirmation that their Claude account has extra usage off (Claude Code offers no signal to read it, so without that saved confirmation no send goes and an earlier activation without it asks again). The confirmation is bound to the signed-in account (`claude_code.identity`, a hash of email, plan and sign-in method; a session without an email cannot be confirmed): another account is asked again, an unidentifiable one gets no confirmation and the screen says why, and `claude_code.run` refuses both at launch. This proves who is signed in, never the account's setting; the checkbox is shown only for the Claude subscription, on a screen naming what is
read, who receives it and the provider, with a switch in Ajustes; the default is the plan with `sonnet` whenever the Claude Code program is installed (the tab then guides signing in if
there is no session yet) and Anthropic with `sonnet` and the person's key when it is not; a saved choice is never replaced.

A question launches the person's unmodified `claude -p` (`claude_code.command`: `--tools ""`, `--strict-mcp-config`,
`--setting-sources ""`, `--no-session-persistence`, `--disable-slash-commands`). Hunter never reads or limits the
program's sign-in, but it sends only when `claude auth status` positively says `claude.ai` and Anthropic's own provider, read
again at each launch, and the environment holds no API key, cloud flag or model-alias override. Its only tools are Hunter's own: `claude_code.ToolServer` listens on 127.0.0.1 for the length of the
question, behind a per-question secret that reaches the program through a private 0600 file, never argv. The tools
(`agente.LOOKUPS`, `agente.PROPOSALS`) run inside Hunter's process, at most 8 lookups per question: ten lookups
(roles to decide, one role, roles in progress, search, counts, history, search profile, contacts as labels, the master
CV, the interview bank) and two proposals (a decision card, a button to a screen), which keep their own gates; Hunter
proposes and never sends.

Free text never leaves as text. A posting, the notes on a role, a decision's reason, the master CV, the interview bank
and a contact's position are read by fixed rules (`tooling/facts.py`, no model) into facts made only of Hunter's own
catalogs: skills, themes of the interview bank, languages, modality, studies, kinds of position, topics of a note,
the discard reason of the closed list (`workflow.DISCARD_REASONS`), whole numbers (years of experience, a published
salary with a known currency code, counts of stories by theme) and the module's own wording. Every word such a fact can
hold is known before any text is read (`facts.VOCABULARY`) and none is also somebody's name (`vocabulario.NAMESAKES`),
so a name in the text has no way out; the worst it can do is match a term and add that term's label. The written line
of a referral exception (`app_decisions.reason` for «Postular») leaves only as «con referencia confirmada». A role's
posting is read from its own `JD.md` inside Opportunities, the CV only from `maestro.md`.

| Data rule | Where it is enforced |
|---|---|
| The minimum salary is allowed; the currency is the one the profile itself holds, never matched by amount from another record, else «la moneda no está confirmada» | `agente_ui.Source.floor` |
| A role is «vacante A», a contact «persona 1»; real names return only on screen | `copiloto.Labels` |
| The typed question never leaves: Hunter sends one of its own sentences for each topic the words name, plus the visit's labels the question uses; a question that names no topic is given back unsent | `agente.request_of`, `agente.needs_rewording` |
| Emails, links, phone numbers, contact names and the person's own name never leave: every lookup and the earlier answers go through one scrub, and a value the person typed into their search (a profile name, a title, a place, a lane) crosses only when every word in it is recognised (`agente.omit_typed`, the closed list of `vocabulario`), else as «valor omitido» with one notice of how many went | `agente.scrub`, `agente.name_pattern`, `agente.prompt`, `Tools._item` |
| No word of a posting, note, decision reason, CV, story or contact position is sent: only catalog labels, whole numbers and Hunter's own wording, checked against the closed vocabulary with planted names in `tests/test_facts.py`; a contact is a label, a count and the kind of their position | `facts`, `Tools._role`, `Tools._history`, `Tools._contacts`, `Tools._master_cv`, `Tools._interview_stories` |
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
keeps the real program from ever launching.

## The situation behind the cards (no model)

`copiloto.situation` gathers what the app's own rules already know; `decision_cards.build` turns it, with the mail
states and this Mac's import record, into the cards of the Conversación, and `decision_cards_html` draws them. The
cards, their buttons and the gate each button goes through are in `docs/app.md`, «Decision cards in the
Conversación». 

| Part of the situation | Where it comes from |
|---|---|
| `apply` | Undecided roles with recommendation APPLY (`triage`, each profile's threshold). |
| `referral` | CONSIDER roles (never SKIP) with a confirmed referral (`outreach.referral_state`). Its rule is named in the card: the score is below the profile's apply threshold, or the profile caps a related role (`ui_text.related_cap`). |
| `stuck` | Roles whose stage passed its deadline (`workflow.clock`, state `stuck`; it can be Preparando, an interview or Oferta, not only an application), most overdue first. |
| `interviews` | The ones booked in the next 7 days, with the stories `prep` chose for that round. |
| `search` | The last finished search (the `AAAA-MM-DD-discovery.json` report `discover.py run` writes) and the daily schedule's state (`daily_schedule`). No network, no model. |

## With a key (Anthropic or DeepSeek)

`agente_key.py` drives the same lookups (`agente.Tools`, the same eight lookups cap, the same labels and receipt) with a
small loop over `providers.call_tools`, which speaks Anthropic's tool format and the OpenAI-compatible one DeepSeek uses
(a reply is handed back untouched on the next step, so a model's reasoning blocks stay valid; no reasoning, sampling or
forced tool choice is sent, because Sonnet 5.5 and Opus 5.5 reject them).

1. The person turns the tab on **once per company** (`agente.key_consent`, kept in `segundo_lector/estado.json`): the
   activation screen names the company, the model and what is read. The plan's yes never covers a key, nor Anthropic's
   DeepSeek. The one off switch in Ajustes turns every company off.
2. A question reserves the loop's worst case against the daily budget (`agente_key.reserve`: six calls, the first with
   only the prompt, each later one carrying every lookup text at its ceiling, 2,000 output tokens each). Only after that
   is the key read from the Keychain (`providers.api_key`). With Opus the bound can exceed the default US$1.00 and the
   person raises the budget; a model without a price blocks.
3. Up to six calls (`agente_key.MAX_CALLS`), the last one with tools off so a question always ends in text, and the
   whole question ends at `claude_code.TIMEOUT` (120 s). A lookup is answered inside Hunter; an unknown or capped one
   is answered with its error. Each call logs its real tokens to `uso.jsonl` (`via: "asistente"`, counted in the daily
   budget, never any text) and the reservation is released at the end.
4. The answer goes through `copiloto.verify_free` against the prompt and every lookup text, exactly as with the plan.

A failure (no key, no budget, a provider error) is shown in the tab with its reason and keeps the visit.
`/copiloto/revisar` and `/copiloto/preguntar`, the old one-shot reviewed question of the Conversación, no longer exist.

## Pruebas

`tests/test_copiloto.py` uses a synthetic search; `tests/test_agente_key.py` checks both wire formats with fake openers and
`tests/test_agente_tab.py` drives the key loop through the HTTP routes with a scripted provider. No test opens the private
data or the CV, and none reaches the network.

Quota block and profile values: Claude Code shows no «extra usage» setting, so `claude_code.blocked()` ends in `QUOTA_BLOCK`. The tab stays visible and explains it, `/copiloto/enviar` launches nothing and `claude_code.run` refuses; the account confirmation above stays for the day the setting can be read. A profile's own values (its name, target titles, levels, places) cross as «valor omitido» unless Hunter can tell they hold no person's name (`Tools._value`); thresholds, the validated currency and recognised fields stay.

While the quota block stands the tab opens on its explanation from the first visit: no activation screen, switch, sign-in guidance or account probe (`agente_ui.warm_status` returns at once), `/copiloto/activar` saves no consent and Ajustes and the Conversación offer no way into a chat that cannot answer. Each profile value (name, titles, levels, places, a lane name in the counts) is judged alone, as the original field and before it becomes text, by `Tools._item`; a salary floor carries a currency only when it is one of `vocabulario.CURRENCIES`. A question is read off the closed topics of `agente.TOPICS` and goes as Hunter's own sentence for each topic its words name (`agente.request_of`), plus the labels of this visit it uses; the typed words never leave. It is refused before it counts or launches when it names no topic (`agente.needs_rewording`, `agente.REFORMULATE`, which lists what Hunter understands), and every refusal that needs no data comes before the source is built, so a refused question reads nothing. The page shows the sentence Hunter asked beside the typed question. A lookup that omitted a value or was cut to the limit opens with one notice that counts the omitted values of the whole text before the cut and names the cut; the cut falls at a whole line, so a figure is never split, and a label is published only when its own whole row line is in the text. The fixed score breakdown (dimension names, numbers and the rules' reason) is not judged as prose; only the fit reading's caution, which quotes the person's own lists, is judged per value. The blocked tab names the provider and model selected and points to Ajustes; it mentions the Conversación's reviewed question only for a provider with a key. The receipt header makes no claim about delivery: each block says whether it was delivered, not sent or of unknown delivery.

