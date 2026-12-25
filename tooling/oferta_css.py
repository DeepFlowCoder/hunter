"""The sheet of /oferta's terms table, days-to-reply figure and ask form. Appended to `ui_base.CSS`, whose file sits at
its line cap; it uses only that sheet's tokens. Every page gets this sheet, so each selector names a class only /oferta
draws: a shared piece such as `.box .datum` would change every screen that shows one."""

CSS = """
.terms{width:100%;border-collapse:collapse;margin:var(--sp-3) 0}
.terms th,.terms td{padding:var(--sp-2) var(--sp-3) var(--sp-2) 0;text-align:left;vertical-align:baseline;border-bottom:1px solid var(--line)}
.terms th{font:500 var(--t-xs)/1.3 var(--font-ui);color:var(--muted)}
.terms td:last-child,.terms th:last-child{text-align:right;padding-right:0;font-variant-numeric:tabular-nums}
.offer-reply{margin:var(--sp-3) 0 var(--sp-4)}
.ask-line{margin:var(--sp-2) 0;color:var(--fg);font-variant-numeric:tabular-nums}
.ask-line:empty{display:none}
"""
