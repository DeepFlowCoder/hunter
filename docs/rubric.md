# The scoring rubric

A role is scored on **six dimensions that sum to 100**. The shape matters more
than any specific number: title, seniority, geography, comp, skills, and sector.
Tune the values to your own profile — the structure is the reusable part.

## Dimensions (max points)

| # | Dimension | Max | What it captures |
|---|---|---|---|
| 1 | Title | 25 | Is this the role you want, or adjacent to it? |
| 2 | Seniority | 10 | Is the level right (stretch is fine, mismatch is not)? |
| 3 | Geography | 15 | Can you actually work there, legally and practically? |
| 4 | Compensation | 15 | Is the band in your range (or disclosed at all)? |
| 5 | Skills | 20 | Does it match your skill keywords? |
| 6 | Sector | 15 | Is the company's sector one where you thrive? |

### Compensation without a range

A profile may set only `comp.hard_floor`. When both band endpoints are zero and
the minimum is nonzero, a published salary below that minimum earns the
`below_floor` points; one at or above it earns the `in_band` points. A posting
with no salary always earns the neutral `not_disclosed` points.

Hunter has no exchange-rate source. Bienvenida saves the salary currency implied
by the person's country, and the survey saves its currency with the minimum it
changes. A lone-minimum comparison happens only when the posting explicitly
names the profile's currency (USD, EUR or MXN, or €) and states an annual or
hourly period, and no monthly one; otherwise it earns `not_disclosed`. The
fit-by-role salary filter and the map's salary ratio follow the same rule.
Monthly pay is not converted.
A configured salary band keeps its existing scoring behavior.

## Thresholds

These are the default thresholds before the adjacent-lane cap. A profile can
override them with `rubric.thresholds.apply` and `rubric.thresholds.consider_floor`.

| Recommendation | Score |
|---|---|
| **APPLY** | ≥ 75 |
| **CONSIDER** | ≥ 60 and < 75 |
| **SKIP** | < 60 |

The thresholds matter more than the exact points. They turn a fuzzy "should I
apply?" into a mechanical "the rubric said so."

## Skills groups and multiple profiles

The skills dimension can be a flat keyword list or **groups** of keywords
(`skills.groups` in the profile). With groups, the dimension's points split
evenly across groups, so a role blending several skill families — say
consulting + marketplace expertise + AI building — scores near full marks
while a single-family role earns only its own family's share.

A keyword counts as a whole word. A one-letter keyword such as R or C counts
only standing alone, so R never matches R&D and C never matches C-level, C++,
C# or C.V.

You can also keep **one profile per target role family** (e.g. an AI/FDE
profile and a Program/Strategy & Operations profile) in `data/profiles/`.
Every role is scored against every profile and the best fit wins; the report
names the winning profile and lane. Keep the rubric shape and thresholds
identical across profiles so the scores stay comparable.

## Lanes

Tag every role with a **lane** — a priority bucket. A role can match keywords
from several lanes; the lane determines priority order and tie-breaking, not
just classification. Typical lanes:

- **Spine lane** — the role family you're actually strongest in (and that
  converts). Wins ties.
- **Next-step lane** — the realistic promotion toward your aspiration.
- **Adjacent** — operations-flavored but not clearly your lane.
- **Skip** — the rubric already said no.

## Deltas (stacking adjustments)

Base dimension points are not the whole story. Deltas stack on top:

- **Warm-path bonus** — prior interview history, a referral, or recruiter
  inbound adds points. Guard: only when the base score is already near
  threshold — a bonus never resurrects a SKIP.
- **Adjacent cap** — adjacent-lane roles cap at CONSIDER; they never get
  full tailoring effort.
- **Brand gate** — the same title at a recognized brand is a different role
  than at an unknown company; treat it as a different lane, not a delta.

## Hard disqualifiers

Some things are not a score — they're an instant zero. Examples: wrong country
with no sponsorship, junior title for a senior profile, "pure" customer service
when you're an operations lead, staffing/body-shop sectors. Keep this list
short, explicit, and non-negotiable.

## Evaluation (Claude, on by default)

`tooling/evaluator.py`. One reading per role replaces the retired second reader and fit-by-role formula.
The switch is the old «Segundo lector» one, now «Evaluación» in Ajustes → Claude y gastos.

