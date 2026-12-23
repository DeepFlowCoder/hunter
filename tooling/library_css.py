"""The sheet of the library screens: Contactos' company rows and groups, Historias' story rows and theme chips, the
sheets that hold a form, and the Biblioteca's shelves as single links. Appended to `ui_base.CSS`; it uses only that
sheet's tokens."""

CSS = """
.cx{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:0 var(--sp-3);border-top:1px solid var(--line)}
.cx>details>summary{display:grid;grid-template-columns:minmax(0,1.3fr) minmax(0,1fr) auto;gap:var(--sp-3);align-items:center;min-height:68px;padding:var(--sp-2) 0;list-style:none}
.cx>details>summary::-webkit-details-marker,.sr>summary::-webkit-details-marker{display:none}
.cx-main{display:flex;flex-direction:column;min-width:0}.cx-main b{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.cx-main span,.cx-who{color:var(--muted);font-size:var(--t-sm);min-width:0}
.cx-act{display:flex;align-items:center;height:68px}
.cx-more{padding:0 0 var(--sp-3);font-size:var(--t-sm)}.cx-more h3{font:var(--type-group);margin:var(--sp-2) 0 var(--sp-1)}
.cx-more ul{margin:0 0 var(--sp-2);padding-left:var(--sp-4)}
.groupline{font:var(--type-group);margin:var(--sp-5) 0 var(--sp-1)}
.cover{display:flex;flex-wrap:wrap;gap:var(--sp-1) var(--sp-2);margin:0 0 var(--sp-4);padding:0;list-style:none}
.cover b{font-weight:600;font-variant-numeric:tabular-nums}
.chip.dim{position:relative;background:transparent;border:1px dashed var(--field);color:var(--muted);text-decoration:none}
.chip.dim::after{content:"";position:absolute;inset:min(0px,calc(50% - 22px)) 0}
.chip.dim:hover{color:var(--bar);border-color:var(--bar)}
.sr{border-top:1px solid var(--line)}
.sr>summary{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:var(--sp-1) var(--sp-3);align-items:center;min-height:68px;padding:var(--sp-2) 0;list-style:none}
.sr-main{display:flex;flex-direction:column;gap:var(--sp-1);min-width:0}.sr-main b{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.sr-meta{display:flex;flex-wrap:wrap;align-items:center;gap:var(--sp-1) var(--sp-2);font-size:var(--t-sm);color:var(--muted)}
.sr-body{padding:0 0 var(--sp-3)}
dialog.sheet[open]:not(:modal){position:static;width:auto;max-height:none;margin:0 0 var(--sp-4);border:1px solid var(--line)}
a.shelf{color:var(--fg);text-decoration:none}a.shelf:hover{background:var(--sunken)}
.shelf-answer{font:var(--type-body);font-weight:600}.shelf-go{margin-top:auto;color:var(--bar);font-size:var(--t-sm);font-weight:600}
.ag-row{display:flex;flex-wrap:wrap;align-items:center;gap:var(--sp-2);margin:0}.ag-row b{font-weight:600}
.ag-row input,.ag-row select{flex:0 1 9rem;min-width:0}.ag-row select{flex-basis:12rem}
.head-line{display:flex;flex-wrap:wrap;justify-content:space-between;align-items:end;gap:var(--sp-3) var(--sp-5);margin:0 0 var(--sp-3)}
.timer{display:flex;align-items:center;gap:var(--sp-4);margin:var(--sp-4) 0}.timer .count{margin:0}
details.gate{margin:var(--sp-3) 0}details.gate>summary{display:inline-flex;align-items:center;min-height:44px;padding:0 var(--sp-4);border:1px solid var(--bar);border-radius:var(--r-2);background:var(--chip);color:var(--bar);font-weight:600;list-style:none}
details.gate[open]>summary{margin-bottom:var(--sp-3)}
@media (max-width:760px){.cx{grid-template-columns:minmax(0,1fr)}.cx>details>summary{grid-template-columns:minmax(0,1fr) auto}
.cx-who{grid-column:1/-1;order:3}.cx-act{height:auto;padding:0 0 var(--sp-2)}}
"""
