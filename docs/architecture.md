# Architecture

The Python modules of Hunter live directly in `tooling/`, in one flat folder
(alongside the Swift window in `tooling/ventana/`, the shell scripts and the fonts).
This page groups those modules by function, describes the layers between them, and
states the rules the test suite already enforces. It describes the files as they are;
no folder has moved to fit the groups.

## Module groups

Each module is `tooling/<name>.py`. The groups are a reading guide, not folders: a
module belongs to the group that matches what it does.

### Screens and text (64)

Views, HTML builders and shared rendering: every screen the person sees, plus the
labels, CSS, navigation tables and presentation-only wording behind them.

`agente_formulario_ui`, `agente_tarjeta_ui`, `ajustes_css`, `bank_ui`, `cards_html`, `caso_css`, `caso_ui`,
`consent_ui`, `copiloto_ui`, `correo_proceso_ui`, `cv_ui`, `datos_ui`, `decidir_ui`,
`decision_cards_html`, `deck_ui`, `documents_ui`, `drafting_ui`, `en_curso_css`,
`ensayo_ui`, `envio_ui`, `fill_window`, `fit_review_ui`, `fit_ui`, `flow_html`, `formulario_ui`,
`gmail_guide_ui`, `hidden_css`, `historial_ui`, `home_ui`, `inicio_ui`,
`intake_assets`, `intake_ui`, `library_css`, `memoria_css`, `memoria_ui`,
`oferta_ui`, `panels_html`, `panorama`, `panorama_css`, `panorama_ui`, `perfil_publico_ui`, `phone_guide_ui`, `phone_ui`, `portales_ui`,
`por_enviar_ui`, `prefill_ui`, `prep_ui`, `proceso_ui`, `profile_summary_ui`,
`profile_ui`, `recordings_ui`, `referrals_ui`, `respuestas_fijas_ui`, `settings_ui`, `sources_css`,
`sources_rows_ui`, `sources_ui`, `survey_ui`, `ui_base`, `ui_text`, `vacante_ui`,
`vistas`, `voz_ui`, `week_css`.

### Server and entry (14)

The local HTTP server and its guards: request routing (`app`), shared reads, scores
and decisions (`app_core`), loopback-only binding, phone access, uploads, paging,
the process lock, the QR helper, phone pairing with the browser key's signature
check, the iPhone app's keys and signed requests, the iPhone push, and the
failure and search logs.

`app`, `app_core`, `apns`, `failures`, `loopback`, `p256`, `paging`, `phone`,
`phone_keys`, `phone_pairing`, `process_lock`, `qrcode_min`, `search_log`,
`uploads`.

### Sources and discovery (20)

Finding roles: public job boards and employer sites, email alerts, page and
connection intake, geography rules, the configured source list and whether each
posting is still published.

`board_discovery`, `capture`, `capture_mail`, `career_sites`, `discover`, `expiry`,
`geography`, `getonboard`, `gmail_alerts`, `large_boards`, `linkedin_alerts`,
`linkedin_connections`, `mail_domains`, `mail_follow`, `mail_link`, `mail_process`, `mail_replay`, `mail_replies`, `page_extract`, `sources`.

### Scoring and deciding (11)

The triage gate, the quoted per-role evaluation, fit lists, grouping and the map,
salary reading, decision cards, and the shared model-provider settings and budget.

`decision`, `decision_cards`, `evaluator`, `fit_compare`, `grouping`, `providers`,
`quadrant`, `role_fit`, `salary_text`, `second_reader`, `triage`.

### Flow and tracking (14)

The search over time: application packets, stages and clocks, interview debriefs,
outreach and referrals, offers and their negotiation, the daily report, notice and schedule, and funnel and
retrospective checks.

`applications`, `daily_notice`, `daily_schedule`, `funnel_metrics`, `interviews`,
`negociacion`, `negociacion_ai`, `ofertas`, `outreach`, `referrals`, `report`, `retro_watch`, `scheduled_daily`, `workflow`.

### Documents, CV and preparation (22)

CV generation and profiles, drafts and claim tracing, printing and `Mis datos`
markers, the interview bank and preparation, spoken practice, recordings, a role's prepared
case, and the form-prefill rules.

