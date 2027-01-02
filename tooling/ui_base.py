"""Screen basics shared by every view: Spanish labels, escaping, the CSS, the page scripts, navigation tables and icons."""
import html
import urllib.parse
import re
from tooling import discover, icono, report, workflow, quadrant, fill_window, week_css, en_curso_css, library_css, memoria_css, ajustes_css, sources_css, intake_assets, hidden_css, vacante_css, oferta_css, caso_css, panorama_css

DISPOSITIONS = {"aplicar": ("To Apply", "Postular"), "despues": ("Hold", "En 7 días"),
                "descartar": ("Skipped", "Descartar")}

DIM_ES = {"title": "Título", "seniority": "Nivel", "geography": "Geografía",
          "comp": "Sueldo", "skills": "Habilidades", "sector": "Sector"}

REC_ES = {"APPLY": "Postular", "CONSIDER": "Considerar", "SKIP": "No pasa"}

SOURCE_ES = {"linkedin": "LinkedIn", "greenhouse": "Bolsa oficial", "lever": "Bolsa oficial",
             "ashby": "Bolsa oficial", "own-site": "Sitio propio", "getonboard": "Get on Board"}

def _e(s):
    return html.escape(str(s if s is not None else ""), quote=True)


def _fmt(x):
    return f"{float(x):g}"


def _hidden(csrf, **kw):
    return f"<input type=hidden name=csrf value=\"{_e(csrf)}\">" + "".join(
        f"<input type=hidden name={_e(k)} value=\"{_e(v)}\">" for k, v in kw.items())


def refused_html(sent, names, fix="Corrige «{}», marcado abajo."):
    """The note that opens a screen whose last send was refused: what to fix, and that nothing typed was lost.

    `sent` is {"error", "field"} or None; `names` gives each field's name on screen for `fix`."""
    if not sent:
        return ""
    field = sent["field"]
    what = fix.format(_e(names[field])) if field in names else _e(sent["error"])
    return f"<p class=\"flash err\">{what} No se guardó nada; lo que escribiste sigue aquí.</p>"


def field_mark(sent, field):
    """(attributes, note) that tie the refused field to the reason beside it; empty for every other field."""
    if not sent or sent["field"] != field:
        return "", ""
    return (f" aria-invalid=true aria-describedby={field}-error",
            f"<p class=\"flash err\" id={field}-error>{_e(sent['error'])}</p>")


def _safe_href(url):
    return report._safe_href(url)


def _is_linkedin(url):
    return discover.is_never_fetch(url)


def is_new(row, today):
    """Arrived since yesterday: what «N nuevas desde ayer» counts and Decidir's «Nuevas» shows."""
    added, day = workflow.date(row.get("date_added")), workflow.date(today)
    return bool(added and day and (day - added).days <= 1)


# The sign of each state on a 24 px grid: bien, ojo, mal. One drawing for the chips and the notes.
SIGNS = {"ok": "<path d='M5 12l4 4 10-10'/>", "warn": "<path d='M12 4l9 16H3z'/><path d='M12 10v4M12 17v.5'/>",
         "bad": "<path d='M6 6l12 12M18 6L6 18'/>"}


def _sign(paths):
    """A sign as a CSS mask image, so it takes the colour of the text beside it. A data: image, which the
    page's own policy allows (img-src 'self' data:)."""
    svg = ("<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='black' "
           f"stroke-width='2.2' stroke-linecap='round' stroke-linejoin='round'>{paths}</svg>")
    return 'url("data:image/svg+xml,' + svg.replace("<", "%3C").replace(">", "%3E") + '")'


# The interaction layer (docs/design-language.md, "Paper, not chrome"): a press is answered with a flat fill or a
# small scale, never a shadow, from tokens the sheet already has. Everything that moves sits under no-preference, so
# a person who asked for less motion gets the states without the movement.
INTERACTION_CSS = """
html{-webkit-tap-highlight-color:transparent}
:root{accent-color:var(--bar)}
::selection{background:color-mix(in srgb,var(--bar) 30%,var(--card));color:var(--fg)}
/* Focus is Hunter's green everywhere, fields included. A script-focused region (tabindex -1) takes it without a ring:
   the engine's blue would be the only blue in the product. */
input:not([type=checkbox]):not([type=radio]):focus-visible,textarea:focus-visible,select:focus-visible{outline:0;border-color:var(--bar);
box-shadow:0 0 0 3px color-mix(in srgb,var(--bar) 28%,transparent)}
input[type=checkbox]:focus-visible,input[type=radio]:focus-visible{outline:2px solid var(--bar);outline-offset:2px}
[tabindex="-1"]:focus,[tabindex="-1"]:focus-visible{outline:none}
.segmented a:focus-visible,nav.side a:focus-visible,.mobile-tabs a:focus-visible,.item:focus-visible,.paso a:focus-visible{outline:2px solid var(--bar);outline-offset:2px}
/* Hover, only where there is a pointer to hover with; a press on any control. */
@media (hover:hover){
.btn:not(.p):not(.t):hover,button:not(.p):not(.t):not(.link):hover,.acts summary:hover,.groupby-phone>summary:hover{background:color-mix(in srgb,var(--fg) 6%,transparent)}
.btn.p:hover,button.p:hover{background:color-mix(in srgb,var(--apply) 88%,var(--fg))}
.btn.t:hover,button.t:hover{background:color-mix(in srgb,var(--chip) 90%,var(--bar))}
button.link:hover{color:var(--fg)}
nav.side a:not([aria-current]):hover,.mobile-tabs a:not([aria-current]):hover,.topbar .icon:not([aria-current]):hover,.topbar .back:hover{background:var(--chip)}
.tabs a:not([aria-current]):hover{color:var(--fg);border-bottom-color:var(--field)}
.segmented a:not([aria-current]):hover,.choices label:hover input:not(:checked)+span{background:var(--chip)}
.item:not([aria-current]):not(.on):hover,.paso:hover,.prow:hover{background:var(--sunken)}
.strip-line a:not([aria-current]):hover{background:var(--chip)}
}
.btn[aria-busy=true],button[aria-busy=true]{cursor:progress;opacity:.7;pointer-events:none}
.btn.working::before,button.working::before{content:"";flex:none;width:12px;height:12px;margin-right:var(--sp-2);
border:2px solid currentColor;border-right-color:transparent;border-radius:50%}
/* A press is answered in a flat fill even where there is no hover and with reduced motion; the scale below is motion. */
.btn:not(.p):not(.t):active,button:not(.p):not(.t):not(.link):active,.acts summary:active,.groupby-phone>summary:active{background:color-mix(in srgb,var(--fg) 10%,transparent)}
.btn.p:active,button.p:active{background:color-mix(in srgb,var(--apply) 80%,var(--fg))}
.btn.t:active,button.t:active{background:color-mix(in srgb,var(--chip) 90%,var(--bar))}
nav.side a:active,.mobile-tabs a:active,.topbar .icon:active,.topbar .back:active,.tabs a:active,.segmented a:active,.segmented label:active span,.item:active,.paso:active,.prow:active,.groupby-phone>summary:active{background:var(--chip)}
main :is(p,.hint,.sub,.why) a:not(.btn):active{color:var(--fg)}
main a:not(.btn):not(.case-dim):active{background:var(--chip)}
/* A row is one target: its title link stretches over it, and its own buttons stay above. */
.paso{position:relative}.paso-role>a::after{content:"";position:absolute;inset:0}.paso>.btn,.paso>.chip{z-index:1}
/* A link inside a sentence stays on its line. Its 44 px touch area is an invisible extension, like a button's. A link
   that opens a list item (li) stays a box: nothing else stands beside it to keep the line for. */
main :is(p,.hint,.sub,.why) a:not(.btn){display:inline;min-height:0;min-width:0;position:relative;white-space:nowrap;text-underline-offset:.18em;
text-decoration-thickness:1px;text-decoration-color:color-mix(in srgb,currentColor 45%,transparent)}
main :is(p,.hint,.sub,.why) a:not(.btn):hover{text-decoration-color:currentColor}
@media (pointer:coarse){main :is(p,.hint,.sub,.why) a:not(.btn)::after{content:"";position:absolute;inset:min(0px,calc(50% - 22px)) 0}}
@media (prefers-reduced-motion:no-preference){
.btn,button,.acts summary,.groupby-phone>summary,nav.side a,.mobile-tabs a,.topbar .icon,.tabs a,.segmented a,.segmented label span,.choices span,.item,.paso,.prow{
transition:background-color .12s,border-color .12s,color .12s,transform .1s cubic-bezier(.2,0,0,1)}
.decide .list .item{transition:background-color .12s,border-color .12s,color .12s,opacity .16s,transform .16s cubic-bezier(.2,0,0,1)}
input,textarea,select{transition:box-shadow .12s,border-color .12s}
.btn:active,button:active,.acts summary:active,.choices label:active span{transform:scale(.97)}
.btn.working::before,button.working::before{animation:spin .7s linear infinite}
@keyframes spin{to{transform:rotate(360deg)}}
@keyframes enter{from{opacity:0;translate:0 var(--sp-3)}}
@keyframes enter-sheet{from{opacity:0;translate:0 100%}}
@keyframes fade{from{opacity:0}}
dialog.sheet[open],.flash{animation:enter .2s cubic-bezier(.2,0,0,1)}
dialog.sheet[open]::backdrop,.decide.open .case-dim{animation:fade .2s}
@media (max-width:760px){dialog.sheet[open]{animation-name:enter-sheet;animation-duration:.24s}}
@media (max-width:1000px){.decide.open .case{animation:enter-sheet .24s cubic-bezier(.2,0,0,1)}}
/* A page change crossfades; the frame keeps its own layer, so only the page's content moves. */
@view-transition{navigation:auto}
::view-transition-old(root),::view-transition-new(root){animation-duration:.16s;animation-timing-function:cubic-bezier(.2,0,0,1)}
nav.side{view-transition-name:frame-side}.topbar{view-transition-name:frame-top}.mobile-tabs{view-transition-name:frame-tabs}
}
@media (prefers-reduced-motion:reduce){.btn.working::before,button.working::before{border-right-color:currentColor}}
"""

