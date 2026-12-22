# The data of the cards

The home's cards (`docs/app.md`, «The card home») are drawn from what the app's own rules already know, with no
model. The chat tab «Tu copiloto» (`/copiloto`) is retired: its routes, its navigation entry and its model row in
Ajustes are gone. What it built that other parts reuse stays here, without a screen.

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
| `agente.omit_typed` | A typed fragment crosses only when every word in it is recognised (the closed list of `vocabulario`). |
| `facts` | Free text leaves only as catalog labels, whole numbers and Hunter's own wording (`facts.VOCABULARY`, which shares no word with `vocabulario.NAMESAKES`). |
| `providers.call_tools` | One step of a tool loop in Anthropic's format or the OpenAI-compatible one DeepSeek uses; a reply is handed back untouched on the next step. |
| `agente_key.reserve` | A tool loop's worst case (six calls, each later one carrying every lookup text at its ceiling) is reserved against the daily budget before the key is read. |

The use `asistente` (`copiloto.USE`) keeps its price, its daily budget (`second_reader.BUDGET_VIAS`) and its old
`uso.jsonl` lines, which the spend readers still count; no screen asks with it.

## Tu plan de Claude

`providers.PROVIDERS["claude_plan"]` is the person's own Claude subscription, reached only through their unmodified
`claude -p` (`claude_code.py`, `docs/llm-safety.md`). Claude Code shows no «extra usage» setting, so every plan send
needs the person's word that it is off, given once in Ajustes → Claude y gastos, «Tu plan de Claude»
(`settings_ui.plan_html`, `POST /ajustes/claude/plan`). The confirmation is bound to the signed-in account
(`claude_code.identity`): another account is asked again and `claude_code.run` refuses it at launch. It is kept under
the same `copiloto` key of `segundo_lector/estado.json` the tab used (`second_reader.confirmed_account`), so nobody
confirms again after the update. While `claude_code.QUOTA_BLOCK` stands the box only explains the block and the
program is not asked about the account. `claude_code.claude_status` caches `claude auth status` for a minute and
`app.py` warms it before the app lock on `/ajustes/claude`.

## Pruebas

`tests/test_copiloto.py` uses a synthetic search; `tests/test_agente.py` checks the scrub; `tests/test_agente_key.py`
checks both wire formats of `call_tools` with fake openers; `tests/test_claude_plan_confirmation.py` drives «Tu plan de
Claude» with a stand-in `claude` (`tests/claude_standin.py`). No test opens the private data or reaches the network.