`bank`, `caso`, `caso_auto`, `claims`, `cv_gen`, `cv_master`, `cv_profile`, `datos`,
`documents`, `drafting`, `ensayo`, `interview_coach`, `paso_workday`, `prep`, `prep_llm`,
`portales`, `prep_sources`, `prefill`, `recordings`, `respuestas_datos`, `respuestas_fijas`, `role_render`.

### Copilot, memory and profile (15)

The agent in each card (its engine, with the cleaning and the key engine's tool loop),
the form agent that names which saved datum or answer goes in a question the window's rules
left, and the cards' situation, the Claude plan's launcher, Hunter's
memory of the person, the survey and public profile, the closed vocabulary, and
reviewed LLM sends.

`agente`, `agente_formulario`, `agente_key`, `agente_tarjeta`, `claude_code`, `copiloto`, `facts`,
`llm_jobs`, `llm_send`, `memoria`, `perfil_publico`, `survey`, `survey_ai`,
`vocabulario`, `voz`.

### Data and state (8)

Private storage and edit helpers: the pipeline database, atomic state files, the
YAML cache, profile and targets edits, data export and import, the disk-encryption check, and legacy migration.

`datos_zip`, `filevault`, `mudanza`, `pipeline_db`, `profile_edit`, `state_file`,
`targets_edit`, `yaml_cache`.

### Packaging and publishing (15)

Building and shipping the app: the bundle and icon, version lists, channels and
Sparkle updates, release notes, the download page data, the public-tree check,
package checks and release probes.

`actualizaciones`, `canal`, `icono`, `info_plist`, `lista_versiones`,
`notas_version`, `pagina_datos`, `paquete`, `probar_paquete`, `publicar`,
`sonda_publicacion`, `sparkle_textos`, `testflight`, `verificar_llave`, `version`.

## Layers and imports

- `tooling/app.py` is the entry point of the local app. It builds every `*_ui.Views`,
  gathers the routes each screen declares (`tooling/rutas.py`) in `make_handler`, and calls the logic and data
  modules below it. No other tooling module imports `app`.
- The screens (`*_ui`, `*_html`, `ui_base`) are the top layer. Logic below them never
  imports a screen; the seven imports that still do are listed, one by one, and the
  list only shrinks.
- Below the screens, modules may import one another, but module-level imports have no
  cycles. Function-level cycles exist in two fixed sets (a 23-module core set and
  `report` with `triage`); that baseline only shrinks.
- A module imports its siblings by package name only (`from tooling import x`). The
  app and every script start from the repository root with `python3 -m tooling.<module>`,
  so a stray file in a folder on `sys.path` cannot shadow a sibling. Three entries run by
  path on purpose: `.githooks/pre-push` runs `tooling/publicar.py` (standard library only,
  and it must be the main checkout's copy, not the pushing worktree's), `tooling/testflight.py`
  runs under `python3 -E -S` from the release workflows and `ios.yml`'s Release build (standard library only,
  checked by `tests/test_testflight.py`), and an agent an earlier version wrote runs
  `tooling/scheduled_daily.py`, which hands over to `-m` itself.
- Private storage lives in the Data and state group: `pipeline_db` is the pipeline
  database, `state_file` the atomic state-file writer, and `yaml_cache`,
  `profile_edit` and `targets_edit` the read and edit helpers. Writes to shared state
  run under the app lock (`process_lock`).

## Rules the tests enforce

| Rule | Test | Limit today |
|---|---|---|
| A screen is imported only by `app` or another screen | `tests/test_module_boundaries.py` | 49 modules in `SCREENS`; 7 exceptions, shrink-only |
| No tooling module imports `app` | `tests/test_module_boundaries.py` | none |
| Module-level imports have no cycles | `tests/test_module_boundaries.py` | none |
| Function-level cycles do not grow | `tests/test_module_boundaries.py` | 2 listed sets, shrink-only |
| Each tooling module imports its siblings by package name, so a stray file under a sibling's name never replaces it | `tests/test_tooling_package.py` | every tooling module |
| No file in `tooling/` or `tests/` passes the line cap | `tests/test_file_length.py` | 1,000 lines; `discover.py` allowed 1,100 and `test_app.py` 1,700, shrink-only |
| pyright checks every module not listed as failing | `pyrightconfig.json`, `tests/test_type_gate.py` | all 164 modules checked; none excluded, the list is empty and may only shrink |
| `AGENTS.md` stays under its byte cap, and every file, route and test it or a skill in `.agents/skills` names exists | `tests/test_agents_md.py` | `CAP` bytes, shrink-only |

