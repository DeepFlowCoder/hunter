# Hunter: UX review 2, recommendations 8–10

Local implementation on `fm/hunter-vacante-ajustes-lenguaje`, based on
`e0e00f3` (the navigation round on main). No deployment, remote push or pipeline.

The vacancy now leads with its stage's next action. Preparing an application is
three explicit steps: review the CV, open and fill the employer's page, then
confirm whether it was sent. Opening a page or moving between steps never marks
an application as sent. Interview preparation and the debrief keep priority;
score details, descriptions, documents and history are disclosures.

Ajustes contains Lo que busco, Claude y gastos, Datos para postular, Fuentes y
conexiones and Teléfono. The separate Laboratory visibility setting defaults to
off and gates its page, Comparar and experimental writes. Showing or hiding it
never changes the existing encaje scoring switch. Profile lists can be edited
only in Laboratorio. Apagar remains Mac-only with confirmation. Fuentes has a
clearly marked place for adding a company by link; that feature is still queued.

Presentation uses Spanish stage and lane names, whole scores, readable dates,
plain cost estimates and descriptive option labels. Provider recipients and
review gates remain explicit. Internal model IDs stay in form values and caches;
source job descriptions, editable search keywords, cited evidence and the
person's documents retain their original wording and precision.

List actions in Sin descripción and En curso are tinted. The latter links to the
next action without reproducing the vacancy's controls. Historias and Comparar
use labelled rows on a phone and tables on desktop. Comparar shows 12 roles per
page, with previous/next links and a page count.

## Measurements

Same deterministic seed (`7`), 675 vacancies, two example profiles, 47 target
companies and 857 synthetic contacts. The fixture has 42 decided roles in
Comparar and an empty interview bank (coverage still has all eight themes).
The interview vacancy is in the first-call stage without a booking; booked-round
priority and its clock are covered by the app tests. These are fresh synthetic
snapshots, not the person's data or the review's older fixture counts.

Viewport sizes are asserted in the browser: **360×780** and **1440×900**.
Use device emulation for 360 px: resizing a desktop Chrome window can silently
stop at 500 px. Measurements below use verified emulation, light appearance and
100% text size. Filled buttons are visible `.p` elements inside `main`; closed
sheets and disclosures are excluded. Targets count visible links, buttons,
inputs, selects, textareas and summaries across the page, excluding the offscreen
skip link. A target fails if either dimension is below 44 px (0.1 px tolerance).
Screen length is document height divided by viewport height, rounded to tenths.

Each cell is **before → after**. All these screens have no horizontal overflow
in either viewport, before or after. All final measured controls meet 44 px.

| Screen | Length at 360 | Length at desktop | Filled buttons (both sizes) | Targets under 44 at 360 | Targets under 44 at desktop |
|---|---:|---:|---:|---:|---:|
| Vacancy: deciding | 5.5 → 1.1 | 1.5 → 1.0 | 0 → 0 | 3 → 0 | 3 → 0 |
| Vacancy: preparing, step 1 | 6.6 → 1.5 | 2.0 → 1.1 | 2 → 1 | 3 → 0 | 6 → 0 |
| Vacancy: interview | 4.8 → 1.2 | 1.8 → 1.0 | 1 → 1 | 3 → 0 | 4 → 0 |
| Ajustes index | 1.0 → 1.1 | 1.0 → 1.0 | 0 → 0 | 0 → 0 | 0 → 0 |
| Perfil → Lo que busco | 9.8 → 1.7 | 4.5 → 1.0 | 3 → 1 | 1 → 0 | 2 → 0 |
| Comparar | 18.3 → 8.2 | 3.4 → 2.2 | 0 → 0 | 41 → 0 | 43 → 0 |
| Sin descripción | 34.1 → 35.8 | 21.9 → 23.4 | 68 → 0 | 62 → 0 | 68 → 0 |
| En curso | 19.7 → 15.2 | 13.7 → 12.2 | 16 → 0 | 0 → 0 | 96 → 0 |
| Mi banco → Historias | 2.6 → 3.5 | 1.4 → 1.4 | 0 → 0 | 0 → 0 | 0 → 0 |

The deciding vacancy is below the direct-apply threshold, hence zero filled
buttons. Eligible direct applications and all three steps have one, verified
by HTTP tests. The long synthetic list in Sin descripción becomes slightly taller
because every link now has its full target area. Historias trades the cramped
four-column phone table for readable labelled rows. Neither list was truncated
to improve a measurement.

New or split views, after only:

| View | Length at 360 | Length at desktop | Filled buttons | Targets under 44 (both sizes) |
|---|---:|---:|---:|---:|
| Apply: open and fill, step 2 | 1.5 | 1.0 | 1 | 0 |
| Apply: confirm sending, step 3 | 1.3 | 1.0 | 1 | 0 |
| Claude y gastos | 4.3 | 2.2 | 0 | 0 |
| Laboratorio | 3.0 | 1.4 | 1 | 0 |
| Teléfono | 1.0 | 1.0 | 1 | 0 |
| Fuentes y conexiones | 7.5 | 4.5 | 1 | 0 |

Comparar's fixture has no complete fit lists, so its send button is absent.
Tests cover the reviewed send path when the lists are ready, including that
viewing the comparison reads no key and never enables encaje.

## Reproduce

