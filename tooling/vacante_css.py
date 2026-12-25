"""The sheet of a role's page panel (vacante_panel). Appended to `ui_base.CSS`, whose file sits at its line cap; it uses
only that sheet's tokens."""

CSS = """
.vpanel{background:var(--card);border:1px solid var(--line);border-radius:var(--r-3);padding:0 var(--sp-4);margin-bottom:var(--sp-3)}
.vpanel>details{border-top:1px solid var(--line)}.vpanel>details:first-child{border-top:0}
.vpanel>details>summary{font-weight:600;display:flex;flex-wrap:wrap;align-items:center;gap:0 var(--sp-2)}
.vpanel>details[open]>summary{padding-bottom:var(--sp-2)}.vpanel>details>:not(summary){margin-bottom:var(--sp-3)}
.vpanel .vsub{border-top:1px solid var(--line)}.vpanel .vsub>summary{font-weight:600;font-size:var(--t-sm)}
.vpanel>details>summary::before{content:"▸";color:var(--muted);flex:none;width:1em}.vpanel>details[open]>summary::before{content:"▾"}
.vpanel>details>summary::-webkit-details-marker{display:none}.vpanel>details>summary{list-style:none}
.vpanel .vsub>summary{list-style:none}.vpanel .vsub>summary::-webkit-details-marker{display:none}.vpanel .vsub>summary::before{content:"▸";color:var(--muted);margin-right:var(--sp-2)}.vpanel .vsub[open]>summary::before{content:"▾"}
.vsum-why,.vpanel summary .ojo{font-weight:400}.vsum-src{font:var(--type-meta);color:var(--muted);font-weight:400}
"""
