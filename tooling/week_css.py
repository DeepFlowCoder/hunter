"""The sheet of the week and event screens: Tu semana's week stepper and weekly columns, Historial's event book,
Por enviar's compact rows and Decidir's «Sin descripción» rows with their paste sheet. Appended to `ui_base.CSS`; it
uses only that sheet's tokens. The event book's row rules sit under `.book`: everywhere else `.ev` is `ui_base`'s muted
note or quote, and a bare `.ev` row rule would draw each of those as a two-column grid."""

CSS = """
.stepper{display:flex;align-items:center;gap:var(--sp-1);font:500 var(--t-sm)/1.2 var(--font-ui);white-space:nowrap}
.stepper a,.stepper .off{display:inline-flex;align-items:center;min-height:44px;padding:0 var(--sp-2);border-radius:var(--r-1);text-decoration:none}
.stepper a:hover{background:var(--chip)}.stepper b{font-weight:600;padding:0 var(--sp-1)}.stepper .off{color:var(--muted);opacity:.6}
.weeks{display:grid;grid-template-columns:repeat(8,minmax(0,1fr));gap:var(--sp-2);align-items:end;margin:var(--sp-3) 0 0;padding:0;list-style:none}
.wk{display:flex;flex-direction:column;align-items:center;gap:var(--sp-1);font-size:var(--t-xs);color:var(--muted);font-variant-numeric:tabular-nums}
.wk-n{font-weight:600;color:var(--fg)}.wk-whole{display:flex;align-items:flex-end;width:100%;max-width:40px;height:96px}
.wk-whole span{display:flex;align-items:flex-end;width:100%;background:var(--track);border-radius:var(--r-1);overflow:hidden}
.wk-whole i{display:block;width:100%;background:var(--bar)}
.weeks-axis{display:grid;grid-template-columns:repeat(8,minmax(0,1fr));gap:var(--sp-2);margin:var(--sp-1) 0 0;font-size:var(--t-xs);color:var(--muted);text-align:center}
.weeks-axis b{color:var(--fg);font-weight:600}
.legend{display:flex;flex-wrap:wrap;gap:var(--sp-1) var(--sp-4);margin:var(--sp-3) 0 0;font-size:var(--t-sm);color:var(--muted)}
.legend span{display:inline-flex;align-items:center;gap:var(--sp-2)}.legend i{width:12px;height:12px;border-radius:var(--r-1);background:var(--track)}.legend i.on{background:var(--bar)}
.lane{display:grid;grid-template-columns:minmax(0,1.2fr) minmax(0,1fr) minmax(0,1.2fr);gap:var(--sp-3);align-items:center;padding:var(--sp-2) 0;border-top:1px solid var(--line)}
.lane:first-of-type{border-top:0}.lane .bar{margin:0}
.book{background:var(--card);border:1px solid var(--line);border-radius:var(--r-3);margin:0 0 var(--sp-3);overflow:hidden}
.book .ev{display:grid;grid-template-columns:4rem minmax(0,1fr);gap:var(--sp-3);align-items:baseline;min-height:44px;padding:var(--sp-2) var(--sp-4);border-top:1px solid var(--line);color:var(--fg);text-decoration:none}
.book .ev:first-child{border-top:0}.book .ev:hover{background:var(--sunken)}.book .ev time{color:var(--muted);font-size:var(--t-sm);font-variant-numeric:tabular-nums}
.book .ev span span{color:var(--muted)}
.po-row{display:grid;grid-template-columns:44px minmax(0,1fr) auto;gap:var(--sp-3);align-items:center;min-height:68px;padding:var(--sp-3) 0;border-top:1px solid var(--line)}
.po-main{min-width:0}.po-main a{display:block;min-height:0;color:var(--fg);font-weight:600;text-decoration:none}.po-main a:hover{text-decoration:underline}
.po-main p{margin:0;font-size:var(--t-sm);color:var(--muted)}.po-more{margin:0 0 var(--sp-2) var(--sp-7)}
.pd-row{display:flex;align-items:center;gap:var(--sp-3);min-height:68px;padding:var(--sp-2) var(--sp-4);border-top:1px solid var(--line)}
.pd-row.on{background:var(--card);box-shadow:inset 3px 0 0 var(--bar)}.pd-pick{flex:1 1 auto;min-width:0;display:block;color:var(--fg);text-decoration:none}
.pd-pick b{display:block;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.pd-pick>span{display:block;font-size:var(--t-sm);color:var(--muted)}
main details.tap p a:not(.btn){white-space:normal}
.paste{margin:0 0 var(--sp-3);padding:var(--sp-3) var(--sp-4);border-top:1px solid var(--line);background:var(--card)}
@media (max-width:760px){.lane{grid-template-columns:minmax(0,1fr) minmax(0,1fr)}.lane .bar{grid-column:1/-1}
.po-row{grid-template-columns:44px minmax(0,1fr)}.po-row>.po-go{grid-column:2}.po-more{margin-left:0}.book .ev{grid-template-columns:3.5rem minmax(0,1fr)}
.stepper{flex-wrap:wrap}}
"""
