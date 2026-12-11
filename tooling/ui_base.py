"""Screen basics shared by every view: Spanish labels, escaping, the CSS, the page scripts, navigation tables and icons."""
import html
import re
try:
    import discover
    import report
    import workflow
    import quadrant
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling import discover, report, workflow, quadrant


DISPOSITIONS = {"aplicar": ("To Apply", "Postular"), "despues": ("Hold", "En 7 días"),
                "descartar": ("Skipped", "Descartar")}

DIM_ES = {"title": "Título", "seniority": "Nivel", "geography": "Geografía",
          "comp": "Sueldo", "skills": "Habilidades", "sector": "Sector"}

REC_ES = {"APPLY": "APLICAR", "CONSIDER": "CONSIDERAR", "SKIP": "NO PASA"}

SECOND_ES = {"off": "Apagado en Claude y gastos: este puntaje es solo de reglas.",
             "pending": "Pendiente: se pide en la próxima búsqueda si tienes la clave del proveedor elegido en el Llavero. "
                        "Mientras, cuenta solo el puntaje de reglas.",
             "unreachable": "Sin lectura: ni con +25 puntos llegaría a CONSIDERAR, así que no se gasta una consulta.",
             "disqualified": "Sin lectura: un descalificador de tus reglas la deja en 0.",
             "too_long": "Sin lectura: la descripción es demasiado larga y no se envía cortada."}

SOURCE_ES = {"linkedin": "LinkedIn", "greenhouse": "Bolsa oficial", "lever": "Bolsa oficial",
             "ashby": "Bolsa oficial", "own-site": "Sitio propio", "getonboard": "Get on Board"}

def _e(s):
    return html.escape(str(s if s is not None else ""), quote=True)


def _fmt(x):
    return f"{float(x):g}"


def _hidden(csrf, **kw):
    return f"<input type=hidden name=csrf value=\"{_e(csrf)}\">" + "".join(
        f"<input type=hidden name={_e(k)} value=\"{_e(v)}\">" for k, v in kw.items())


def _safe_href(url):
    return report._safe_href(url)


def _is_linkedin(url):
    return discover.is_never_fetch(url)


def is_new(row, today):
    """Arrived since yesterday: what «N nuevas desde ayer» counts and Decidir's «Nuevas» shows."""
    added, day = workflow.date(row.get("date_added")), workflow.date(today)
    return bool(added and day and (day - added).days <= 1)




