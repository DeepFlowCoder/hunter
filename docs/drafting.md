# Redactar con Claude (D2) · nunca enviar (D4)

En una vacante con carpeta preparada, **Redactar con Claude** abre la pantalla
de postulación. Claude propone:

- **CV ajustado** (tailored CV): up to six changes to the variant chosen by the
  winning profile, or to your master CV while you have no variant for that kind of
  role (see «Without a CV variant»). Each change replaces or removes a bullet (never adds one) and
  shows the variant's line (before), the new wording (after), whether it moves to
  the top of its list, and the posting's line behind it.
- **Nota de presentación** (cover note) of 60 to 120 words. Claude writes it
  sentence by sentence: each sentence with a fact tells one line of your master
  CV or of a story, and Hunter joins the sentences into one paragraph. A greeting
  or closing that Hunter cannot back, such as one repeating a figure from the
  posting, is left out of the note instead of marking it.
- **Preguntas probables**, cada una con la línea de la vacante y la historia de tu
  banco que mejor la responde. Las rastreadas aparecen también en la página de
  preparación de entrevista mientras esa ronda no tenga sus propias preguntas
  probables con Claude, que eligen entre todo tu banco
  ([interview-bank.md](interview-bank.md)).

In **Revisa tu mensaje** you can also ask Claude for the body of the message: a
follow-up, a thank-you, a referral ask or its reminder, and a reply to a company's
mail. The greeting is added on this Mac, with the contact's name only in a referral
message; contact names are never sent. A reply is drafted without the company's
mail, because Hunter never stores its text: read it in Gmail and adjust the draft
before you paste it. While a draft still lacks its sources (your master CV or the
role's description), the message's box names the missing one,
with a link to Maestro when it is the master CV, instead of offering the review;
a review that fails anyway returns to the same message with the reason.

## Qué sale del Mac y cuándo

(When the person switches on «El caso, listo», the text of a role prepared on its own is not reviewed one by one: the one-time activation is the review, and each send keeps a receipt. See «Preparing a case on its own» below.)

Before drafting you see **the exact text** that will leave, and which company receives it (Anthropic by default):
the posting, your variant, your master CV (`data/cv/maestro.md`, with line numbers) and up to twelve stories from your
bank. While the role has no variant, a line saying the master stands in for it takes the variant's place, so the master
goes only once. The whole text goes through the one contact mask (`datos.scrub`, [llm-safety.md](llm-safety.md)): your full
name, phone, email, LinkedIn, GitHub and portfolio, where they appear exactly as written in Mis datos, go as the markers
printing fills (`[name]`, `[phone]`…), and any other email address or phone number, in the master, the variant, the
stories or the posting, goes as `[correo omitido]` or `[teléfono omitido]`, which printing leaves as written. The city
is not changed. Contact names, paths, notes, five-tap summaries and recordings are never sent. Your key is read only
when you press **Enviar y redactar**, after ticking that you reviewed the text, and if the text changed since the review
(CV, bank or posting) you are asked to review it again. By default it uses the same client, the same Keychain key and
the same model as interview coaching: see [interview-recordings.md](interview-recordings.md)
(`job-search-as-a-process.anthropic` / `api-key`, `INTERVIEW_COACH_MODEL`). In Ajustes → Claude y gastos → **Modelos
de IA** you can pick another provider or model for drafts only (today also DeepSeek, with its own Keychain key saved
from the app); the review screen always names the company that receives the text. The answer is restricted to JSON
validated in code; a cut, refused or malformed answer saves nothing. Posting evaluation uses the same client and the
same key, but sends only the posting and your profiles: see [rubric.md](rubric.md).

Al confirmar, la app responde de inmediato con **Redactando con Claude...** y
actualiza sola la página al terminar. Puedes seguir usando las otras pantallas.
La red corre sin el candado; antes de guardar se comprueba de nuevo el material.
Solo hay un intento: un error muestra la causa concreta, sin reenvío automático.
Los tokens, incluso de respuestas fallidas, se incluyen en el gasto completo de
Ajustes → Claude y gastos. Detalles y barreras contra instrucciones maliciosas en una vacante:
[llm-safety.md](llm-safety.md).

## Cómo se rastrea cada afirmación

No es Claude quien se verifica a sí mismo. `tooling/claims.py` revisa cada frase
de forma determinista, **cada vez que abres la pantalla**, contra tu CV maestro y
las historias que se enviaron:

- Una línea del CV ajustado siempre es una afirmación. En la nota y los mensajes,
  una frase es afirmación si tiene una cifra, un nombre propio (que no sea la
  empresa o el puesto) o experiencia en primera persona («llevo», «lideré», «I
  led», «years»…).
- Está **rastreada** si un mismo pasaje (una línea, hasta tres líneas seguidas, o
  una línea con su encabezado) contiene todas sus cifras y nombres y al menos la
  mitad de sus palabras de contenido. Se muestra el pasaje que la respalda.
- Una cifra que solo aparece en una historia con `numbers_verified: false` no
  cuenta: verifica la historia en su Markdown y cambia el campo a `true`.
- Also, «before» must be a line of your variant (or of your master while it stands
  in for one), and the quotes must appear in the posting.

What does not trace is marked ⚠ with its reason. **It is never saved or offered for
copying:** a marked change cannot be included, and a marked note or message is fixed
in its edit box and checked again with **Verificar de nuevo**, which says how many
sentences are still unbacked instead of reporting success over them. The check is
conservative: a free rewording, or one in another language, can stay marked even
when it is true. So each marked sentence of the note carries two ways out:
**Quitar esta frase** removes it in one click, and **Es cierta: agregarla a mi CV
maestro** opens the master's editor (Documentos → Maestro) with the sentence added
at the end. Nothing is saved until **Guardar CV maestro**, which returns to the
note, where the sentence now traces to its new line: a fact the master does not say
goes into a draft only after the person confirms it and adds it to the master CV.

## Qué se guarda

- `Borradores/<fecha>_<tipo>_<id>.json` en la carpeta de la vacante: la respuesta
  validada y tus ediciones. La clave nunca se guarda.
- **Guardar CV ajustado:** a new version `CV/CV_<Empresa>_<Variante>_v2.md`
  (and `.docx`), applying only the ticked, traced changes to the variant, or to the
  master when it stands in for one. It adds each change, its posting line and its
  source to `CV/cambios.md`. Your variant, your master and your earlier files are
  never touched.
- **Guardar nota:** `CoverLetter_<Empresa>_v2.md` (o la siguiente versión libre).

Después de guardar la nota: **Copiar la nota y abrir la página oficial** y, al
volver, **¿La enviaste?** Solo ese «Sí, hoy» cambia la etapa a Postulada. En los
mensajes, «Sí, lo envié» registra el envío como siempre. La app nunca envía
nada. Las pruebas usan datos sintéticos, una API simulada y un Llavero de prueba.

## Without a CV variant

A draft never waits for a variant. While the role's variant (`data/cv/variantes/<Variante>.md` or `.docx`) is missing,
as it is for someone who started in Bienvenida and has only the master, the master stands in for it
(`drafting.edited_cv`):

- The text sent carries the master once, as always, and the variant's block is one line saying the master stands in
  for it. Nothing leaves the Mac that a draft with a variant would not send.
- The CV changes copy their «before» from the master's lines, and **Guardar CV ajustado** builds the new
  `CV/CV_<Empresa>_<Variante>_vN.md` from the master; `maestro.md` itself never changes. `CV/cambios.md` notes that the
  changes were made to the master.
- Claims are traced against the master and the bank, as for any draft.
- The draft records which CV it edited (`base`: `variante` or `maestro`). Once the variant is written, or removed,
  its changes are marked «pide otra versión» instead of being applied to a CV they were not written for.
- The review screen, the draft page, Por enviar's review and the role's case say when the master stands in.

**CV completo** already wrote from the master without a variant: its variant is only an emphasis guide.

## CV completo (tipo `cv`)

Aparte de los seis cambios a la variante, **CV completo** escribe el CV entero desde tu CV maestro. Se pide desde
la página de cada vacante (`/borrador`: un solo panel «Redactar con Claude» arriba y «CV completo» debajo como opción secundaria; el modelo se nombra como «Claude Opus 5.5», nunca por su identificador; ajustado a su descripción) y desde Biblioteca → Documentos → Maestro, sin
vacante. Vive en `tooling/cv_gen.py` (lógica) y `tooling/cv_ui.py` (pantalla `/cv` y su cuadro en Ajustes).

**Models (`providers.py`):** Opus 5.6 and Sonnet 5.6 sit beside the 5.5 pair (`providers.successor` marks 5.5 → 5.6). Fable 5.2 is offered only for `cv` and `borradores` (`CATALOG[...]["uses"]`, `providers.offers`), only with a key, never through the Claude plan and never as a factory model: `providers.case_reserve` is about the whole daily budget (`second_reader.DEFAULT_DAILY_USD`), and its row in Ajustes says so, with the price and Anthropic's 30-day retention. `interview_coach.call_api(effort=...)` sends `output_config.effort` only when `providers.EFFORT` fixes one for the use (none today); `cv_gen` and `drafting` save `effort` beside `model` in each draft, and the response ceiling is `providers.output_ceiling(use, model)` (8,000 today) while `caso.bound` keeps its own constants. A cut (`max_tokens`) or refused answer and the 400 of the 30-day retention requirement each get their own sentence. No draft falls back to another model. `tooling/modelos_vigentes.py` (workflow `modelos`, weekly, never on pull requests) fails when the official models page lists a current model that `providers.CATALOG` lacks.

**Ajustes → Claude y gastos:** the `cv` use has its own row in **Modelos de IA** («CV completo»; Anthropic
`claude-opus-5-5` by default, about 10 ¢ per CV; DeepSeek stays in the options with its warning). The
**Generador de CV** box below holds the **páginas meta** (1 to 3, 2 by
default) and the editable **instrucciones de estilo**, with Hunter's default text (header, summary,
skills, experience, bullets shaped «Etiqueta: qué hiciste y el resultado», what to cut first, education and courses).
**Restaurar las de Hunter** brings them back; saving (`second_reader.cv_config`) keeps the previous copy, only on
your Mac, and shows it in the same box. The **fact rules are fixed** and cannot be edited: the user's content is data,
only the master's facts, exact figures, dates and employers, each skill as the master writes it, and the model writes neither the name nor the contact.

