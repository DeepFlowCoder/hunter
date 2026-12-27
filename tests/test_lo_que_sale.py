"""What leaves for a model: each use's real request carries none of the person's contact data, as its screen says.

Intent: the one-contact-mask goal: every send to a model goes through one contact mask, `datos.py` alone owns its
patterns, and each use keeps the promise its screen shows after «recibe» (`providers.USES[use]["data"]`). The defect
behind it: the Borrador sent the bank's stories with their email and phone although Ajustes → Claude y gastos says
Borradores sends them «sin tu nombre completo ni tus datos de contacto». Each test builds one use's real request with
contact data planted in every source that use reads, and checks that none of it leaves. Synthetic person and texts
only; transports are stand-ins, the Keychain is the conftest stub and nothing reaches the network.
"""
import importlib
import json
from pathlib import Path

import pytest

from tooling import (agente, applications as a, bank, cv_gen, datos, documents, drafting, interview_coach as coach, memoria,
                     perfil_publico, prefill, prep_llm, prep_sources, providers, recordings as rec, second_reader as sr,
                     survey_ai, triage)
from tests.support_discover import TODAY
from tests.support_drafting import OUTPUT, Store
from tests.support_recordings import intake, segments
from tests.support_role_fit import JD as POSTING, profile
from tests.support_second_reader import Store as ReaderStore

PERSON = {"first_name": "Lucía", "last_name": "Rivas", "email": "lucia.rivas@example.com", "phone": "+52 81 5555 0142",
          "city": "Monterrey", "linkedin": "https://www.linkedin.com/in/lucia-rivas-ejemplo", "github": "",
          "portfolio": ""}
# The person's own values as saved, their phone without its country code, and a provider's address and two phones
# written the Spanish way: what a bank story, a CV or a pasted note really holds.
SENTENCE = ("Para escalar, escribir a Lucía Rivas, lucia.rivas@example.com, +52 81 5555 0142, 81 5555 0142, "
            "https://www.linkedin.com/in/lucia-rivas-ejemplo, soporte@proveedor-ejemplo.com, +34 612 34 56 78, "
            "612 345 678.")
# Mis datos values become the markers printing fills; anything else, the markers it leaves as written.
MASKED = ("Para escalar, escribir a [name], [email], [phone], [teléfono omitido], [linkedin], [correo omitido], "
          "[teléfono omitido], [teléfono omitido].")
PLANTED = ("Lucía Rivas", "lucia.rivas", "5555 0142", "lucia-rivas-ejemplo", "soporte@", "proveedor-ejemplo",
           "612 34 56 78", "612 345 678")

# use -> (what its screen promises after «recibe», the tests that build its real request and check that promise)
PROMISES = {
    "calificacion": ("sin tus datos de contacto",
                     ["test_scoring_sends_the_profiles_without_contact_data_and_the_posting_as_published"]),
    "borradores": ("tus historias del banco, sin tu nombre completo ni tus datos de contacto",
                   ["test_a_draft_sends_the_bank_stories_master_variant_and_posting_without_contact_data"]),
    "cv": ("sin tu nombre completo ni tus datos de contacto",
           ["test_a_full_cv_sends_master_variant_and_posting_without_contact_data"]),
    "coaching": ("todo sin nombres, datos de contacto ni enlaces",
                 ["test_coaching_sends_the_transcript_and_the_stories_without_contact_data_or_links"]),
    "perfil": ("nunca tu correo ni tu teléfono",
               ["test_my_lists_and_the_public_profile_send_no_contact_data",
                "tests.test_voz:test_an_email_or_phone_the_person_typed_leaves_as_a_marker_from_notes_messages_and_turns"]),
    "asistente": ("tu CV maestro sin tu nombre completo ni tus datos de contacto",
                  ["tests.test_agente_tarjeta:test_what_leaves_has_no_email_phone_link_or_contact_name_and_the_reads_"
                   "come_back_clean"]),
    "formulario": ("sin tus datos de contacto",
                   ["tests.test_agente_formulario:test_what_leaves_has_no_value_of_mis_datos_no_sensitive_label_and_the_record_"
                    "equals_what_was_sent"]),
    "negociacion": ("sin ninguna cifra",
                    ["tests.test_negociacion_ai:test_the_request_names_the_terms_and_the_ask_but_carries_no_figure_"
                     "and_no_name"]),
    "correo": ("sin tus datos de contacto, sin enlaces ni códigos",
               ["tests.test_mail_llm:test_the_request_has_no_contact_data_link_or_code_and_stays_within_the_body_cap"]),
    "preparacion": ("sin tu nombre completo ni tus datos de contacto",
                    ["test_interview_prep_sends_the_bank_the_tips_and_the_posting_without_contact_data"]),
}


def leaked(text):
    return [value for value in PLANTED if value in text]


def promised(use):
    assert PROMISES[use][0] in providers.USES[use]["data"]


