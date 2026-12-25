"""The sheet of a role's page panel (vacante_html). Appended to `ui_base.CSS`, whose file sits at its line cap; it uses
only that sheet's tokens."""

# The marker has a fixed width at both levels so every fold's title starts at the same x, and the first fold's summary
# wraps inside its own `.vsum` so a second line on the phone starts under the score, not under the marker.
CSS = """
.vpanel{background:var(--card);border:1px solid var(--line);border-radius:var(--r-3);padding:0 var(--sp-4);margin-bottom:var(--sp-3)}
.vpanel>details{border-top:1px solid var(--line)}.vpanel>details:first-child{border-top:0}.vpanel .vsub{border-top:1px solid var(--line)}
.vpanel>details>summary,.vpanel .vsub>summary{font-weight:600;display:flex;align-items:baseline;gap:var(--sp-2);list-style:none}
.vpanel>details>summary::-webkit-details-marker,.vpanel .vsub>summary::-webkit-details-marker{display:none}
.vpanel>details>summary::before,.vpanel .vsub>summary::before{content:"▸";color:var(--muted);flex:none;width:var(--sp-4)}
.vpanel>details[open]>summary::before,.vpanel .vsub[open]>summary::before{content:"▾"}.vpanel .vsub>summary{font-size:var(--t-sm)}
.vpanel>details[open]>summary{padding-bottom:var(--sp-2)}.vpanel>details>:not(summary){margin-bottom:var(--sp-3)}
.vsum{display:flex;flex-wrap:wrap;align-items:baseline;gap:0 var(--sp-2)}.vsum-why,.vsum .ojo{font-weight:400}
.vsum-src{font:var(--type-meta);color:var(--muted)}
"""