CSS = """
/* WCAG 2.1 AA: text 4.5:1 (on-apply/on-consider over their fills too), control borders (--field) 3:1. */
:root{--bg:#f6f2e9;--fg:#1d2621;--muted:#55605a;--line:#ddd5c4;--field:#78806f;--card:#fffdf8;--chip:#e6efe8;
--apply:#2f6b4f;--on-apply:#ffffff;--consider:#9e5510;--on-consider:#ffffff;--bar:#2f6b4f;--track:#ebe5d6;--err:#b8401f}
@media (prefers-color-scheme:dark){:root{--bg:#0f1411;--fg:#e6ede8;--muted:#9aa8a0;--line:#26302a;--field:#66756b;
--card:#161d19;--chip:#1f2c24;--apply:#7fd1a6;--on-apply:#0f1411;--consider:#ffa257;--on-consider:#0f1411;
--bar:#7fd1a6;--track:#1b241f;--err:#ff6b52}}
/* Sizes in rem follow the browser's text size; on iPhone and iPad, Dynamic Type sets the root. */
@supports (font:-apple-system-body) and (-webkit-touch-callout:none){html{font:-apple-system-body}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);
font:1rem/1.45 var(--font-ui)}
.skip{position:absolute;left:-9999px;top:8px;z-index:20}.skip:focus{left:8px;background:var(--card);color:var(--bar);
padding:10px 14px;border:2px solid var(--bar);border-radius:7px}
a{color:var(--bar)}main a{min-height:44px;min-width:44px;display:inline-flex;align-items:center}.app{display:grid;grid-template-columns:190px 1fr;min-height:100vh}
nav.side{background:var(--card);border-right:1px solid var(--line);padding:14px 10px;display:flex;flex-direction:column;
position:sticky;top:0;height:100vh;overflow-y:auto}
.logo{font:700 1.125rem var(--font-ui);margin:0 6px 14px}
nav.side a,.mobile-tabs a{display:flex;justify-content:space-between;align-items:center;min-height:44px;padding:7px 9px;border-radius:7px;color:var(--fg);text-decoration:none;margin-bottom:1px}
nav.side a.on,.mobile-tabs a.on{background:var(--chip);color:var(--bar);font-weight:600}nav .n{font-size:.8125rem;color:var(--muted)}
nav.side a.add{justify-content:center;margin:0 0 12px;color:var(--bar)}
nav.side .foot{margin-top:auto;padding-top:18px;font-size:.9375rem;color:var(--muted)}nav.side .foot a{margin:8px 0 0}
.ico{display:inline-flex;align-items:center;gap:8px}.ico svg{width:1.125rem;height:1.125rem}
.topbar{display:none}
.row-link{display:flex;flex-direction:column;justify-content:center;min-height:56px;padding:8px 2px;border-top:1px solid var(--line);
color:var(--fg);text-decoration:none}.row-link:first-child{border-top:0}.row-link b{color:var(--bar)}
.seg{display:flex;gap:4px;margin:0 0 14px;padding:3px;background:var(--track);border-radius:10px}
.seg a{flex:1 1 auto;display:flex;align-items:center;justify-content:center;min-height:44px;padding:6px 10px;border-radius:8px;
color:var(--fg);text-decoration:none;font-weight:600;font-size:.9375rem;text-align:center;overflow-wrap:normal}
.seg a.on{background:var(--card);color:var(--bar)}
dialog.sheet{border:0;border-radius:14px;padding:14px 18px;width:min(560px,calc(100% - 32px));max-height:90vh;background:var(--card);color:var(--fg)}
dialog.sheet::backdrop{background:rgb(0 0 0 / .45)}
.sheet-head{display:flex;justify-content:space-between;align-items:center;gap:12px}.sheet-head h2{font:600 1.25rem var(--font-ui);margin:0}
main{padding:18px 22px;max-width:1200px;min-width:0;width:100%;overflow-wrap:anywhere}h1{font:600 1.5rem var(--font-ui);margin:0 0 2px}
.sub{color:var(--muted);margin:0 0 14px}h3{margin:0 0 8px;font-size:1.0625rem}
.card{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:12px;margin-bottom:10px;min-width:0;
display:grid;grid-template-columns:56px 1fr auto;gap:12px;align-items:start}
.score{width:52px;height:52px;border-radius:50%;display:flex;align-items:center;justify-content:center;font:700 1.125rem var(--font-ui)}
mark{background:var(--chip);color:var(--fg);border-bottom:2px solid var(--apply);padding:0 .1em}
.score.a{background:var(--apply);color:var(--on-apply)}.score.c{background:var(--consider);color:var(--on-consider)}.score.s{background:var(--muted);color:var(--card)}
.card h2{margin:0;font-size:1.0625rem;line-height:1.3}.ttl{font-weight:600;color:var(--fg);text-decoration:none}.ttl:hover{text-decoration:underline}
.co{color:var(--muted);font-size:.9375rem}
.chips{margin-top:4px;display:flex;gap:5px;flex-wrap:wrap}.chip{background:var(--chip);border-radius:20px;padding:0 8px;font-size:.8125rem}
.chip.new{color:var(--bar);font-weight:700}
.bars{margin-top:8px;display:grid;grid-template-columns:repeat(3,72px 1fr 34px);gap:2px 8px;font-size:.8125rem;color:var(--muted);align-items:center}
.bar{height:5px;background:var(--track);border-radius:3px;overflow:hidden;min-width:40px}.bar i{display:block;height:100%;background:var(--bar)}
td .bar{margin-top:4px}
.warm{color:var(--apply);font-size:.9375rem;margin-top:5px}
.btns{display:flex;flex-direction:column;gap:5px}
.btn,button{border:1px solid var(--field);background:var(--card);color:var(--fg);border-radius:7px;padding:5px 12px;
font:600 .9375rem var(--font-ui);cursor:pointer;white-space:nowrap;text-decoration:none;display:inline-flex;align-items:center;
justify-content:center;min-height:44px;min-width:44px}
.btn.p,button.p{background:var(--apply);border-color:var(--apply);color:var(--on-apply)}
.btn.t,button.t{background:var(--chip);border-color:var(--bar);color:var(--bar)}
button.link{border:0;background:none;padding:6px 0;color:var(--muted);font-weight:400}
summary{cursor:pointer;padding:.7rem 0;min-height:44px}
.apply-steps{display:flex;flex-wrap:wrap;gap:8px 24px;padding-left:24px;margin:12px 0}
.apply-steps a{display:inline-flex;align-items:center;min-height:44px}
.apply-steps [aria-current=step]{font-weight:700;color:var(--fg)}small,code{font-size:.9375rem}
details.stage-menu{margin-top:8px}details.stage-menu summary{color:var(--bar)}
.box{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:12px 14px;margin-bottom:10px}
.two{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px}
.kv{display:grid;grid-template-columns:140px 1fr;gap:3px 10px}
textarea,input,select{width:100%;border:1px solid var(--field);border-radius:7px;background:var(--bg);color:var(--fg);padding:6px 8px;font:1rem var(--font-ui);min-height:44px}
input[type=checkbox]{min-width:44px}
textarea{min-height:90px}textarea.tall{min-height:150px}label{display:block;font-weight:600;margin:10px 0 3px;font-size:.9375rem}
.hint{color:var(--muted);font-size:.9375rem;font-weight:400}.row{display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin-top:8px}
.grid3{display:grid;grid-template-columns:repeat(3,1fr);gap:0 10px}
.grid4{display:grid;grid-template-columns:repeat(4,1fr);gap:10px;margin-bottom:10px}
.stat{text-align:center;margin:0}.stat .big{font:700 1.625rem var(--font-ui)}
.flash{border-radius:7px;padding:7px 11px;margin:0 0 12px;border:1px solid var(--apply);color:var(--apply)}
.flash.err,.warn{border:1px solid var(--consider);color:var(--consider);border-radius:7px;padding:7px 11px;margin:0 0 12px}
.flash.err{border-color:var(--err);color:var(--err)}
table{border-collapse:collapse;width:100%;font-size:.9375rem;font-variant-numeric:tabular-nums}
td,th{padding:3px 6px;vertical-align:top;border-top:1px solid var(--line);text-align:left}
td.n{white-space:nowrap;text-align:right;width:70px}td.d{width:90px}.ev{color:var(--muted)}
ul{margin:4px 0 0;padding-left:18px}pre{white-space:pre-wrap;font:.9375rem/1.5 var(--font-ui);margin:0}
caption{text-align:left;font-weight:600;padding:8px 0}
.review-table{table-layout:auto}.review-table td,.review-table th{overflow-wrap:anywhere;white-space:normal;width:auto}
.review-table a{display:inline-flex;align-items:center;min-height:44px;min-width:44px}
@media(max-width:760px){.review-table,.review-table tbody,.review-table tr,.review-table td{display:block;width:100%}
.review-table thead{position:absolute;clip-path:inset(50%);width:1px;height:1px;overflow:hidden}
.review-table tr{padding:10px 0;border-top:1px solid var(--line)}
.review-table td{border:0;padding:4px 0;display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1.7fr);gap:12px}
.review-table td::before{content:attr(data-label);font-weight:600}.review-table td br{display:none}}
.tabs{display:flex;gap:6px;margin:0 0 10px;flex-wrap:wrap}
.drop{border:2px dashed var(--field);border-radius:10px;padding:16px;display:flex;flex-wrap:wrap;gap:10px;align-items:center;margin-bottom:10px}
.drop.over,.drop:focus-within{border-color:var(--bar);background:var(--chip)}.pick{cursor:pointer;display:inline-flex;align-items:center;min-height:44px}
.visually-hidden{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0);white-space:nowrap}.drop p{flex-basis:100%;margin:0}
.home{max-width:46rem}.say{font:1.25rem/1.4 var(--font-ui);margin:6px 0 16px}.figure .say{font-size:1.125rem;margin:4px 0 8px}
.eyebrow{margin:0;font-size:.8125rem;font-weight:600;letter-spacing:.04em;text-transform:uppercase;color:var(--muted)}
.hero{border-left:4px solid var(--apply)}.hero .big{font:700 1.625rem/1.2 var(--font-ui);margin:2px 0}.hero p{margin:0 0 10px}
.panels{background:var(--card);border:1px solid var(--line);border-radius:16px;padding:6px 16px 10px;margin-bottom:10px}
.panels section+section{margin-top:12px}.panels .eyebrow{padding:10px 0 4px}
.prow{display:flex;align-items:center;gap:10px;min-height:44px;color:var(--fg);text-decoration:none;border-top:1px solid var(--line)}
.panels .eyebrow+.prow{border-top:0}.prow:hover .plabel{text-decoration:underline}
.dot{flex:none;width:8px;height:8px;border-radius:50%;background:var(--bar)}.dot.consider{background:var(--consider)}.dot.idle{background:var(--field)}
.plabel{flex:1;min-width:0}.pval{font:500 .9375rem var(--font-mono);font-variant-numeric:tabular-nums}
@media (min-width:1000px){.home{max-width:72rem;display:grid;grid-template-columns:minmax(0,46rem) minmax(15rem,1fr);column-gap:32px;align-items:start}
.home>*{grid-column:1}.home>.panels{grid-column:2;grid-row:1/span 4}}
.weeks{display:flex;align-items:end;gap:6px;height:64px;margin:8px 0}.weeks span{flex:1;min-width:0;border-radius:3px 3px 0 0;background:var(--bar)}
.weeks span.empty{background:var(--track)}
.why{margin:4px 0 0;font-size:.9375rem}.ojo{color:var(--consider)}.gate{max-width:16rem}.gate .hint,.gate .warn{margin:0 0 6px}
.group{font-size:1.0625rem;margin:18px 0 8px}.done{display:flex;gap:8px;align-items:center;color:var(--apply);font-weight:600;margin:16px 0}
.decide.open{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1.15fr);gap:14px;align-items:start}
.decide.open .list{grid-column:1;grid-row:1}.decide.open .card{grid-template-columns:56px minmax(0,1fr)}
.decide.open .gate{grid-column:2;max-width:none}.decide.open .gate .btns{flex-direction:row;flex-wrap:wrap}
.case{grid-column:2;grid-row:1;position:sticky;top:14px;max-height:calc(100vh - 28px);overflow:auto;background:var(--card);
border:1px solid var(--line);border-radius:12px;padding:14px 16px}.case h2{font:600 1.375rem/1.25 var(--font-ui);margin:10px 0 2px}
.case .btns{flex-direction:row;flex-wrap:wrap;align-items:end;margin:8px 0 0}.case .btns label{flex-basis:100%;margin:0}
.case .actions{position:sticky;bottom:-14px;background:var(--card);border-top:1px solid var(--line);margin:12px 0 0;padding:10px 0 14px}
.case .actions .hint,.case .actions .warn{margin:0}.card .ttl{display:inline-flex;align-items:center;min-height:44px}.card h2{margin:-8px 0 -4px}
.case-dim{display:none}
.mobile-tabs{display:none}
.choices{display:flex;flex-wrap:wrap;gap:6px}.choices label{position:relative;margin:0;cursor:pointer}
.choices input{position:absolute;inset:0;opacity:0;width:100%;height:100%;min-height:0;margin:0;cursor:pointer}.choices span{display:block;min-height:44px;padding:10px 12px;border:1px solid var(--field);border-radius:18px;font-weight:400}
.sources .row-link{align-items:flex-start}
.choices input:checked+span{border-color:var(--bar);background:var(--chip);color:var(--bar)}
.choices input:focus-visible+span{outline:2px solid var(--bar);outline-offset:2px}
fieldset{min-width:0;border:0;padding:0;margin:14px 0}legend{font-weight:600;margin-bottom:8px}
.letter{border-left:4px solid var(--bar)}.letter h2{font:600 1.25rem/1.3 var(--font-ui);margin:0 0 12px}
.letter p{font:1rem/1.5 var(--font-ui)}
button,a,input,select,textarea{touch-action:manipulation}button:focus-visible,a:focus-visible,summary:focus-visible{outline:2px solid var(--bar);outline-offset:3px}
@media (max-width:760px){.app{display:block}nav.side{display:none}main{padding:14px 14px 90px}
.topbar{display:flex;align-items:center;gap:4px;position:sticky;top:0;z-index:10;background:var(--card);
border-bottom:1px solid var(--line);padding:2px 8px 2px 14px}.topbar .logo{margin:0 auto 0 0}
.topbar .icon{display:inline-flex;align-items:center;justify-content:center;width:44px;height:44px;color:var(--bar);border-radius:8px}
.topbar .icon[aria-current]{background:var(--chip)}
dialog.sheet{margin:auto 0 0;width:100%;max-width:100%;border-radius:14px 14px 0 0}
.mobile-tabs{display:grid;position:fixed;bottom:0;left:0;right:0;z-index:10;grid-template-columns:repeat(4,minmax(0,1fr));padding:5px 4px calc(5px + env(safe-area-inset-bottom));background:var(--card);border-top:1px solid var(--line)}
.mobile-tabs a{margin:0;min-height:48px;padding:12px 2px;text-align:center;display:block;font-size:.8125rem;white-space:nowrap}
.card{grid-template-columns:40px minmax(0,1fr);gap:8px}.score{width:40px;height:40px;font-size:1rem}
.btns{flex-direction:row;flex-wrap:wrap;grid-column:1/-1}.btn,button{white-space:normal}
.gate,.decide.open .gate{grid-column:1/-1;max-width:none}.decide.open{display:block}.decide.open .card{grid-template-columns:40px minmax(0,1fr)}
.case{position:fixed;left:0;right:0;bottom:0;top:auto;z-index:30;max-height:88vh;border-radius:14px 14px 0 0;
padding-bottom:calc(14px + env(safe-area-inset-bottom))}.case-dim{display:block;position:fixed;inset:0;z-index:25;background:rgb(0 0 0 / .45)}
p>a:only-child,h3>a:only-child,li>a:first-child{display:inline-flex;align-items:center;min-height:44px}
.two,.grid3,.grid4{grid-template-columns:minmax(0,1fr)}.bars{grid-template-columns:72px minmax(0,1fr) 34px}
.kv{grid-template-columns:100px minmax(0,1fr)}table{font-size:.8125rem;table-layout:fixed}td,th{padding:3px;overflow-wrap:anywhere}td.n{width:auto;white-space:normal}td.d{width:60px}.grid4{grid-template-columns:repeat(2,minmax(0,1fr))}}
"""

