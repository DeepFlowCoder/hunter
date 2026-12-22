"""The cleaning every text that leaves for a model goes through (agente.scrub, agente.omit_typed). Synthetic text only."""
from tooling import agente


def test_the_persons_own_name_links_and_phones_never_leave_even_with_no_contacts_export():
    names = agente.name_pattern([], own=["Renata Prueba", "Renata"])
    text = agente.scrub("Renata Prueba vive cerca; Renata escribe a x@y.mx, +52 55 1234 5678, www.ejemplo.mx/renata", names)
    assert text == "una persona vive cerca; una persona escribe a [correo omitido], [teléfono omitido], [enlace omitido]"
    assert agente.scrub("Sueldo 70,000 MXN, rango 100000 - 120000") == "Sueldo 70,000 MXN, rango 100000 - 120000"


def test_a_contacts_full_name_is_replaced_and_a_single_common_word_is_never_taken_for_a_person():
    names = agente.name_pattern(["Pedro Salas", "Marta Ibarra", "Luz"])
    assert agente.scrub("Habla con pedro salas y con Marta Ibarra; luz de día", names) == (
        "Habla con una persona y con una persona; luz de día")


def test_free_text_keeps_only_the_fragments_whose_every_word_is_recognised():
    """Policy: a name nobody saved cannot be found, so a fragment is kept only when each of its words is recognised,
    whatever its case; the answer is partial, never a quote on a guess."""
    text = ("Hablé con Roberta Quiñones sobre el puesto. Revisa la lista de empresas. Te reporta octavio.\n"
            "ALBA confirmó la entrevista. Hoy es lunes en Monterrey.")
    out, dropped = agente.omit_typed(text)
    assert dropped == 3
    assert out == (f"{agente.OMITTED} Revisa la lista de empresas. {agente.OMITTED}\n{agente.OMITTED} Hoy es lunes en Monterrey.")
    assert agente.omit_typed("Hay que revisar la lista. Las herramientas son Python y SQL.") == (
        f"Hay que revisar la lista. {agente.OMITTED}", 1)


def test_a_name_that_only_looks_like_a_common_word_is_omitted_at_the_start_of_a_fragment():
    """Intent: omit what cannot be verified safe: «Fernando» ends like a gerund, «Asunción» like a noun."""
    for name in ("Fernando confirmó la entrevista", "Asunción confirmó la entrevista", "Soledad confirmó la entrevista"):
        assert agente.omit_typed(name) == (agente.OMITTED, 1)
    assert agente.omit_typed("Hay que revisar la entrevista") == ("Hay que revisar la entrevista", 0)