def story(title="Agente de soporte con el proveedor"):
    record = bank.candidate("story", title, "Situación: los tickets crecieron.\nAcción: desplegué un agente de soporte. "
                            f"{SENTENCE}\nResultado: el agente resolvió 40% de los tickets.", tags=["automatizacion"])
    bank.accept([record], {record["id"]})
    return record


def plant(row):
    """The sentence at the end of the drafted fixture's master, posting and AI-Builder variant."""
    for path in (documents.CV_ROOT / "maestro.md", Path(row["jd_path"]), Path(a.VARIANTS_DIR) / "AI-Builder.md"):
        path.write_text(path.read_text() + SENTENCE + "\n")


class Wire:
    """call_api's opener: keeps each request's body and answers with a typed Anthropic reply."""

    def __init__(self, answer):
        self.answer, self.bodies = answer, []

    def __call__(self, request, timeout=None):
        self.bodies.append(json.loads(request.data.decode("utf-8")))
        raw = json.dumps({"content": [{"type": "text", "text": json.dumps(self.answer)}], "stop_reason": "end_turn",
                          "usage": {"input_tokens": 19, "output_tokens": 13}}).encode()
        return Reply(raw)


class Reply:
    def __init__(self, raw):
        self.raw = raw

    def read(self, limit=-1):
        return self.raw

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def test_every_use_shows_what_it_promises_and_has_a_test_that_checks_it():
    assert set(PROMISES) == set(providers.USES)  # a use added to the screens without a test here fails
    for use, (phrase, tests) in PROMISES.items():
        assert phrase in providers.USES[use]["data"], use
        for name in tests:
            module, _, function = name.rpartition(":")
            owner = importlib.import_module(module) if module else globals()
            found = getattr(owner, function, None) if module else owner.get(function)
            assert callable(found), name


# Every shape one of the three earlier pattern sets caught (Mis datos' own mask, the card agent's and coaching's):
# unifying them must leave no send masking less than before.
PHONES = ["+52 55 5555 0100", "81 1234 5678", "(81) 1234-5678", "8112345678", "555-123-4567", "+1 (555) 123-4567",
          "612 345 678", "612345678", "+34 612 34 56 78", "+44 (0)20 7946 0958", "+52 1 81 1234 5678"]
# A CV's and a posting's figures that a draft must still be able to cite.
FIGURES = ["Sueldo 70,000 MXN, rango 100000 - 120000", "Operaciones 2019-2023 y 2019 - 2023", "12.000.000 de pedidos",
           "US$ 1,200,000 al año", "el 24/12/2026 a las 10:30", "40% de los tickets", "versión v1.2.3",
           "MXN 25,000 - 30,000"]
MASKS = {"datos": lambda text: datos.scrub(text, {}),
         "agente": agente.scrub,
         "coaching": lambda text: coach.redact(text, [], detector=lambda _: [])}


@pytest.mark.parametrize("mask", MASKS)
def test_each_send_masks_every_phone_shape_any_earlier_mask_caught_and_keeps_the_figures(mask):
    scrub = MASKS[mask]
    for phone in PHONES:
        assert scrub(f"Llama al {phone} hoy") == "Llama al [teléfono omitido] hoy", phone
    assert scrub("Escribe a ana.maria+empleo@correo.example.com.") == "Escribe a [correo omitido]."
    for figures in FIGURES:
        assert scrub(figures) == figures


def test_links_become_markers_only_where_a_use_asks_for_it():
    text = "Ver https://portafolio-ejemplo.example/lucia, www.ejemplo.mx/renata y github.com/lucia-ejemplo"
    assert datos.scrub(text, {}, links=True) == "Ver [enlace omitido] [enlace omitido] y [enlace omitido]"
    assert agente.scrub(text) == "Ver [enlace omitido] [enlace omitido] y [enlace omitido]"
    assert datos.scrub(text, {}) == text  # a CV's project links are not contact data


def test_an_address_number_or_figure_masked_for_a_model_never_prints_as_the_persons_own():
    # Bug: a supplier's address, another number and three years in a row went to the model as [email] and [phone],
    # which printing fills from Mis datos, so a draft that echoed them printed the person's contact in their place.
    sent = datos.scrub("Escalé con soporte@proveedor-ejemplo.com y al 800 123 4567; premios 2019 2020 2021. "
                       "Escríbeme a lucia.rivas@example.com", PERSON)
    assert datos.fill(sent, PERSON)[0] == ("Escalé con [correo omitido] y al [teléfono omitido]; premios "
                                           "[teléfono omitido]. Escríbeme a lucia.rivas@example.com")