Run `python3 tests/measure_ux.py baseline` on the baseline revision and
`python3 tests/measure_ux.py final` on the final revision. The exporter refuses
to overwrite a previous export. It reuses `tests/bench_screens.py` isolation,
puts fake `security` and `op` first on PATH, points every private path and the
SQLite temporary file into ignored `data/ux-review/<revision>/synthetic`, and
exports static HTML before closing its synthetic server. The exporter was
introduced with this round; to measure the old revision, use the same exporter
there. Its routes detect the new Laboratory setting only when available.

Open any exported HTML with `chrome-devtools-axi open file://<absolute path>`.
Then run, one job at a time:

```sh
chrome-devtools-axi emulate --viewport '360x780x1,mobile,touch' --color-scheme light
chrome-devtools-axi run < tests/measure_ux_browser.js
chrome-devtools-axi emulate --viewport '1440x900x1' --color-scheme light
chrome-devtools-axi run < tests/measure_ux_browser.js
```

The browser script measures both saved revisions and rejects an incorrect
viewport or a location outside the synthetic exports. Model option values,
cache formats, provider transport, the apply/referral gates and scoring
precision remain unchanged. Daily budget editing presents integer cents;
the existing budget API still stores dollars.

## Validation

- `python3 -m pytest -q --tb=short`: **681 passed**.
- After the final generated-document label adjustment:
  `python3 -m pytest -q tests/test_documents.py tests/test_ui_text.py tests/test_prefill.py tests/test_prep_llm.py --tb=short`: **45 passed**.
- The full suite includes AA contrast and minimum type/target checks, the four
  navigation moments, Mac-only shutdown, application/referral gates, stale-stage
  protection, booked interviews, reviewed LLM sends, provider choices and
  credential stubs. No real credential store was read.
- Browser geometry: all 15 final views at both verified viewport sizes have
  at most one visible filled button, zero undersized controls and no sideways
  overflow. Static mobile rendering was also inspected in Chrome.
- `git diff --check`: clean.

## Follow-up: Fuentes by link

Branch `fm/job-search-fuentes-por-enlace`. The reserved place in Fuentes now
adds a company from its careers link, with a preview before saving
(`docs/discovery.md`, "Adding a source by link"). `tests/measure_ux.py` also
exports the preview (synthetic Lever board), the unreadable case and one
company's filters, and writes a synthetic daily report so status lines show
reads and failures. Same seed and procedure as above; baseline is `main` at
`b965aad`.

| Screen | Length at 360 | Length at desktop | Filled buttons | Targets under 44 (both) | Smallest text | Sideways scroll at 360 |
|---|---:|---:|---:|---:|---:|---|
| Fuentes y conexiones | 7.5 → 3.6 | 4.5 → 1.9 | 1 → 1 | 0 → 0 | 13 px | no |
| Fuentes, list of 47 opened | — → 8.4 | — | 1 | 0 | 13 px | no |
| Revisar empresa (preview) | 1.8 | 1.1 | 1 | 0 | 13 px | no |
| Página no leída | 1.0 | 1.0 | 1 | 0 | 13 px | no |
| One company's filters | 1.8 | 1.1 | 1 | 0 | 13 px | no |

Fuentes is shorter because companies that need attention come first and the
ones read without problems sit behind «Ver las otras (N)», one line each,
instead of a five-column table. Nothing was truncated: every company stays one
tap away.

## Follow-up: Decidir by company and the map

Branch `fm/hunter-agrupar-empresa-cuadrantes`. Same seed and procedure; baseline
is `main` at `546006c` (exports `agrupar-antes` → `agrupar-despues`). The
exporter now also saves Decidir's Nuevas and Todas, Todas grouped by
«Remoto o ciudad», and the map. The fixture has no fit readings, so for the map
export only, `tests/measure_ux.py` gives each scored role synthetic
role/strengths/learning parts (80% of roles; the rest stay off the map, as real
roles without a reading would). The browser script now reads each export's
`screens.json`; prepend `const PHASES = [...]` to choose exports.

| Screen | Length at 360 | Length at desktop | Visible cards | Longest run of one company | Filled buttons | Targets under 44 (both) | Smallest text | Sideways scroll at 360 |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| Decidir · Nuevas | 140.3 → 110.4 | 91.9 → 71.8 | 374 → 306 | 4 → 1 | 0 → 0 | 0 → 0 | 13 px | no |
| Decidir · Todas (by company) | 151.6 → 50.7 | 91.9 → 30.9 | 374 → 122 | 4 → 1 | 0 → 0 | 0 → 0 | 13 px | no |
| Todas by «Remoto o ciudad» | — → 119.5 | — → 72.0 | 306 | 1 | 0 | 0 | 13 px | no |
| Decidir · Mapa (308 points, 66 off) | — → 9.4 | — → 5.3 | — | — | 0 | 0 | 13 px | no |
| Ajustes (Misma empresa box) | 1.1 → 1.6 | 1.0 → 1.1 | — | — | 0 → 0 | 0 → 0 | 13 px | no |

Nothing was truncated: the 68 roles at companies with an application in the
window wait in the folded «Misma empresa» group, and every other role of a
company is one tap away under «Ver N otras». Map points are 44 px links (the
dot inside is 8–21 px); the per-quadrant list below the figure is the text
alternative. «Longest run» counts consecutive visible cards of one company.