CSS = """
/* Colours. WCAG 2.1 AA: text 4.5:1 (on-apply/on-consider over their fills, each -ink over its -soft), control
   borders (--field) 3:1; --faint is for marks and idle dots, never text. Light and dark stay the first two :root
   blocks: the phone colours below, the window's state pages and the tests read them by position. Dark is warm ink
   with its own ladder (--bg, --sunken, --card, --raised, --track). */
:root{--bg:#f6f2e9;--fg:#1d2621;--muted:#55605a;--line:#ddd5c4;--field:#78806f;--card:#fffdf8;--chip:#e6efe8;
--apply:#2f6b4f;--on-apply:#ffffff;--consider:#9e5510;--on-consider:#ffffff;--bar:#2f6b4f;--track:#ebe5d6;--err:#b8401f;
--sunken:#efe9dc;--raised:#efe9dc;--faint:#a39f92;--consider-soft:#f6e8d2;--consider-ink:#8c4b0c;--err-soft:#f7e1d9;--err-ink:#9a3418}
@media (prefers-color-scheme:dark){:root{--bg:#161412;--fg:#ece6da;--muted:#aca595;--line:#3a352d;--field:#6f695d;
--card:#221f1b;--raised:#2d2924;--chip:#243329;--apply:#7cc499;--on-apply:#10130f;--consider:#f0a35c;--on-consider:#10130f;
--bar:#8fd0a8;--track:#4a443c;--err:#ff7a5c;
--sunken:#1b1916;--faint:#6b655a;--consider-soft:#3a2b1a;--consider-ink:#f4b272;--err-soft:#3b211a;--err-ink:#ff9078}}
/* The scale (docs/design-language.md): a rule takes its type size, its gaps and its corners from here. Fields alone
   stay at 1rem, because iOS zooms the page into a smaller one on focus. */
:root{color-scheme:light dark;
--t-xs:.8125rem;--t-sm:.875rem;--t-md:.9375rem;--t-lg:1.125rem;--t-xl:1.5rem;--t-2xl:2.5rem;
--sp-1:4px;--sp-2:8px;--sp-3:12px;--sp-4:16px;--sp-5:24px;--sp-6:32px;--sp-7:48px;
--r-1:6px;--r-2:10px;--r-3:14px;--icon:1.125rem;
--measure:40rem;--measure-field:44rem;
--type-title:500 var(--t-xl)/1.2 var(--font-ui);
--type-section:600 var(--t-lg)/1.3 var(--font-ui);
--type-group:600 var(--t-md)/1.4 var(--font-ui);
--type-body:400 var(--t-md)/1.55 var(--font-ui);
--type-meta:400 var(--t-sm)/1.4 var(--font-ui);
--font-ui:"Space Grotesk",-apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;
--font-mono:"JetBrains Mono",ui-monospace,SFMono-Regular,Menlo,monospace}
@font-face{font-family:"Space Grotesk";font-weight:300 700;font-display:swap;src:url(/assets/fonts/spacegrotesk-latin.woff2) format("woff2")}
@font-face{font-family:"JetBrains Mono";font-weight:300 700;font-display:swap;src:url(/assets/fonts/jetbrainsmono-normal-latin.woff2) format("woff2")}
/* Sizes in rem follow the browser's text size; on iPhone and iPad, Dynamic Type sets the root. */
@supports (font:-apple-system-body) and (-webkit-touch-callout:none){html{font:-apple-system-body}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);
font:var(--type-body);-webkit-font-smoothing:antialiased}
/* One reading measure (~68 characters at 15 px) for running text and single fields; rows, tables, the deck and
   the case stay full width. */
main :is(p,li,.sub,.hint,.letter,.say){max-width:var(--measure)}
main :is(input:not([type=checkbox]):not([type=radio]):not([type=hidden]):not([type=file]),textarea,select){max-width:var(--measure-field)}
.rows :is(p,li),.deck :is(p,li),.case :is(p,li),table :is(p,li){max-width:none}
.skip{position:absolute;left:-9999px;top:var(--sp-2);z-index:20}.skip:focus{left:var(--sp-2);background:var(--card);color:var(--bar);
padding:var(--sp-2) var(--sp-4);border:2px solid var(--bar);border-radius:var(--r-2)}
a{color:var(--bar)}main a{min-height:44px;min-width:44px;display:inline-flex;align-items:center}

/* The frame: on the Mac a sidebar with the four moments and, under the one you are in, its views; on the phone a
   top bar (mark or a way back), the views of the moment as one segmented control and the moments at the bottom. */
.app{display:grid;grid-template-columns:212px 1fr;min-height:100vh}
nav.side{background:var(--sunken);border-right:1px solid var(--line);padding:var(--sp-4) var(--sp-3);display:flex;
flex-direction:column;gap:var(--sp-1);position:sticky;top:0;height:100vh;overflow-y:auto}
/* Hunter's Mac window adds the class. Its title strip (window buttons, arrows, title, update control) floats over the
   page, so the page leaves the top 40 px (--sp-6 + --sp-2; the bar measures 38 on macOS 15 and 40 on macOS 26) free at any width: the frame starts below a fixed band
   that content scrolls under, and the sidebar and the phone-width top bar stick to its lower edge. */
html.ventana{--franja:calc(var(--sp-6) + var(--sp-2))}
html.ventana::before{content:"";position:fixed;top:0;left:0;right:0;height:var(--franja);z-index:40;pointer-events:none;
background:linear-gradient(to right,var(--sunken) 212px,var(--bg) 212px)}
html.ventana .app{margin-top:calc(var(--sp-6) + var(--sp-2));min-height:calc(100vh - var(--franja))}
html.ventana nav.side{top:var(--franja);height:calc(100vh - var(--franja))}
.logo{display:flex;align-items:center;gap:var(--sp-2);margin:0;padding:var(--sp-2) var(--sp-2) var(--sp-4);
font:600 var(--t-lg)/1 var(--font-ui);letter-spacing:-.01em}nav.side .logo svg{flex:none;width:1.375rem;height:1.375rem}
nav.side a{display:flex;align-items:center;gap:var(--sp-3);min-height:44px;padding:0 var(--sp-3);border-radius:var(--r-2);
color:var(--fg);font-size:var(--t-md);font-weight:500;text-decoration:none}
nav.side a[aria-current]{background:var(--chip);color:var(--bar);font-weight:600}
nav.side svg{flex:none;width:var(--icon);height:var(--icon)}
nav.side a.add{margin:0 0 var(--sp-3);border:1px solid var(--field);background:var(--card);font-size:var(--t-sm);font-weight:600}
nav.side a.add[aria-current]{border-color:var(--bar)}
/* The views hang from a line that starts under the middle of the moment's icon. */
nav.side .views{display:flex;flex-direction:column;margin:0 0 var(--sp-2) calc(var(--sp-3) + var(--icon)/2);padding-left:var(--sp-3);
border-left:1px solid var(--line)}
nav.side .views a{justify-content:space-between;border-radius:var(--r-1);color:var(--muted);font-size:var(--t-sm);font-weight:400}
nav.side .views a[aria-current]{background:var(--chip);color:var(--bar);font-weight:600}
nav .n{font:500 var(--t-xs)/1 var(--font-mono);font-variant-numeric:tabular-nums;color:var(--muted)}
nav.side .foot{margin-top:auto;padding-top:var(--sp-4);display:flex;flex-direction:column;gap:var(--sp-1);
font-size:var(--t-xs);color:var(--muted)}
nav.side .foot p{display:flex;align-items:center;gap:var(--sp-2);margin:0;padding:var(--sp-1) var(--sp-3)}
.dot{flex:none;width:8px;height:8px;border-radius:50%;background:var(--bar)}.dot.consider{background:var(--consider)}.dot.idle{background:var(--faint)}
.topbar{display:none}.mobile-tabs{display:none}
/* Tabs: slim, underlined, with an optional count. A strip a phone cannot hold on one row wraps onto the next,
   and the hairline is a tile as tall as a tab, so every row stands on one. */
.tabs{display:flex;flex-wrap:wrap;gap:0 var(--sp-5);margin:0 0 var(--sp-4);
background:linear-gradient(to top,var(--line) 1px,transparent 1px) 0 0/100% 44px}
.tabs a{flex:none;display:inline-flex;align-items:center;justify-content:center;gap:var(--sp-2);min-height:44px;min-width:44px;
border-bottom:2px solid transparent;color:var(--muted);font:500 var(--t-sm)/1.2 var(--font-ui);text-decoration:none;white-space:nowrap}
.tabs a[aria-current]{border-bottom-color:var(--bar);color:var(--fg);font-weight:600}
.segmented.views,.views-row{display:none}
/* The value and view switcher: a sunken track of 32 px segments, the current one on the card with a ring. 44 px
to a finger through an invisible extension, like buttons. */
.segmented{display:inline-flex;flex-wrap:wrap;gap:var(--sp-3) 2px;padding:2px;border-radius:var(--r-2);background:var(--sunken);max-width:100%}
.segmented a,.segmented label{position:relative;display:inline-flex;align-items:center;gap:var(--sp-1);min-height:32px;min-width:44px;flex:none}
.segmented label span{display:inline-flex;align-items:center;justify-content:center;width:100%;min-height:32px;padding:0 var(--sp-3);border-radius:var(--r-1);
color:var(--muted);font:500 var(--t-sm)/1.2 var(--font-ui);white-space:nowrap;text-align:center;transition:background-color 120ms,color 120ms}
.segmented a{color:var(--muted);font:500 var(--t-sm)/1.2 var(--font-ui);text-decoration:none;padding:0 var(--sp-3);border-radius:var(--r-1);transition:background-color 120ms,color 120ms}
.segmented a::after,.segmented label::after{content:"";position:absolute;inset:min(0px,calc(50% - 22px)) 0}
.segmented a[aria-current=page],.segmented input:checked+span{background:var(--card);box-shadow:0 0 0 1px var(--line);color:var(--fg);font-weight:600}
.segmented input{position:absolute;inset:0;width:100%;height:100%;min-height:0;margin:0;opacity:0;cursor:pointer}
.segmented input:focus-visible+span{outline:2px solid var(--bar);outline-offset:2px}
.segmented label:has(>input[type=radio]){display:inline-flex;margin:0}

main{padding:var(--sp-5) var(--sp-6);max-width:1200px;min-width:0;width:100%;overflow-wrap:anywhere}
h1{font:var(--type-title);letter-spacing:-.02em;margin:0 0 2px}
main h2{font:var(--type-section);letter-spacing:-.01em;margin:var(--sp-5) 0 var(--sp-3)}.box h2{margin-top:0}
h3{font:var(--type-group);margin:0 0 var(--sp-2)}h3.sec{margin-top:var(--sp-4)}
.sub{font:var(--type-meta);color:var(--muted);margin:0 0 var(--sp-4)}small,code{font-size:var(--t-sm)}
/* Panel labels and captions: Space Grotesk sentence case. The one mono eyebrow sits above a screen's title. */
.eyebrow{margin:0;font:500 var(--t-xs)/1.3 var(--font-ui);color:var(--muted)}
.screen-eyebrow{margin:0 0 var(--sp-1);font:500 var(--t-xs)/1.3 var(--font-mono);letter-spacing:.09em;text-transform:uppercase;color:var(--muted)}
.hint{font:var(--type-meta);color:var(--muted);font-weight:400}
ul{margin:var(--sp-1) 0 0;padding-left:var(--sp-4)}pre{white-space:pre-wrap;font:var(--t-sm)/1.5 var(--font-ui);margin:0}
mark{background:var(--chip);color:var(--fg);border-bottom:2px solid var(--apply);padding:0 2px}
summary{cursor:pointer;padding:var(--sp-3) 0;min-height:44px}
.visually-hidden{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0);white-space:nowrap}

/* Panels are flat: a hairline and the card colour, no shadow. */
.box{background:var(--card);border:1px solid var(--line);border-radius:var(--r-3);padding:var(--sp-3) var(--sp-4);margin-bottom:var(--sp-3)}
details.box>summary,.box>details>summary{font-weight:600}
.two{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:var(--sp-3)}
.kv{display:grid;grid-template-columns:140px 1fr;gap:var(--sp-1) var(--sp-3)}
.grid3{display:grid;grid-template-columns:repeat(3,1fr);gap:0 var(--sp-3)}
.grid4{display:grid;grid-template-columns:repeat(4,1fr);gap:var(--sp-3);margin-bottom:var(--sp-3)}
.row{display:flex;gap:var(--sp-3) var(--sp-2);align-items:center;flex-wrap:wrap;margin-top:var(--sp-2)}
.row>select,.row>input:not([type=checkbox]):not([type=radio]){min-width:0;flex:1 1 12rem}
.btnrow{display:flex;gap:var(--sp-3) var(--sp-2);margin:0 0 var(--sp-3);flex-wrap:wrap}
.row-link{display:flex;flex-direction:column;justify-content:center;align-items:flex-start;text-align:left;min-height:56px;
padding:var(--sp-2) 2px;border-top:1px solid var(--line);color:var(--fg);text-decoration:none}
.row-link:first-child{border-top:0}.row-link b{color:var(--bar);font-weight:600}
.stat{text-align:center;margin:0}.stat .big{font:500 var(--t-xl) var(--font-ui);font-variant-numeric:tabular-nums;letter-spacing:-.02em}
.hero{border-left:0;box-shadow:inset 3px 0 0 var(--apply)}.hero .big{font:500 var(--t-xl)/1.2 var(--font-ui);font-variant-numeric:tabular-nums;letter-spacing:-.02em;margin:2px 0}
.hero p{margin:0 0 var(--sp-3)}
.shelves{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:var(--sp-3);margin-bottom:var(--sp-3)}
.shelf{display:flex;flex-direction:column;align-items:flex-start;gap:var(--sp-2);margin:0}
.shelf h2{font:var(--type-group);margin:0}.shelf p{margin:0}
.shelf .big{font:500 var(--t-xl) var(--font-ui);font-variant-numeric:tabular-nums;letter-spacing:-.02em}.shelf .btn{margin-top:auto}
.letter{border-left:0;box-shadow:inset 3px 0 0 var(--bar)}
.letter h2{font:var(--type-section);letter-spacing:-.01em;margin:0 0 var(--sp-3)}
.letter p{font:var(--t-md)/1.5 var(--font-ui);letter-spacing:-.005em}
dialog.sheet{border:0;border-radius:var(--r-3);padding:var(--sp-4) var(--sp-5);width:min(560px,calc(100% - 32px));max-height:90vh;
background:var(--card);color:var(--fg)}
dialog.sheet::backdrop{background:rgb(0 0 0 / .45)}
.sheet-head{display:flex;justify-content:space-between;align-items:center;gap:var(--sp-3)}
.sheet-head h2{font:var(--type-section);letter-spacing:-.01em;margin:0}
.box>form+form,.box>form+details,.box>form+nav,.box>form+section{margin-top:var(--sp-5)}

/* Controls: one filled button (.p) per screen, the rest outlined or tinted (.t). A button, like Decidir's group-by
   pills, is 32 px tall to the eye and 44 px to the touch: its ::after reaches 6 px past its top and bottom. Rows
   that wrap buttons (.row, .btnrow, .btns, .acts) keep 12 px between lines so the two touches meet
   without overlapping, and a strip that scrolls sideways keeps 8 px above and below, or it would clip them. */
.btn,button,.acts summary{position:relative;border:1px solid var(--field);background:transparent;color:var(--fg);
border-radius:var(--r-2);padding:var(--sp-1) var(--sp-3);font:500 var(--t-sm) var(--font-ui);cursor:pointer;white-space:nowrap;
text-decoration:none;display:inline-flex;align-items:center;justify-content:center;min-height:32px;min-width:44px}
.btn::after,button::after,.acts summary::after{content:"";position:absolute;inset:min(0px,calc(50% - 22px)) 0}
.btn.p,button.p{background:var(--apply);border-color:var(--apply);color:var(--on-apply);font-weight:600}
.btn.t,button.t{background:var(--chip);border-color:var(--bar);color:var(--bar)}
button.link{border:0;background:none;padding:var(--sp-1) 0;color:var(--muted);font-weight:400}
.btns{display:flex;flex-direction:column;gap:var(--sp-3) var(--sp-2)}
textarea,input,select{width:100%;border:1px solid var(--field);border-radius:var(--r-2);background:var(--card);color:var(--fg);
padding:var(--sp-2) var(--sp-3);font:1rem var(--font-ui);min-height:44px}
input[type=checkbox]{min-width:44px}
textarea{min-height:90px}textarea.tall{min-height:150px}
select{-webkit-appearance:none;appearance:none;padding-right:var(--sp-6);background-image:linear-gradient(45deg,transparent 50%,var(--muted) 50%),linear-gradient(135deg,var(--muted) 50%,transparent 50%);background-position:calc(100% - 18px) 50%,calc(100% - 13px) 50%;background-size:5px 5px;background-repeat:no-repeat}
label{display:block;font-weight:600;margin:var(--sp-3) 0 var(--sp-1);font-size:var(--t-sm)}
label.confirm{display:flex;align-items:center;gap:var(--sp-1);font-weight:600;margin:0}label.confirm input{width:auto}
label:has(>input[type=checkbox]){display:flex;align-items:center;gap:var(--sp-3);min-height:44px;margin:var(--sp-3) 0;font-weight:400;cursor:pointer}
label:has(>input[type=checkbox]) input{flex:none;width:1.375rem;height:1.375rem;min-width:0;min-height:0;margin:0;padding:0;accent-color:var(--bar)}
fieldset{min-width:0;border:0;padding:0;margin:var(--sp-4) 0}legend{font-weight:600;margin-bottom:var(--sp-2)}
.choices{display:flex;flex-wrap:wrap;gap:var(--sp-2)}input:not([type=hidden])+.choices{margin-top:var(--sp-2)}.choices label{position:relative;margin:0;cursor:pointer}
.choices input{position:absolute;inset:0;opacity:0;width:100%;height:100%;min-height:0;margin:0;cursor:pointer}
.choices span{display:flex;align-items:center;min-height:44px;padding:var(--sp-2) var(--sp-3);border:1px solid var(--field);border-radius:999px;font-weight:400}
.choices input:checked+span{border-color:var(--bar);background:var(--chip);color:var(--bar)}
.choices input:focus-visible+span{outline:2px solid var(--bar);outline-offset:2px}
.choices label:has(>input[type=checkbox]){display:block;min-height:0;margin:0}
.choices label:has(>input[type=checkbox]) input{position:absolute;inset:0;opacity:0;width:100%;height:100%;min-height:0}
.choices input[type=checkbox]:checked+span::before{content:"\\2713\\00a0"}
input[type=file]{padding:var(--sp-1);color:var(--fg)}
input[type=file]::file-selector-button{margin-right:var(--sp-3);min-height:32px;padding:var(--sp-1) var(--sp-4);border:1px solid var(--bar);
border-radius:var(--r-2);background:var(--chip);color:var(--bar);font:600 var(--t-sm) var(--font-ui);cursor:pointer}
.drop{border:2px dashed var(--field);border-radius:var(--r-2);padding:var(--sp-4);display:flex;flex-wrap:wrap;gap:var(--sp-3);align-items:center;margin-bottom:var(--sp-3)}
.drop.over,.drop:focus-within{border-color:var(--bar);background:var(--chip)}
.drop p{flex-basis:100%;margin:0}
button,a,input,select,textarea{touch-action:manipulation}button:focus-visible,a:focus-visible,summary:focus-visible{outline:2px solid var(--bar);outline-offset:3px}

/* State chips: a word on a soft fill and, for bien (.is-ok), ojo (.is-warn) and mal (.is-bad), a sign too, so a
   state never rests on colour alone. Without a state the chip is neutral and carries the word only. The is-
   prefix keeps a state apart from .warn, the note. */
details.box>.box{border:0;padding:0;margin:0}
.mrow{padding:var(--sp-3) 0;border-top:1px solid var(--line)}.models>h3+.hint+.mrow{border-top:0}
.mhead{display:grid;grid-template-columns:minmax(0,3fr) minmax(0,2fr) 9rem;gap:var(--sp-3);align-items:start}
.mwho,.mnow,.mcost{display:flex;flex-direction:column;gap:var(--sp-1)}.mcost{text-align:right;font:500 var(--t-md) var(--font-mono);font-variant-numeric:tabular-nums}
.mnow b .chip,.mnow>b{display:inline}.mnow .chip{align-self:flex-start}
details.mchange,details.msend{margin-top:0}.mfoot{display:flex;flex-wrap:wrap;column-gap:var(--sp-5)}.mfoot details[open]{flex-basis:100%}details.mchange>summary,details.msend>summary,details.older>summary{color:var(--bar);font-weight:600;font-size:var(--t-sm);min-height:44px;display:flex;align-items:center}
.og{margin:var(--sp-3) 0 var(--sp-1);font-weight:600;font-size:var(--t-sm)}
label.opt{display:grid;grid-template-columns:auto minmax(0,1fr) auto;gap:var(--sp-1) var(--sp-3);align-items:center;min-height:44px;margin:0;padding:var(--sp-2) 0;font-weight:400;font-size:var(--t-md);cursor:pointer}
label.opt input{grid-row:1/3;width:1.375rem;height:1.375rem;min-width:0;min-height:0;margin:0;padding:0;accent-color:var(--bar)}
.opt-c{font:500 var(--t-sm) var(--font-mono);font-variant-numeric:tabular-nums}.opt-l{grid-column:2/4}
@media(max-width:640px){.mhead{grid-template-columns:minmax(0,1fr) 8rem}.mnow{grid-column:1/3;grid-row:2}}
.chips{margin-top:var(--sp-1);display:flex;gap:var(--sp-1);flex-wrap:wrap}.chips>.hint{align-self:center}
.chip{display:inline-flex;align-items:center;gap:var(--sp-1);min-height:1.625rem;padding:2px var(--sp-2);border-radius:var(--r-1);
background:var(--raised);color:var(--fg);font:500 var(--t-xs)/1.3 var(--font-ui)}
.chip.new{color:var(--bar);font-weight:600}
.chip.is-ok{background:var(--chip);color:var(--bar)}.chip.is-warn{background:var(--consider-soft);color:var(--consider-ink)}
.chip.is-bad{background:var(--err-soft);color:var(--err-ink)}
.chip.is-ok::before,.chip.is-warn::before,.chip.is-bad::before{content:"";flex:none;width:.8125rem;height:.8125rem;background:currentColor;
-webkit-mask:var(--sign-ok) center/contain no-repeat;mask:var(--sign-ok) center/contain no-repeat}
.chip.is-warn::before{-webkit-mask-image:var(--sign-warn);mask-image:var(--sign-warn)}
.chip.is-bad::before{-webkit-mask-image:var(--sign-bad);mask-image:var(--sign-bad)}
/* Quiet notes: the sentence in ink on a soft fill, its sign in the gutter. .flash says it went well, .warn asks
   for a look, .flash.err says it failed. */
.flash,.warn{position:relative;margin:0 0 var(--sp-3);padding:var(--sp-2) var(--sp-4) var(--sp-2) calc(var(--sp-4) + var(--sp-5));
border-radius:var(--r-2);background:var(--chip);color:var(--fg);font-size:var(--t-sm)}
.flash::before,.warn::before{content:"";position:absolute;left:var(--sp-4);top:calc(var(--sp-2) + 2px);width:1rem;height:1rem;
background:var(--bar);-webkit-mask:var(--sign-ok) center/contain no-repeat;mask:var(--sign-ok) center/contain no-repeat}
.warn{background:var(--consider-soft)}.warn::before{background:var(--consider-ink);-webkit-mask-image:var(--sign-warn);mask-image:var(--sign-warn)}
.flash.err{background:var(--err-soft)}.flash.err::before{background:var(--err-ink);-webkit-mask-image:var(--sign-bad);mask-image:var(--sign-bad)}
.warn>p{margin:0 0 var(--sp-2)}
/* A note right under a field says why that field was refused, so it keeps a gap from the field's edge. */
input+.flash,textarea+.flash,select+.flash{margin-top:var(--sp-2)}
.ojo{color:var(--consider)}
/* The ruler: a track, the stretch filled so far, named marks and, optionally, a marker where the value stands. */
.ruler{position:relative;padding:var(--sp-5) 0}
.ruler-track{position:relative;height:8px;border-radius:999px;background:var(--track)}
.ruler-fill{position:absolute;left:0;top:0;bottom:0;border-radius:999px;background:var(--bar)}
.ruler-fill.is-warn{background:var(--consider)}.ruler-fill.is-bad{background:var(--err)}.ruler-fill.is-off{background:var(--muted)}
.ruler-mark{position:absolute;top:-5px;width:2px;height:18px;border-radius:1px;background:var(--fg);transform:translateX(-1px)}
.ruler-mark b{position:absolute;top:22px;left:50%;transform:translateX(-50%);font:500 var(--t-xs)/1 var(--font-ui);color:var(--muted);white-space:nowrap}
.ruler-mark.is-before b{left:auto;right:var(--sp-1);transform:none}.ruler-mark.is-after b{left:var(--sp-1);transform:none}
.ruler-here{position:absolute;top:-24px;min-height:12px;transform:translateX(-50%);font:600 var(--t-xs)/1 var(--font-mono);color:var(--fg);white-space:nowrap}
.ruler-here::after{content:"";position:absolute;left:50%;top:15px;width:8px;height:8px;border-radius:1px;background:var(--fg);transform:translateX(-50%) rotate(45deg)}
/* The small track of a row: a share of a whole, without marks; a share that asks for a look takes the caution tone. */
.bar{height:6px;background:var(--track);border-radius:999px;overflow:hidden;min-width:40px}.bar i{display:block;height:100%;border-radius:999px;background:var(--bar)}
.bar i.is-warn{background:var(--consider)}td .bar{margin-top:var(--sp-1)}
/* The figure with its basis: what it measures, the figure, and a line saying where it comes from. */
.datum-num{margin:var(--sp-1) 0;font:500 var(--t-xl)/1.15 var(--font-ui);font-variant-numeric:tabular-nums;letter-spacing:-.01em}
.datum-num.is-big{font-size:var(--t-2xl);line-height:1.05;letter-spacing:-.02em}
.datum-basis{margin:0;font-size:var(--t-xs);line-height:1.4;color:var(--muted)}
.stamp{display:inline-flex;align-items:center;min-height:1.25rem;padding:0 var(--sp-1);border:1px solid var(--field);border-radius:var(--r-1);
font:500 var(--t-xs)/1 var(--font-ui);color:var(--muted);vertical-align:middle}

table{border-collapse:collapse;width:100%;font-size:var(--t-sm);font-variant-numeric:tabular-nums}
td,th{padding:var(--sp-1) var(--sp-2);vertical-align:top;border-top:1px solid var(--line);text-align:left}
td.n{white-space:nowrap;text-align:right;width:70px}td.d{width:90px}.ev{color:var(--muted)}
caption{text-align:left;font-weight:600;padding:var(--sp-2) 0}
.review-table{table-layout:auto}.review-table td,.review-table th{overflow-wrap:anywhere;white-space:normal;width:auto}
.case-steps td,.case-steps th{overflow-wrap:normal}
.review-table a{display:inline-flex;align-items:center;min-height:44px;min-width:44px}
@media(max-width:760px){.review-table,.review-table tbody,.review-table tr,.review-table td{display:block;width:100%}
.review-table thead{position:absolute;clip-path:inset(50%);width:1px;height:1px;overflow:hidden}
.review-table tr{padding:var(--sp-3) 0;border-top:1px solid var(--line)}
.review-table td{border:0;padding:var(--sp-1) 0;display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1.7fr);gap:var(--sp-3)}
.review-table td::before{content:attr(data-label);font-weight:600}.review-table td br{display:none}}

/* An empty place: the line icon in a sunken circle, a title, one sentence on what fills it and where to go, and
the one next step. */
.empty{max-width:28rem;margin:var(--sp-7) auto 0;text-align:center}
.empty-icon{width:64px;height:64px;border-radius:50%;background:var(--sunken);color:var(--muted);display:flex;
align-items:center;justify-content:center;margin:0 auto var(--sp-4)}
.empty-icon svg{width:32px;height:32px}
.empty h2,.empty h1{font:var(--type-section);font-weight:500;letter-spacing:-.01em;margin:0 0 var(--sp-2)}
.empty p{margin:0 auto var(--sp-4);color:var(--muted)}
.empty ol{text-align:left;margin:0 auto var(--sp-4);max-width:24rem;font-size:var(--t-sm);color:var(--muted)}
/* A role's score: a 44 px square in its verdict's tint, bien or ojo, neutral when it does not pass. On the
   home a card that asks about something else carries its kind's icon in the same square. */
.score{flex:none;width:44px;height:44px;border-radius:var(--r-2);display:flex;align-items:center;justify-content:center;
background:var(--raised);color:var(--muted);font:600 var(--t-lg)/1 var(--font-ui);font-variant-numeric:tabular-nums}
.score.a{background:var(--chip);color:var(--bar)}.score.c{background:var(--consider-soft);color:var(--consider-ink)}
.score svg{width:var(--icon);height:var(--icon)}
/* A screen's head: its moment, its title and, beside them, one line about what the list holds. */
/* Focus screens: a sticky bar with the exit on the left, the title centred and an optional ⋯ on the right. */
.focus main{max-width:1100px;margin:0 auto;padding:0 var(--sp-6) var(--sp-7)}
.fbar{position:sticky;top:0;z-index:5;display:grid;grid-template-columns:1fr auto 1fr;align-items:center;gap:var(--sp-2);
min-height:52px;margin:0 calc(-1*var(--sp-6)) var(--sp-4);padding:var(--sp-1) var(--sp-5);background:var(--card);border-bottom:1px solid var(--line)}
.fbar>a{justify-self:start;display:inline-flex;align-items:center;min-height:44px;min-width:44px;color:var(--bar);text-decoration:none;font-weight:500}
.fbar>b{min-width:0;overflow:hidden;text-align:center;text-overflow:ellipsis;white-space:nowrap;font-size:var(--t-md)}
.fbar>.fmenu{justify-self:end;display:flex;align-items:center}.fbar .menu>summary{min-height:44px;min-width:44px;display:flex;align-items:center;justify-content:center;padding:0 var(--sp-2);font-size:var(--t-lg);color:var(--bar);cursor:pointer;list-style:none}
.fbar .menu>summary::-webkit-details-marker{display:none}.fbar .menu{position:relative}
.fbar .menu>div{position:absolute;right:0;top:100%;width:min(340px,calc(100vw - 32px));background:var(--card);border:1px solid var(--line);
border-radius:var(--r-3);padding:var(--sp-2) var(--sp-4) var(--sp-3);box-shadow:0 8px 24px rgba(0,0,0,.18)}
.fbar .menu form,.fbar .menu .links{border-top:1px solid var(--line);padding-top:var(--sp-3);margin-top:var(--sp-3)}
@media (max-width:760px){.focus main{padding:0 var(--sp-4) var(--sp-6)}.fbar{margin:0 calc(-1*var(--sp-4)) var(--sp-4);padding:var(--sp-1) var(--sp-2)}}
.parent-link{margin:0 0 var(--sp-1)}.parent-link a{display:inline-flex;align-items:center;min-height:44px;color:var(--bar);font:500 var(--t-sm) var(--font-ui);text-decoration:none}
.groupby-phone{display:none}
.head{display:flex;flex-wrap:wrap;align-items:end;justify-content:space-between;gap:var(--sp-2) var(--sp-5);margin:0 0 var(--sp-3)}
.decide .list .item[data-leaving]{opacity:0;transform:translateX(calc(-1 * var(--sp-3)))}
[data-disp] [hidden],.deck-notice[hidden],.deck-notice [hidden],.decide a[data-row][hidden]{display:none!important}
[data-disp] .deck-notice:has(.deck-say:empty){display:none}
.head h1{margin:0}.head .hint{margin:0;max-width:36rem}.head .btnrow{margin:0;align-items:center}

/* Decidir: one row per role and, beside the list, the case of the one chosen. Up to 1000 px wide the list stands
   alone and a chosen case rises over it as a sheet. */
.item{display:grid;grid-template-columns:44px minmax(0,1fr);gap:var(--sp-4);align-items:center;min-height:68px;
padding:var(--sp-2) var(--sp-4);border-bottom:1px solid var(--line);color:var(--fg);text-decoration:none}
.item:hover .item-t>span:first-child{text-decoration:underline}
.item[aria-current]{background:var(--card);box-shadow:inset 3px 0 0 var(--bar)}
.item-t,.item-s{display:flex;align-items:center;gap:var(--sp-2);min-width:0}
.item-t{font-weight:600}.item-s{font-size:var(--t-sm);color:var(--muted)}
.item-t>span:first-child{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.item-s>span:first-child{flex:0 0 auto;max-width:60%;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
/* The second line wraps: what does not fit moves under it, and a long caution wraps inside the row. A caution that
   cannot shrink overflows the row and, with main's overflow-wrap:anywhere, squeezes the reason to a letter a line. */
.item-s{flex-wrap:wrap;gap:0 var(--sp-2)}.item .chip{flex:none}
.ttl{font-weight:600;color:var(--fg);text-decoration:none}.ttl:hover{text-decoration:underline}
.co{color:var(--muted);font-size:var(--t-sm)}
.warm{color:var(--apply);font-size:var(--t-sm);margin-top:var(--sp-1)}
.why{margin:var(--sp-1) 0 0;font-size:var(--t-sm)}
.group{font:var(--type-section);letter-spacing:-.01em;margin:var(--sp-4) 0 var(--sp-2)}
.cohead{margin:0;padding:var(--sp-4) var(--sp-4) var(--sp-1);font:var(--type-group)}
.done{display:flex;gap:var(--sp-2);align-items:center;color:var(--apply);font-weight:600;margin:var(--sp-4)}
.case{min-width:0;background:var(--card);border:1px solid var(--line);border-radius:var(--r-3);padding:var(--sp-4) var(--sp-5)}
.case .sheet-head{align-items:start}.case h2{font:var(--type-section);letter-spacing:-.01em;margin:0}
.case .btns{flex-direction:row;flex-wrap:wrap;align-items:end}.case .btns label{flex-basis:100%;margin:0}
/* «Postular de todos modos» folds under the gate's own buttons, on a line of its own. */
.btns>details.anyway{flex-basis:100%;margin:0}details.anyway>summary{color:var(--bar);font-weight:600;font-size:var(--t-sm);display:flex;align-items:center;padding:0}
details.anyway>:not(summary){margin:0 0 var(--sp-2)}details.anyway>.hint{margin-top:var(--sp-1)}
.case .actions{margin:var(--sp-3) 0;padding:var(--sp-3) 0 0;border-top:1px solid var(--line)}
.case .actions .hint,.case .actions .warn{margin:0 0 var(--sp-2)}.case .actions :is(form+.hint,.deck-notice+.hint){margin:var(--sp-2) 0 0}
.case:focus{outline:0}.case-dim{display:none}
/* The verdict header a case and a role's page share: the score, its verdict in a word, where it came from, the
   ruler with the two thresholds, and each criterion's points out of its maximum. */
.verdict{display:flex;flex-wrap:wrap;align-items:center;gap:var(--sp-1) var(--sp-3);margin:var(--sp-3) 0 0}
.verdict-num{margin:0;font:600 var(--t-2xl)/1 var(--font-ui);font-variant-numeric:tabular-nums;letter-spacing:-.03em}
.verdict+.ruler{padding:var(--sp-4) 0 var(--sp-6)}
.criteria{display:grid;grid-template-columns:6rem minmax(0,1fr) auto;gap:var(--sp-2) var(--sp-3);align-items:center;
margin:var(--sp-2) 0 var(--sp-3);font-size:var(--t-sm)}
.criteria .num{text-align:right;white-space:nowrap;color:var(--muted);font:500 var(--t-xs)/1.3 var(--font-mono);font-variant-numeric:tabular-nums}
.criteria .num.ojo{color:var(--consider)}
details.fold{border-top:1px solid var(--line)}details.fold>summary{font-weight:600;font-size:var(--t-sm)}
details.more{border-bottom:1px solid var(--line)}details.more>summary{padding:var(--sp-3) var(--sp-4);color:var(--bar);font-weight:600;font-size:var(--t-sm)}
details.more[open]>summary{border-bottom:1px solid var(--line)}details.more>.item:last-child{border-bottom:0}
.samebox{margin-top:var(--sp-3)}.samebox>summary{font-weight:600}
.more-rows{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:var(--sp-3);margin:var(--sp-4)}
.more-rows .count{margin:0;color:var(--muted)}
@media (min-width:1001px){.decide.has-case{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,29rem);gap:var(--sp-5);align-items:start}
.item.on{background:var(--card);box-shadow:inset 3px 0 0 var(--bar)}
.case{position:sticky;top:var(--sp-4);max-height:calc(100vh - 2*var(--sp-4));overflow:auto}.case [data-close-case]{display:none}}

/* Proceso and Historial: a row is a role and why it is there; its action sits at the end. */
.group-head{display:flex;flex-wrap:wrap;align-items:baseline;justify-content:space-between;gap:0 var(--sp-3);margin:var(--sp-4) 0 var(--sp-2)}
.group-head h2{flex:none;margin:0}
.rows{background:var(--card);border:1px solid var(--line);border-radius:var(--r-3);margin:0 0 var(--sp-3)}
.strip-line{display:flex;flex-wrap:wrap;align-items:center;gap:var(--sp-1) var(--sp-2);margin:0 0 var(--sp-3);font-size:var(--t-sm)}
.strip-line a{position:relative;display:inline-flex;align-items:center;min-height:32px;padding:0 var(--sp-1);color:var(--muted);
text-decoration:none;border-radius:var(--r-1)}
.strip-line a+a::before{content:"·";margin-right:var(--sp-2);color:var(--muted);font-weight:400}
.strip-line a[aria-current=true]{color:var(--bar);font-weight:600}
.strip-line a::after{content:"";position:absolute;inset:min(0px,calc(50% - 22px)) 0}
.chev{display:none}
.paso{display:flex;align-items:center;justify-content:space-between;gap:var(--sp-3);min-height:48px;padding:var(--sp-1) var(--sp-4);
 border-bottom:1px solid var(--line)}
.paso:last-child{border-bottom:0}.paso-role{min-width:0;flex:1 1 auto}.paso-role>a{color:var(--fg);text-decoration:none}
.paso-role>a:hover b{text-decoration:underline}.paso-role>a span,.paso-role p{color:var(--muted);font-size:var(--t-sm)}
.paso-role p{margin:0}.paso-role p b{color:var(--fg);font-weight:500}.paso-role p b.ojo{color:var(--consider)}.paso-role{line-height:1.3}.paso-role>a{display:block;min-height:0}.paso>a:only-child{min-height:0;padding:var(--sp-1) 0}.path{line-height:1.3}.paso>.btn,.paso>.chip{flex:none}
.paso-role p .chip,.item-t .chip{vertical-align:middle}
.cols{display:grid;grid-template-columns:repeat(auto-fit,minmax(14rem,1fr));gap:var(--sp-3);align-items:start;margin:0 0 var(--sp-3)}
.col h3{display:flex;justify-content:space-between;margin:0 0 var(--sp-2);font-size:var(--t-md)}
.mini{display:flex;flex-direction:column;gap:2px;padding:var(--sp-2) var(--sp-3);margin:0 0 var(--sp-2);color:var(--fg);text-decoration:none;
 background:var(--card);border:1px solid var(--line);border-radius:var(--r-2)}
.mini span{font-size:var(--t-sm);color:var(--muted)}.mini mark{background:var(--consider-soft);color:var(--consider-ink);border-radius:var(--r-1);padding:0 var(--sp-1)}
.sum .eyebrow{margin:0 0 var(--sp-2)}.sum-grid{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:var(--sp-3)}
.sum-grid div{display:flex;flex-direction:column}.sum-grid b{font:500 var(--t-xl)/1.1 var(--font-ui);font-variant-numeric:tabular-nums}
.sum-grid span{font-size:var(--t-sm);color:var(--muted)}
.path{list-style:none;display:flex;flex-wrap:wrap;gap:var(--sp-1) var(--sp-3);margin:2px 0 0;padding:0;font-size:var(--t-sm);color:var(--muted)}
.path li+li::before{content:"›";margin-right:var(--sp-2)}.path time{margin-left:var(--sp-1);font-size:var(--t-xs);font-variant-numeric:tabular-nums}
details.tap{margin-top:var(--sp-1)}details.tap summary{cursor:pointer;color:var(--bar);font-size:var(--t-sm)}details.tap p{margin:var(--sp-1) 0 0}

/* A role's page: the three steps of applying and the menu of a stage's other moves. */
.apply-steps{list-style:none;padding:0;margin:var(--sp-3) 0;display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:var(--sp-2);counter-reset:paso}
.apply-steps li{counter-increment:paso;min-width:0}
.apply-steps a{display:inline-flex;align-items:center;justify-content:center;gap:var(--sp-2);width:100%;min-height:44px;padding:var(--sp-1) var(--sp-2);
border:1px solid var(--field);border-radius:var(--r-2);color:var(--fg);text-decoration:none;font-size:var(--t-sm);text-align:center}
.apply-steps a::before{content:counter(paso);flex:none;display:inline-flex;align-items:center;justify-content:center;width:1.5rem;
height:1.5rem;border-radius:50%;background:var(--track);font:600 var(--t-xs) var(--font-ui)}
.apply-steps [aria-current=step]{border-color:var(--bar);background:var(--chip);color:var(--bar);font-weight:700}
.apply-steps [aria-current=step]::before{background:var(--apply);color:var(--on-apply)}
.apply-steps a.is-done::before{content:"\\2713";background:var(--chip);color:var(--bar)}
details.stage-menu{margin-top:var(--sp-2)}details.stage-menu summary{color:var(--bar)}

/* The home figure and the panels beside it. */
.home{max-width:46rem}.say{font:var(--t-lg)/1.4 var(--font-ui);letter-spacing:-.005em;margin:var(--sp-1) 0 var(--sp-4)}
.panels{background:var(--card);border:1px solid var(--line);border-radius:var(--r-3);padding:var(--sp-1) var(--sp-4) var(--sp-3);margin-bottom:var(--sp-3)}
.panels section+section{margin-top:var(--sp-3)}.panels h2{margin:0;padding:var(--sp-3) 0 var(--sp-1);font:600 var(--t-sm)/1.3 var(--font-ui)}
.prow{display:flex;align-items:center;gap:var(--sp-3);min-height:44px;color:var(--fg);text-decoration:none;border-top:1px solid var(--line)}
.panels h2+.prow{border-top:0}.prow:hover .plabel{text-decoration:underline}
.plabel{flex:1;min-width:0}.pval{font:500 var(--t-sm) var(--font-ui);font-variant-numeric:tabular-nums}
@media (min-width:1000px){.home{max-width:72rem;display:grid;grid-template-columns:minmax(0,46rem) minmax(15rem,1fr);column-gap:var(--sp-6);align-items:start}
.home>*{grid-column:1}.home>.panels{grid-column:2;grid-row:1/span 4}}
/* Oportunidades: the week's sentence on top, then one lane. A lane's case draws the role's asks one after the
   other, each the same card body the decision cards use. Hunter's voice (profile conversation) keeps its bubbles. */
.voice{margin:2px 0 0;font:var(--type-title);line-height:1.3;letter-spacing:-.01em}.voice a{color:inherit;text-decoration:none}.voice a:is(:hover,:focus-visible){text-decoration:underline;text-decoration-thickness:1px}
.home-head{margin:0 0 var(--sp-4)}.home-head .hint{margin:var(--sp-1) 0 0}
/* A lane's list and case end with no margin of their own, so the row keeps its own gap above it. */
.offer-row{margin-top:var(--sp-3)}.offer-row p{margin:0}.offer-row b{color:var(--bar)}
.item.plain{grid-template-columns:minmax(0,1fr)}.case .ask+.ask{margin-top:var(--sp-4);padding-top:var(--sp-4);border-top:1px solid var(--line)}
.case .ask h3{margin:0 0 var(--sp-2);font:var(--type-group)}.case .ask p{margin:0 0 var(--sp-2)}
.say-hunter{max-width:88%}.say-hunter .who{margin:0 0 2px;font-size:var(--t-xs);color:var(--muted)}
.say-hunter .say{margin:0;background:var(--card);border:1px solid var(--line);border-radius:var(--r-3);padding:var(--sp-3) var(--sp-4)}
.say-hunter .reply{background:var(--card);border:1px solid var(--line);border-radius:var(--r-3);padding:var(--sp-2) var(--sp-4)}
.dcard{padding:var(--sp-4) var(--sp-5)}.dcard p{margin:0 0 var(--sp-2)}
.dhead{display:flex;gap:var(--sp-4);align-items:flex-start;margin-bottom:var(--sp-2)}.dhead>div{min-width:0}
.dcard h2{margin:0;min-height:44px;display:flex;align-items:center;font:var(--type-section)}.dhead .why{margin:0}
.dcard .ruler{padding:var(--sp-4) 0 var(--sp-6)}
.dcard ul{margin:0 0 var(--sp-2);padding-left:var(--sp-4)}.dcard .drop{margin:0 0 var(--sp-2)}
.acts{display:flex;flex-wrap:wrap;gap:var(--sp-3) var(--sp-2);align-items:flex-start}.acts .more{margin-left:auto;gap:var(--sp-1);font-size:var(--t-sm)}
.acts form{display:flex;flex-wrap:wrap;gap:var(--sp-3) var(--sp-2);align-items:end;margin:0}.acts label{margin:0}.acts>form:has(>label){display:contents}.acts>form>label{flex-basis:100%}
.acts details[open]{flex-basis:100%}.acts details form{margin-top:var(--sp-2)}.acts input[type=date]{display:block;width:auto}
.acts summary{list-style:none}.acts summary::-webkit-details-marker{display:none}
.count,td.n{font-family:var(--font-mono);font-variant-numeric:tabular-nums}

/* Nuevas as a deck (deck_ui.py): the cards stack in one grid cell, the top one follows the pointer. Without the
   script (no .live) the top card shows its plain form and the rest wait. */
html:has(.deck.live){overscroll-behavior-x:none}
.deck{max-width:32rem;margin:0 auto}.deck [hidden]{display:none!important}
.deck-stage{display:grid;position:relative;margin-bottom:var(--sp-4)}
.deck-card{grid-area:1/1;position:relative;min-width:0;background:var(--card);border:1px solid var(--line);border-radius:var(--r-3);padding:var(--sp-5)}
.deck:not(.live) .deck-card:not(:first-child),.deck.live .deck-card[data-depth=far]{display:none}
.deck:not(.live) :is(.deck-bar,.deck-notice,.deck-touch),.deck.live .deck-form,.deck-end:not(.on){display:none}
.deck.live .deck-card{user-select:none;-webkit-user-select:none;touch-action:none;cursor:grab;transition:transform .25s cubic-bezier(.2,0,0,1),opacity .25s cubic-bezier(.2,0,0,1)}
.deck:focus{outline:0}.deck:focus-visible{outline:2px solid var(--bar);outline-offset:var(--sp-1)}
.deck-card[data-leaving]{pointer-events:none;z-index:4}
.deck.live .deck-card.dragging{transition:none;cursor:grabbing}
/* With the criteria open a finger scrolls the page; the card still goes left and right, and up is the button. */
.deck.live .deck-card:has(.deck-more[open]){touch-action:pan-y}
.deck.live .deck-card[data-depth="0"]{z-index:3}
.deck.live .deck-card[data-depth="1"]{z-index:2;pointer-events:none;transform:translateY(var(--sp-3)) scale(.96)}
.deck.live .deck-card[data-depth="2"]{z-index:1;pointer-events:none;transform:translateY(var(--sp-5)) scale(.92)}
.deck.live .deck-card[data-depth="1"]>*:not(.deck-stamp){opacity:.55}
.deck.live .deck-card[data-depth="2"] *{visibility:hidden}
.deck-head{display:flex;align-items:flex-start;justify-content:space-between;gap:var(--sp-4)}
.deck-title{margin:0;font:var(--type-section);letter-spacing:-.01em}
.deck-meta{margin:var(--sp-1) 0 0;color:var(--muted);font-size:var(--t-sm)}
.deck-what{margin:var(--sp-2) 0 0;display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:2;overflow:hidden;line-height:1.45}
.deck-more{margin-top:var(--sp-3)}.deck-more>summary{min-height:44px;display:flex;align-items:center;cursor:pointer;color:var(--bar);font-weight:600}
.deck-stamp{position:absolute;bottom:var(--sp-4);padding:var(--sp-1) var(--sp-3);border:2px solid currentColor;border-radius:var(--r-1);
background:var(--card);font:700 var(--t-md)/1.2 var(--font-ui);opacity:0;pointer-events:none;z-index:4;transform:rotate(-6deg)}
.deck-stamp.go{right:var(--sp-4);color:var(--bar);transform:rotate(6deg)}
.deck-stamp.no{left:var(--sp-4);color:var(--err-ink);transform:rotate(-6deg)}
.deck-stamp.up{left:50%;translate:-50% 0;color:var(--consider-ink);transform:rotate(-4deg)}
.deck-bar{display:flex;gap:var(--sp-3)}.deck-bar button{flex:1}
.deck-bar kbd{font:600 var(--t-sm)/1 var(--font-ui);margin-right:var(--sp-1);opacity:.75}
.deck-gate{margin:0 0 var(--sp-3);padding:var(--sp-3) var(--sp-4);background:var(--card);border:1px solid var(--line);border-radius:var(--r-2)}
.deck-gate>*{margin:var(--sp-1) 0}.deck-gate input:not([type=checkbox]){width:100%}
.deck-notice{display:flex;flex-wrap:wrap;align-items:center;gap:var(--sp-2) var(--sp-3);min-height:44px;margin-top:var(--sp-3)}
.deck-notice .deck-why,.deck-notice .deck-when{display:flex;align-items:center;gap:var(--sp-2);margin:0}
.deck-touch{display:none;text-align:center;margin:var(--sp-2) 0 0}
.deck-gate-actions{display:flex;flex-wrap:wrap;gap:var(--sp-2);margin-top:var(--sp-2)}.deck-msg{margin:var(--sp-3) 0 0}.deck-end .done{margin:var(--sp-4) 0}
@media (prefers-reduced-motion:reduce){.deck.live .deck-card{transition:none}}
/* The phone has no room under the card: the buttons stay above the bottom tabs and the notice floats above them. */
@media (max-width:760px){body:has(.deck) .head :is(.hint,.sub){display:none}.deck{padding-bottom:calc(var(--sp-7) + var(--sp-7) + var(--sp-5))}
.deck-bar kbd{display:none}.deck .deck-touch{display:block}
.deck.live .deck-bar{position:fixed;left:var(--sp-4);right:var(--sp-4);bottom:calc(60px + env(safe-area-inset-bottom));z-index:14;
margin:0;padding:var(--sp-2) 0;background:var(--bg)}
.deck.live .deck-notice,.deck-gate:not([hidden]){position:fixed;left:var(--sp-4);right:var(--sp-4);bottom:calc(128px + env(safe-area-inset-bottom));
z-index:15;margin:0;background:var(--card);border:1px solid var(--line);border-radius:var(--r-2);padding:var(--sp-2) var(--sp-3);box-shadow:0 2px 12px rgb(0 0 0 / .2)}
.deck.live .deck-notice:has(.deck-say:empty){display:none}.deck-gate:not([hidden]){z-index:16;max-height:50vh;overflow:auto}}
@media (max-width:1000px){.decide:not(.open) .case{display:none}
.case{position:fixed;left:0;right:0;bottom:0;z-index:30;width:min(100%,40rem);max-height:88vh;margin:0 auto;overflow:auto;
border-radius:var(--r-3) var(--r-3) 0 0;padding-bottom:calc(var(--sp-4) + env(safe-area-inset-bottom))}
.decide.open .case-dim{display:block;position:fixed;inset:0;z-index:25;background:rgb(0 0 0 / .45)}
.paso{flex-wrap:wrap}.sum-grid{grid-template-columns:repeat(2,minmax(0,1fr))}}
@media (max-width:760px){html.ventana::before{background:var(--card)}html.ventana .topbar{top:var(--franja)}.app{display:block}nav.side{display:none}main{padding:var(--sp-4) var(--sp-4) calc(2*var(--sp-7))}
.topbar{display:flex;align-items:center;gap:var(--sp-1);position:sticky;top:0;z-index:10;background:var(--card);
border-bottom:1px solid var(--line);padding:2px var(--sp-2) 2px var(--sp-4)}.topbar .logo{margin:0 auto 0 0;padding:0}
.topbar .logo svg{flex:none;width:1.375rem;height:1.375rem}
.topbar.has-parent{display:grid;grid-template-columns:auto minmax(0,1fr) auto;column-gap:var(--sp-2)}.topbar .back{display:inline-flex;align-items:center;
min-width:44px;min-height:44px;color:var(--bar);font:500 var(--t-sm)/1.2 var(--font-ui);text-decoration:none;white-space:nowrap}
.topbar .top-title{min-width:0;overflow:hidden;text-align:center;text-overflow:ellipsis;white-space:nowrap;font:600 var(--t-md)/1.2 var(--font-ui)}
.topbar .top-act{display:flex;align-items:center}
.topbar.has-parent .back{grid-column:1}.topbar.has-parent .top-title{grid-column:2}.topbar.has-parent .top-act{grid-column:3}
.topbar .icon{display:inline-flex;align-items:center;justify-content:center;width:44px;height:44px;color:var(--bar);border-radius:var(--r-2)}
.topbar .icon[aria-current]{background:var(--chip)}
.tabs{column-gap:var(--sp-4)}.segmented.views{display:inline-flex;flex-wrap:nowrap;width:max-content;max-width:none;margin:0}
/* A moment's views on one row that scrolls sideways (app.VIEWS_SCRIPT centres the current one); its padding holds each segment's invisible 44 px extension, which a scrolling box would cut, and its margins give that space back. */.views-row{display:block;overflow-x:auto;overscroll-behavior-x:contain;scrollbar-width:none;padding:calc(var(--sp-1) + 2px) 0;margin:calc(-1*(var(--sp-1) + 2px)) 0 calc(var(--sp-1) + 2px)}.views-row::-webkit-scrollbar{display:none}
dialog.sheet{margin:auto 0 0;width:100%;max-width:100%;border-radius:var(--r-3) var(--r-3) 0 0}
.mobile-tabs{display:grid;position:fixed;bottom:0;left:0;right:0;z-index:10;grid-template-columns:repeat(3,minmax(0,1fr));
padding:0 var(--sp-1) env(safe-area-inset-bottom);background:var(--card);border-top:1px solid var(--line)}
.mobile-tabs a{display:flex;flex-direction:column;align-items:center;justify-content:center;gap:2px;min-height:56px;padding:0 1px;border-radius:var(--r-2);
color:var(--fg);font:500 var(--t-xs)/1.2 var(--font-ui);text-decoration:none;text-align:center}
.mobile-tabs a svg{flex:none;width:22px;height:22px}
.mobile-tabs a[aria-current]{color:var(--bar);font-weight:600}
.btns{flex-direction:row;flex-wrap:wrap}.btn,button{white-space:normal}
.parent-link{display:none}.head.decide-head{display:none}.voice{font-size:var(--t-lg)}.dcard{padding:var(--sp-3) var(--sp-4)}.dcard .ruler,.verdict+.ruler{margin-right:var(--sp-4)}
.segmented.groupby{display:none}.groupby-phone{display:block;margin:0 0 var(--sp-3)}
.groupby-phone>summary{position:relative;display:inline-flex;align-items:center;min-height:32px;padding:0 var(--sp-3);border:1px solid var(--field);border-radius:var(--r-2);
background:var(--card);color:var(--fg);font:500 var(--t-sm) var(--font-ui);cursor:pointer;list-style:none}
.groupby-phone>summary::-webkit-details-marker{display:none}.groupby-phone[open]>summary{border-color:var(--bar);color:var(--bar)}
.groupby-phone>summary::after{content:"";position:absolute;inset:min(0px,calc(50% - 22px)) 0}
.groupby-list{display:flex;flex-direction:column;margin:var(--sp-2) 0 0;padding:var(--sp-1) var(--sp-2);background:var(--card);border:1px solid var(--line);border-radius:var(--r-2)}
.groupby-list a{display:flex;align-items:center;min-height:44px;color:var(--fg);text-decoration:none}.groupby-list a[aria-current]{color:var(--bar);font-weight:600}
.item{gap:var(--sp-3);padding:var(--sp-3) 0}
.item-t>span:first-child,.item-s>span:first-child{white-space:normal}.item-s>span:first-child{flex:0 1 auto;max-width:none}.cohead,details.more>summary{padding-left:0;padding-right:0}
p>a:only-child:not(.btn),h3>a:only-child:not(.btn),li>a:first-child:not(.btn){display:inline-flex;align-items:center;min-height:44px}
.two,.grid3,.grid4,.shelves{grid-template-columns:minmax(0,1fr)}
.kv{grid-template-columns:100px minmax(0,1fr)}table{font-size:var(--t-xs);table-layout:fixed}td,th{padding:var(--sp-1);overflow-wrap:anywhere}
td.n{width:auto;white-space:normal}td.d{width:60px}.grid4{grid-template-columns:repeat(2,minmax(0,1fr))}
.apply-steps a{flex-direction:column;gap:var(--sp-1);line-height:1.25}
.rows .paso:not(:first-child){flex-wrap:nowrap}.rows .paso:not(:first-child)>.btn{display:none}
.rows .paso:first-child:has(>.btn)>.chev{display:none}
.chev{display:inline-flex;align-items:center;flex:none;color:var(--muted);font-size:var(--t-lg);pointer-events:none}}
""" + INTERACTION_CSS + (f":root{{--sign-ok:{_sign(SIGNS['ok'])};--sign-warn:{_sign(SIGNS['warn'])};--sign-bad:{_sign(SIGNS['bad'])}}}"
       + quadrant.CSS + fill_window.CSS + week_css.CSS + en_curso_css.CSS + library_css.CSS + memoria_css.CSS + ajustes_css.CSS + sources_css.CSS + intake_assets.CSS + hidden_css.CSS + vacante_css.CSS + oferta_css.CSS + caso_css.CSS + panorama_css.CSS)

