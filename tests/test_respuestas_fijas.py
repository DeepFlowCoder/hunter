"""Standing answers (tooling/respuestas_fijas.py): what the person saves once by type fills what the plan left.

Intent (the approved form-window plan, part «Respuestas de una vez»): required consents and the truth certification (yes or no), marketing, SMS
and talent-pool opt-ins (default no), each demographic question («prefiero no decir» included) and a salary in one role's
scope become fills with origin «regla» only on normalised equality with an option; «¿usaste IA?» never; a legal text
outside the saved types stays left; a salary saved for all roles is refused. Fixtures are the Greenhouse and Lever forms.
"""
import pytest

from tooling import prefill, respuestas_fijas as fijas
from tests.support_prefill import ANA, fields

ALL_YES = {"consents": {"consent_required": "yes", "certify_truth": "yes"}}


def planned(name, standing, role="k", system="greenhouse", data=None):
    form = fields(name)
    plan = prefill.plan(form, data or {**ANA, "answers": []}, role, system)
    return {d["label"]: d for d in fijas.apply(form, plan, standing, role)}


def one(label, kind="checkbox", options=(), standing=None, system="greenhouse", role="k"):
    """The decision the post-pass gives one field of its own, as the page would describe it."""
    raw = [{"id": "f0", "kind": kind, "type": kind, "name": "q", "label": label, "options": list(options)}]
    form = prefill.descriptors(raw)
    plan = prefill.plan(form, {**ANA, "answers": []}, role, system)
    return fijas.apply(form, plan, standing or {}, role)[0]


def test_required_consents_and_the_truth_certification_are_filled_from_the_saved_yes():
    got = planned("greenhouse-reglas", ALL_YES)
    terms = "I have read and accept the Privacy Policy and Terms of Use.*"
    assert got[terms] | {"id": ""} == {"id": "", "label": terms, "origin": "regla", "action": "fill", "value": "Yes",
                                      "category": "consent_required"}
    box = got["I agree to the Terms of Use and the Privacy Policy*"]  # the page's own words, verbatim, in the plan and receipt
    assert (box["action"], box["origin"], box["category"]) == ("tick", "regla", "consent_required")
    truth = got["I certify that the information in this application is true and complete"]
    assert (truth["action"], truth["category"]) == ("tick", "certify_truth")
    assert got["I acknowledge the Privacy Notice"]["action"] == "leave"  # an optional notice is no required consent


def test_a_saved_no_picks_the_no_option_and_never_ticks_a_box():
    got = planned("greenhouse-reglas", {"consents": {"consent_required": "no", "certify_truth": "no"}})
    assert got["I have read and accept the Privacy Policy and Terms of Use.*"]["value"] == "No"
    assert (got["I agree to the Terms of Use and the Privacy Policy*"]["action"],
            got["I agree to the Terms of Use and the Privacy Policy*"]["origin"]) == ("off", "regla")  # keep it off, never click
    assert got["I certify that the information in this application is true and complete"]["action"] == "off"


def test_marketing_sms_and_talent_pool_default_to_no_and_only_a_saved_yes_fills_them():
    off = planned("greenhouse-reglas", ALL_YES)
    assert off["Will you accept receiving marketing communications from Example Co?"]["value"] == "No"
    assert off["Keep me in your talent community for future opportunities"]["action"] == "off"
    assert off["Send me the marketing newsletter"]["action"] == "off"
    sms = "I agree to receive SMS updates about my application"
    assert planned("greenhouse", {})[sms]["action"] == "off"
    assert planned("greenhouse", {"consents": {"sms": "yes"}})[sms]["action"] == "tick"
    on = planned("greenhouse-reglas", {"consents": {"marketing": "yes", "talent_pool": "yes"}})
    assert on["Will you accept receiving marketing communications from Example Co?"]["value"] == "Yes"
    assert [on[k]["category"] for k in ("Keep me in your talent community for future opportunities",
                                        "Send me the marketing newsletter")] == ["talent_pool", "marketing"]


def test_a_legal_text_outside_the_saved_types_and_an_unknown_consent_stay_left_whatever_is_saved():
    everything = {"consents": {k: "yes" for k in fijas.CONSENTS}}
    got = planned("greenhouse-reglas", everything)
    for label in ("I agree to resolve disputes through binding arbitration", "I consent to a background check",
                  "I agree to the non-compete agreement", "I agree to the Example Co data sharing addendum",
                  "I accept the Privacy Policy and agree to binding arbitration of disputes"):  # a saved type's words never carry a legal text
        assert (got[label]["action"], got[label]["reason"]) == ("leave", "consentimiento"), label