def test_scoring_sends_the_profiles_without_contact_data_and_the_posting_as_published(stub_credential_store):
    promised("calificacion")
    prefill.save_data(PERSON)
    calls = []

    def api(text, key, **kw):
        calls.append(text)
        kw["usage"].update({"input_tokens": 3700, "output_tokens": 900})
        return json.dumps({"profiles": []})
    posting = POSTING + " Escribe a talento@fictional.example."
    triage.score_jd_multi(posting, company="Fictional Co", title="Program Manager", location="Remote US",
                          profiles=[("test", {**profile(), "disqualifiers": [SENTENCE]})], role_key="role-1",
                          caller=sr.Caller(keychain=ReaderStore(), api=api))
    assert len(calls) == 1
    assert leaked(calls[0]) == [] and f"- {MASKED}" in calls[0]
    assert posting in calls[0]  # every quote is checked against the posting as published, so it is not masked


def test_scoring_sends_nothing_while_mis_datos_cannot_be_read_and_the_rules_stand_in(stub_credential_store):
    # Without Mis datos the profiles cannot be masked: the daily search must neither send them as written nor stop.
    prefill.DATA_PATH.parent.mkdir(parents=True, exist_ok=True)
    prefill.DATA_PATH.write_text("- no es una tabla\n", encoding="utf-8")
    calls = []
    res = triage.score_jd_multi(POSTING, company="Fictional Co", title="Program Manager", location="Remote US",
                                profiles=[("test", profile())], role_key="role-1",
                                caller=sr.Caller(keychain=ReaderStore(), api=lambda text, key, **kw: calls.append(text)))
    assert calls == [] and res["fit"]["status"] == "pending" and res["final_score"] == res["rules_score"]


def test_a_draft_sends_the_bank_stories_master_variant_and_posting_without_contact_data(drafted):
    promised("borradores")
    _, row, result = drafted
    prefill.save_data(PERSON)
    plant(row)
    story()
    snapshot = drafting.preview(row, result, "application")
    wire = Wire(OUTPUT)
    drafting.draft(row, result, "application", snapshot, True, TODAY, keychain=Store(),
                   api=lambda text, key, **kw: providers.call(text, key, wire, **kw))
    content = wire.bodies[0]["messages"][0]["content"]
    sent = "".join(block["text"] for block in content) if isinstance(content, list) else content
    assert sent == snapshot["text"]  # what the review screen showed is what the transport sent
    assert leaked(sent) == []
    # The master, the story, the posting and the variant each still went, with markers in place of the values.
    assert sent.count(MASKED) == 4 and "· Agente de soporte con el proveedor" in sent


def test_a_full_cv_sends_master_variant_and_posting_without_contact_data(drafted):
    promised("cv")
    _, row, result = drafted
    prefill.save_data(PERSON)
    plant(row)
    text = cv_gen.preview(row, result, "AI-Builder")["text"]
    assert leaked(text) == [] and text.count(MASKED) == 3


def test_coaching_sends_the_transcript_and_the_stories_without_contact_data_or_links(prepared):
    promised("coaching")
    _, row, _ = prepared
    prefill.save_data(PERSON)
    session = intake(row)
    said = dict(start=210, end=240, speaker="yo", text=f"{SENTENCE} Mi portafolio: https://portafolio-ejemplo.example/lucia")
    rec.save_segments(row, session, segments() + [said])
    rec.evaluate(row, session)
    story("Agente de soporte con el proveedor Fabrikam")
    text = coach.preview(row, session, [], detector=lambda _: [])["text"]
    assert leaked(text) == [] and "portafolio-ejemplo" not in text
    assert f"{MASKED} Mi portafolio: [enlace omitido]" in text and text.count(MASKED) == 2


def test_my_lists_and_the_public_profile_send_no_contact_data():
    promised("perfil")
    prefill.save_data(PERSON)
    lists = survey_ai.context({"do": f"Quiero coordinar soporte. {SENTENCE}", "avoid": "Guardias nocturnas"})
    assert leaked(lists) == [] and f"Quiero coordinar soporte. {MASKED}" in lists
    master = documents.CV_ROOT / "maestro.md"
    master.parent.mkdir(parents=True, exist_ok=True)
    master.write_text(f"# Lucía Rivas\n\n{SENTENCE}\n\n## Experiencia\n- Líder de soporte en Monterrey.\n")
    public = perfil_publico.envelope(memoria.load(), perfil_publico.master_text(), datos.current())
    assert leaked(public) == [] and MASKED in public and "Monterrey" not in public


def test_interview_prep_sends_the_bank_the_tips_and_the_posting_without_contact_data(prepared):
    promised("preparacion")
    _, row, _ = prepared
    prefill.save_data(PERSON)
    jd = documents.role_root(row) / "JD.md"
    jd.write_text(f"# Synthetic role\n---\nOwn the support agent rollout.\n{SENTENCE}\n")
    row = {**row, "jd_path": str(jd)}
    story()
    prep_sources.save_tips(row, f"Preguntan por agentes de soporte. {SENTENCE}", TODAY)
    text = prep_llm.preview(row, "Technical")["text"]
    assert leaked(text) == [] and text.count(MASKED) == 3