NEW_CHIP = "<span class=\"chip new\">Nueva</span>"
APPLIED = {"Applied", "Submitted", "Offer"} | workflow.INTERVIEWS
PREFILL_BOX = ("<div class=box><h3>Mis datos</h3><p>Nombre, contacto, enlaces, autorización de trabajo "
               "y preaviso: Hunter los pone en tu CV al imprimirlo y la extensión de Chrome llena con ellos formularios "
               "de Greenhouse, Lever, Ashby, Workable, Workday, Teamtailor, BambooHR y Eightfold. Por ahora la ventana de Hunter solo llena y deja lista la página; el clic de Enviar es tuyo.</p><a class=btn href=/prellenado>Abrir Mis datos</a></div>")
PDF_SCRIPT = r"""
const pdfForm = document.querySelector('[data-pdf-upload]');
if (pdfForm) {
  const file = pdfForm.querySelector('input[type=file]');
  const hidden = pdfForm.querySelector('input[name=pdf]');
  const status = pdfForm.querySelector('[data-pdf-status]');
  const button = pdfForm.querySelector('button');
  file.addEventListener('change', () => {
    hidden.value = ''; button.disabled = true;
    const chosen = file.files[0];
    if (!chosen) return;
    if (chosen.size > 650000 || !chosen.name.toLowerCase().endsWith('.pdf')) {
      status.textContent = 'Elige un PDF de hasta 650 KB.'; return;
    }
    const reader = new FileReader();
    reader.onload = () => {
      hidden.value = reader.result.split(',')[1].replace(/\+/g, '-').replace(/\//g, '_'); button.disabled = false;
      status.textContent = 'Listo para guardar. Una nueva versión conserva la anterior.';
    };
    reader.onerror = () => { status.textContent = 'No pude leer el archivo. Selecciónalo otra vez.'; };
    reader.readAsDataURL(chosen);
  });
}
"""
def fill_here_html(key, nonce, primary=False, compact=False, label="Llenar en Hunter"):
    """«Llenar en Hunter»: hidden until Hunter's own window answers (it alone has the `llenar` message handler). The window gets
    the role's key and a one-use token naming this visit (`fill_window.SCRIPT`); the server picks the address. `compact` is the
    button alone, for a list row whose page loads `FILL_SCRIPT` once."""
    if compact:
        return f'<span data-llenar-hunter hidden><button type=button class="btn t" data-llenar-clave="{_e(key)}">{_e(label)}</button></span>'
    return (f'<div data-llenar-hunter hidden><p><button type=button class="btn t" data-llenar-clave="{_e(key)}"'
            f'{" data-primario" if primary else ""}>Llenar en Hunter</button></p>'
            '<p class=hint>Abre la página de la empresa en una ventana de Hunter y llena tus datos al cargar. '
            'Tú resuelves el captcha y pulsas Enviar; el permiso de la ventana de Hunter por ahora solo la deja lista.</p>'
            f'<p><a href="/envio?k={urllib.parse.quote(key, safe="")}">{fill_window.permit_line(key)}</a></p></div>'
            f'<script nonce="{_e(nonce)}">{FILL_SCRIPT}</script>')


