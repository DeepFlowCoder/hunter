"""How Historial arranges what it shows, kept in the same private file as the window of «Misma empresa»
(grouping.STATE_PATH), so no new data path exists to export, package or isolate.

Historial lists what happened by role or by week. An unknown or missing value reads as the first option.
"""
try:
    import grouping
    import state_file
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling import grouping, state_file

HISTORIAL_AGRUPAR = (("vacante", "Por vacante: una línea por vacante"), ("semana", "Por semana: un bloque por semana"))


def _read(name, options, path=None):
    try:
        value = grouping.read_state(path).get(name)
    except state_file.Unreadable:
        return options[0][0]
    return value if value in dict(options) else options[0][0]


def historial_agrupar(path=None):
    return _read("historial_agrupar", HISTORIAL_AGRUPAR, path)


def save(agrupar, path=None):
    if agrupar not in dict(HISTORIAL_AGRUPAR):
        raise ValueError("Elige una de las opciones de la lista.")
    grouping.write_state({"historial_agrupar": agrupar}, path)
