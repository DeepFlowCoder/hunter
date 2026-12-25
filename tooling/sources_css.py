"""Fuentes › «Más fuentes»: the source rows and the back link of a source's page. Appended to `ui_base.CSS`; it uses
only that sheet's tokens."""

CSS = """
.srow{display:flex;align-items:center;gap:var(--sp-3);min-height:56px;padding:var(--sp-2) 0;border-top:1px solid var(--line);color:var(--fg);text-decoration:none}
.srow:first-child{border-top:0}.srow:hover{background:var(--sunken)}
.srow-t{display:flex;flex:1 1 auto;flex-direction:column;min-width:0}.srow-t .hint{margin:0}
.srow .chip{flex:none;white-space:nowrap}
.srow-go{flex:none;color:var(--muted);font-size:var(--t-lg)}
"""
