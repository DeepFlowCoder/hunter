"""Sheet of «Lo que Hunter sabe de ti» (compact note rows, the missing-topics notice) and of «Tu perfil público» (its
three facts). Appended to `ui_base.CSS`; it uses only that sheet's tokens, and ui_base is already at the file-length cap."""

CSS = """
.notas{list-style:none;margin:0 0 var(--sp-5);padding:0}
/* ui_base caps every li at the reading measure; a row of columns spans the page. */
main .notas>.nota{max-width:none}
.nota{display:grid;grid-template-columns:11rem minmax(0,1fr) auto auto;gap:var(--sp-1) var(--sp-3);align-items:start;
padding:var(--sp-3) 0;border-top:1px solid var(--line)}
.nota-tema{font-size:var(--t-sm);padding-top:var(--sp-2)}
.nota-cuerpo{min-width:0;padding-top:var(--sp-2)}.nota-cuerpo p{margin:0}.nota-text{white-space:pre-wrap;overflow-wrap:anywhere}
.nota details{min-width:0}.nota details[open]{grid-column:1/-1}.nota details>span{display:block;margin:var(--sp-1) 0}
.faltan{display:flex;flex-wrap:wrap;align-items:center;gap:var(--sp-1) var(--sp-3);margin:0 0 var(--sp-4);padding:var(--sp-3) var(--sp-4);
background:var(--chip);border-radius:var(--r-2)}.faltan p{margin:0;flex:1 1 16rem}
.hechos{display:grid;grid-template-columns:max-content minmax(0,1fr);gap:var(--sp-2) var(--sp-4);margin:0 0 var(--sp-5);padding:var(--sp-4);
background:var(--card);border:1px solid var(--line);border-radius:var(--r-3)}
.hechos dt{font-weight:600;font-size:var(--t-sm)}.hechos dd{margin:0;min-width:0;overflow-wrap:anywhere}
@media (max-width:760px){.nota{grid-template-columns:auto auto 1fr}.nota-tema,.nota-cuerpo{grid-column:1/-1;padding-top:0}
.hechos{grid-template-columns:minmax(0,1fr);gap:var(--sp-1)}.hechos dd{margin:0 0 var(--sp-2)}}
"""
