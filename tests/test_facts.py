"""The facts Hunter may still send from free text that can name people (tooling/facts.py). Policy: nothing of a note,
a decision's reason or a contact's position is quoted, and a posting only gives its published pay; what leaves is built from Hunter's own catalogs,
so every word it can hold is known before any text is read, and a name in the text has no way out. Synthetic texts
only; the planted names are assembled from pieces so no real person is named."""
import random
import re

from tooling import facts, vocabulario

FIRST = ["Zor" + "bina", "Quil" + "mar", "Ber" + "tilde", "Ab" + "ril", "Ro" + "sa", "Ru" + "by"]
LAST = ["Vel" + "dráez", "Ocam" + "pio", "Frans" + "sen", "Mo" + "reno"]
PAY = ["USD 70,000 - 90,000 per year", "$120k-$150k", "70.000 a 90.000 EUR anuales", "MXN 45,000 mensual", "$5 lunch",
       "401(k)", "sueldo de 60000 MXN al mes y USD 3,000 bonus"]


def _words(text):
    return re.findall(r"[^\W\d_]+", text)


def _aliases():
    out = []
    for catalog in (facts.FAMILIES, facts.NOTE_TOPICS):
        for aliases in catalog.values():
            out += [a.lstrip("=") for a in aliases]
    return out


def _text(rng, planted):
    """A text mixing catalog terms, planted names and made-up words, numbers, money and punctuation."""
    pieces = []
    for n in range(rng.randint(5, 40)):
        kind = rng.random()
        if kind < .35:
            pieces.append(rng.choice(_aliases()))
        elif kind < .6:
            name = f"{rng.choice(FIRST)} {rng.choice(LAST)}"
            planted.update(name.split())
            pieces.append(name if rng.random() < .5 else name.lower())
        elif kind < .75:
            word = "".join(rng.choice("bcdfgjkpqvxz") + rng.choice("aeiou") for _ in range(4)) + str(n)[-1:]
            word = re.sub(r"\d", "", word)
            planted.add(word)
            pieces.append(word.capitalize() if rng.random() < .5 else word)
        elif kind < .85:
            pieces.append(f"{rng.randint(1, 15)}+ years of experience")
        elif kind < .92:
            pieces.append(rng.choice(PAY))
        else:
            pieces.append(rng.choice([".", ",", ";", "\n", "- ", "•", ":", "(", ")"]))
    return " ".join(pieces)


def _sent_by_every_rule(text):
    return [facts.salary(text), facts.notes(text), facts.position(text),
            facts.reason("Skipped", text), facts.reason("To Apply", text), facts.reason("Skipped", "sueldo")]


def test_every_word_a_fact_can_hold_is_in_the_closed_vocabulary_whatever_the_text():
    """The guarantee: whatever a text says, every word of what the rules give is in `facts.VOCABULARY`, and no word
    planted in the text (a name, a made-up word) comes out."""
    rng = random.Random(20261216)
    for _ in range(400):
        planted = set()
        text = _text(rng, planted)
        for line in _sent_by_every_rule(text):
            outside = [w for w in _words(line) if vocabulario.fold(w) not in facts.VOCABULARY]
            assert not outside, (outside, line)
            assert not {vocabulario.fold(w) for w in _words(line)} & {vocabulario.fold(w) for w in planted
                                                                    if vocabulario.fold(w) not in facts.VOCABULARY}


def test_no_word_hunter_can_send_from_a_text_is_also_somebodys_name():
    assert not facts.VOCABULARY & vocabulario.NAMESAKES
    for first in FIRST + LAST:
        if vocabulario.fold(first) in vocabulario.NAMESAKES:
            assert vocabulario.fold(first) not in facts.VOCABULARY


def test_each_mention_of_money_stays_apart_so_a_bonus_is_never_the_top_of_the_range():
    assert facts.salary("Ofrecemos 60000 MXN al mes y USD 3,000 de bono") == (
        "cantidades de dinero que menciona: 60000 MXN; 3000 USD al mes")
    assert facts.salary("range: $120,000-$150,000") == "sueldo publicado: 120000 a 150000 (moneda no confirmada)"
    assert facts.salary("Great 401(k) and a $5 lunch") == ""


def test_notes_give_only_the_topics_they_touch():
    name = "Ber" + "tilde"
    assert facts.notes(f"Me llamó {name}, la reclutadora. Hablamos de sueldo y de una entrevista.") == (
        "Tus notas tocan, según el catálogo de Hunter (el texto no se envía): referencia o contacto, sueldo, entrevista.")
    assert facts.notes(f"Comida con {name} el viernes") == (
        "Tus notas no tocan ninguno de los temas que Hunter reconoce (el texto no se envía).")
    assert facts.notes("") == "Notas: no hay."


def test_a_decision_gives_a_discard_reason_of_the_closed_list_and_never_the_line_written_for_a_referral():
    assert facts.reason("Skipped", "sueldo") == "motivo: sueldo"
    assert facts.reason("Skipped", "me cae mal el jefe") == ""
    assert facts.reason("To Apply", "Me lo recomendó " + "Ber" + "tilde") == (
        "con referencia confirmada (su motivo escrito no se envía)")
    assert facts.reason("Applied", "sueldo") == ""


def test_a_position_gives_at_most_three_kinds_and_never_the_position():
    assert facts.position("Senior Technical Recruiter") == "puesto: reclutamiento"
    assert facts.position("Engineering Manager") == "puesto: gerencia, ingeniería"
    assert facts.position("Socia de " + "Ber" + "tilde") == "puesto: sin categoría"