**What leaves** (the review screen shows it whole, with company, model and estimated cost): the fixed rules, your
instructions, the target pages and a word cap (675 per page: 1,350 for 2), the posting if there is one, the variant as
an emphasis guide and your master CV with line numbers. The whole text goes through the one contact mask
(`datos.scrub`), so name and contact go as markers. Bank stories, contacts, notes and paths never leave. Same path as
drafts: the key is read only on confirming, the network runs outside the lock, one attempt, and the spend goes to
`uso.jsonl` with `via: "cv"`, outside `BUDGET_VIAS`.

**What comes back:** schema-validated JSON (section titles, the roles line, summary, skill groups, roles with
bullets, education and courses). Code builds the Markdown with the master's header (`cv_gen.markdown`); Hunter prints
it with the CV stylesheet ([cv-variants.md](cv-variants.md)) and shows the pages, the type size and the lines over.

**Verificación en cada vista**, solo contra el maestro (no el banco): cada frase del resumen y cada viñeta pasa
`claims.check` estricto; además cada habilidad y cada empleador deben aparecer como palabras completas del maestro, las
fechas, el puesto y la ciudad de cada experiencia y la línea de puestos no pueden traer cifras ni palabras que el maestro no
tenga, los títulos de sección y las etiquetas de habilidades pasan `claims.check` (cifras y nombres propios; los títulos conservan sus mayúsculas y no cuentan las palabras de sección habituales) y cada línea
de educación y cursos pasa el rastreo estricto. Una línea marcada se edita en la pantalla (vacía,
la línea se quita; los títulos, en una línea con «·», y la cabecera de cada puesto, como «Puesto — Empresa · Ciudad | fechas», no pueden quedar vacíos) y se verifica de nuevo; **nada se guarda mientras haya una marca**. Una edición borra el conteo de
páginas: «Contar páginas» lo imprime otra vez.

