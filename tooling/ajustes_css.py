"""The sheet of Perfil y Ajustes: Lo que busco's summary card, the profile conversation's notes list, Claude y gastos's
consent table and daily cap, Fuentes' «Más fuentes» rows and Comparar's table. Appended to `ui_base.CSS`; it uses only
that sheet's tokens."""

CSS = """
.resumen{padding:0 var(--sp-4)}.prof-row{padding:var(--sp-3) 0;border-top:1px solid var(--line)}.prof-row:first-child{border-top:0}
.prof-h{display:grid;grid-template-columns:minmax(0,12rem) minmax(0,1fr);gap:var(--sp-3);align-items:start}
.prof-h h3{margin:0;font:var(--type-group)}.prof-v{min-width:0;overflow-wrap:anywhere}.prof-v ul{margin:0;padding:0;list-style:none}
.prof-e{margin:var(--sp-1) 0 0}.prof-e>summary{display:inline-flex;align-items:center;min-height:44px;color:var(--bar);font-weight:600}
@media (max-width:760px){.prof-h{grid-template-columns:minmax(0,1fr);gap:var(--sp-1)}}
.notas{list-style:none;margin:0;padding:0}.nota{padding:var(--sp-3) 0;border-top:1px solid var(--line)}.nota:first-child{border-top:0}
.nota-text{margin:0;white-space:pre-wrap;overflow-wrap:anywhere}.nota .hint{margin:var(--sp-1) 0 0}
.nota-acts{display:flex;flex-wrap:wrap;align-items:center;column-gap:var(--sp-4)}
.nota-acts details{margin:0}.nota-acts details[open]{flex-basis:100%}
.nota-acts summary{display:inline-flex;align-items:center;min-height:44px;color:var(--muted);font-size:var(--t-sm)}
.nota-acts .borrar[open]{display:flex;flex-wrap:wrap;align-items:center;gap:var(--sp-2)}.nota-acts .borrar>form{margin:0}
.consent{margin:var(--sp-2) 0 0;color:var(--muted);font-size:var(--t-sm)}.consent b{color:var(--fg);font-weight:600}
/* Each row is its own grid: the state column takes a fixed width, so cost and state line up from row to row. */
.mfoot{align-items:center}.mhead{grid-template-columns:minmax(0,3fr) minmax(0,2fr) 9rem 9rem}.mstate{display:flex;align-items:flex-start}
@media (max-width:640px){.mhead{grid-template-columns:minmax(0,1fr) 8rem}.mstate{grid-column:1/3}}
/* JetBrains Mono draws a space as wide as a figure, so «< 1 ¢» spreads over five cells: a cost draws its spaces narrower. */
.mcost,.opt-c{word-spacing:-.35em}.mcost .hint{word-spacing:normal}
.cap{margin:0 0 var(--sp-4);padding:0 0 var(--sp-3);border-bottom:1px solid var(--line)}.cap p{margin:0 0 var(--sp-2)}
.cap form{margin:0 0 var(--sp-2)}.cap button[aria-pressed=true]{background:var(--bar);color:var(--card)}
/* ui_base's field rule (main :is(input…)) outranks a max-width here; the row's flex basis sizes the field instead.
   On a phone the label takes its own line, so the field and Guardar stay side by side. */
.cap form.row>input[type=number]{flex:0 1 9rem}@media (max-width:640px){.cap form.row>label{flex-basis:100%}}
.srow{border-top:1px solid var(--line)}.srow:first-child{border-top:0}
.srow>summary{display:flex;align-items:center;justify-content:space-between;gap:var(--sp-3);min-height:52px;list-style:none}
.srow>summary::-webkit-details-marker{display:none}.srow-body{padding:0 0 var(--sp-3)}
.review-table td{overflow-wrap:break-word;word-break:normal}
.review-table td[data-label=Decisión],.review-table td[data-label=Actual],.review-table td[data-label=Evaluación]{white-space:nowrap}
"""
