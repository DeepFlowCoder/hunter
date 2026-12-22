# The opportunity folder

One folder per **active** role. Self-contained: everything about that role —
status, decisions, artifacts, prep — lives in one place. Dead roles don't get
folders; they get archived or discarded.

## Layout

```
Opportunities/<Company>_<Role>/
├── README.md          # status + links + decision log (the front door)
├── JD.md              # the job description, captured verbatim
├── CV/
│   ├── CV_<Company>_<Variant>.md   # editable source (Word copy: .docx)
│   ├── CV_<Company>_<Variant>.pdf  # generated from the editable, ready to send
│   ├── CV_<Company>_<Variant>_v2.md/.docx/.pdf # a CV tailored with Claude
│   ├── CV_<Company>_<Variant>_enviado.pdf    # frozen copy explicitly saved as sent
│   ├── CV_<Company>_<Variant>_enviado_v2.pdf # a later sent version
│   └── cambios.md     # changes, JD evidence and manual verification notes
├── CoverLetter_<Company>.md      # editable template, completed by you
├── CoverLetter_<Company>_v2.md/.pdf # note approved with Claude, with its PDF
├── CoverLetter_<Company>_enviado.pdf # explicit sent copy; later copies use _v2
├── Prep/              # <date>_<round>.md + .pdf: questions, drills, one-pagers
├── .pdfs.json         # private: why the last PDF generation failed, if it did
├── Entrevistas/       # <date>_<round>/{resumen,transcripcion,feedback}.md
└── Postulacion/       # existing item-4 packets and their manifests, preserved
```

Every document Hunter generates here (CV, cover note once completed, interview
prep sheet) gets a PDF printed beside its editable source by headless Chrome,
or by the window program's WebKit printer when Chrome is absent
(`documents.ensure_pdfs`). Editing the `.md` or `.docx` marks the PDF stale until
**Regenerar PDF**; a failed print keeps the previous PDF and records why. A path
saved as sent is never reprinted, including older sent copies frozen before the
`_enviado` suffix, which share a source's name.

CVs print with their own stylesheet (`documents._cv_css`: Letter, 12.7/13 mm margins, Helvetica Neue, accent section headings, square bullets), the same for `data/cv/maestro.md`, `data/cv/variantes/*.md` and each role's `CV/*.md`; cover notes and `Prep/` keep the plain one. A CV aims for two pages (one to three for a CV written with the generator, kept as `target` in the stamp): Hunter prints at 10 pt and steps the body size down to 9.5, 9.25 and 9 pt until the PDF fits the target (it reads the count from the PDF itself). A CV that is still longer at 9 pt keeps that print and records how many lines run over; **Documentos** (Maestro, Variantes) and the role page show each CV's pages, its size and that overflow, which is a cue to shorten the text. The pages and overflow live in the private `.datos-pdf.json` stamp beside each PDF, with the stylesheet version: a CV PDF printed with an older version shows as out of date until **Regenerar PDF**. A sent copy (`_enviado`) is never reprinted, nor is a dated copy under `data/cv/variantes/anteriores/`. Full-CV drafts from the generator are private JSON: `Borradores/<date>_cv_completo_<id>.json` in a role folder, `data/cv/borradores/` for the master.

The app's **Documentos** screen browses this tree, offers each PDF first (open or
download) and then its editable, compares the editable CV with its variant, and
opens the folder in Finder. **Guardar copia enviada** saves the PDF you actually used; it never
changes a previous PDF or marks the application submitted. Its private receipt
records the date, variant and content hash. Files are not sent to an employer.

Markers such as `[phone]`, `[email]`, `[name]`, `[city]`, `[linkedin]`, `[github]` and `[portfolio]` (English or Spanish, any case or accent) in a CV are filled from Ajustes → Mis datos only while printing the PDF and the Word copy (`datos.fill`); the `.md` sources and `_enviado` copies keep the markers. An empty value drops the marker and one neighbouring separator; unknown markers such as `[N]` stay and are reported in Mis datos. A `.datos-pdf.json` stamp beside each PDF records the values it printed, so changing Mis datos marks only the affected PDFs out of date, and saving Mis datos reprints them.
Do not edit a frozen PDF: save a new version. A separate copy is retained for
each version; a repeated upload of identical bytes reuses its receipt.

The prefill extension (`docs/prellenado.md`) appends to a private
`.prellenado.json` in the role folder: date, form URL, system, the labels of the
fields filled and left (never their values) and the uploaded PDF's name, hash
and source. After **Sí, hoy** that exact PDF can be kept as the sent copy.

Private CV sources live in `data/cv/maestro.md` and `data/cv/variantes/` (include
accuracy notes beside each variant). The previous `data/cv-variants/` location
is still read as a fallback; originals are never moved. A Markdown variant
produces a plain, editable DOCX preserving its text. A PDF-only variant remains
downloadable and is clearly flagged as lacking an editable source.

Preparing again fills missing files and preserves edits. Canonical editable
files in `CV/` and `CoverLetter_<Company>.md` become the app's downloads after
preparation; old `Postulacion/` copies remain available in the browser. Merely
browsing an old packet does not migrate it. **Volver a preparar** creates the
organized files without deleting the old packet or changing its source.

**Guardar preparación** on the interview prep page creates
`Prep/<date>_<round>.md` once (`screen`, `tecnica` or `final`; the date is the
interview date when recorded, else today) and never overwrites it. The private
`Prep/.agenda.json` holds each round's date, time and time zone, and
`Prep/.preguntas_<round>.json` the latest reviewed Claude answer for that round
(likely questions with their cited line, its source and story) or why the last
request failed; `Prep/.consejos.json` the tips the person pasted and
`Prep/.empresa.json` the one company page Hunter read for the preparation (see
`docs/interview-bank.md`). Recording
feedback lives in `Entrevistas/` (see `docs/interview-recordings.md`). Audio remains in
`recordings/<Company>/` and is never moved into an application folder.

## The README is the front door

When you come back to a role after two weeks, the README must answer, without
opening anything else:

- Where does this stand right now? (screening / applied / on hold / dead)
- What did I decide, and why?
- What's the next action, and who owns it?

Write it so that *future you* — or an agent helping you — can pick up in 60
seconds.

## The decision log

Append-only. Every significant call (applied, skipped, held, rejected, ghosted,
re-opened) gets a dated line with the *reason*. This is what stops you from
re-litigating decisions you already made, and it's the raw material for the
retro loop.

## Rules

- A role becomes active → create its folder immediately.
- A role dies → archive the folder, don't delete it (history is cheap and useful).
- Never let two folders track the same role.
