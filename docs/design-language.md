# Design language

Hunter's screens stand on one base: a scale for type, spacing and corners, a palette of named roles in a light and
a dark theme, a frame, and a set of shared pieces. This page says what each is for and where it lives. The values
themselves are owned by `tooling/ui_base.py` (`CSS`); where this page and the stylesheet differ, the stylesheet
is right and this page needs the fix.

The screens are Spanish; this page names classes and tokens as the code does.

## Principles

- **Paper, not chrome.** Panels are flat: the card colour and a hairline, no shadow. Depth comes from the
  page, the sunken sidebar, the card and the raised step, with the dark theme's own ladder.
- **One filled button per screen or sheet** (`.btn.p`). Everything else is outlined or tinted (`.btn.t`).
- **`hidden` means hidden** (`hidden_css.py`): one global `[hidden]{display:none!important}` beats any class display. A control that waits for a script ships with `hidden` and the script clears the attribute, never a class.
  A list never repeats it in each row: it stands where the decision is made, in the case beside a list or on
  the top card of the deck.
- **A state never rests on colour alone.** A chip or a note that says good, look or bad carries a sign and a word.
- **A figure says where it comes from.** A number that matters stands with a line naming its basis.
- **A list opens with its rows; machinery folds.** Contactos draws one 68 px row per company in groups, Historias
  starts with its story rows and a line of theme chips (a missing theme is a quiet chip that opens the add form),
  and a form that is not the screen's point opens as a sheet (`bank_ui.sheet`: open in the page without scripts,
  its Cerrar still closes it). The Biblioteca's shelves are each one link that opens with its answer.
- **The home is not a to-do list.** No count stands beside the home's lanes; counts belong to Todas, Historial and
  Biblioteca.

## The scale

A rule takes its type size, its gaps and its corners from these tokens and from nowhere else;
`tests/test_design_base.py` fails on a literal.

| Type | rem | at a 16 px root | Used for |
|---|---|---|---|
| `--t-xs` | .8125 | 13 px | eyebrows, chips, counts, table text on the phone; nothing is smaller |
| `--t-sm` | .875 | 14 px | secondary text, buttons, tabs, notes, tables |
| `--t-md` | .9375 | 15 px | body |
| `--t-lg` | 1.125 | 18 px | section headings, the brand |
| `--t-xl` | 1.5 | 24 px | screen titles, a figure |
| `--t-2xl` | 2.5 | 40 px | the one big figure of a screen |

Sizes are in rem so they follow the reader's text size (on iPhone and iPad, Dynamic Type sets the root).
Two exceptions: a field keeps `1rem`, because iOS zooms the page into a smaller one on focus, and the root itself.

Five named type roles sit on that scale (`--type-title`, `--type-section`, `--type-group`, `--type-body` and
`--type-meta`): every heading maps to one of them, and body text uses the body role. Running text and single
fields keep a reading measure: `--measure` (40rem, about 68 characters at 15 px) for prose and `--measure-field`
(44rem) for single-line fields; rows, tables, the deck and the case stay full width. Space Grotesk is the one
reading voice and JetBrains Mono carries figures in columns, chart axes, the ruler's numbers and the one uppercase
`.screen-eyebrow` above a screen's title; every other label, chip, hint and date inside a sentence reads in
Space Grotesk. `page()` draws that one eyebrow from `SCREEN_LABEL`, and the home's dateline carries it too.

| Spacing | px | | Radius | px | Used for |
|---|---|---|---|---|---|
| `--sp-1` | 4 | | `--r-1` | 6 | chips, labels, sidebar views |
| `--sp-2` | 8 | | `--r-2` | 10 | buttons, fields, notes |
| `--sp-3` | 12 | | `--r-3` | 14 | panels, sheets |
| `--sp-4` | 16 | | | | |
| `--sp-5` | 24 | | | | |
| `--sp-6` | 32 | | | | |
| `--sp-7` | 48 | | | | |