- **What Claude returns, per profile:** the points of five criteria (0 to each one's maximum), each with a verbatim
  quote of the posting and one sentence; the fragment of the posting that says where the job is and what it pays; the
  profile's disqualifiers the posting meets by meaning, with their quote; and a confidence. Never a total.
- **What code does:** the criteria's maxima are role 30, strengths 25, level 15, learning 15, sector 15; the profile's
  role, strengths and learning weights (Lo que busco) share those first, second and fourth 70 points (`evaluator.maxima`).
  Points count only with a quote of at least 3 words that `claims.quoted` finds in the posting (0 points stand without
  one); otherwise the criterion counts 0 and the page lists it under «Descartadas, no cuentan». The verified points add
  up, the warm-path and brand deltas apply as before and the thresholds (75 / 60) decide. Fewer than three graded
  criteria is no reading. A disqualifier counts only if its name is one of the person's own and its quote verifies;
  then the role is a SKIP at 0.
- **Place and pay** are compared by code on the Mac, from the place and pay fragments Claude quoted that are in the
  posting (`triage._quoted_checks`: geography, minimum salary); a quoted place or pay outside the profile is a SKIP at
  0. No keyword or number pattern decides a role by itself, and a fragment Claude did not quote counts as unknown.
  The profile's places and pay are never in the request. Only titles, levels, skills, sectors, the four fit lists (an item
  the person marked with «*» goes as «principal»), the ideal share of new work (Punto ideal de novedad, which Claude uses
  to grade learning), the criteria's maxima and the disqualifiers are.
  When a profile's lists are empty, Claude grades role against the titles the profile seeks (the work the posting describes
  against the work of those titles, not their words), strengths against its skills, and learning against what is new
  to its skills and sectors; the card says so.
- **Without a verified reading** (no key, no budget, a failed or unverifiable answer, the switch off) the keyword rules
  stand in and the role says «Reglas · sin lectura · motivo».
- **Model:** the person picks it for «Calificar vacantes»: Anthropic with their key (Haiku 5.5 by default) or their own
  Claude plan through the unmodified Claude Code program, with no tools, no key and no money (`second_reader.Caller._ask_plan`,
  at most `PLAN_DAILY_READINGS` a day). The plan path needs the confirmation in Ajustes → Claude y gastos («Tu plan de Claude») and, while
  `claude_code.QUOTA_BLOCK` is set because Hunter cannot read whether extra usage is on, nothing is launched.
- **Cache and re-reading:** `segundo_lector/evaluacion/`, keyed by posting text, what the request says about the profiles,
  provider and model. A change to any of them (the lists and weights included) is read again by the next search, within the daily budget, without asking. Roles
  are read newest first.

In the code: the one switch is `second_reader.enabled`, which also counts an old «Encaje por rol» switch that was on.
`triage.score_jd_multi` uses the evaluation whenever a role key is given; without one it returns the rules-only
baseline that `/comparar` uses. Every plan send counts toward `PLAN_DAILY_READINGS` (a launch refused by
`claude_code.QUOTA_BLOCK` does not), and plan sends never enter the money budget. «Encaje por rol»'s switch, review
run and screens are gone: Lo que busco keeps only the lists form, and restores empty lists from `.backups/`.

## Provider per use (Ajustes → Claude y gastos)

Anthropic is the default provider everywhere (`job-search-as-a-process.anthropic` / `api-key` in the Keychain).
Ajustes → Claude y gastos → **Modelos de IA** can switch each use — calificación, borradores, coaching — to another
provider (today DeepSeek, OpenAI-compatible, key in `job-search-as-a-process.deepseek` / `api-key`, saved from the
app itself and never to a file). Each row shows the chosen model, its tradeoff tag and the estimated cost of one call
in cents; **which data leaves, and the company that receives it today**, is under the row's folded «Qué se envía»,
while each option group's heading states that company's conditions. DeepSeek processes and stores inputs in China and
its privacy policy allows training on them unless you opt out, so the choice is explicit per use.
`tooling/providers.py` owns the catalog, the prices (`PRICES`, verified against the official pages with the date in a
comment) and the DeepSeek transport, which mirrors `call_api`'s hardening; schema answers are requested as JSON
objects and keep the same code-side validation. A changed provider or model re-reads open roles (the cache id includes
both). The uses are calificación, borradores, cv, coaching, preparación, perfil, asistente, negociacion and correo;
`second_reader.selection` and `set_selection` keep each choice in the private `segundo_lector/estado.json`, and the
defaults stay Anthropic with the models in `providers.PRICES`.
- **When it calls:** in the daily triage (`triage.py daily`, **Buscar
  ahora**) and when you paste or send a description. Page views only read the
  cache in `data/segundo_lector/evaluacion/`, kept per role, description hash,
  profile hash and model, so nothing is asked twice; editing a profile
  re-reads open roles at the next search. `SECOND_READER_DIR` moves the folder.
- **Cost:** `claude-haiku-5-5` by default (`SECOND_READER_MODEL` changes it;
  a Ajustes → Claude y gastos choice wins over the default). Prices per model live in
  `providers.PRICES`; an unknown price blocks new budgeted calls.
  Every call's input and output tokens go to `data/segundo_lector/uso.jsonl`,
  rejected answers included (they were billed), and **Ajustes → Claude y gastos** shows this
  month's estimated spend. Failed calls are logged even without usage tokens:
  HTTP status and sanitized `error.type`/`error.message`, or timeout/network
  category. No credentials or echoed job/profile text are saved. Ajustes → Claude y gastos
  shows the latest failure and a plain-language explanation; it never reads
  credentials just to display that status.
