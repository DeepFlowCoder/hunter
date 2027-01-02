"""«¿La enviaste?»: whether the person pressed the send button of a role's form in Hunter's window, so the role asks.

One signal for every screen that asks it (Preparando's rows, the role's case). For a system whose send button Hunter measures
(`envio_auto.SYSTEMS`) it is the click `envio_ui.medida` keeps on record; for any other system it is the press of the window
button that opened the form (`formulario_ui.Views.visits`, bound to the visit of Hunter that pressed). Opening or closing a
window never asks by itself, and nothing here sends or presses anything.
"""
from tooling import envio_auto, prefill


def asks(row, visits, visit):
    """True when the person pressed the send button themselves (or, for a system Hunter does not measure, opened its form
    from their own press) and has not answered yet."""
    try:
        system = prefill.route(prefill.apply_url(row))[0]
    except (ValueError, OSError):
        system = ""
    if system in envio_auto.SYSTEMS:
        return envio_auto.uncertain(row["key"])
    return bool(visit) and (visits or {}).get(row["key"]) == visit
