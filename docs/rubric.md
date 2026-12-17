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

`tooling/evaluator.py`. One reading per role replaces the second reader below and fit by role: they stay documented
as history and are reachable only from `/comparar` (`fit_mode`). The switch is the old «Segundo lector» one, now
«Evaluación» in Ajustes → Claude y gastos.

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
  The profile's places and pay are never in the request. Only titles, levels, skills, sectors, the four fit lists, the
  criteria's maxima and the disqualifiers are.
- **Without a verified reading** (no key, no budget, a failed or unverifiable answer, the switch off) the keyword rules
  stand in and the role says «Reglas · sin lectura · motivo».
- **Model:** the person picks it for «Calificar vacantes»: Anthropic with their key (Haiku 5.5 by default) or their own
  Claude plan through the unmodified Claude Code program, with no tools, no key and no money (`second_reader.Caller._ask_plan`,
  at most `PLAN_DAILY_READINGS` a day). The plan path needs the confirmation of Tu copiloto and, while
  `claude_code.QUOTA_BLOCK` is set because Hunter cannot read whether extra usage is on, nothing is launched.
- **Cache and re-reading:** `segundo_lector/evaluacion/`, keyed by posting text, what the request says about the profiles,
  provider and model. A change to any of them (the lists and weights included) is read again by the next search, within the daily budget, without asking. Roles
  are read newest first.

## Second reader (Claude, optional)

Keywords miss synonyms and paraphrase ("client-facing technical deployments"
is "forward deployed"), the real scope of a role, required versus
nice-to-have, and a remote role that includes your country without naming it.
`tooling/second_reader.py` has Claude read the full description against your
profiles and propose an **adjustment** on top of the rules:

- **The rules stay the auditable floor.** Everything above is computed first
  and shown on its own; the role screen shows the rules score, Claude's
  adjustment and each reason separately.
- **Every reason quotes the posting.** Each carries signed points and a
  verbatim quote. Code checks every quote on every view (ignoring case,
  accents and punctuation; at least three words); a reason whose quote is not
  in the posting is dropped with its points and listed as dropped.
- **Bounded.** Kept reasons sum to at most ±25 and the final score stays in
  0..100. Thresholds and the adjacent-lane cap apply to the adjusted score.
  Each profile gets its own adjustment; the best final score still wins.
- **Only what can change.** Roles that ±25 cannot lift to CONSIDER, and roles
  a disqualifier zeroes, are never sent.
- **What leaves the Mac:** the job text (company, title, location and
  description, without the `JD.md` header) and your profiles, with the keyword
  breakdown computed from those two alone (never the warm-path or brand
  deltas). Never the CV, contacts, notes or recordings. Same transports,
  Keychain key and JSON-validated answer as [drafting](drafting.md): a cut,
  refused or malformed answer saves nothing and the role keeps its rules
  score.
- **Provider per use (Ajustes → Claude y gastos).** Anthropic is the default provider
  everywhere (`job-search-as-a-process.anthropic` / `api-key` in the Keychain).
  Ajustes → Claude y gastos → **Modelos de IA** can switch each use — calificación,
  borradores, coaching — to another provider (today DeepSeek, OpenAI-compatible,
  key in `job-search-as-a-process.deepseek` / `api-key`, saved from the app
  itself and never to a file). Each row shows the chosen model, its tradeoff
  tag and the estimated cost of one call in cents; **which data
  leaves, and the company that receives it today**, is under the row's folded «Qué se envía»,
  while each option group's heading states that company's conditions;
  DeepSeek processes and stores inputs in China and its privacy policy allows
  training on them unless you opt out, so the choice is explicit per use.
  `tooling/providers.py` owns the catalog, the prices (`PRICES`, verified
  against the official pages with the date in a comment) and the DeepSeek
  transport, which mirrors `call_api`'s hardening; schema answers are requested
  as JSON objects and keep the same code-side validation. A changed provider
  or model re-reads open roles (the cache id includes both).
- **When it calls:** in the daily triage (`triage.py daily`, **Buscar
  ahora**) and when you paste or send a description. Page views only read the
  cache in `data/segundo_lector/lecturas/`, kept per role, description hash,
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
  estimate, then settles from recorded tokens using `PRICES`. Only the second
  reader consumes this budget; the monthly estimate includes drafts and coaching
  too. **Buscar ahora** reads every eligible uncached role that fits. The rest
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
  line. Both use the Caller's normal timeout, outside the lock. The scheduler releases its outer lock for triage;
  `DAILY_DEFER_TRIAGE=1` is its internal discovery-only shell mode.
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

## Fit by role (superseded by the evaluation)