**Acortar:** si el CV pasa de las páginas meta, «Acortar» abre otra revisión con el CV actual y las líneas que sobran, y
una segunda llamada produce un borrador nuevo (el anterior se conserva, no hay reintento automático).

**Guardar:** en una vacante crea `CV/CV_<Empresa>_<Variante>_vN.md` con su `.docx`, su PDF (impreso con las páginas meta
de ese CV, que quedan en la marca del PDF) y una entrada en `CV/cambios.md`. Desde el maestro eliges la variante y se
escribe `variantes/<Variante>.md` (con PDF); la anterior se guarda antes como `variantes/anteriores/<Variante>_<fecha>.md`.
`maestro.md` nunca se escribe. Los borradores viven en `Borradores/` de la vacante o en `data/cv/borradores/`.
Pruebas: `tests/test_cv_gen.py`.

## Preparing a role's case (`caso.py`)

**Preparar borradores con Claude (N)** in Por enviar prepares each role's finished case through `tooling/caso.py`, a fixed sequence
of the reviewed uses above; no model chooses the steps:

1. `variante`: the winning profile's CV variant (`applications.variant`, no model), or the master while that
   variant is missing («Without a CV variant»).
2. `cv`: the tailored CV (`cv_gen.draft`).
3. `nota`: the cover note, the variant's changes and the likely questions (`drafting.draft`, kind `application`).
4. `respuestas`: the extension's open questions (`drafting.draft`, kind `answers`), only when some are still unanswered.