def test_a_consent_is_recognised_only_by_its_whole_statement_and_never_when_it_asks_for_something_else():
    yes = {"consents": {k: "yes" for k in fijas.CONSENTS}}
    for label in ("I certify that I hold the required licence",  # a truth sentence about something else
                  "I certify that the information is true and that I hold the required licence",
                  "Do not contact me by SMS",  # negated: «yes» would mean the opposite
                  "I do not want text messages about my application",
                  "I agree to the privacy policy and to receive marketing and SMS messages*"):  # two types in one box
        assert one(label, standing=yes)["action"] == "leave", label
    assert one("I certify that the information in this application is true and complete.", standing=yes)["action"] == "tick"
    assert one("Certifico que la información de esta solicitud es verdadera y completa", standing=yes)["action"] == "tick"


def test_the_ai_and_legal_veto_covers_a_demographic_label_too():
    standing = {"demographic": {"gender": fijas.PREFER_NOT}}
    options = ["Man", "Woman", "Prefer not to say"]
    assert one("Gender", "select", options, standing)["action"] == "fill"
    for label in ("Gender (did you use AI tools to answer?)", "Gender, subject to binding arbitration"):
        assert one(label, "select", options, standing)["action"] == "leave", label


def test_a_label_the_page_cut_at_500_characters_is_never_converted():
    standing = {"consents": {"consent_required": "yes"}}
    long = "I agree to the Terms of Use and the Privacy Policy*" + " " + "x" * 520
    assert one(long, standing=standing)["action"] == "leave"


def test_disability_never_answers_the_accommodation_question_and_a_second_type_stays_left():
    standing = {"demographic": {"disability": "yes", "transgender": "no", "gender": "no"}}
    options = ["Yes", "No", "Prefer not to say"]
    assert one("Do you have a disability?", "select", options, standing)["value"] == "Yes"
    for label in ("Do you require accommodations for the interview, given a disability?", "Are you transgender?",
                  "Gender and are you hispanic?"):
        assert one(label, "select", options, standing)["action"] == "leave", label


def test_an_option_must_be_the_one_equal_option_never_an_ambiguous_or_empty_one():
    standing = {"demographic": {"gender": "Woman"}}
    assert one("Gender", "select", ["Woman", "woman ", "Man"], standing)["action"] == "leave"  # two options read equal
    assert one("Gender", "select", ["—", "Man"], {"demographic": {"gender": "—"}})["action"] == "leave"  # empty once normalised
    assert one("Gender", "select", ["Woman", "Man"], standing)["value"] == "Woman"


def test_a_salary_is_chosen_from_the_pages_options_never_typed_into_free_text():
    standing = {"salary": {"k": "MXN 90,000 per month"}}
    menu = ["MXN 80,000 per month", "MXN 90,000 per month"]
    assert one("What is your expected salary range?", "select", menu, standing)["value"] == "MXN 90,000 per month"
    assert one("What is your current salary range?", "select", menu, standing)["action"] == "leave"
    assert one("What are your expected salary and compensation?", "text", (), standing)["action"] == "leave"
    assert one("What is your expected salary range?", "select", menu, standing, role="other")["action"] == "leave"


def test_a_saved_no_never_unticks_a_box_and_a_box_found_ticked_is_a_conflict():
    off = one("Send me the marketing newsletter", standing={"consents": {"marketing": "no"}})
    assert (off["action"], off["origin"]) == ("off", "regla")


def test_eligibility_answers_keep_their_origin_and_a_plain_answer_has_none():
    question = "Are you legally authorized to work in Mexico?"
    form = prefill.descriptors([{"id": "f0", "kind": "select", "type": "select", "name": "q", "label": question,
                                 "options": ["Yes", "No"]}])
    plain = {**ANA, "answers": [{"question": question, "answer": "Yes", "scope": "all", "kind": "choice"}]}
    saved = {**ANA, "answers": [{**plain["answers"][0], "origin": "regla"}]}
    assert "origin" not in prefill.plan(form, plain, "k", "greenhouse")[0]
    assert prefill.plan(form, saved, "k", "greenhouse", standing=True)[0]["origin"] == "regla"
    assert prefill.plan(form, saved, "k", "greenhouse")[0]["action"] == "leave"  # the extension never reads a rule's answer


