"""How Proceso and Historial arrange what they show: two choices kept in the same private file as the window
of «Misma empresa» (grouping.STATE_PATH), so no new data path exists to export, package or isolate.

Proceso lists what is in motion by urgency or by stage; Historial lists what happened by role or by week.
An unknown or missing value reads as the first option of each.
"""
try:
    import grouping
    import state_file
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling import grouping, state_file

PROCESO_ORDEN = (("urgencia", "Por urgencia: primero lo que te toca"), ("etapa", "Por etapa: una columna por etapa"))
HISTORIAL_AGRUPAR = (("vacante", "Por vacante: una línea por vacante"), ("semana", "Por semana: un bloque por semana"))


def _read(name, options, path=None):
    try:
        value = grouping.read_state(path).get(name)
    except state_file.Unreadable:
        return options[0][0]
    return value if value in dict(options) else options[0][0]


def proceso_orden(path=None):
    return _read("proceso_orden", PROCESO_ORDEN, path)


def historial_agrupar(path=None):
    return _read("historial_agrupar", HISTORIAL_AGRUPAR, path)


def save(orden, agrupar, path=None):
    if orden not in dict(PROCESO_ORDEN) or agrupar not in dict(HISTORIAL_AGRUPAR):
        raise ValueError("Elige una de las opciones de la lista.")
    grouping.write_state({"proceso_orden": orden, "historial_agrupar": agrupar}, path)