CSS += """
.groupby{display:flex;flex-wrap:wrap;gap:6px;align-items:center;margin:0 0 12px}.groupby .hint{margin-right:4px}
.groupby a{min-height:44px;padding:0 12px;border:1px solid var(--field);border-radius:18px;color:var(--fg);text-decoration:none;
font-size:.9375rem}.groupby a.on{border-color:var(--bar);background:var(--chip);color:var(--bar);font-weight:600}
.company{margin:0 0 10px}.cohead{font-size:1.0625rem;margin:14px 0 6px}
details.more{margin:-4px 0 10px}details.more>summary{color:var(--bar);font-weight:600}
.chip.same{color:var(--consider);font-weight:600}.samebox>summary{font-weight:600}
label.confirm{display:flex;align-items:center;gap:4px;font-weight:600;margin:0}label.confirm input{width:auto}

@font-face{font-family:"Space Grotesk";font-weight:300 700;font-display:swap;src:url(/assets/fonts/spacegrotesk-latin.woff2) format("woff2")}
@font-face{font-family:"JetBrains Mono";font-weight:300 700;font-display:swap;src:url(/assets/fonts/jetbrainsmono-normal-latin.woff2) format("woff2")}
:root{--font-ui:"Space Grotesk",-apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;
--font-mono:"JetBrains Mono",ui-monospace,SFMono-Regular,Menlo,monospace;--shadow:0 0 0 transparent}
@media (prefers-color-scheme:dark){:root{--shadow:0 12px 40px -16px rgb(0 0 0 / .65),inset 0 1px 0 rgb(150 180 255 / .06)}}
body{font-family:var(--font-ui);-webkit-font-smoothing:antialiased;line-height:1.55}
h1{font-weight:500;letter-spacing:-.02em}.case h2,.letter h2,.sheet-head h2{font-weight:500;letter-spacing:-.01em}
.logo{font-weight:600;letter-spacing:-.01em}
nav.side{background:var(--bg);border-right:1px solid var(--line)}
nav.side a.on,.mobile-tabs a.on{font-weight:500}
main{padding:24px 32px}
.card,.box,.case{border-radius:16px;box-shadow:var(--shadow)}
.btn,button{border-radius:10px;font-family:var(--font-ui);font-weight:500;background:transparent}
.btn.p,button.p{font-weight:600}
textarea,input,select{border-radius:10px;font-family:var(--font-ui);background:var(--card)}
select{-webkit-appearance:none;appearance:none;padding-right:34px;background-image:linear-gradient(45deg,transparent 50%,var(--muted) 50%),linear-gradient(135deg,var(--muted) 50%,transparent 50%);background-position:calc(100% - 18px) 50%,calc(100% - 13px) 50%;background-size:5px 5px;background-repeat:no-repeat}
.chip{border-radius:6px}
.score,.stat .big,.hero .big,.count,td.n,nav .n,.bars,.qticks{font-family:var(--font-mono);font-variant-numeric:tabular-nums}
.score{font-weight:600}.hero .big,.stat .big{font-weight:500;letter-spacing:-.02em}
.eyebrow,.qq{font-family:var(--font-mono);font-weight:500;letter-spacing:.09em}
.say,.letter p{letter-spacing:-.005em}
.hero{border-left:0;box-shadow:inset 3px 0 0 var(--apply),var(--shadow)}
.letter{border-left:0;box-shadow:inset 3px 0 0 var(--bar),var(--shadow)}
.seg{border-radius:999px}.seg a{border-radius:999px}
.groupby a,.choices span{border-radius:999px}
@media (max-width:760px){main{padding:14px 16px 90px}}
/* Pulido de pantallas: lists read from the left, steps are separate, checkboxes sit on their text's line. */
:root{color-scheme:light dark}
.row-link{align-items:flex-start;text-align:left}.row-link b{font-weight:600}
.apply-steps{list-style:none;padding:0;margin:12px 0;display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:8px;counter-reset:paso}
.apply-steps li{counter-increment:paso;min-width:0}
.apply-steps a{width:100%;justify-content:center;gap:8px;padding:6px 8px;border:1px solid var(--field);border-radius:10px;
color:var(--fg);text-decoration:none;font-size:.9375rem;text-align:center}
.apply-steps a::before{content:counter(paso);flex:none;display:inline-flex;align-items:center;justify-content:center;width:1.5rem;
height:1.5rem;border-radius:50%;background:var(--track);font:600 .8125rem var(--font-mono)}
.apply-steps [aria-current=step]{border-color:var(--bar);background:var(--chip);color:var(--bar);font-weight:700}
.apply-steps [aria-current=step]::before{background:var(--apply);color:var(--on-apply)}
label:has(>input[type=checkbox]){display:flex;align-items:center;gap:12px;min-height:44px;margin:10px 0;font-weight:400;cursor:pointer}
label:has(>input[type=checkbox]) input{flex:none;width:1.375rem;height:1.375rem;min-width:0;min-height:0;margin:0;padding:0;accent-color:var(--bar)}
label.confirm{font-weight:600}
.stage{margin-top:12px}.stage h3{margin:0 0 8px}.stage .row{margin:10px 0 0}.stage p{margin:0 0 8px}
main h2{margin:22px 0 10px;font-size:1.25rem}.box h2{margin-top:0}
.more-rows{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:10px;margin:14px 0 18px}
.more-rows .count{margin:0;color:var(--muted);font-family:var(--font-mono);font-variant-numeric:tabular-nums}
input[type=file]{padding:6px;color:var(--fg)}
input[type=file]::file-selector-button{margin-right:12px;min-height:44px;padding:5px 14px;border:1px solid var(--bar);
border-radius:10px;background:var(--chip);color:var(--bar);font:600 .9375rem var(--font-ui);cursor:pointer}
details.box>summary,.box>details>summary{font-weight:600}
.row>select,.row>input:not([type=checkbox]):not([type=radio]){min-width:0;flex:1 1 12rem}
@media (max-width:760px){.seg{gap:2px}.seg a{padding:6px 4px;font-size:.8125rem;white-space:nowrap;min-width:0}
.apply-steps a{flex-direction:column;gap:4px;line-height:1.25}}

/* Conversación: Hunter's lines on the left, the person's on the right, a view beside it when there is room. */
.conv{display:grid;grid-template-columns:minmax(0,1.5fr) minmax(0,1fr);gap:24px;align-items:start;max-width:76rem}
.chat{display:flex;flex-direction:column;gap:12px;min-width:0}.chat h1{margin:0}
.say-hunter{max-width:88%}.say-hunter .who{margin:0 0 2px;font-size:.8125rem;color:var(--muted)}
.say-hunter .say{margin:0;background:var(--card);border:1px solid var(--line);border-radius:16px;padding:10px 14px;font-size:1.0625rem}
.say-hunter .reply{background:var(--card);border:1px solid var(--line);border-radius:16px;padding:6px 14px}
.chat .say.me{align-self:flex-end;max-width:88%;margin:0}.chat .say.me p{margin:0;background:var(--chip);border-radius:16px;padding:8px 14px}
.chat .box,.chat .home{margin:0}.chat th{overflow-wrap:normal}.dcard p{margin:0 0 8px}
.dhead{display:flex;gap:12px;align-items:center;margin-bottom:8px}.dhead .score{flex:none}.dcard h2{margin:0;font:600 1.125rem/1.3 var(--font-ui)}
.dcard ul{margin:0 0 8px;padding-left:1.2rem}.dcard .drop{margin:0 0 8px}
.acts{display:flex;flex-wrap:wrap;gap:8px;align-items:flex-start}
.acts form{display:flex;flex-wrap:wrap;gap:8px;align-items:end;margin:0}.acts label{margin:0}.acts>form:has(>label){display:contents}.acts>form>label{flex-basis:100%}
.acts details[open]{flex-basis:100%}.acts details form{margin-top:8px}.acts input[type=date]{display:block;width:auto}
.acts summary{display:inline-flex;align-items:center;padding:5px 12px;border:1px solid var(--field);border-radius:10px;
font-weight:500;font-size:.9375rem;list-style:none}.acts summary::-webkit-details-marker{display:none}
.composer{position:sticky;bottom:0;background:var(--bg);padding:8px 0 10px;border-top:1px solid var(--line)}
.composer .row{margin-top:0;flex-wrap:nowrap}.composer .hint{margin:6px 0 0}
.panel{position:sticky;top:14px;min-width:0}.panel h2{margin:4px 0 8px}
.stage-row{display:grid;grid-template-columns:96px minmax(0,1fr) 28px;gap:8px;align-items:center;margin:6px 0;color:var(--muted)}
.stage-row .num{font-family:var(--font-mono);text-align:right;color:var(--fg)}
.timeline{list-style:none;padding:0;margin:0 0 8px}.timeline li{padding:8px 0;border-top:1px solid var(--line)}
.timeline li:first-child{border-top:0}.day{margin:10px 0 2px;font-size:.9375rem;color:var(--muted)}
@media (max-width:1000px){.conv{display:block}.panel{position:static;margin-top:18px}.chat .composer{bottom:60px}}
""" + quadrant.CSS