FILL_SCRIPT = fill_window.SCRIPT
COPY_SCRIPT = """
document.querySelectorAll('[data-copy-open]').forEach(button => {
  button.addEventListener('click', async () => {
    const text = document.getElementById('borrador');
    const status = document.getElementById('copy-status');
    try {
      await navigator.clipboard.writeText(text.value);
      status.textContent = 'Copiado. Elige el destinatario y envíalo tú; al volver confirma abajo.';
      window.open(button.dataset.copyOpen, '_blank', 'noopener,noreferrer');
    } catch (error) {
      text.focus(); text.select();
      status.textContent = 'Copia el texto seleccionado y pulsa Abrir sin copiar. Después confirma si lo enviaste.';
    }
  });
});
const debrief = document.querySelector('[data-debrief]');
if (debrief) {
  const steps = [...debrief.querySelectorAll('fieldset')];
  steps.forEach((step, index) => {
    if (index) step.hidden = true;
    step.addEventListener('change', event => {
      if (event.target.type !== 'radio') return;
      if (index < steps.length - 1) {
        step.hidden = true; steps[index + 1].hidden = false;
        steps[index + 1].querySelector('input').focus();
      } else debrief.requestSubmit();
    });
  });
  debrief.querySelector('[data-review]').hidden = false;
  debrief.querySelector('[data-review]').addEventListener('click', () => steps.forEach(step => step.hidden = false));
}
"""
# What a phone draws around Hunter outside the page: the browser bar (theme-color) and an installed app's title bar
# and splash (the manifest app.py serves). Read from CSS's palettes so they cannot drift; the manifest keeps light.
def _css_value(pattern, text):
    found = re.search(pattern, text)
    if found is None:
        raise ValueError(f"CSS has no {pattern!r}")
    return found.group(1)