Beside a step of the spacing scale a rule may use `0`, `auto`, a 1-2 px optical nudge, a whole multiple in
`calc()`, the phone's safe area and `--icon` (the 18 px line icon). Pills and dots use `999px` and `50%`.
Controls are at least 44 px tall and wide to the touch. A button (`.btn`, `button`, the summary that opens a
decision card's menu, and a `.segmented` segment) is drawn 32 px tall so the screens stay compact: its `::after`
reaches 6 px past its top and bottom, which makes up the 44 px a finger needs. So two touches meet without
overlapping, a row that wraps buttons (`.row`, `.btnrow`, `.btns`, `.acts`, `.sug`) keeps 12 px between
its lines, and a strip that scrolls sideways keeps 8 px above and below them, or it would clip their touch.
`tests/test_phone_width.py` measures both on every screen at a phone's width.
A link inside a sentence (`p`, `.hint`, `.sub`, `.why`) stays a word on its line, never a box: on a touch screen its
`::after` reaches the same 44 px without moving the line, and `tests/test_phone_width.py` measures it too.

## Answering a press

`ui_base.INTERACTION_CSS` and the shared script answer every press, flat and from the tokens above, never with a
shadow. A button, tab, pill or row fills on hover (only where there is a pointer); tabs, rows and every link in `main` fill
flat while pressed, which also answers a tap, and a button or pill scales to .97 while pressed; a
form is sent once, its button keeps its label and shows a ring after 150 ms; a saved form keeps the scroll place and
shows its note beside the form (a press in the home's case shows it inside the case); a page change cross-fades while the
sidebar, top bar and bottom bar keep their own layer; the sheet, the case and notices enter with a short move. All
motion stands behind `prefers-reduced-motion: no-preference`; the flat fill of a press stays. The guard
(`ui_base.GUARD_SCRIPT`) loads on every screen, full-screen ones included. A POST form that answers with a file must
carry `data-download`, or its button stays busy for 30 s instead of 4. Focus is the `--bar` green: a 2 px ring on
buttons, links, checkboxes and radios, a green border with a soft halo on text fields (`tests/test_app.py` measures the
pair at 3:1); a region the script focuses (`tabindex="-1"`) draws none. `tests/test_interaction.py` drives these in
Chrome.

## Colour roles

Light is warm paper with forest green; dark is warm ink, the same hues on a brown-black.
A rule names a role, never a value.

| Role | Light | Dark | What it is for |
|---|---|---|---|
| `--bg` | `#f6f2e9` | `#161412` | the page |
| `--card` | `#fffdf8` | `#221f1b` | panels, fields, sheets |
| `--sunken` | `#efe9dc` | `#1b1916` | the sidebar |
| `--raised` | `#efe9dc` | `#2d2924` | the neutral chip and score |
| `--fg` | `#1d2621` | `#ece6da` | text |
| `--muted` | `#55605a` | `#aca595` | secondary text |
| `--faint` | `#a39f92` | `#6b655a` | marks and idle dots; never text |
| `--line` | `#ddd5c4` | `#3a352d` | hairlines |
| `--field` | `#78806f` | `#6f695d` | control borders (3:1) and the chart's whole columns |
| `--track` | `#ebe5d6` | `#4a443c` | the empty part of a ruler or bar (at least 1.6:1 off the card in dark) |
| `--bar` | `#2f6b4f` | `#8fd0a8` | the accent: links, the focus ring, what is done or good |
| `--apply` | `#2f6b4f` | `#7cc499` | the filled button |
| `--on-apply` | `#ffffff` | `#10130f` | text on the accent |
| `--chip` | `#e6efe8` | `#243329` | the accent's soft fill: the current item, good chips and notes |
| `--consider` | `#9e5510` | `#f0a35c` | look: a fill or a short word on the page or a panel |
| `--on-consider` | `#ffffff` | `#10130f` | text on that fill |
| `--consider-soft`, `--consider-ink` | `#f6e8d2`, `#8c4b0c` | `#3a2b1a`, `#f4b272` | look, as a soft fill with its own ink |
| `--err` | `#b8401f` | `#ff7a5c` | bad: a fill or a short word on the page or a panel |
| `--err-soft`, `--err-ink` | `#f7e1d9`, `#9a3418` | `#3b211a`, `#ff9078` | bad, as a soft fill with its own ink |

Text meets WCAG 2.1 AA (4.5:1) on every surface it is set on, in both themes: `--fg`, `--muted` and `--bar` on
the page, panels, the sidebar, the raised step and the accent's soft fill; each `-ink` and `--fg` on its
`-soft`. On a soft fill use the `-ink`, not `--consider` or `--err`, which are only measured against the page
and panels. `--field` reaches 3:1 against the page and the panel for control borders and the chart's whole
columns; the dark `--track` reaches 1.6:1 against `--card` so an empty bar reads. The pairs are recomputed by
`tests/test_app.py::test_base_accessibility_contrast_type_and_landmarks`; a new pair is added there before it is
used.

The two themes are the first two `:root` blocks of the sheet and stay there: the phone's install colours
(`ui_base.PHONE_COLORS`), the tests and the window's own state pages (`tooling/ventana/Estados.swift`, which
repeats the palette because it draws before the server answers) read them by position. The extension's popup
(`extension/popup.html`) repeats the roles it uses for the same reason: it opens while the app is closed. The
public page (`sitio/style.css`) repeats the roles it uses too, because it is served without the app. A
changed value is changed in those copies too; `tests/test_ventana.py`, `tests/test_design_base.py` and
`tests/test_sitio.py` fail until they follow.

The public page's pictures of the app (`sitio/img`: two stills and a tour, each in the light and the dark
theme) are photographs of these screens over synthetic data. When a screen on them changes its look, retake
them with `python3 tests/site_pictures.py`, which needs Google Chrome and ffmpeg, and look at each one before
committing it.