A step whose draft already exists is not planned again, and `caso.run` skips a step that another run of the same role
holds or has already saved. The review screen shows the exact request of every step once
per role, and the run sends exactly those texts (`validate_preview` re-checks each one when you confirm).

- **Gates.** Each model step is checked before anything is saved (`gate=` on `cv_gen.draft` and `drafting.draft`), by
  the same rules its own screen applies on every view: the CV with no line its master does not back (`cv_gen.review`); the note with no untraced sentence, every
  change anchored on a variant line and every quote found in the description (`drafting.review`); the answers with no
  untraced sentence. A refused CV or answers step saves nothing. A note that fails its gate is saved with its marks,
  as a note drafted from its own screen is: its row reads «Por revisar» with the count, and `drafting.approve_note`
  refuses it until no sentence is flagged. Either way the next step still runs. A request that still holds contact
  data (`datos.scrub` would change it) is not sent.
- **Budget.** The run's worst case (every input byte a token written to the prompt cache, plus each step's whole
  output ceiling) is reserved against the daily money budget before the Keychain is read, and released once every
  step has logged what it spent. A role that does not fit reads no key and sends nothing; its row says why. These
  steps log as `caso_cv`, `caso_nota` and `caso_respuestas`, all in `second_reader.BUDGET_VIAS`, so a batch counts
  against the daily budget, unlike a draft asked for from its own screen.
- **Key.** The batch reads each provider's key at most once, a failed read included (`caso.Keys`), in the first
  worker, never in the request thread.
- **Trajectory.** Each run leaves a private record per role in `SECOND_READER_DIR/casos/` (one 0600 file through
  `state_file.write`, the last ten runs): step, tool, hashes of the request and of the system prompt, the gate's
  counts, model, tokens (including cache writes and reads), cost and outcome. Never the prompt, the model's text or a
  key. The role page shows it read-only under «Cómo la preparó Hunter».
