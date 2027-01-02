# Discovery — feeding the gate automatically

Discovery is the cheap end of the funnel (see `methodology.md` §1). This
module automates it: every morning it reads the public job boards of the
companies you target, writes each new role as an opportunity folder with a
`JD.md`, and hands them to the deterministic triage gate. It finds roles. It
does not score them, judge them, or apply to them.

```
data/targets.yaml ──► discover.py run ──► Opportunities/<Company>_<Role>/JD.md
                                     └──► pipeline_db (undispositioned rows)
                                                │
                       triage.py daily --report ◄┘
                                │
                                ├──► data/reports/<date>.html   (APPLY + CONSIDER, by score)
                                └──► the same summary in the terminal
```

## What it reads

Only public, unauthenticated sources. No login, no cookies, no scraping
of LinkedIn or Indeed.

| ATS | Endpoint |
|---|---|
| Greenhouse | `boards-api.greenhouse.io/v1/boards/<token>/jobs?content=true`; a filtered target or one over the size limit reads `/jobs` without content, then `/jobs/<id>` only for roles that pass them |
| Lever | `api.lever.co/v0/postings/<token>?mode=json`; oversized responses use `limit` and `skip` |
| Ashby | `api.ashbyhq.com/posting-api/job-board/<token>?includeCompensation=true` |
| Amazon (`own-site`) | `amazon.jobs/en/search.json?base_query=&loc_query=Spain&country=ESP&offset=0&result_limit=100` |
| Google (`own-site`) | `www.google.com/about/careers/applications/jobs/results/?location=Spain&page=1&hl=en` (embedded JSON in public HTML) |
| Microsoft (`own-site`) | `apply.careers.microsoft.com/api/pcsx/search?domain=microsoft.com&location=Spain&start=0&num=2`, then `/api/pcsx/position_details?position_id=<id>&domain=microsoft.com` |