## The frame

`Handler.page()` in `tooling/app.py` draws it; a screen only passes its path.

- **On the Mac**, a sidebar on the sunken surface: Hunter's mark, **Mandar vacante**, the three moments
  (`ui_base.NAV`) each with a line icon (`ui_base.NAV_ICONS`), and at the foot the last search, the Gmail state
  and Ajustes. The moment you are in lists its views (`ui_base.SUBVIEWS`) under it, each with its count when the
  view counts something (`Handler._view_counts`); the lanes of Oportunidades carry none. A count is drawn on every
  screen of the moment, so it must cost next to nothing there.
- **In Hunter's own Mac window** the title bar is transparent and hidden, with the page running to the full window:
  the window's user script adds a `ventana` class to the root and `ui_base.CSS` pads `nav.side` 28 px more on
  top, so the traffic lights sit over the sunken sidebar and the wordmark lines up beneath them. The browser and
  the phone never carry the class.
- **On the phone** (760 px and under) there is no sidebar: a top bar with the mark (or, on a page with a parent,
  a back link such as «‹ Todas» and the centred page title when it fits), ＋ and ⚙︎; the three moments at the bottom with their
  icons over the labels (56 px plus the safe area, the current one in `--bar` without a filled pill); and the
  views of the moment as one `segmented views` control with the same counts, on one row (`views-row`) that scrolls
  sideways rather than wrapping, the current view brought into sight. A page with a parent hides that
  views strip; on the Mac the same parent is a quiet link above the `h1`. On the phone Decidir hides its
  repeated head, folds the grouping into a `groupby-phone` control and drops the best role's title from a
  company header because that role is the next row. The browser bar and installed app read
  `ui_base.PHONE_COLORS` from the two palette blocks.

A new screen maps its path to a moment in `ui_base.SECTION`; it never adds a moment.

The mark in the sidebar is the icon's own drawing (`icono.svg`) in the page's colours, so it follows the theme.
The icon files (`tooling/icono.py`) take the same two colours: the light theme's forest green for the body, lit
brighter at the top, and its paper for the cards.

## Shared pieces

Each is a function or a class in `ui_base`; a screen uses it instead of styling its own.

**Tabs** (`tabs_html(label, links, current)`): slim, underlined, the current one marked with `aria-current`;
a link may carry a count. Use them for a screen's own filter; a moment's views use the segmented switcher on the
phone. A strip wider than the screen wraps onto a second row, so no view is ever off screen. A row of buttons
is `.btnrow`, not tabs.

**Segmented switcher** (`segmented_html(label, options, current, name=None, cls="segmented")`): the one value
switcher, a sunken track of 32 px segments whose current one sits on the card with a 1 px ring and weight 600,
with `aria-current` on a link or a checked radio inside a form (`name`), and a 120 ms background transition.
A link option may carry a count as its third item; `cls` adds a modifier such as `views` or `groupby`. Use it
for Decidir's «Agrupar por», Ajustes' «Cómo ver tu búsqueda», Documentos' sections, Preparar's «Ronda» and the
moment's views on the phone, while Perfil's profiles and
Preparar's Plan/Practicar/Repaso modes are `tabs_html`.
The sidebar draws the current moment and the current view the same way (`--chip` with `--bar` text; the view is
simply indented).