The evaluation above replaced this formula, its switch and «Revisar K vacantes»; the text below describes the earlier
design, which only `/comparar` and `fit_mode=True` still run.

Fit by role redesign: score how the role actually looks, how
well it uses your strengths and whether you would learn, instead of keyword
points. `tooling/role_fit.py`, switched in Lo que busco → **Encaje por rol** (turning it on confirms the daily
budget); off, nothing changes and nothing is asked. The lists form lives there too.
«Revisar K vacantes (≈US$X)» shows the exact text, the typical cost (average of the last 50
real readings, from 10; else 3,800/4,900 tokens) and a cap (1.5× typical, never below one
reading's worst case), then reads in the background without passing the cap
(`fit_review.py`, `second_reader.RunCap`; logged `via: "encaje_manual"`, outside the daily
budget). Automatic searches read only roles that never had a reading; stale ones wait for it.

- **Filters, not points.** Geography, minimum salary (`comp.hard_floor`) and
  disqualifiers become pass/fail checks (`triage.filters`). Only a "fail"
  stops a role, at 0 and without asking the model: a location matching none
  of your places (location or description), a published salary below the
  floor, a disqualifier. Nothing published to check ("unknown") or nothing
  configured ("inactive") lets the role through. Unlike the old 15 geography
  points, a role outside your places can no longer pass on strong fit.
- **Three parts, your weights.** Each profile keeps four lists under `fit:`
  (`do`, `avoid`, `strengths`, `learn`), `weights` (default role 5, strengths
  4, learning 3: 42% / 33% / 25%) and `ideal_new` (default 50). The model lists
  the role's real responsibilities (what the posting says you would do, not
  the title or the brand), each with a verbatim quote, a central (×2) or
  secondary (×1) weight and the exact names from your lists it is, avoids,
  uses or grows. Code then computes:
  - **Role** = (weight of responsibilities on your do list − weight on your
    avoid list) / total weight, floored at 0.
  - **Strengths** = weight of responsibilities that use a strength / total.
  - **Learning**: a responsibility with no strength is new, one that uses a
    strength and grows a learn item is half new. The share of new work goes
    through a curve that is 1 at `ideal_new` and falls linearly to 0 at 0% and
    100% new, times the share of the new part that is on your learn list.
  - **Score** = 100 × weighted mean of the three parts; the warm-path bonus
    and brand gate stack as before; thresholds as before; no adjacent-lane cap
    (the reading replaces the lane keywords). The scores table keeps the rules
    verdict; `opportunities.score` takes the final one.
- **Broad lists do not flatten scores.** Every share is over the role's
  responsibilities, never over your lists: marking every strength cannot lift
  a role whose work uses none of them. If almost everything is marked, put
  `*` before your top items (`"* program management"`); when a list has any,
  a match on the rest of that list counts 60% (`TOP_REST`). Ajustes → Laboratorio warns
  when do or strengths has more than six items and no `*`.
- **Verified like the second reader.** Code checks every quote (≥3 words,
  verbatim, ignoring case/accents/punctuation) and every name (must be one of
  your own) on every read; a responsibility without its quote is dropped and
  listed. Weights, `ideal_new` and `*` markers are never sent, so changing them
  rescores from the cache; a changed list is read again.
- **What leaves the Mac:** the job text and the four lists of each profile
  that passed the filters, nothing else (no geography, salary, notes, CV).
  Same provider selector, Keychain key, daily money budget (`via: "encaje"` in
  `uso.jsonl`) and cache rules as the second reader (`segundo_lector/encaje/`,
  per role, description, lists, provider and model). On, it replaces the
  second reader's calls (cached second readings still apply to the fallback).
- **Fallback.** No lists, no key, over budget, a failed or malformed answer,
  or a reading with no verified responsibility: the role keeps the current
  system (rules plus any cached second reading) and the role page says why.
  When any profile has a fit score, only fit-scored profiles compete, so the
  two scales are never compared.

**Compare before switching.** `tooling/fit_compare.py` scores the roles you
already decided in Decidir (latest `app_decisions` per role: Postular against
Descartar; holds apart; only roles with a JD.md) with the current system, the
new one, and the fit reading without filters, and reports how well each
separates them: AUC, mean scores, gate agreement, the rank of each applied
role and the min–max of each fit part. It never writes the pipeline: the CLI
copies the DB to a private temporary directory and opens it read-only, and
`--answers FILE` (`{role key: model answer JSON}`) runs the new system on
recorded or simulated answers without a model or a cache write. In the app,
**/comparar** (linked from Ajustes → Laboratorio) shows the same report from the cache,
and only its «Leer con el modelo» button buys the missing readings for decided
roles, within the daily budget. With a handful of decisions the numbers are a
sanity check, not statistics; the report lists its own limitations.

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