_LIGHT = _css_value(r":root\{([^}]*)\}", CSS)
_DARK = _css_value(r"@media \(prefers-color-scheme:dark\)\{:root\{([^}]*)\}", CSS)
PHONE_COLORS = {"background_color": _css_value(r"--bg:(#[0-9a-f]{6})", _LIGHT),
                "theme_color": _css_value(r"--card:(#[0-9a-f]{6})", _LIGHT),
                "theme_color_dark": _css_value(r"--card:(#[0-9a-f]{6})", _DARK)}
# The icon Hunter shows in a browser tab, on a phone's home screen and in the install manifest; the files
# are served by app.py from icono.py's one drawing.
ICON_PATH = "/assets/icono/"
HEAD_ICONS = (f'<link rel=icon type=image/png sizes=32x32 href={ICON_PATH}pestana-32.png>'
              f'<link rel=icon type=image/png sizes=16x16 href={ICON_PATH}pestana-16.png>'
              f'<link rel=apple-touch-icon href={ICON_PATH}telefono-180.png>'
              f'<link rel=manifest href=/manifest.webmanifest>'
              f'<meta name=theme-color content="{PHONE_COLORS["theme_color"]}" media="(prefers-color-scheme: light)">'
              f'<meta name=theme-color content="{PHONE_COLORS["theme_color_dark"]}" media="(prefers-color-scheme: dark)">')
