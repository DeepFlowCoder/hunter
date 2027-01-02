"""How Historial arranges what it shows, kept in the same private file as the window of «Misma empresa»
(grouping.STATE_PATH), so no new data path exists to export, package or isolate.

Historial lists what happened by role or by week. An unknown or missing value reads as the first option.
"""
from tooling import grouping, state_file

HISTORIAL_AGRUPAR = (("vacante", "Por vacante: una línea por vacante"), ("semana", "Por semana: un bloque por semana"))


def _known(value, options):
    """`value` when it is one of the options, else the first. An imported file may hold a list or an object, which
    cannot be looked up in a dict, so only a string is compared."""
    return value if isinstance(value, str) and value in dict(options) else options[0][0]


def _read(name, options, path=None):
    try:
        value = grouping.read_state(path).get(name)
    except state_file.Unreadable:
        return options[0][0]
    return _known(value, options)


def historial_agrupar(path=None):
    return _read("historial_agrupar", HISTORIAL_AGRUPAR, path)


def save(agrupar, path=None):
    if agrupar not in dict(HISTORIAL_AGRUPAR):
        raise ValueError("Elige una de las opciones de la lista.")
    grouping.write_state({"historial_agrupar": agrupar}, path)


# Panorama (the home's funnel of points): what «Ver» changes, where Hunter opens and the trail of a recent change. The
# first option of each is the default, the approved one.
PANORAMA_VER = {
    "color": (("estado", "Estado"), ("encaje", "Encaje")),
    "forma": (("origen", "Origen"), ("tipo", "Tipo de puesto"), ("igual", "Igual")),
    "agrupar": (("juntas", "Juntas"), ("tipo", "Por tipo de puesto"), ("origen", "Por origen")),
    "etiqueta": (("empresa", "Empresa"), ("puntaje", "Puntaje"), ("dias", "Días"), ("nada", "Ninguna")),
}
PANORAMA_ABRE = (("panorama", "Panorama: ves toda la búsqueda"), ("mazo", "El mazo: decides la de hoy"))
PANORAMA_COMETA = (("estela", "Estela"), ("meteoro", "Meteoro"), ("chispa", "Chispa"))


def panorama_ver(path=None):
    """{color, forma, agrupar, etiqueta}: the saved choice of each, the default where one is missing or unknown."""
    try:
        saved = grouping.read_state(path).get("panorama_ver")
    except state_file.Unreadable:
        saved = None
    saved = saved if isinstance(saved, dict) else {}
    return {name: _known(saved.get(name), options) for name, options in PANORAMA_VER.items()}


def save_panorama_ver(values, path=None):
    """Save «Ver»: each of the four must be one of its options."""
    for name, options in PANORAMA_VER.items():
        if values.get(name) not in dict(options):
            raise ValueError("Elige una de las opciones de cada lista.")
    grouping.write_state({"panorama_ver": {name: values[name] for name in PANORAMA_VER}}, path)


def panorama_abre(path=None):
    return _read("panorama_abre", PANORAMA_ABRE, path)


def panorama_cometa(path=None):
    return _read("panorama_cometa", PANORAMA_COMETA, path)


def aviso_fila(path=None):
    """Whether Hunter posts a Mac notice when it stops filling or writing (on unless the person turned it off)."""
    try:
        return grouping.read_state(path).get("aviso_fila") is not False
    except state_file.Unreadable:
        return True


def save_aviso_fila(on, path=None):
    grouping.write_state({"aviso_fila": bool(on)}, path)


def save_settings(agrupar, abre=None, path=None):
    """Ajustes' «Guardar»: Historial's grouping and, when the form has it, where Hunter opens, validated together and
    written in one update so a refusal leaves neither half saved."""
    if agrupar not in dict(HISTORIAL_AGRUPAR) or (abre is not None and abre not in dict(PANORAMA_ABRE)):
        raise ValueError("Elige una de las opciones de la lista.")
    changes = {"historial_agrupar": agrupar}
    if abre is not None:
        changes["panorama_abre"] = abre
    grouping.write_state(changes, path)