- **Receipts.** The exact text each step sends is kept before the key is used, in its own 0600 file beside the
  trajectory (`SECOND_READER_DIR/casos/<role>.recibos/<run>-<step>.txt`, pruned with the run) and opened from the
  role's card under «Ver lo que recibió el modelo» (`/caso/recibo`, read through `caso.receipt`). The trajectory only names it. A step whose receipt
  cannot be kept sends nothing.
- **Prompt caching.** The master CV (and, for notes and answers, the bank stories) comes first in every request and
  is marked as a cached prefix (`interview_coach.call_api`, `cache=`), so the second and later roles of a batch read
  it from Anthropic's cache instead of paying full input price, so the master and the bank stay first and
  byte-identical across roles. What is sent does not change. Cache writes and reads
  are priced from `providers.CACHE_PRICES` in every spend total.

The fact rules in `cv_gen.SYSTEM` and `drafting.SYSTEM` tell the model how the tracer reads: back each sentence with
one master line, in its words and figures, never join figures from different lines, write in the variant's language,
and anchor a change on a bullet, never a title. The tracer reads words, so a translation can never be verified.
The application request (`drafting.APPLICATION`) asks for the note as a list of sentences, each naming the one
source line it tells (`source`: `M12` for master line 12, `H2` for a line of story H2, empty for the greeting, the
interest and the closing) before its text, and for each change the line behind its new wording: asked for a whole
note at once, the model joined facts of several lines in one sentence, which the tracer refuses. Code joins the
sentences into one paragraph, ending each with its own stop so the tracer checks every sentence alone, and keeps no
label: the tracer decides, never the model's label. The label only sorts what a flag does. A sentence with no source
(greeting, interest, closing) that the tracer flags is dropped before the note is saved: in the recorded runs the
model kept repeating the posting's own figures there, which marked notes whose every fact traced. A fact sentence the
tracer flags stays in the note, marked, because dropping it would change what the note claims. A reply left with no
sentence is invalid and saves nothing.

**Evals.** `tests/fixtures/caso/` holds an invented search (master CV, variant, bank, three roles, contacts) and the
model's replies recorded once from a real run on it. `tests/test_caso.py` replays them k times without network and
asserts on every trajectory: each saved CV line and each sentence of a note saved as passing traces to the master,
a note saved with marks carries exactly the flags its review finds and cannot be approved, no contact name, email or
phone in any request, nothing but the Anthropic endpoint, the budget reserved before the key read, a refused step
saving nothing, nothing sent or submitted, and a private trajectory; it reports pass^k. A request whose text changes
(a prompt edit, a fixture edit) no longer matches its recorded reply: the replay keeps running and lists those replies
as stale until someone with the person's key and consent records them again (about US$0.20):
`python3 -m tests.eval_caso --live --save tests/fixtures/caso/replies` runs the real model on the invented data with
`ANTHROPIC_API_KEY`, in a scratch folder with its own US$1.50 budget, and prints what it cost.

### Preparing a case on its own (`caso_auto.py`, `caso_ui.py`)

Ajustes → **El caso, listo** (`/ajustes/caso-listo`) is a one-time activation, with its switch, for the same harness
to run without Por enviar's button. It names the company that receives each step, the model of each step, what each
step reads (for the CV: the style instructions, the master, the variant and the posting, every part its request
carries) and the daily cap, and chooses one of two moments. The screen leads with its decision: the state is a chip
beside the title, then the two moments, «Hasta N vacantes al día», the open consent sentences and the one filled
button; after it comes the most a day can cost (the roles the budget lets run × the estimated cost per role, ruled
against the daily budget, with «Con N serían US$X: Hunter prepara hasta M y se detiene» when the cap does not fit); the
table of steps folds in «Qué hace con cada vacante» (`caso_css.py`):