**Órbitas** (`panorama_ui`, `panorama_css`): Panorama's drawing of a stage, an ellipse of points as wide as the stage's
share of the roles that reached it, so the seven stages taper as the search does; Por decidir draws one cluster per
recommendation with its count under it. Colour carries the state (or the fit), the shape the origin, a ring «Te toca», hollow «Sin respuesta»,
a pause mark «En pausa»; the brightness of a point follows its place on the ellipse and never replaces any of those.
Rules use only existing tokens (its own classes are `pn-`/`pano-`, beside the band's `.band`, `.disc` and `.orbit`), a band
is one 56 px link, and one clock moves every ring in opposite senses. `panorama_ui._look` decides the look (colour and shape) of the funnel's points and of the miniatures of rows and the case strip; the legend explains the colour and shares the ring and pause mark `_marks` with them, and draws its own small figure; a second legend draws the shapes. Both, the reading sentence, «Pausar giro» and the saved choices live in one «Vista» menu, a flat panel over the funnel. The far side of an orbit never drops below `panorama.DEPTH_MIN`.

**Empty place** (`empty_html(icon, title, sentence, action, heading="h2")`): a place's line icon at 32 px in
`--muted` inside a 64 px `--sunken` circle, a `--t-lg` 500 title, one muted sentence on what fills it and where to
go, and at most one tinted next step, centred in a 28rem column with `--sp-7` above. Use it for empty places and
the not-found page; the copy says what will appear and where to go, never a push to apply more.

**The ruler** (`ruler_html(value, label, marks, here, tone)`): a track filled up to a value on a scale of 0 to
100, with named marks for the thresholds that give the value its meaning and, optionally, a marker where the
value stands. Use it where a number is read against a line it has to cross. `label` is the whole drawing in
words, for a screen reader. A mark's name does not wrap: keep it to a word, and set it `before` or `after`
the mark where it would otherwise run past an end of the track on a phone. `tone` is the state of the value:
none for good, `warn` for look, `bad`, or `off` for a value that does not count (a score that does not pass).
The small `.bar` is its row-sized relative: a share of a whole, without marks; a share that asks for a look
takes `is-warn`.

**A score on the ruler** (`cards_html.score_ruler_html`): the ruler with the two thresholds a score is read
against, taken from the profile that won it (`cards_html.thresholds`; 60 and 75 unless that profile says
otherwise). `cards_html._marks` names them «considerar 60» before its mark and «75 postular» after it; when
other thresholds would push a name off the track or into the other mark, the name moves to the free side or the
marks show their numbers alone. The fill is plain for a role to apply to, `warn` for one to consider and `off`
for one that does not pass.

**The figure with its basis** (`datum_html(label, figure, basis, stamp, big)`): what is measured, the figure,
and a line saying what it was counted from; `stamp` adds its provenance in a word. Use it for any figure a
person might act on.

**State chips** (`.chip` with `.is-ok`, `.is-warn` or `.is-bad`): a word on a soft fill with a check, a triangle or a
cross before it. Without a state class the chip is neutral and carries the word only. The signs are CSS masks
(`ui_base.SIGNS`), so they take the chip's ink. A state modifier is always `is-…`, on the ruler's fill
too, so it never meets `.warn`, the note.

**Quiet notes** (`.flash`, `.warn`, `.flash.err`): one sentence in the text colour on a soft fill, with the sign
in the gutter: it went well, it asks for a look, it failed. The sign is drawn by the stylesheet; a note whose
text starts with a typed sign wraps that sign in `.visually-hidden`, so it is read out but not drawn twice.
A `.flash.err` right after a field says why that field was refused: it sits one step under it, and the field
points at it with `aria-invalid` and `aria-describedby` (`ui_base.field_mark`). A refused form comes back with
everything as it was sent, under one note at the top that names the field and says nothing was saved
(`ui_base.refused_html`); a closed `<details>` holding that field opens. A note holds no link, because a link
in `main` is a 44 px target and would push the sentence off its sign.

**The score square** (`cards_html.score_html`, `.score`): a role's score in a 44 px square on its verdict's soft
fill, good or look, neutral when it does not pass; the verdict's word is in the square for a screen reader. It
opens a row of Todas and a card of the Por decidir deck, and a card above the home's lane carries its
kind's line icon in the same square.

**The verdict header** (`cards_html.verdict_html`): what a role's case in Decidir and an undecided role's own page
open with, drawn by one function so they cannot differ; once Postular is chosen the role page opens with its three
steps and the header waits in the first fold of the role page's panel (`vacante_html.summary` is its one line; the home's case keeps `cards_html.verdict_summary_html`). The score as the screen's big figure, its verdict as a state chip
(the app's own words, `ui_base.REC_ES`), «de 100» with where the score came from, the score on the ruler, and
the criteria (`cards_html.criteria_html`): one `.bar` per criterion with its points out of its maximum, in the
caution tone under half. By rules they are the six of `triage.DIMENSIONS`; with a verified fit reading they are
its three parts, each worth its weight's share of 100. When the app moved the score after them (a contact at the
company, a preferred company, the second reading), one quiet line under the rows names each adjustment with its
points (`cards_html.adjustments_html`), so the rows and the figure above them agree. The same line names a
related role's cap, which holds the verdict at Considerar without moving a point, so a score past the «postular»
mark never stands beside Considerar unexplained.