NEW_CHIP = "<span class=\"chip new\">NUEVA</span>"
APPLIED = {"Applied", "Submitted", "Offer"} | workflow.INTERVIEWS
PREFILL_BOX = ("<div class=box><h3>Mis datos</h3><p>Nombre, contacto, enlaces, autorización de trabajo "
               "y preaviso: Hunter los pone en tu CV al imprimirlo y la extensión de Chrome llena con ellos formularios "
               "de Greenhouse, Lever, Ashby, Workable, Workday, Teamtailor, BambooHR y Eightfold. Nunca pulsa Enviar.</p><a class=btn href=/prellenado>Abrir Mis datos</a></div>")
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
# and splash (the manifest app.py serves). Read from CSS's light palette so they cannot drift from it; light only,
# because a manifest holds one value of each.
_LIGHT = re.search(r":root\{([^}]*)\}", CSS).group(1)
PHONE_COLORS = {"background_color": re.search(r"--bg:(#[0-9a-f]{6})", _LIGHT).group(1),
                "theme_color": re.search(r"--bar:(#[0-9a-f]{6})", _LIGHT).group(1)}
# The icon Hunter shows in a browser tab, on a phone's home screen and in the install manifest; the files
# are served by app.py from icono.py's one drawing.
ICON_PATH = "/assets/icono/"
HEAD_ICONS = (f'<link rel=icon type=image/png sizes=32x32 href={ICON_PATH}pestana-32.png>'
              f'<link rel=icon type=image/png sizes=16x16 href={ICON_PATH}pestana-16.png>'
              f'<link rel=apple-touch-icon href={ICON_PATH}telefono-180.png>'
              f'<link rel=manifest href=/manifest.webmanifest><meta name=theme-color content="{PHONE_COLORS["theme_color"]}">')