# Three moments of the search; every other screen lives inside one of them (SECTION),
# behind ＋ (send a vacancy, a sheet) or behind ⚙︎ Ajustes. The home is Oportunidades, one lane per kind of
# opportunity; Historial and Biblioteca are moments beside it.
NAV = (("/", "Oportunidades"), ("/historial", "Historial"), ("/biblioteca", "Biblioteca"))
LANES = (("/?carril=panorama", "Panorama"), ("/?carril=decidir", "Por decidir"), ("/?carril=curso", "En curso"), ("/?carril=despues", "Después"),
         ("/decidir", "Todas"))
LIBRARY = (("/banco", "Historias"), ("/documentos", "Documentos"), ("/contactos", "Contactos"), ("/perfil/publico", "Tu perfil público"))
HISTORIAL = (("/historial", "Historial"), ("/embudo", "Tu semana"))
# Moments with views of their own: (aria label, links). The sidebar lists them under the moment; the phone,
# which has no sidebar, shows them as tabs on each of those screens.
SUBVIEWS = {"/": ("Oportunidades", LANES), "/biblioteca": ("Biblioteca", LIBRARY), "/historial": ("Historial", HISTORIAL)}
# A screen that belongs to a lane without being its home page passes the alias as its active path.
LANE_OF = {"/proceso": "/?carril=curso"}
SECTION = {**{to: "/" for to, _ in LANES}, "/en-curso": "/", "/proceso": "/", "/embudo": "/historial", "/por-enviar": "/",
           "/por-enviar/conocidos": "/", "/banco": "/biblioteca", "/documentos": "/biblioteca", "/contactos": "/biblioteca", "/perfil/publico": "/biblioteca",
           "/perfil": "/ajustes", "/fuentes": "/ajustes", "/fuentes/nueva": "/ajustes",
           "/fuentes/empresa": "/ajustes", "/prellenado": "/ajustes", "/prellenado/respuestas": "/ajustes",
           "/comparar": "/ajustes", "/comparar/modelos": "/ajustes", "/ajustes/claude": "/ajustes", "/ajustes/caso-listo": "/ajustes",
           "/ajustes/laboratorio": "/ajustes", "/ajustes/telefono": "/ajustes"}