**Rows beside a case** (`.decide`, `.item`, `.case`; `cards_html.row_html`, `case_html`): a list where each
row is one link and the place to decide is the case of the row chosen. Over 1000 px the case is a pane that
stays in view beside the list and is never empty (the first row in sight shows its case until another is
chosen); under that width the list stands alone and a chosen case rises as a sheet with its way back. A row
keeps to a 68 px line: the square, a title, then one muted line whose caution keeps its place while the rest
shortens.

**The clock** (`flow_html.clock_html`, `.clock`): how much of a stage's time has gone, as a `.bar` over the
day it started and the day it is due. Past due the bar is full in the caution tone and the day reads «venció»;
the word beside the stage chip («Toca un empujón») says the same, so the colour is never alone. A stage with
no deadline (a role still to decide) shows the day it started alone, without a bar.

**A screen's head** (`head_html(title, sub, action)` and `.head`): the title, one muted sentence about what the
screen holds and, at its end, its one action. `page()` puts the single uppercase mono eyebrow above the title.

**A full-screen mode's bar** (`focus_bar_html(exit_href, exit_label, title, menu=None)` and `.fbar`): a sticky
bar with «‹ exit» on the left, the title centred at `--t-md` 600 and an optional ⋯ menu on the right. Use it for
Preparar, the Conversación de perfil and Bienvenida.

**Week stepper** (`.stepper`; `flow_html.week_stepper_html`): «‹ previous week · this week · next ›» as links to `?domingo=`; the forward arrow is a disabled span on the latest Sunday.

**Event book** (`.book`, `.book .ev`; `historial_ui`): a card per week of one-line events, the day in a 4 rem margin and the whole line a link to its role.
Its row rules stay under `.book`: anywhere else `.ev` is a muted note or quote (`ui_base`), such as a role's mail line note or a draft's source quote.

**Columns by week** (`.weeks`, `.weeks-axis`, `.legend`; `flow_html.first_call_figure_html`): eight columns,
each a week's whole with its counted part filled, the count above it and its Monday below, the month named
where it changes, and a legend. The drawing is one image for a screen reader, named with every week's counts.

**Composer shortcuts** (`.sug`): the phrases a field understands, as outlined pills above it. One sends its
phrase; one that needs a word more only fills the field (`data-fill`). On the phone the strip scrolls sideways.
They and the note under the field show only while the composer has focus (`:focus-within`, no script), so at
rest the composer is one sticky row.

## Where each sheet lives

A sheet appended to `ui_base.CSS` reaches every page, so its selectors name classes only its own screens draw: a rule
on a shared piece, such as `.box .datum`, would restyle that piece on every screen.

| Sheet | For |
|---|---|
| `ui_base.CSS` | every screen |
| `quadrant.CSS` | Decidir's map; appended to `ui_base.CSS` |
| `week_css.CSS` | Tu semana's stepper and columns, Historial's event book, Por enviar's and Sin descripción's rows; appended to `ui_base.CSS` |
| `intake_assets.CSS` | the one-field intake sheet, the card agent's chat turns and activation rows; appended to `ui_base.CSS` (its `SCRIPT` runs the sheet's wait and result) |
| `library_css.CSS` | Contactos' company rows and groups, Historias' story rows, theme chips and sheets, the Biblioteca's single-link shelves, Preparar's compact date row and the practice timer; appended to `ui_base.CSS` |
| `prep_ui.FOCUS_CSS` | the full-screen interview mode, added on top |
| `tooling/ventana/Estados.swift` | the window's state pages, which repeat the palette |
| `extension/popup.html` | the extension's popup, which repeats the palette's roles it uses |
| `sitio/style.css` | the public page, which repeats the palette's roles it uses |