- **Daily budget:** Ajustes → Claude y gastos configures a money limit (default USD 1/day;
  zero pauses new readings). Each attempt reserves a conservative upper
  estimate, then settles from recorded tokens using `PRICES`. The budgeted uses are listed in
  `second_reader.BUDGET_VIAS`; the monthly estimate includes drafts and coaching too. **Buscar ahora** reads every eligible uncached role that fits. The rest
  retain rules scores and stay pending; Ajustes → Claude y gastos counts them and explains
  insufficient budget or an unknown model price. They can be read on a later
  day's search. See [llm-safety.md](llm-safety.md) for reservation/crash semantics
  and the prompt-injection threat model.
- **Responsiveness:** daily LLM calls use a 30-second HTTP timeout and stop
  after two consecutive failures; remaining jobs keep rules/cached scores.
  Only automatic daily readings retry 429, 529 and timeouts with bounded
  exponential backoff and jitter, outside the lock; retries count toward the
  same two-consecutive-failure breaker. Never retry 400/401. Manual capture,
  drafts and coaching make one attempt and show a concrete cause on failure.
  `run_daily(..., lock=...)` snapshots inputs under the app lock, calls outside
  it, and reopens the DB and recomputes from current inputs/cache under it.
  No copy-through-`WORK` connection spans a network call. Captures and pasted
  descriptions save their local score first. From the app the model then reads
  in the background (`llm_jobs.Jobs.read_role`); mail and daily captures read in
  line. Both use the Caller's normal timeout, outside the lock. The scheduled run holds no outer lock: each
  step of `daily.sh`, triage included, takes the app's lock only around its own reads and writes.
- **Off switch** in Ajustes → Claude y gastos: off means rules only, exactly as before.
  Without a key in the Keychain everything works as before too, with no
  errors.

`triage.py score` stays rules-only. In the database, `scores` keeps the rules
verdict and `opportunities` the final one.

Messages API contract checked against Anthropic's documentation on 2026-12-01:
[`output_config.format`](https://platform.claude.com/docs/en/build-with-claude/structured-outputs)
with `type: "json_schema"` and `schema` is valid, with no beta header needed.
[`claude-haiku-5-5`](https://platform.claude.com/docs/en/models/haiku-5-5/overview)
accepts the current `max_tokens=8000` (maximum output 128K; thinking also
uses that budget). `Content-Type: application/json`, `x-api-key` and
[`anthropic-version: 2023-06-01`](https://platform.claude.com/docs/en/api/versioning)
remain valid. The request needed no format correction. An offline contract
test checks the outgoing body and headers; no live API call verifies account
access or availability.

## Fit by role (retired)

The evaluation above replaced the earlier fit formula (a model tagging responsibilities against the person's lists,
and code computing role, strengths and learning shares), its switch and «Revisar K vacantes»; that code is gone.
What stays of it: the four lists and the weights under `fit:` in each profile (`role_fit.prefs`), which the evaluator
sends and uses to share the 70 points of role, strengths and learning; `role_fit.enabled` is the evaluation's switch.
`role_fit.ready` says whether a profile has what to do and strengths to compare against, and `role_fit.Recorded` stands in for the model with a comparison's recorded answers.

**Compare before switching.** `tooling/fit_compare.py` scores the roles you
already decided in Decidir (latest `app_decisions` per role: Postular against
Descartar; holds apart; only roles with a JD.md) with the rules-only baseline
and the evaluation, and reports how well each
separates them: AUC, mean scores, gate agreement, the rank of each applied
role and the min–max of each criterion. It never writes the pipeline: the CLI
copies the DB to a private temporary directory and opens it read-only, and
`--answers FILE` (`{role key: model answer JSON}`) runs the new system on
recorded or simulated answers without a model or a cache write. In the app,
**/comparar** (linked from Ajustes → Laboratorio) shows the same report from the cache,
and only its «Leer con el modelo» button buys the missing readings for decided
roles, within the daily budget. With a handful of decisions the numbers are a
sanity check, not statistics; the report lists its own limitations.

**Measuring another model.** /comparar has a second button, «Leer con el retador»: it reads the decided roles with one
challenger model (`second_reader.challenger`: Opus 5.6 unless the person picks another of the catalog), with the person's
key and daily budget, one reading per role and never twice for a stored one. The readings are cached under the challenger's
own id and no screen reads them for a score: `evaluator.read(sel=...)` is used only here. The table gains a row per model
and `python3 -m tooling.fit_compare` prints one line per model («puntaje mínimo: k/n postuladas pasan, k/n descartadas no
pasan») from the cache, over the roles every model read, calling none. The number to beat is the line of the chosen model
(claude-haiku-5-5 by default). Not built here, a proposal for its own issue (it changes a score): if the challenger gets
more decisions right without worsening either count, re-read the doubtful readings (the per-role review) by themselves
with a new use the person turns on once.

## Why a rubric and not a feeling

A rubric has three jobs:

1. **Make "no" cheap.** Sub-threshold roles are disposed mechanically, without
   spending a human minute on them.
2. **Make the decision auditable.** When you wonder "why did I apply to that
   one?", the score is the answer.
3. **Stop leakage.** The single most expensive failure in a job search is
   applying to roles your own grader said to skip — and it happens constantly
   without a gate.

The rubric is a template, not a truth. Tune it with evidence: every time a
score disagrees with an actual outcome, adjust the rubric, then re-score.