GUARD_SCRIPT = """
(() => {
// Every form answers its press and cannot be sent twice. The button that sent it is marked busy (never disabled: a
// disabled button's name and value would not travel with the form) and shows a ring after 150 ms, so a quick save
// does not flash one. A form that answers with a file leaves the page where it is, so it lets go after a moment, and
// every form lets go after 30 s should the page never change. The page coming back from the back-forward cache
// shows its buttons as they were.
const release = form => {
  delete form.dataset.sending;
  form.querySelectorAll('[aria-busy]').forEach(b => { b.removeAttribute('aria-busy'); b.classList.remove('working'); });
};
// A saved form keeps the person's place and says its result beside the button they pressed: the page after the
// redirect is the same path, so the scroll comes back, the <details> that held the form reopen (a menu of next steps stays closed) and the note moves
// next to the form, or, on the home, to where the answered card was. An error stays at the top, where it is
// read first. Decidir keeps its own place below.
const PLACE = 'lugar';
const slots = () => [...document.querySelectorAll('.dcard')];
document.addEventListener('submit', event => {
  const form = event.target, button = event.submitter;
  if (event.defaultPrevented || form.method === 'dialog' || (form.target && form.target !== '_self')) return;
  if (form.dataset.sending) { event.preventDefault(); return; }
  form.dataset.sending = '1';
  if (button) {
    button.setAttribute('aria-busy', 'true');
    setTimeout(() => { if (form.dataset.sending) button.classList.add('working'); }, 150);
  }
  setTimeout(() => release(form), form.hasAttribute('data-download') ? 4000 : 30000);
  if (form.method === 'post' && !form.closest('.decide, dialog')) {
    const card = form.closest('.dcard');
    try {
      sessionStorage.setItem(PLACE, JSON.stringify({path: location.pathname, y: scrollY, form: [...document.forms].indexOf(form),
        action: form.getAttribute('action'), slot: card ? slots().indexOf(card) : -1}));
    } catch (e) { /* no storage: the form still goes and the page opens at its top */ }
  }
});
addEventListener('pageshow', event => {
  if (event.persisted) document.querySelectorAll('form[data-sending]').forEach(release);
});
  let kept = null;  // a browser that denies the tab's storage keeps no place, and the scripts after this one still run
  try { kept = JSON.parse(sessionStorage.getItem(PLACE) || 'null'); sessionStorage.removeItem(PLACE); } catch (e) { kept = null; }
  const note = document.querySelector('main > .flash:not(.err)');
  if (kept && kept.path === location.pathname && !document.querySelector('.flash.err')) {
    const form = document.forms[kept.form];
    const cards = slots();
    let moved = false;
    if (note && kept.slot >= 0 && cards.length) {
      if (cards[kept.slot]) cards[kept.slot].before(note); else cards[cards.length - 1].after(note);
      for (let d = note.closest('details:not([open])'); d; d = d.closest('details:not([open])')) d.open = true;  // inside Panorama's folded notices it would be out of sight
      moved = true;
    } else if (note && kept.slot < 0 && form && form.getAttribute('action') === kept.action) {
      // A menu of next steps stays closed, or the step just taken would sit under the finger again.
      let anchor = form;
      for (let d = form.closest('details'); d; d = d.parentElement.closest('details')) {
        if (d.matches('details.menu')) { anchor = null; break; }  // a dropdown over the page: its note would sit inside it
        if (d.matches('.stage-menu, .acts details')) anchor = d; else d.open = true;
      }
      if (anchor) { anchor.insertAdjacentElement('afterend', note); moved = true; }
    }
    // The place comes back only when the note went to it; otherwise the page opens at the top, where the note is.
    if (moved || !note) scrollTo(0, kept.y);
    if (moved) { note.setAttribute('role', 'status'); note.scrollIntoView({block: 'nearest'}); }
  }
})();
"""
# A stage form marked data-undo (the En curso card's «Sí, la envié» and «Ya no voy a postular») waits data-undo
# milliseconds with a Deshacer button before it posts, because no screen moves a role back to a stage it left.
# Without scripts the form posts as always. A page that goes while one waits sends it first (keepalive), so a tap
# is never lost; `done` keeps the timer and pagehide from sending it twice.
UNDO_STAGE_SCRIPT = """
document.querySelectorAll('form[data-undo]').forEach(form => {
  form.addEventListener('submit', e => {
    const acts = form.closest('.acts');
    if (!acts || acts.dataset.waiting) return;
    e.preventDefault();
    acts.dataset.waiting = '1'; acts.style.display = 'none';
    const note = document.createElement('div');
    note.className = 'acts'; note.setAttribute('role', 'status');
    const say = document.createElement('span'); say.textContent = form.dataset.say;
    const undo = document.createElement('button'); undo.type = 'button'; undo.textContent = 'Deshacer'; undo.dataset.undoStage = '';
    note.append(say, undo); acts.after(note);
    let done = false;
    const claim = () => { if (done) return false; done = true; clearTimeout(timer); removeEventListener('pagehide', onHide); return true; };
    const onHide = () => { if (claim()) fetch(form.action, {method: 'POST', keepalive: true, credentials: 'same-origin', body: new URLSearchParams(new FormData(form))}); };
    const timer = setTimeout(() => { if (claim()) form.submit(); }, Number(form.dataset.undo));
    addEventListener('pagehide', onHide);
    undo.addEventListener('click', () => {
      if (!claim()) return;
      note.remove(); acts.style.display = ''; delete acts.dataset.waiting;
    });
    undo.focus();
  });
});
"""
SHEET_SCRIPT = """
document.querySelectorAll('[data-sheet]').forEach(link => link.addEventListener('click', event => {
  const sheet = document.getElementById(link.dataset.sheet);
  if (sheet && sheet.showModal) { event.preventDefault(); sheet.showModal(); }
}));
// Decidir keeps its place. Choosing a row, closing its case or setting a role aside loads the page again, which
// would send a long list back to its top. A row's link ends in #caso for a page without scripts; here it is
// followed without it, because the case stays in view on its own and the jump to it would move the list. Applying
// leaves for the role's page and an error is said at the top, so neither keeps the place.
const decide = document.querySelector('.decide');
if (decide) {
  const query = new URLSearchParams(location.search);
  const place = 'decidir:' + (query.get('vista') || query.get('carril') || 'todas');
  const kept = sessionStorage.getItem(place);
  sessionStorage.removeItem(place);
  if (kept !== null && !document.querySelector('.flash.err')) scrollTo(0, Number(kept));
  const keep = () => sessionStorage.setItem(place, String(scrollY));
  decide.addEventListener('click', event => {
    const link = event.target.closest('a[data-row],a[data-close-case],a.case-dim');
    if (!link || event.metaKey || event.ctrlKey || event.shiftKey) return;
    keep();
    event.preventDefault();
    location.href = link.href.split('#')[0];
  });
  decide.addEventListener('submit', event => {
    const pressed = event.submitter && event.submitter.value;
    if (event.target.getAttribute('action') === '/disposicion' && pressed !== 'aplicar') keep();
  });
}
const closeCase = document.querySelector('[data-close-case]');
if (closeCase) {
  document.getElementById('caso').focus({preventScroll: true});
  document.addEventListener('keydown', event => {
    if (event.key === 'Escape' && !document.querySelector('dialog[open]')) closeCase.click();
  });
}
"""
SHEET_SCRIPT += intake_assets.SCRIPT
ICON_PLUS = ('<svg aria-hidden=true viewBox="0 0 24 24" width=22 height=22 fill=none stroke=currentColor '
             'stroke-width=2 stroke-linecap=round><path d="M12 5v14M5 12h14"/></svg>')