Notes on the counts:

- The screen group has 63 modules, while `SCREENS` in `tests/test_module_boundaries.py`
  names 49 (`vacante_html` among them sits in another group). The eleven stylesheet and script modules (`ajustes_css`,
  `caso_css`, `en_curso_css`, `fill_window`, `hidden_css`, `intake_assets`, `library_css`, `memoria_css`,
  `panorama_css`, `sources_css`, `week_css`) and `formulario_ui`, `panorama` (data and geometry, no HTML), `ui_text`
  and `vistas` sit in the screen group but are not in that set.
- The screen test allows seven logic-to-screen imports: `app_core` → `ui_base`,
  `copiloto` → `flow_html`, `llm_jobs` → `bank_ui`, `profile_edit` → `fit_ui` and
  `ui_base`, `survey` → `fit_ui`, and `targets_edit` → `ui_base`.
- A shrink-only list is a baseline: removing a file or fixing a violation means
  deleting its entry from the list, and an entry that no longer matches the code fails
  the test. Adding a new item to any of these lists is a test failure.
- `tests/test_state_file.py` also keeps a shrink-only list, `HAND_REPLACES`, of the
  functions (or a module's top level, for an alias of `os.rename`) that still replace a
  file by hand, each with the reason `state_file` cannot do it (an SQLite save, a
  streamed file, a whole folder swapped).
- `tests/test_agents_md.py` keeps `AGENTS.md` at or under `CAP` bytes. Once the file sits
  more than `SLACK` bytes under the cap, the test asks for a lower `CAP`, so the cap
  follows every pruning down and is never raised.
- Detail only some sessions need can also move into a skill,
  `.agents/skills/<name>/SKILL.md`, which an agent opens when its `description` matches
  the work; `AGENTS.md` keeps the pointer (the `release` skill). Claude Code reads project
  skills only from `.claude/skills`, a link to `../.agents/skills`; the same test checks
  each pointer, that link, each skill's name and description, and every file and test a
  skill names.

### Lint, types and test isolation

- `ruff.toml` selects E9, F (F811 included) and ANN201 only for `discover`,
  `pipeline_db` and `app_core`.
- `pyrightconfig.json` checks all of `tooling/` in basic mode, with no `exclude` list.
  A module that starts failing is fixed in the change that breaks it, never excluded;
  `tests/test_type_gate.py` pins the empty set.
- Siblings are imported as `from tooling import x`. Before removing an import that looks unused, search for who reaches the name as
  `mod.name` (functions such as `discover._fold`, modules, constants).
- A pytest fixture shared by several test files lives in a `tests/support_<owner>.py`
  module registered in `pytest_plugins` of `tests/conftest.py`, with the ordinary
  helpers it needs beside it; tests never import a fixture from another test file.
- `tests/conftest.py` points every private-path setting (shared with
  `tests/bench_screens.py` through `tests/private_env.py`) and `tempfile.tempdir` at a
  session temp folder before any tooling import, and its autouse fixture redirects
  private-path module constants per test to `tmp_path`. `tests/test_private_paths.py`
  also fails if a constant resolves to the live default work file, and `pytest.ini`
  keeps collection at `testpaths = tests`.

## Continuous integration

`.github/workflows/pruebas.yml` runs on every pull request and every push to main.

- A pull request runs the Linux job without the `browser` tests (`-m "not browser"`).
  With them, the pytest step measured 286 s and 306 s in one process against the 300 s
  budget pull requests then had, so they run only on the push to main, which runs
  everything.
- A pull request's tests run in one worker process per processor (`pytest-xdist`,
  `-n auto --dist loadfile`, each test file whole in one worker); the push to main keeps
  one process. Hosted runners of one image come from machine pools of different speeds:
  in one process the same tests took about 190 s on the faster machines and about 300 s
  on the slower ones, on either image. In a parallel run only the controller judges the
  budget and the skip baseline, and the seeded private-files audit
  (`tests/seeded_private_folders.py`) gathers every worker's accesses, counting a worker
  that died as an access. Each CI run ends with a `CI gate:` line naming its time,
  workers and processor, so a slow run can be told from a slow machine.