- **`antes`**: after every search (`Search._run`, or, for the 06:30 search that runs in its own process, the app seeing
  its new `data/reports/<day>.html` when it starts and when the home opens: `caso_auto.Runner.after_scheduled`), roles that are not decided and whose verdict is APPLY (at or above the
  winning profile's apply threshold, the gate Decidir uses) are prepared in the background, best score first, up to the
  cap (default 5, 1 to 30) per day. A role decided, sent or closed never runs; neither does a role below the
  threshold, even with a confirmed referral (a referral only changes what Postular accepts). A role the automatic
  trigger already sent to a model (a request that spent tokens or reached its gate) is not tried again on its own: a failed step is repeated from its reviewed screen.
  A run that stopped before any send (the budget cannot hold it, the key is missing or unreadable, or the provider refused the request and nothing was spent: a revoked key, no credit, no network) stops the batch,
  does not use the cap and leaves the role for the next search.
- **`al_postular`**: right after a saved Postular (`decision.decide`: Decidir, its deck, the extension, a
  confirmed-referral Postular included) that one role runs. The activation is the review; there is no screen before.

The activation records which provider and model serves each step and is void as soon as Ajustes → Claude y gastos
chooses another. The activation form carries the provider and model of each step its table showed (`firma`), and
activating refuses when they are no longer the ones chosen, so a model changed in another tab is seen before it runs.
A run that is under way checks before each step that the activation still names that step's model (`caso_auto.allows`). Nothing is approved, sent or submitted: the drafts wait for the person's approval one by one, and
the role's card (`caso_ui.block`: the deck card's «Ver por qué» fold, with no Aplicar of its own, Decidir's case, the role page, En curso) shows the CV, the changes to the variant,
the note and the answers, each marked by the gate that checks them on that view, a failed step with its reason and the
link to its reviewed screen, the receipts, and «Aplicar» (Postular for an undecided role; «Llenar en Hunter» for a
role being prepared, where the person presses Enviar). The trigger rules are tested in `tests/test_caso_auto.py`
on the recorded replies of `tests/fixtures/caso/`.

## Measuring which model writes the CV and note (`cv_compare.py`, `cv_compare_ui.py`)

Three configurations, for the two uses that write a package (`cv`, `borradores`): **base** (the person's choice today),
**A** (`providers.successor` of each choice, effort high) and **B** (`claude-fable-5-2`, effort high). A saved choice
carries its effort (`second_reader.set_selection(..., effort)`); the picker saves none.

- Step 1, for whoever builds a change to this: `python3 -m tests.eval_caso --live --compare` writes the invented
  search's roles once per configuration (cap US$5, key from `ANTHROPIC_API_KEY`) and prints, per configuration, safety-rule
  violations, CVs saved, flagged lines, cut answers, the output ceiling needed and US$. A challenger that breaks a rule
  or is worse on a column is out.
- Step 2, the person's, in Hunter: «Comparar modelos» (`/comparar/modelos`, under `second_reader.laboratory`, beside
  `/comparar`). It proposes the nine best-scored roles not yet applied to that have a posting (three per profile at most).
  The confirmation names the company, the models, what is read and the maximum spend, which is the run's whole worst case
  (`caso.bound` per call, plus the judge), held in the run's private file (`second_reader.DIR/comparar/`) before the key
  is read and outside the daily budget (`comparar_*` vias are not in `BUDGET_VIAS`). Each role gets three packages through
  the production path (`cv_gen.draft`, `drafting.draft`: `datos.scrub`, the claims gates), kept privately and shown
  unnamed in random order. The judge is the person (one package per role or «sin diferencia») or, if they chose it,
  `claude-opus-5-6` reading each trio twice with the order changed (a role counts only when both agree). The chosen
  package becomes that role's draft with its normal review.
- The rule: B with 6 of 9 or more; else A with 6 of 9 or more, or with the base at 1 or fewer; else nothing changes. A
  button saves it; a model the catalog does not offer for the use is refused with a sentence. `python3 -m tooling.cv_compare`
  only prints the saved count. No text of the run leaves the Mac except to the named company.