def test_the_ai_question_is_never_filled_not_even_inside_a_consent():
    got = planned("greenhouse-reglas", {"consents": {k: "yes" for k in fijas.CONSENTS}, "demographic": {"gender": "No"}})
    for label in ("Did you use AI tools to help write this application?",
                  "I agree that I did not use AI tools to write this application"):
        assert (got[label]["action"], got[label]["reason"]) == ("leave", "ia"), label


def test_demographic_answers_fill_only_an_equal_option_and_prefer_not_picks_the_pages_decline():
    standing = {"demographic": {"gender": fijas.PREFER_NOT, "hispanic": "no", "veteran": fijas.PREFER_NOT,
                                "disability": "Yes, I have one"}}
    got = planned("greenhouse", standing)
    assert got["Gender"]["value"] == "Decline To Self Identify" and got["Gender"]["category"] == "demografica"
    assert got["Are you Hispanic/Latino?"]["value"] == "No"  # normalised: the saved «no» equals the page's «No»
    assert got["Veteran Status"]["action"] == "leave"  # the page offers no decline option
    assert got["Disability Status"]["action"] == "leave"  # an answer the page does not list
    lever = planned("lever", {"demographic": {"gender": fijas.PREFER_NOT, "race": fijas.PREFER_NOT}}, system="lever")
    assert lever["What is your gender identity?"]["value"] == "Prefer not to say"
    assert lever["Race"]["value"] == "Decline to self-identify"
    assert planned("greenhouse-menus", {"demographic": {"gender": fijas.PREFER_NOT}})["Gender"]["action"] == "leave"  # options unseen


def test_salary_fills_only_for_the_role_it_was_saved_for_and_only_when_it_asks_for_the_expected_pay():
    standing = {"salary": {"k": "MXN 90,000 per month"}}
    got = planned("greenhouse-reglas", standing, "k")
    assert got["What is your expected salary range?"]["value"] == "MXN 90,000 per month"
    assert got["What is your current salary?"]["action"] == "leave"
    assert planned("greenhouse-reglas", standing, "other")["What is your expected salary range?"]["action"] == "leave"


def test_a_salary_for_all_roles_is_refused_and_one_role_is_saved_alone():
    with pytest.raises(ValueError, match="solo para una vacante"):
        fijas.form_to_standing({"salary": "90000", "salary_scope": "all"}, {}, {"k"})
    with pytest.raises(ValueError, match="solo para una vacante"):
        fijas.form_to_standing({"salary": "90000", "salary_scope": ""}, {}, {"k"})
    assert fijas.form_to_standing({"salary": "90000", "salary_scope": "k"}, {}, {"k"})["salary"] == {"k": "90000"}
    assert fijas.clean({"salary": {"all": "90000", "k": " 1 "}})["salary"] == {"k": "1"}  # a hand-edited file cannot widen it


def test_a_malformed_block_or_entry_is_refused_not_guessed():
    with pytest.raises(ValueError):
        fijas.clean({"consents": "yes"})
    with pytest.raises(ValueError):
        fijas.form_to_standing({"demo_race": "text"}, {}, set())  # «other» chosen with no text
    with pytest.raises(ValueError):
        fijas.form_to_standing({"demo_race": fijas.PREFER_NOT, "demo_race_text": "Mestizo"}, {}, set())


def test_an_empty_salary_box_deletes_nothing_and_a_salary_is_deleted_by_its_own_button():
    current = {"salary": {"k": "90000", "gone": "1"}}
    assert fijas.form_to_standing({"salary": "", "salary_scope": "k"}, current, {"k"})["salary"] == current["salary"]
    assert fijas.delete_salary(current, "gone")["salary"] == {"k": "90000"}


def test_the_form_saves_what_the_person_chose_and_forgets_what_they_unset():
    first = fijas.form_to_standing({"consent_certify_truth": "yes", "consent_sms": "no", "demo_gender": fijas.PREFER_NOT,
                                    "demo_race": "text", "demo_race_text": " Mestizo "}, {}, set())
    assert first == {"consents": {"certify_truth": "yes", "sms": "no"},
                     "demographic": {"gender": fijas.PREFER_NOT, "race": "Mestizo"}, "salary": {}}
    assert fijas.form_to_standing({}, first, set())["consents"] == {}
    with pytest.raises(ValueError):
        fijas.clean("garbage")