# Four moments of the search; every other screen lives inside one of them (SECTION),
# behind ＋ (send a vacancy, a sheet) or behind ⚙︎ Ajustes. The home is the conversation; Proceso, Historial and
# Biblioteca are views beside it.
NAV = (("/", "Conversación"), ("/proceso", "Proceso"), ("/historial", "Historial"), ("/biblioteca", "Biblioteca"))
LIBRARY = (("/banco", "Historias"), ("/documentos", "Documentos"), ("/contactos", "Contactos"))
PROCESO = (("/en-curso", "En curso"), ("/decidir", "Decidir"), ("/embudo", "Tu semana"))
# Sections whose inner screens show a switcher: (aria label, links).
SUBVIEWS = {"/biblioteca": ("Biblioteca", LIBRARY), "/proceso": ("Proceso", PROCESO)}
SECTION = {"/embudo": "/proceso", "/decidir": "/proceso", "/en-curso": "/proceso", "/por-enviar": "/proceso",
           "/por-enviar/conocidos": "/proceso", "/banco": "/biblioteca", "/documentos": "/biblioteca", "/contactos": "/biblioteca",
           "/perfil": "/ajustes", "/fuentes": "/ajustes", "/fuentes/nueva": "/ajustes",
           "/fuentes/empresa": "/ajustes", "/prellenado": "/ajustes",
           "/comparar": "/ajustes", "/ajustes/claude": "/ajustes",
           "/ajustes/laboratorio": "/ajustes", "/ajustes/telefono": "/ajustes"}
SHEET_SCRIPT = """
document.querySelectorAll('[data-sheet]').forEach(link => link.addEventListener('click', event => {
  const sheet = document.getElementById(link.dataset.sheet);
  if (sheet && sheet.showModal) { event.preventDefault(); sheet.showModal(); }
}));
const closeCase = document.querySelector('[data-close-case]');
if (closeCase) {
  document.getElementById('caso').focus();
  document.addEventListener('keydown', event => {
    if (event.key === 'Escape' && !document.querySelector('dialog[open]')) location.href = closeCase.href;
  });
}
"""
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
