"""En curso's groups by next step: the folded «Esperando respuesta» group and the list of the roles to prepare that
sits in their one case. Appended to `ui_base.CSS`; it uses only that sheet's tokens."""

CSS = """
details.espera>summary{display:list-item;list-style-position:inside;min-height:44px;box-sizing:border-box;padding:var(--sp-4) var(--sp-4) var(--sp-3);font:var(--type-group);color:var(--fg);cursor:pointer}
details.espera>summary:focus-visible{outline:2px solid var(--bar);outline-offset:2px}
.rows+details.espera,.rows+.cohead{margin-top:var(--sp-2)}
ul.por-preparar{margin:0;padding:0;list-style:none}
ul.por-preparar a{display:flex;align-items:center;min-height:44px;color:var(--fg);overflow-wrap:anywhere}
.paso+details.fold{margin:0 0 var(--sp-2)}
@media (max-width:720px){details.espera>summary,.cohead{padding-left:0;padding-right:0}}
"""