- The pull-request budget in `tests/ci_gate.py` is 180 s. In four workers the run took
  72 to 119 s on the four processor models measured, on both runner images; the
  budget is half again the slowest, so a run that grows by half fails instead of
  hiding under a budget measured in one process.
- The Linux job keeps every scratch file of the suite in RAM (`TMPDIR: /dev/shm` in its
  Tests step). SQLite and the state files sync each save to disk, and a hosted runner's
  disk sync time varies: on disk one commit's pytest step took 354 s and then 177 s on
  its rerun, with a test that saves on every request twice as slow and one that only
  computes barely slower. In RAM a sync costs nothing, so the budget measures the tests.
- A push to main, and a manual run, also run the `pruebas-mac` job: the whole suite on
  a hosted macOS runner, so the tests that need macOS (launcher, packaging, copilot,
  deck, window) guard main. That job never runs on a pull request. It is required:
  a failure fails the run. Its skip count has its own shrink-only baseline
  (`MACOS_SKIP_BASELINE` in `tests/ci_gate.py`).
- Before its tests, the `pruebas-mac` job saves, replaces, reads back and deletes a key
  through `gmail_alerts.Keychain` in a scratch keychain it creates and then deletes: the
  only place Apple's real `security` tool runs, since every test uses the stand-in.
- The window harness tests run there too, off every display. Their old SIGTRAP with no
  report was a scenario starting before the window finished launching
  (`tests/ventana_harness/main.swift`), never a missing screen.
- The repository is public, so GitHub does not bill these runners; the earlier one-job
  rule came from paid minutes.
- The job limits (`timeout-minutes` in `.github/workflows/pruebas.yml`) are 35 minutes
  for the Linux job and 80 for `pruebas-mac`. Main's last push runs took 22 min 25 s and
  58 min 18 s, and each new suite adds to them, so a run must not reach its limit with
  no failing test.

## Adding code

- A new screen is a new module in the screens group, whose `routes()` declares its routes with
  their marks (`tooling/rutas.py`), and its place in the navigation set in `ui_base`. No logic module may import it.
- Every screen is a `*_ui.Views` that `make_handler` builds and routes: `inicio_ui`,
  `home_ui`, `decidir_ui`, `intake_ui`, `vacante_ui`, `documents_ui`, `settings_ui`,
  `sources_ui`, `profile_ui`, plus the older `bank_ui`, `prep_ui`, `drafting_ui`,
  `recordings_ui`, `referrals_ui`, `fit_ui` and `prefill_ui`, among others. HTML
  builders are in `cards_html` and `flow_html`; labels, CSS and navigation in
  `ui_base`; file edits in `targets_edit` and `profile_edit`.
- Shared data and scoring live in `app_core` and are always called as `core.<name>`
  (`_today`, `score_row`, `undispositioned`, `queues`, `find_row`), so a test patches
  one owner.
- New logic goes in the module group that matches its job. It is checked by pyright
  automatically; fix its type errors instead of adding it to `pyrightconfig.json`'s
  `exclude`.
- Keep every file under 1,000 lines. Split by screen or concern instead of growing a
  file past the cap.
- Save private files with `state_file.write` (text), `state_file.write_bytes` or
  `state_file.update`, and read a store before writing it with `state_file.read_for_write`,
  rather than replacing files by hand.
- Update this page when a module is added, removed or renamed so the nine groups keep
  matching `tooling/`.

Related: `AGENTS.md` holds project-specific sharp edges and conventions, `docs/app.md`
describes the screens and routes, and `CONTRIBUTING.md` has the contribution rules.
