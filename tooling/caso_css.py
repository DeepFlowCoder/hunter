"""The sheet of the activation screen «El caso, listo» (caso_ui.Views.pantalla). Appended to `ui_base.CSS`; it uses only
that sheet's tokens."""

CSS = """
.caso-title{display:flex;flex-wrap:wrap;align-items:center;gap:var(--sp-2) var(--sp-3)}.caso-title .chip{font-size:var(--t-xs)}
.caso-form{display:flex;flex-direction:column;gap:var(--sp-3)}.caso-form fieldset{margin:0}
.caso-form label.row{flex-wrap:nowrap;align-items:center}.caso-form label.row input[type=radio]{flex:none}
/* ui_base's field rule outranks a max-width, so the flex basis of the field in its sentence sizes it. */
.caso-cap{display:flex;flex-wrap:wrap;align-items:center;gap:var(--sp-2);margin:0;font-weight:400}
.caso-cap input[type=number]{flex:0 0 5rem;width:5rem;min-width:0}
.caso-consent{margin:0;padding:var(--sp-3) 0 0;border-top:1px solid var(--line)}
.caso-consent ul{margin:0 0 var(--sp-2);padding:0 0 0 var(--sp-4)}.caso-consent li{margin:0 0 var(--sp-1)}
.caso-stop{margin:var(--sp-2) 0 0;display:flex;flex-wrap:wrap;align-items:center;gap:var(--sp-2)}
details.caso-steps>summary{display:flex;align-items:center;min-height:44px;color:var(--bar);font-weight:600}
"""
