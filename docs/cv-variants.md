# CV variants — match first, tailor second

You do not write one CV per role. You write **one master CV**, a small number of
**variant CVs by archetype**, and then a thin per-role tailoring on top.

## The three layers

1. **Master CV** — the single source of truth. Every fact about your career
   lives here, verified. Never edited for a specific role.
2. **Variants** — a handful of archetypes, each leading with a different spine.
   Common archetypes: *process improvement / operational excellence*,
   *AI & transformation*, *data & go-to-market*, *program / regulated*. A role
   maps to exactly one variant.
3. **Tailoring** — a thin layer on top of the variant: a JD-specific summary,
   reordered bullets, keywords matched to the posting. Minutes of work, not a
   rewrite.

## The rule

**Match first, tailor second.** You never tailor until the role has been scored
against the rubric *and* mapped to a variant. The variant is chosen by the role,
not by mood.

## Why variants beat one-off CVs

- **Consistency** — every application reflects the same verified facts; you're
  not re-inventing your own history under time pressure.
- **Speed** — tailoring a variant is minutes; writing a fresh CV is hours of
  drift-prone work.
- **Honesty** — the variant changes the *emphasis*, never the *facts*. A CV
  that lies to fit a JD fails in the interview anyway.

## Keeping variants honest

Store a short "accuracy note" with each variant: what's emphasized, what's
compressed, and where the emphasis came from. If an interviewer probes a
compressed item, you should be able to expand it without hesitation. If you
can't, the variant overstated it — fix the variant.

## Application packets in the app

Store the master at private, gitignored `data/cv/maestro.md` and variants at
`data/cv/variantes/`. **Documentos → Maestro** creates the master from your
current CV or from text you type, and edits it; Bienvenida offers the CV it read.
Drafts never wait for a variant: while a role's variant is missing they edit the
master instead ([drafting.md](drafting.md), «Without a CV variant»).
Variants are named `AI-Builder.docx`, `AI-Change.docx`, `Data-GTM.docx`,
`Program-Regulated.docx` or `Process-Improvement.docx`, with accuracy notes beside
them. DOCX is preferred, then Markdown, then PDF. Markdown also produces a
plain editable DOCX from its exact text; no content is invented. A PDF-only
variant cannot produce an editable automatically, and the app says so. The
older `data/cv-variants/` directory is still read as a fallback; no files move.

The winning profile can declare `cv_variant: AI-Builder` as its default, and
`cv_variants: {ai-deployment: AI-Builder, ai-transformation: AI-Change}` for
lane-specific choices. Those explicit choices win, then the known lane mapping
in `pipeline_db.LANE_VARIANTS`; the `ai-fde` profile defaults to AI-Builder.
Unmapped profiles use Data-GTM until you set a default or lane rule; scored
roles never use a title regex. The old title fallback only tags unscored
discoveries. A manual `pipeline_db.py set-variant` choice survives rescoring.

### How the CV prints

The master, the variants and each role's CV print to PDF with one CV format (Letter, 12.7 mm
margins, Helvetica Neue): your name large, the first line under it as an accent headline, the next
lines as small grey contact lines, uppercase section headings, `### Title — Company` in bold
followed by an italic `City | dates` line, and square bullets (start a bullet with `**Lead-in:**`
for a bold lead-in). The goal is two pages. Hunter steps the body text from 10 pt down to 9 pt
until it fits and never goes below 9 pt: if the CV still runs over, it prints anyway and
**Documentos** says how many lines to cut. Shortening the text is a change to the `.md`, never
automatic. Cover notes keep their own look.

In the code (`documents.py`):

- The master comes from `cv_master.py`: the person's CV read with no model, or their typed
  text, with structure marks only, saved on their click. The replaced master is kept as
  `data/cv/anteriores/maestro_<date>.md`.
- `render_pdf` prints through headless Chrome, else the window program's `--pdf` mode
  (`documents._motor`). It has two print stylesheets: `_PDF_CSS` for cover notes and `Prep/`,
  and the CV one, `_cv_css`, for `kind="cv"` (the master, the variants and each role's
  `CV/*.md`). The CV one steps the body size 10 → 9.5 → 9.25 → 9 pt until `pdf_pages` (the PDF's `/Pages /Count`, the
  page count in the PDF's own page tree) reaches the 2-page target, else keeps the 9 pt print
  and records the overflow in lines in the PDF's `.datos-pdf.json` stamp. Bump `CV_STYLE`
  when `_cv_css` changes so older CV PDFs show out of date.
- `ensure_pdfs` prints every generated role document (CV, completed cover note, `Prep/`)
  beside its `.md` or `.docx`, marks stale ones, keeps the previous PDF on a failure with the
  reason in the private `.pdfs.json`, and never reprints a receipt path.
  `regenerate_pdfs` does `maestro.pdf` and the `.md`-backed variants.
- Mis datos markers are filled through `datos.fill` only while printing, and the per-PDF
  `.datos-pdf.json` stamps drive `reprint_changed` after Mis datos is saved.
- Tests never launch real Chrome: `tests/conftest.py` empties `documents.CHROMES`, and
  `tests/test_document_pdfs.py` uses a fake executable.

**Postular** creates a private packet under the role's opportunity folder,
`Postulacion/<role-identity>-<variant>/`. It records the winning profile/lane,
copies the CV when present, and creates `Nota.md` from
`templates/cover-letter.md`. The note is a framework to complete, never a claim
that the app checked your career history. Repeating preparation preserves
edits; adding a previously missing CV fills only that missing file. A changed
variant gets a separate packet. The packet also prepares the predictable
`CV/`, `CoverLetter_<Company>.md`, `CV/cambios.md`, `Prep/` and `Entrevistas/`
tree documented in `docs/opportunity-folder.md`. The organized editable CV and
cover letter become the downloads from the role page. Old packets stay intact.

**Documentos** browses each application plus the master and variants, previews
text and opens Finder. Its **Variantes** tab lists the five file names, each with
the kind of role it serves, and its button opens `data/cv/variantes/`. The
Maestro tab also lists `maestro.pdf` with inline view and download, and warns
when a `.md` is newer than its `.pdf`.
**Regenerar PDF** rebuilds `maestro.pdf` and the PDF of every variant with a
sibling `.md` through headless Chrome, or the window program's WebKit printer when Chrome is
absent (`documents.regenerate_pdfs`, stdlib-only minimal Markdown → HTML),
never touching a PDF without its `.md`; with neither it explains instead of failing. **Comparar con la variante**
shows a current text diff
for editable CVs; it never marks claims verified. Maintain the evidence and
verification in `CV/cambios.md`. **Guardar copia enviada** accepts the actual
PDF you used (CV or cover letter, up to 650 KB). It never overwrites a previous
sent PDF: new content gets `_v2`, `_v3`, etc., with dated private receipts and a
decision-log entry. Re-uploading identical bytes is idempotent. Export the
editable to PDF in your editor (the Maestro tab's **Regenerar PDF** only
rebuilds the library PDFs); the app does not render a fake PDF or infer
which attachment you sent. Saving a PDF does not advance the application stage.

If the selected CV is missing, the app shows the exact private filename to
add. It does not substitute a different CV. **Abrir página oficial** opens the
posting from its stored URL or the resolved JD metadata in your browser.
You fill and submit the company's form, then confirm **¿La enviaste?**.

Un CV escrito con el generador ([drafting.md](drafting.md), «CV completo») se imprime con las páginas meta que elegiste (1 a 3) y las guarda en la marca de su PDF; «Regenerar PDF» y las reimpresiones por cambios en Mis datos las respetan. Los demás CV siguen con 2.