Get on Board (`ats: getonboard`, added from Fuentes) is read through its
[public API](https://www.getonbrd.com/api-doc.html), free and keyless, by
`tooling/getonboard.py`:

| Request | When |
|---|---|
| `GET /api/v0/categories` | once per search |
| `GET /api/v0/categories/<slug>/jobs?country_code=<MX>&per_page=120&page=<n>&expand[]=company&expand[]=location_cities` | per category and page |

The query carries only the category and the person's own country (the API
answers with that country's postings and its remote ones); never a title, city,
profile or anything else. Title and city filters, `geography.in_geo` and the
entry's own filters run on this Mac afterwards, then the normal score and
75 gate. Its terms (section 7.1) ask for the credit and link, which Hunter
keeps: each role shows «Get on Board» as its source and links to the original
posting (`public_url`), and nothing about applicants is read or collected. A
company already read through its own board is skipped here, so a role is not
brought twice. The API publishes no numeric rate limit: reads are spaced 2 s
apart with a cap of 60 requests per run. A failed page fails the whole source
for that run (nothing partial is ingested); a 429 gets the one end-of-run retry.
Salary is stored as published, with no currency or period, because the API
states neither. The terms also ask that postings the API stops returning be
removed within 24 hours: after each complete read, a Get on Board role the API
no longer lists and the person has not decided on becomes «Caducada» (status
`Expired`, a line in its folder's decision log), which takes it out of Decidir.
Roles with a decision or stage keep their folder and state, and a read that
fails or lists nothing retires nothing.

Additional own-site endpoints:

| System | Public endpoint |
|---|---|
| Workday | POST `https://<verified-host>/wday/cxs/<tenant>/<site>/jobs`; GET the same base plus the returned `/job/...` path |
| Eightfold | GET `https://<verified-host>/api/pcsx/search?domain=<domain>&location=Mexico&start=0&num=20`, then `/api/pcsx/position_details` |
| BambooHR | GET `https://<verified-host>/careers/list`, then `/careers/<id>/detail` |
| Teamtailor | GET `https://careers.innovamat.com/jobs.rss` |

Targets with `ats: own-site` use the company routes in
[`tooling/career_sites.py`](../tooling/career_sites.py), case/accent insensitive,
without changing the private targets file. `Amazon / AWS` selects Amazon too.
An explicit registered token (for example `bbva` or `amazon`) supports a different
display name. Arbitrary hosts/tokens are never probed. Clara reads the complete Greenhouse response directly
and keeps its Greenhouse source/board identity for dedup. This own-site route does not use the index fallback.
Companies without a reader appear in **Fuentes** as **no se lee automáticamente**
with the system/reason, even before the first search or with an old report.
Runtime failures of supported readers still show their actual error.

It is polite by construction: at least 1s
between requests to the same host, a 20s timeout, up to 3 retries with
exponential backoff on 429/5xx/network errors (honoring `Retry-After`), and a
User-Agent that says what it is. Responses are capped at 2,000,000 bytes (the
manual-capture ceiling); the daily search rejects redirects, including same-host redirects,
so no redirect can bypass the LinkedIn guard or send a probe elsewhere. A link the person
sends (`capture.py`) follows at most 3 redirects, and every hop passes the same checks as the
first: http(s) without credentials, never LinkedIn, only public IP addresses.
A board that fails (bad token, outage) is
reported in the run summary and the morning report. It never stops the other
boards from running.

Large boards still use the same per-response ceiling:

- **Direct Greenhouse entries.** A title, location or city filter selects the light index first. Without a filter,
  only an oversized response triggers this second path. Hunter checks the [index](https://docs.greenhouse.io/job-board.html)
  for distinct IDs and the published total when present. It applies the saved filters locally, then requests
  the matching details (at most 200), checking each ID and description. Above 200 it asks the person to
  narrow their filters; it neither changes them nor saves a truncated result.
- **Lever.** After an oversized response, Hunter uses the [public pagination contract](https://github.com/lever/postings-api#get-a-list-of-job-postings).
  It starts at 20 postings per page, halves the page size on overflow and advances by the number returned.
  Only an empty page after postings confirms the end. Overlapping IDs, a hosted URL from a different board or posting, an invalid page, or exhaustion of
  the 100-page-request budget (including attempts at smaller sizes) fails the board, not the other targets.
- **Ashby.** The [public posting API](https://developers.ashbyhq.com/docs/public-job-posting-api) has no documented pagination.
  An oversized list remains an explicit failure. Hunter does not extract hosted HTML as a substitute: its
  [robots rules](https://jobs.ashbyhq.com/robots.txt) are not permission, and the documented
  [partner feed](https://developers.ashbyhq.com/docs/dedicated-partner-job-feeds) requires enrollment and employer opt-in.
  Small API responses still use the same listed jobs, locations, remote status and published compensation.

These Greenhouse and Lever multi-request reads have five minutes. Host waits and retry delays may not
start a request beyond that deadline. A deadline during a body transfer interrupts that response, even if it is still receiving bytes.
A failed board contributes no roles.

Microsoft has stricter limits: requests ask for two results, wait at least five
seconds between calls, and stop at 40 HTTP attempts per client/run, including
retries and detail requests. HTTP 429 immediately defers the host for the rest
of the run and reports **try later**, with the server’s `Retry-After` when present.
There is no same-run retry, including for another Microsoft target. Deferring
avoids retrying before any `Retry-After` expires. Other temporary failures use
exponential backoff. The daily command creates a fresh client each run;
injected clients should also be fresh per run.

Every adapter returns the same normalized record: source, company, board token,
external id, title, location, remote flag, published comp (if any), URL,
posting date, plain-text description.

## Company-site contracts and geography

The first three public sources were inspected on 2026-11-25; the additional
contracts and inventory below were inspected on 2026-12-01. They are site internals,
not supported vendor APIs; contract checks are deliberately strict. All reads
are unauthenticated, with no cookies, credentials, browser automation or
JavaScript evaluation at runtime. Workday search uses a read-only JSON POST;
all other requests use GET.

- **Amazon:** [public search JSON](https://amazon.jobs/en/search.json?base_query=&loc_query=Madrid&offset=0&result_limit=2&country=ESP).
  `base_query`, `loc_query`, `offset`, and `result_limit` are accepted. In the
  observed response, `loc_query=Madrid` alone returned unrelated countries, so
  discovery also sends `country=ESP` or `MEX` and filters locations locally.
  It walks offsets using the actual returned row count and `hits`, uses
  `id_icims` as the stable posting ID, and reads full descriptions and
  qualifications from search results. All published locations are checked;
  a location's explicit `type: REMOTE` establishes remote eligibility.
- **Google:** [public search page](https://www.google.com/about/careers/applications/jobs/results/?location=Madrid%2C%20Spain).
  The old `/api/v3/search/` URLs returned 404. The current `r06xKb` batch RPC
  rejected GET with 405; discovery does not call that POST endpoint. Instead,
  it reads the `ds:1` `AF_initDataCallback` JSON embedded in the public HTML,
  including description sections, all locations, timestamps, and the explicit
  remote indicator. It follows `page` with the embedded total. Missing wrappers
  or shifted positional fields produce **source changed**; the parser never
  guesses another data block or executes the script.
- **Microsoft:** [public pcsx search](https://apply.careers.microsoft.com/api/pcsx/search?domain=microsoft.com&location=Madrid&start=0&num=2).
  `data.positions` contains summaries, with full descriptions in
  [position details](https://apply.careers.microsoft.com/api/pcsx/position_details?position_id=1970393557044635&domain=microsoft.com).
  The observed search returned six rows despite `num=2`, so offsets advance by
  actual row count, using `data.count` when available or an empty final page.
  Title/location filters run before detail reads. Search `workLocationOption`
  said `onsite` even for a remote posting: only detail `efcustomTextWorkSite`
  establishes remote/hybrid/on-site status. Live research stopped after rate
  limiting; subsequent validation uses offline recorded excerpts only.

Own-site `geos` actively filters results (`tooling/geography.py` owns the rules).
A geo is a city as written (`Bogotá`, `Lisboa`; `CDMX`, `Mexico City` and
`Ciudad de México` are known spellings of one city), a country in English or
Spanish (any published location in it), or remote work: `Remote Spain`,
`España (remoto)`, `Remote Mexico` or `Remote Spain/Mexico` require published
remote eligibility in the named country. A city names its country with a comma
(`Bogotá, Colombia`); without one it belongs to the country the person chose in
the Bienvenida. Countries are the table in `geography.COUNTRIES`; the company
sites are asked for each one by name.
The person's own place is `location: {country: CO, cities: [Bogotá]}` in the
targets file, written by the Bienvenida. Bare `Remote`, or no `geos` at all,
means their cities plus remote work in their country. With no `location`
and no geos or cities, an own-site target fails with «no geography» instead of
guessing a city. Matching ignores case and accents; combined city forms such as
`Madrid/Barcelona` are accepted. Unknown geography fails the target instead of
broadening it. Searches cover the relevant countries, then apply these rules to
each published location. Existing title and `location_include` filters still apply.

Own-site roles use `source: own-site` and stable boards `amazon`, `google`,
`microsoft`, so equal IDs at different employers cannot collide. Normalized
compensation is unset; any published pay text stays in the full JD for triage.

Malformed payloads, changed fields, missing details, repeated pages or premature
pagination endings report **source changed** in `failed` and the morning report.
A 100-page search guard and Microsoft's request cap also fail clearly. No partial
target is ingested after a failed page or detail request; other targets continue.
An empty result is successful. Large Microsoft targets that reach the cap should
use narrower title filters before another run.

## Own-site inventory — checked 2026-12-01

The own-site routes below were verified against each company's public careers page on that date. The table lists every company checked, with or without a reader (rows saying "No reader" have none yet).
These are public company/vendor observations.
“Portal” means the public surface was verified but its underlying ATS was not
exposed/confirmed; it does not assert the company has no ATS.

| Real system / public surface | Company and checked public page | Coverage after change / evidence |
|---|---|---|
| Workday | [Salesforce](https://salesforce.wd12.myworkdayjobs.com/External_Career_Site) | New; CXS POST returned `total`, `jobPostings`, country facets; current tenant is **wd12**, not wd1. |
| Workday | [BBVA](https://bbva.wd3.myworkdayjobs.com/BBVA) | New; CXS search and full detail JSON verified, including postal-prefix location and `country.descriptor`. |
| Workday | [Banco Santander](https://santander.wd3.myworkdayjobs.com/SantanderCareers) | New; CXS search JSON verified. |
| Workday | [Sanofi](https://sanofi.wd3.myworkdayjobs.com/SanofiCareers) | New; CXS search JSON verified, including `2 Locations` summaries. |
| Workday | [Accenture](https://www.accenture.com/us-en/careers/jobsearch) → [wd103](https://accenture.wd103.myworkdayjobs.com/AccentureCareers) | New route; official page links this tenant. Live CXS returned 429; same public contract, rate limit reported, no bypass. |
| Workday (Citi tenant) | [Banamex](https://www.banamex.com/conocenos/bolsa-de-trabajo), [official example](https://jobs.citi.com/job/ciudad-de-mexico/banamex-retencion-afore/287/103097736704) → [Workday](https://citi.wd5.myworkdayjobs.com/2) | New; official Banamex role links `citi.wd5` site `2`. CXS rate limited. Banamex route searches/requires Banamex or Citibanamex in titles, avoiding relabeling unrelated Citi roles. |
| Eightfold pcsx | [Softtek](https://jobs.softtek.com/careers?domain=softtek.com) | New; search + `position_details` JSON verified; domain `softtek.com`. |
| Eightfold pcsx | [Mercado Libre](https://mercadolibre.eightfold.ai/careers) | New; search JSON verified; domain `mercadolibre.com`. |
| BambooHR | [Bitso](https://bitso.bamboohr.com/careers) | New; public `/careers/list` and `/careers/<id>/detail` verified. |
| BambooHR | [Konfío](https://konfio.bamboohr.com/careers) | New; same two public JSON endpoints verified; country-only listings require detail. |
| Greenhouse | [Clara](https://job-boards.greenhouse.io/clara) | New route to existing reader; [board metadata](https://boards-api.greenhouse.io/v1/boards/clara) verified. |
| Teamtailor | [Innovamat](https://careers.innovamat.com/jobs.rss) | New; public RSS verified, including all namespaced locations, remote status, GUID and full description. |
| Own JSON | [Amazon / AWS](https://amazon.jobs/en/) | Existing reader now recognizes the actual company label. |
| Own embedded JSON | [Google](https://www.google.com/about/careers/applications/jobs/results/) | Existing reader. |
| Eightfold pcsx | [Microsoft](https://apply.careers.microsoft.com/) | Existing reader with its stricter work-site interpretation. |
| Oracle Cloud HCM | [Oracle](https://careers.oracle.com/en/sites/jobsearch) | No reader; page loads Oracle candidate-experience assets from `eeho.fa.us2.oraclecloud.com`. |
| Oracle Cloud HCM + own portal | [Uber](https://jobs.uber.com/en/) | No reader; official portal links candidate login on `iaziqy.fa.ocs.oraclecloud.com/.../sites/UberCareers`. No login requested. |
| SuccessFactors + new own portal | [SAP](https://jobs.sap.com/en/jobs/) → [previous portal](https://careers.sap.com/) | No reader; current page explicitly says some roles remain on the previous site. Do not assume one endpoint covers both. |
| SuccessFactors | [Telefónica](https://jobs.telefonica.com/) | No reader; public page contains SuccessFactors assets. |
| IBM portal | [IBM](https://www.ibm.com/careers/search) → [candidate portal](https://careers.ibm.com/en_US/careers) | No reader; candidate portal returned a JavaScript verification challenge. Underlying provider not confirmed from the response. |
| Bain portal / Avature candidate surface | [Bain & Company](https://www.bain.com/careers/find-a-role/), [Avature](https://bain.avature.net/) | No reader; Bain's `/en/api/jobsearch/keyword/get` returned 403. Avature alone does not establish a complete public feed. |
| Factorial ATS | [Factorial](https://careers.factorial.com/) | No reader; own `CompanyPages` assets and `/job_posting/...` links. Its `/jobs.rss` is 404: **not Teamtailor**. |
| Clip portal | [Clip](https://www.payclip.com/) → [careers](https://careers.clip.mx/) → [current route](https://www.clip.mx/go/careers) | No verified reader; public career link redirects. Provider not inferred from old board names. |
| Stori portal | [Stori](https://www.storicard.com/trabaja-en-stori) | No verified reader; own Next.js job page; provider not exposed in inspected HTML. |
| Glovo portal | [Glovo](https://careers.glovoapp.com/jobs-at-glovo/) | No verified reader; own WordPress job listing. Old Greenhouse token `glovo` returned 404. |
| Perk portal | [TravelPerk / Perk](https://www.perk.com/careers/) | No verified reader; current Astro career table; old Greenhouse token `travelperk` returned 404. |

This table measures configured reader coverage, not today's successful
network responses, matching vacancies, or applications. Public Workday HTML
and some CXS calls returned 429 during inspection; a supported source can
still fail visibly at runtime.

The combined label `Banamex/Citi` also selects the verified
Citi board; the standalone `Banamex` route restricts employer identity as above.

### Additional reader contracts and limits

- **Workday:** start with an unauthenticated search POST (`limit=20`, `offset=0`,
  empty `searchText`/`appliedFacets`, except Banamex's employer search); find nested country facets by their published
  descriptors and tenant-specific parameter names, then search Spain/Mexico IDs.
  With no country facet, scan within the same hard limits. Advance by actual
  response size and published `total`; repeated or prematurely empty pages fail
  visibly. Filter titles and clearly different single cities before detail;
  multi-location, remote and country-only summaries require detail. Read full
  `jobPostingInfo`, all locations, `jobReqId`, description, `startDate` and explicit
  remote type. Never append the primary country to a different secondary location.
- **Eightfold:** reuse Microsoft's checked pcsx envelope/required fields, with
  fixed host/domain pairs above. Full detail supplies the JD and locations;
  these tenants publish `workLocationOption`, while Microsoft's known broken
  search flag remains ignored. Microsoft's special five-second/40-attempt policy
  stays confined to its host; the new tenants use the shared limits below.
  For Softtek only, a numeric zero (`postedTs: 0.0`) in a list or detail means
  the date was not published. Hunter leaves it blank rather than recording January 1970.
  No partial target is returned.
- **BambooHR:** require `meta.totalCount == len(result)` for the public list;
  read each title-matching posting's detail and verify its canonical share URL.
  Use `location` plus `atsLocation`, description and `datePosted`. Unknown numeric
  `locationType` values do not establish remote eligibility. No forms are submitted.
- **Teamtailor:** parse the single bounded RSS response; read `tt:locations`
  (city and country, else `tt:name`), `guid`, description, date and published
  remote status (`fully`, `hybrid`, `none`). An item with an empty
  `tt:locations` has no published place: it stays unlocated, the geo filter drops
  it and the board still reads; a missing `tt:locations` element is a source change.
  Reject DTD/entity declarations and job links outside the verified career host.

All four use the same `PoliteClient` as board discovery: 20s/request, 2 MB/response,
fixed hosts, no redirects (even same-host), never LinkedIn, no cookies or auth.
New hosts have a 200-attempt run budget and 1s minimum interval;
searches have the existing 100-page cap. A 429 defers that host, reporting
`Retry-After` in seconds or as an HTTP date; `discover.run` then gives each deferred target one
retry after every other target (`PoliteClient.retry_later`), waiting until `Retry-After` (else 60s) has
passed since the 429. A remaining wait over 120s, a second 429 or Microsoft gets
no retry and reports **try later**. A shared host (Citi/Banamex) gets one retry
per run. A private file beside the reports keeps each host’s deadline across searches, including restarts;
a retry never extends that deadline without a new response. These pauses travel with the search reports.
The summary keeps a `retried` entry, and the search notes when a retry recovered. Budgets persist across duplicate
targets. Failed pages/details return no partial target.
Both `geos` and `location_include` must pass; unavailable geography/remote evidence
never broadens eligibility. Contract tests use synthetic HTTP fixtures only in
[`tests/test_career_sites.py`](../tests/test_career_sites.py), plus Fuentes tests
with missing/stale reports in `tests/test_app.py`.

## Adding a source by link (Fuentes)

Ajustes → Fuentes y conexiones takes a pasted careers link
([`tooling/sources.py`](../tooling/sources.py)); nothing is saved until the
person confirms the preview.

- **Detection, no request first.** The link alone identifies Greenhouse
  (`boards`/`job-boards.greenhouse.io/<token>`, embed `?for=`), Lever, Ashby,
  Google (`google.com/about/careers`), Amazon (`amazon.jobs`), Microsoft
  (`careers.microsoft.com` hosts) and, through `career_sites.parse_url`,
  Workday (`<tenant>.wdN.myworkdayjobs.com/[locale/]<site>`), Eightfold
  (`<x>.eightfold.ai/careers?domain=<company domain>`), Teamtailor
  (`<x>.teamtailor.com`) and BambooHR (`<x>.bamboohr.com`), plus the verified
  custom domains in the fixed tables. A table tenant keeps its table board.
- **Application-page links read too.** ＋ drops a trailing `/apply` or `/apply/<step>` before reading a Workday posting
  (`career_sites.strip_apply`; the steps `autofillWithResume`, `applyManually` and `useMyLastApplication` are
  `career_sites.APPLY_STEPS`, the list `prefill.APPLY_TAIL` builds on), so the link Workday shows on its apply page
  reads the posting instead of answering HTTP 422. The same holds for Eightfold `/apply` and Teamtailor
  `/applications/new`; Lever `/apply`, Ashby `/application` and Workable `/apply` already named their posting. A path that
  continues after `/apply/<step>` (a contact page) is never read as the posting. Offline tests: `tests/test_capture_links.py`.
- **A company's own page** gets one public GET (no cookies, the shared 20s/2 MB
  transport) and redirects are followed by hand, at most three, each checked:
  http(s) only, never LinkedIn, never an IP literal, `localhost`, a dotless or a
  `.local`/`.internal`/`.lan` host. The page is only scanned for links to the
  systems above (the most frequent wins); it is never stored. No match is
  **unreadable**: the screen says so and offers «Mandar vacante».
- **Hosts.** A new Workday/Eightfold/Teamtailor/BambooHR tenant is saved as
  `ats: own-site`, `token: <system>-<tenant>` and a canonical `url` rebuilt from
  the vendor host and the reader's identifiers (tracking parameters dropped).
  Only the vendor's own domain pattern can become a host, and `parse_url`
  re-checks it each time the target loads; a custom domain is never learned
  from a page. Posting URLs never choose a host.
- **Preview.** `sources.preview` builds the target with `discover.make_target`
  (same validation as `load_targets`, file `defaults:` included) and runs the
  normal reader under a 30-request budget for the whole preview and one retry.
  Greenhouse validates and counts its index without detail reads. If a filtered count exceeds the
  daily detail cap, the person can narrow and recount before saving. Without filters that cap applies
  only if the full download does not fit, so the preview states this condition. On a board larger than
  the detail cap, changing the title or city filters at confirmation runs the preview again before saving.
  Exhausting the preview budget leaves the final count unknown, not a daily failure: the person can still
  add the source. A daily reader limit or a malformed page does not turn a partial Lever list into a
  complete preview. Detection and counting run outside the app lock; saving the confirmed entry takes it.
- **Per-company filters.** `cities` (the person's own cities and remote work in
  their country, plus whatever the entry already stores — the `geos` vocabulary) filters any board through
  the same rules as own-site geography; on own-site it replaces `geos`, which
  the screen then removes. On Greenhouse/Lever/Ashby `geos` stays an inert
  annotation. Unknown cities fail the entry. "Puestos que te interesan / que no"
  are `title_include` / `title_exclude`; an empty field removes the key so the
  file's `defaults` apply again.
- **Status.** Fuentes groups the configured companies by completed read (including zero matches),
  deferred read, failure, manual capture or not yet read. A new report marks each unsuccessful read
  as `deferred` or `error`; older reports identify pauses by the transport’s HTTP 429 reason. The last
  successful date carries forward across failed searches, including replacements on the same day.
  Per company, from the last 14 daily reports (ignoring dry runs): last
  good read and how many vacancies passed its filters (and how many were new
  that day), or the latest failure in plain Spanish (`sources.plain_failure`;
  the raw reason stays in the report and search log). Own-site companies without
  a reader say so and point to «Mandar vacante». Fuentes works out its
  unsupported-source warnings from the current configuration, even when there
  is no daily report yet.

Offline coverage: [`tests/test_sources.py`](../tests/test_sources.py) and the
Fuentes tests in `tests/test_app.py`.

## Setup

1. **Targets (private).** Copy `templates/targets.example.yaml` to
   `data/targets.yaml` and replace the example companies with yours. `data/`
   is gitignored, so your list never enters git. Each entry needs `company`,
   `ats` and, except for own-site adapters, `token` (the board slug from the
   company's job-board URL).
   Optional `title_include` / `title_exclude` / `location_include` filters keep
   a 300-role board from becoming 300 folders. `bucket`, `geos` and `why` are
   preserved as metadata; only own-site adapters also use `geos` as a filter.
   `cities` filters any board (see "Adding a source by link"); the app writes it.
2. **Profile (private).** Copy `tooling/targeting_profile.yaml` to
   `data/targeting_profile.yaml` and fill it in. `triage.py` uses that file
   whenever it exists and falls back to the tracked example otherwise. The
   report shows a warning when it was scored with the example profile.
   **More than one target role family?** Put one YAML per family in
   `data/profiles/` (examples: `tooling/profiles/ai-fde.example.yaml`,
   `tooling/profiles/program-strategy-ops.example.yaml`). When that directory
   holds any `*.yaml` it wins over the single-file profile: every role is
   scored against every profile, the highest final score wins (ties break to
   the earlier filename, so the winner is re-derivable), and the morning
   report shows the winning profile next to the lane. Keep the rubric shape
   and thresholds identical across profiles so scores stay comparable.
3. **Try it without saving vacancies or a report** (a server-requested pause still applies to the next search):
   `python3 -m tooling.discover run --dry-run`

## The daily command

```
tooling/daily.sh
```

This runs, in order:

1. `discover.py run`.
2. `python3 -m tooling.mail_sync sync --if-connected --replies` (`gmail_alerts.py` plus the optional «correo» model reader). Besides the alerts, it classifies
   pipeline-company and ATS mail that is about an application
   (`mail_replies.about_an_application`: a shared domain alone never counts, except person mail and calendar
   invitations of a followed company, after the bulk, retail and receipt checks) into
   reply, rejection and invite states, plus an interview or deadline date the mail
   names (`mail_replies.py`). It keeps states and dates only, never bodies. Fuentes'
   «Leer correos de empresas» switch turns this reading off (`docs/gmail.md`).
   The same step proposes LinkedIn recruiter messages copied to Gmail (`mail_recruiters.py`) as
   «¿Es una oportunidad?»; its own Fuentes switch turns that reading off, and only Gmail is read, never linkedin.com.
   `--dry-run` reads and judges but writes nothing: no event, no Gmail state, no stage. See «How the mail reader
   links and judges a message» below.
3. `capture_mail.py`: the roles you mailed yourself (`docs/app.md`).
4. `linkedin_alerts.py run --inbox`.
5. `linkedin_alerts.py resolve`: known boards or verified ATS discovery through
   `board_discovery.py`, with a private weekly negative cache; it never adds targets
   (see «LinkedIn job alerts»).
6. `python3 -m tooling.expiry check`: asks each open role's own site whether it
   still publishes it (see «When a posting expires»).
7. `triage.py daily --report`.
8. `daily_notice.py send`, at most once per weekday; its failure never marks the
   day's search as failed (`docs/telefono.md`).

If discovery fails, triage still runs, so yesterday's queue still gets a report.
The exit code is non-zero if any step failed.

## When a posting expires

Postings close: the role is filled, or the company takes it down. Hunter measures
the time and asks the posting's own site (`tooling/expiry.py`).

Time. A role's age counts from the day its source says it was published
(`discovered.posted_at`), else from the day Hunter found it. Its cards in Por
decidir, Decidir and its own page say «Publicada hace 12 días»; from 30 days on
(`LIKELY_DAYS`) the chip turns into a warning, «Puede estar cerrada: publicada
hace 41 días», unless its site said in the last three days that it still lists it.
Time alone never closes a role. Decidir's rows carry only the warning; the age
itself waits in the role's case.

Site. Once a day, the daily command and «Buscar ahora» (after the boards are
read) ask, for each role waiting for a decision or being prepared:

| Published on | Asked | Gone when |
|---|---|---|
| Greenhouse | `GET boards-api.greenhouse.io/v1/boards/{board}/jobs/{id}` | 404 (`{"status":404,"error":"Job not found"}`) |
| Lever | `GET api.lever.co/v0/postings/{site}/{id}` (`api.eu.lever.co` for an EU board) | 404 (`{"ok":false,"error":"Document not found"}`) |
| Ashby | the board's public list, once per board and run | the board stops listing it, or the board answers 404 |
| any other page | the posting's own page | 404 or 410, or its schema.org `JobPosting` has a `validThrough` already past |

Get on Board is left to its own complete read above, linkedin.com is never
requested, and a role with no address to ask is measured by time alone. A role
found today is not asked, since its site just showed it, and each role is asked at
most once a day, those being prepared first, up to 100 per run and five minutes.
An answer that says neither (no network, a 5xx, an empty board, a page without
`validThrough`) is «unknown» and changes nothing, and a host that failed is not
asked again in the same run.

A role waiting for a decision whose site says it is gone becomes «Caducada»
(status `Expired`, run op `app-posting-gone`, a line «su sitio ya no la publica»
in its folder's decision log), which takes it out of Por decidir. A role being
prepared keeps its stage: its case in En curso asks «Ya no está publicada», with
«Cerrar» and «Sí, la envié» through the same stage gate as «¿Enviaste tu
postulación…?». Roles already sent are not asked: a posting that closes then is
the process moving on. The newest reading of each role is its row in the pipeline
DB's `posting_checks` (day, state, what the site answered, and the `validThrough`
day when there is one).

## Dedup: what counts as "already known"

A discovered role is skipped when any of these is true, checked in this order:

1. its `(source, board token, external id)` is already in the `discovered` table
2. its posting URL is already a row in `opportunities`
3. its normalized company + title already matches a row or a folder-map entry.
   The normalization lowercases, drops parentheticals and trailing
   "- Remote"-style suffixes. So "Program Manager (Remote)" matches
   "Program Manager" at the same company, and the first one found wins.

Rule 3 is deliberate. If you already decided on a role (applied, skipped,
held), a re-post doesn't bring the decision back.

## LinkedIn job alerts

LinkedIn is read **only from the job-alert emails it already sends you**
(`jobalerts-noreply@linkedin.com`). No code ever requests a linkedin.com URL:
its robots.txt forbids automated access, and every "View job" link in an alert
carries one-click login tokens (`otpToken`, `midToken`, `midSig`). Following
one would be a logged-in visit made by a script. The HTTP client refuses
linkedin.com and lnkd.in outright, and so does `triage.py score --url`.

```
alert email (.eml, pasted "Show original", or Gmail) ──► linkedin_alerts.py
   cards: job id, title, company, location, badges
   URL kept: https://www.linkedin.com/jobs/view/<id>/   (tokens dropped, never stored)
        │
        ├─ known board OR verified Greenhouse/Lever/Ashby board discovered by company name
        │     and a unique title/location match
        │     └─► full JD from that official board ──► JD.md ──► triage scores it
        └─ otherwise ──► folder WITHOUT JD.md ──► triage lists it as "needs JD"
                         (open it in your own browser, paste the description in the app)
```

- **Input.** Connect Gmail once (read-only, token in the Keychain:
  [`docs/gmail.md`](gmail.md)) and the daily command reads new alerts itself.
  Without Gmail, save alert emails as `.eml` into `data/linkedin/inbox/` (the
  daily command reads that folder too), or run
  `python3 -m tooling.linkedin_alerts run FILE.eml` / `--stdin` with the raw
  message (Gmail: ⋮ → *Show original* → *Copy to clipboard*). Only the
  text/plain part is read. `parse FILE` previews the cards and writes nothing.
  Alert header lines attached to a card ("Your job alert ...", "<Name>, your
  latest updates for ...") are dropped, never read as the vacancy's title; a
  block that is only such a header plus a link is discarded, not guessed.
- **Roles saved before that rule.** Earlier, a header line was saved as the
  title, the real title as the company, the company as the location and the
  location as the first badge. `resolve` (daily command and *Buscar ahora*)
  first reads such a role's lines in `linkedin.json` again
  (`linkedin_alerts.repair_misread`), whatever its stage, and corrects its
  company, title, location and workplace in the pipeline, `linkedin.json` and
  the generated headings of `README.md` and `JD.md`. Its key, folder, stage,
  score and documents stay, the decision log says what was re-read, and
  `--dry-run` only lists the roles.
- **Identity.** Each job becomes `Role(source="linkedin", board="alert",
  external_id=<job id>)`. A job already known (same LinkedIn id, URL, or
  company + title) is dropped *before* any board is fetched, so a job repeated
  across daily alerts costs no request.
- **JD resolution.** Known boards in `data/targets.yaml` take precedence. When
  the company has no known board, `tooling/board_discovery.py` probes Greenhouse,
  Lever and Ashby using compact, hyphenated and underscored company-name tokens,
  with accents folded and legal suffixes removed (also trying the full spelling).
  Original case is retained as a candidate because Ashby tokens are case sensitive.
  Probes use only fixed public ATS hosts through the same `discover.PoliteClient`:
  rate limits, timeout, retries, size cap and redirect refusal all still apply.
  After a host exhausts transient-error retries, further candidate probes for
  that ATS are deferred for the rest of the run rather than multiplying retries.
  No search engine, LinkedIn request, login or browser automation is involved.
  A token returning HTTP 200 is insufficient: the
  [Greenhouse board metadata](https://docs.greenhouse.io/job-board.html#retrieve-job-board)
  `name`, the [Lever hosted page title](https://help.lever.co/s/article/Configure-Your-Lever-hosted-Job-Site),
  or Ashby's hosted page title (`<Company> Jobs`) must equal the normalized
  company name before the existing postings adapter is called. A missing or
  different identity leaves the role in **Por completar**, for manual pasting.
  The board is fetched once per company/run; the posting must have the same normalized
  title (narrowed by location when several match). Ambiguous or missing means
  "needs JD": never a guess. The resolved role uses the board's title,
  location, URL and JD; the JD header also names the LinkedIn URL and the board.
  A role already sitting in "needs JD" (the company became a target later, the
  board was down, or the posting went up after the alert) is retried by
  `python3 -m tooling.linkedin_alerts resolve` — part of the daily command and
  of the app's *Buscar ahora* — with the same conservative match. This also
  covers jobs captured manually or by self-mail and other pending opportunity
  folders without a JD, regardless of source. A JD pasted while the board is
  loading is preserved, and non-LinkedIn jobs retain their own provenance.
- **Private board cache.** `data/board_discovery.sqlite` (override:
  `BOARD_DISCOVERY_CACHE`, also carried by the bundled app and daily schedule)
  maps normalized company names to ATS/token plus a check date, or a dated
  negative result. Negatives are probed again no sooner than seven days later;
  repeated cards in one run share the same result. Confirmed tokens are reused
  without candidate probes, but their company identity is rechecked before
  reading postings. An outage never erases a confirmed token. A verified board
  is cached even when it currently has no matching posting, and even if its
  postings request fails. `--dry-run` may read the cache and probe public boards
  but never creates or updates the cache or opportunity files. Discovery never
  edits `data/targets.yaml`, follows a company, applies, or bypasses scoring.
- **Company names.** Legal forms and accents are ignored ("DemoOrg S.L." =
  "DemoOrg"). Other spellings ("Accenture México") need an `aliases:` entry on
  the target, or the alert job and the board job are treated as different.
- **Filters.** The `linkedin:` mapping in `data/targets.yaml` (`title_include`,
  `title_exclude`, `location_include`), else its `defaults:`.
- **Badges.** Alert badges ("2 company alumni", "Actively recruiting") are kept
  in the folder's `linkedin.json`, not in `JD.md` or the notes, so they never
  change a score. A badge alone never establishes a known contact.

### Offline coverage measurement

`python3 -m pytest -q tests/test_board_discovery.py` includes
`test_fixture_database_before_after_measurement`: a throwaway pipeline built
from four cards in `linkedin_alert.eml` and the recorded Greenhouse/Lever/Ashby
payloads, with synthetic board-name/title responses and no configured targets.
The previous unknown-company path leaves **4 needs-JD, 0 resolved**; discovery
leaves **2 needs-JD, 2 resolved**, and both resolved jobs reach ordinary triage.
The two unresolved jobs are the ambiguous Greenhouse requisitions and the
company with no verified board. Dry-run and a repeat pass are checked too.

On 2026-12-01, the optional personal estimate opened the primary
`data/pipeline.sqlite` with SQLite `mode=ro` (never `pipeline_db.connect`) and
read the folder map. It found **0 open rows lacking a real JD.md**, using
triage's criterion; thus there were **0 eligible rows to probe**, rather than
the 40 mentioned in the brief. Eight open LinkedIn rows had stale `has_jd=0`
flags but existing JD files. No primary files, flags or cache were changed,
and no personal-company probes were needed. This is a snapshot count, not a
claim about live board coverage for the earlier backlog.

## Private connections export (offline)

Save LinkedIn's official **Connections.csv** export at
`data/linkedin/Connections.csv` (Settings → Data privacy → Get a copy of your
data → Connections). `tooling/linkedin_connections.py` skips the export's
notes before the header, handles UTF-8 BOMs and quoted CSV fields, and ignores
rows without a name or company. Missing files mean no imported contacts;
invalid files yield no partial matches and a warning in Fuentes/daily output.

Company matching reuses the alert adapter's normalization and the target
`aliases`. Matching is exact after normalization; ambiguous aliases are
rejected. This works for any employer in the export, including employers not
listed as targets. No HTTP request is made and no profile URL is followed.

The local app shows names, positions and a suggested referral/contact ask
([details](app.md#a-quién-conoces-en-cada-empresa)). Daily triage and the app
activate the existing `warm_path_bonus` when a known contact matches, for every
profile before selecting the winner. Existing notes still count; notes and
contacts together never double the bonus. The existing base-score guard and
disqualifiers remain in force. Contacts indicate an available path, not an
agreed referral. Only the score delta enters the pipeline and reports; contact
names, email addresses and profile URLs never enter them. Updating/removing the
CSV takes effect on the next score calculation.

## What lands on disk

For each new role:

- `Opportunities/<Company>_<Role>/JD.md`: a short header (source, URL,
  location, workplace, published comp, dates) followed by the posting text. The
  header is what lets the comp and geography dimensions score published data.
- `Opportunities/<Company>_<Role>/README.md`: the opportunity front door, at
  stage `discovery`, with a first decision-log line.
- a folder-map entry (`data/opp_folder_map.json`), a `pipeline_db` row (status
  empty = undispositioned) and a `discovered` row.
- `data/reports/<date>-discovery.json`: the run summary the morning report reads; its `time` (local clock,
  when the boards were read) and `failed` boards are what the sidebar, Decidir and Oportunidades say of a search
  the app did not run itself.
- LinkedIn roles also get `linkedin.json` (job id, canonical URL, alert name,
  company as posted, badges) and `data/reports/<date>-linkedin.json`; a role
  still needing its JD has no `JD.md` until you paste one or the daily
  `resolve` pass finds the same role on the company's board.

Discovered roles that triage scores SKIP stay undispositioned and are re-scored
each day. Dispose of them in bulk with `pipeline_db.py` as you do for any other
row.

## The morning report

`data/reports/<date>.html` is one static file: no server, no scripts, no
external assets. It lists every undispositioned APPLY and CONSIDER role by
score. Each card shows the per-dimension breakdown with the evidence behind
each number, the deltas, any disqualifiers, the lane, a NEW badge for roles
added today, and links to the posting, the opportunity folder and its `JD.md`.
The terminal gets the same list.

## Schedule it (launchd, macOS)

In the app, **Fuentes → Buscar cada mañana a las 6:30** installs the user job
only when you enable it. It records the app's Python interpreter, serializes
with the app through `data/pipeline.sqlite.app.lock`, and gives the daily run
its own TMPDIR. Each step takes that lock only around its database, state and
cache reads and writes, never while it reads boards, mail or a model, so the
app keeps answering during the run. Turning it off unloads the job and removes its plist. No job
is installed by opening the app or running tests.

For manual setup, the legacy template is
`templates/com.example.jobsearch.daily.plist` (07:30). Use either the switch
or the manual setup, never both. For the same private TMPDIR and interpreter,
replace its ProgramArguments with your Python interpreter, `-m` and
`tooling.scheduled_daily`, and keep WorkingDirectory at the project folder, then:

```
# 1. copy and fill in the paths (REPO_PATH, and PYTHON = a python3 with PyYAML)
cp templates/com.example.jobsearch.daily.plist ~/Library/LaunchAgents/com.example.jobsearch.daily.plist
sed -i '' "s#REPO_PATH#$PWD#g" ~/Library/LaunchAgents/com.example.jobsearch.daily.plist
mkdir -p data/reports            # launchd needs the log directory to exist

# 2. load it (runs daily at 07:30; a run missed while asleep fires on wake)
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.example.jobsearch.daily.plist

# run once now to check, then read the log
launchctl kickstart gui/$(id -u)/com.example.jobsearch.daily
tail data/reports/daily.log

# remove it
launchctl bootout gui/$(id -u)/com.example.jobsearch.daily
```

## Tests

`tests/test_discover.py`, `tests/test_own_site.py`, `tests/test_linkedin_alerts.py` and `tests/test_report.py`
exercise adapters and reports with injected transports, so the suite never
touches the network. Own-site captures and trimming details are documented in
`tests/fixtures/README.md`; pagination, schema drift and rate limits are simulated.

## How the mail reader links and judges a message

`mail_replies.judge` is the one place that decides, in memory and without writing, whether a message is mail about an
application and what it says; `process` (a sync), the recheck and `tooling/mail_replay.py` all call it.

- **Senders** (`mail_domains.py`). A sender speaks for a pipeline company by its registrable name (`exampleco.com.mx`
  and `exampleco.com` are the same company; `exampleco.com.evil.net` is not). A careers domain (`*.jobs`, a `careers.`
  or `talent.` host) or an ATS host is a recruiting sender whose company is read from the text. The store, cloud and
  billing hosts of a company (`aws.`, `payments.`, `orders.`) are never mail about an application.
- **The role** (`mail_link.py`). The job id the mail names, then the title it names (the longest one), then the company's
  one role with process mail already (a role only applied to is no evidence). Otherwise the
  event keeps an empty `key`: it waits for the person to assign it, and no stage moves.
- **The kind and the date.** The subject is read first: a confirmation of an application, a receipt of availability and
  an online assessment are replies; an invitation to schedule is an invite. An interview day comes from a calendar part
  or from a sentence about the interview, never from availability.
- **Judging again.** `mail_replies.RULES_VERSION` is bumped when the rules change what is kept; after such an update, or
  a Gmail reconnect, the next sync judges every stored event again by its message id (`recheck_events`): noise goes, a
  misfiled event moves to its role, the person's `handled` and `offer` marks stay, an event whose message Gmail no
  longer has stays as it is, and the old file is kept beside the new as `mail_events.json.antes-<day>`. No stage moves.
  A read with no history to continue lists all mail since the last good sync (a day earlier), a page at a time with
  no 200-message cap.
- **Recruiter messages** (`mail_recruiters.py`). A message from a LinkedIn recruiter address
  (`inmail-hit-reply@linkedin.com` and its siblings, never the job-alert sender) becomes a pending proposal on the home:
  its subject line while it waits, a company hint parsed from the subject for the person to correct, and no body, link
  or sender name. **Seguir** creates a captured role through `app_core.capture_one` (it is scored when its description is
  pasted) and records its key; the company is added to the followed companies, so its person mail and calendar
  invitations from that domain count without recruiting words (receipts, bulk and retail still do not), and an
  invitation gives its stage and date. **No me interesa** only remembers the state.
- **The replay.** `python3 -m tooling.mail_replay [--days 45] [--seguir ID]... [--empresa NAME]` judges the last days
  of the person's own mail and prints one line per kept message: id, sender domain, kind, role key and date, never a
  subject or text. `--seguir ID` simulates following a recruiter proposal (company from its subject unless `--empresa`
  names one) without writing, so the company's later invitation appears linked to that captured role's key with its
  calendar date. With `data/mail_expected.json` (a list of ids, or an object from each id to `key`, `kind`, `date` and, for a
  recruiter proposal, `company`, which its line prints as `company=NAME`) it marks each line `ok`, `wrong` or `extra`, lists `missing` ids and exits 1 unless every expected id reads
  right. It writes nothing.

## What Hunter asks when mail shows a process it does not have in motion

Mail never moves a role that is undecided, on hold or expired, and moves one in Preparando only for a receipt tied to
the person's own click (`acuse.settle`, docs/app.md «Revisión de cada vacante»); `workflow.apply_mail` moves only an applied
one otherwise, so Hunter asks instead of staying silent (`tooling/mail_process.py`, drawn by `decision_cards.build`; the answers
are `tooling/correo_proceso_ui.py`).

- **«¿Es tu proceso?»** A role not in motion with a reply or an invite from its company (60 days at most, unless its
  newest mail is a rejection) asks on the home, above whichever lane is open, with the company, role, kind and day of
  the mail. **Sí, es mi proceso** goes through the apply gate (`decision.decide`; below the threshold the apply-anyway
  path with the reason «Postulé fuera de Hunter el <day>; lo prueba su correo.» and the verdict it went against). A role
  with no description, which the gate cannot score, is recorded against the verdict stored for it and gets its folder
  but no packet. Then the role moves to the stage its mail proves, each step stamped with the mail's own day: Applied
  on the first mail's, Phone Screen on the invitation's, with the interview's day and hour in the role's agenda when the
  mail gave them (`mail_process.booking`: a zone name as written, an abbreviation only when this Mac wears it that day).
  **No es mío** marks that role's mails `process: "no"` (kept through a recheck); a later mail asks again.
- **«¿De qué vacante es?»** Mail naming none of the company's roles asks once per company: one tap links all its unlinked
  mails to a role (`/correo/asignar`), and each then moves the stage as it would have.
- **A company from ＋.** «Un proceso que ya llevas» keeps a name in `data/mail_companies.json`
  (`mail_follow.py`), which `pipeline_companies` reads beside the pipeline's; the next Gmail read looks back over recent
  mail, as after a reconnect. Nothing is ever marked applied without the person's tap.