ICON_GEAR = ('<svg aria-hidden=true viewBox="0 0 24 24" width=22 height=22 fill=none stroke=currentColor '
             'stroke-width=1.8 stroke-linecap=round stroke-linejoin=round><circle cx=12 cy=12 r=3 /><path d="M19.4 15a1.65 1.65 0 0 0 '
             '.33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 1 1-4 0v-.09'
             'A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 '
             '1.65 1.65 0 0 0-1.51-1H3a2 2 0 1 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 '
             '2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 1 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 '
             '1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9a1.65 1.65 0 0 0 1.51 1H21'
             'a2 2 0 1 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z"/></svg>')


def _icon(paths):
    return ('<svg aria-hidden=true viewBox="0 0 24 24" fill=none stroke=currentColor stroke-width=1.6 '
            f'stroke-linecap=round stroke-linejoin=round>{paths}</svg>')


# The line icon the sidebar draws beside each moment.
NAV_ICONS = {
    "/": _icon('<rect x=4 y=8 width=13 height=12 rx=2 /><path d="M8 4h10a2 2 0 0 1 2 2v10"/>'),
    "/historial": _icon('<circle cx=12 cy=12 r=8 /><path d="M12 8v4l3 2"/>'),
    "/biblioteca": _icon('<path d="M5 4h11a3 3 0 0 1 3 3v13H8a3 3 0 0 1-3-3z"/><path d="M5 17a3 3 0 0 1 3-3h11"/>'),
    "/documentos": _icon('<path d="M7 3h8l4 4v14H7z"/><path d="M15 3v4h4M10 12h6M10 16h6"/>'),
    "/banco": _icon('<path d="M6 4h12v16H6z"/><path d="M9 8h6M9 12h6M9 16h4"/>'),
    "/contactos": _icon('<circle cx=12 cy=8 r=3.5 /><path d="M5 20c1-4 4-6 7-6s6 2 7 6"/>'),
    "/decidir": _icon('<path d="M4 7l4 4 8-8"/><path d="M4 17h16"/>'),
}
# The icon's own drawing in the page's colours, so the mark follows the theme, which the PNG files cannot.
BRAND_MARK = icono.svg("var(--bar)", "var(--on-apply)")


def tabs_html(label, links, current, cls="tabs"):
    """Slim tabs for the views of one place. `links` are (href, name) or (href, name, count); the one whose href
    is `current` is marked as the page, and a count of None draws nothing."""
    def tab(href, name, count=None):
        n = "" if count is None else f" <span class=n>{count}</span>"
        return f'<a{" aria-current=page" if href == current else ""} href="{_e(href)}">{_e(name)}{n}</a>'
    return f'<nav class="{cls}" aria-label="{_e(label)}">' + "".join(tab(*link) for link in links) + "</nav>"


def segmented_html(label, options, current, name=None, cls="segmented"):
    """A view or value switcher: a sunken track whose current segment sits on the card with a ring.

    Without `name`, each option is (href, text) or (href, text, count) and the current one carries aria-current=page.
    With `name`, each option is (value, text) and the radios live inside a form, the checked one drawn as current."""
    attr = "class=segmented" if cls == "segmented" else f'class="{cls}"'
    if name:
        cells = "".join(
            f'<label><input type=radio name={_e(name)} value={_e(value)}'
            + (" checked" if value == current else "") + f'><span>{_e(text)}</span></label>'
            for value, text in options)
        return f'<div {attr} role=radiogroup aria-label="{_e(label)}">{cells}</div>'
    def link(option):
        count = "" if len(option) < 3 or option[2] is None else f' <span class=n>{option[2]}</span>'
        return (f'<a href="{_e(option[0])}"' + (" aria-current=page" if option[0] == current else "")
                + f'>{_e(option[1])}{count}</a>')
    cells = "".join(link(option) for option in options)
    return f'<nav {attr} aria-label="{_e(label)}">{cells}</nav>'


def empty_html(icon, title, sentence, action=None, heading="h2"):
    """An empty place: the line icon in a sunken circle, a title, one sentence on what fills it and where to go,
    and its one next step (`action` is (href, label) or ready-made HTML)."""
    art = NAV_ICONS.get(icon) if isinstance(icon, str) and icon in NAV_ICONS else icon
    svg = f'<div class=empty-icon aria-hidden=true>{art}</div>' if art else ""
    if isinstance(action, tuple):
        step = f'<p><a class="btn t" href="{_e(action[0])}">{_e(action[1])}</a></p>'
    else:
        step = action or ""
    return (f'<div class=empty>{svg}<{heading}>{_e(title)}</{heading}>'
            f'<p>{_e(sentence)}</p>{step}</div>')


def head_html(title, sub="", action=None, cls="head"):
    """Every screen's head: the title, an optional one-line subtitle under it, and its one action at the end."""
    paragraph = f"<p class=sub>{_e(sub)}</p>" if sub else ""
    right = f'<div class="head-act">{action}</div>' if action else ""
    attr = "class=head" if cls == "head" else f'class="head {cls}"'
    return f'<div {attr}><div><h1>{_e(title)}</h1>{paragraph}</div>{right}</div>'


def focus_bar_html(exit_href, exit_label, title, menu=None):
    """A full-screen mode's top bar: left «‹ exit», centred title, optional ⋯ menu (`menu` is ready-made HTML)."""
    return (f'<header class=fbar><a href="{_e(exit_href)}">‹ {_e(exit_label)}</a>'
            f'<b>{_e(title)}</b><div class=fmenu>{menu or ""}</div></header>')


def _percent(x):
    return f"{min(max(float(x), 0.0), 100.0):g}%"


def ruler_html(value, label, marks=(), here=None, tone=""):
    """The ruler: a track filled up to `value`, on a scale of 0 to 100 that out-of-range numbers are held to.

    `marks` are (position, name) or (position, name, side); side "before" or "after" sets the name beside the mark
    when centred under it would run off an end. `here` puts a marker at the value carrying that text. `tone` is
    "", "warn", "bad" or "off" (a value that does not count). A screen reader gets the whole drawing as one image
    named `label`."""
    def mark(position, name, side=""):
        return (f'<i class="ruler-mark{" is-" + side if side else ""}" style="left:{_percent(position)}">'
                f"<b>{_e(name)}</b></i>")
    marker = "" if here is None else f'<span class=ruler-here style="left:{_percent(value)}">{_e(here)}</span>'
    return (f'<div class=ruler role=img aria-label="{_e(label)}"><div class=ruler-track>'
            f'<span class="ruler-fill{" is-" + tone if tone else ""}" style="width:{_percent(value)}"></span>'
            + "".join(mark(*m) for m in marks) + marker + "</div></div>")


def datum_html(label, figure, basis, stamp=None, big=False):
    """The figure with its basis: what it measures, the figure, and a line saying where it comes from.
    `stamp` adds its provenance in a word, such as «calculado»."""
    seal = f" <span class=stamp>{_e(stamp)}</span>" if stamp else ""
    return (f"<div class=datum><p class=eyebrow>{_e(label)}</p>"
            f'<p class="datum-num{" is-big" if big else ""}">{_e(figure)}</p>'
            f"<p class=datum-basis>{_e(basis)}{seal}</p></div>")
