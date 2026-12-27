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
    return {d["label"]: d for d in fijas.apply(form, plan, standing, role, company="Example Co")}


def one(label, kind="checkbox", options=(), standing=None, system="greenhouse", role="k", company=""):
    """The decision the post-pass gives one field of its own, as the page would describe it."""
    raw = [{"id": "f0", "kind": kind, "type": kind, "name": "q", "label": label, "options": list(options)}]
    form = prefill.descriptors(raw)
    plan = prefill.plan(form, {**ANA, "answers": []}, role, system)
    return fijas.apply(form, plan, standing or {}, role, company=company)[0]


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
    for label in ("Have you subscribed to our marketing emails?",  # a question about the past asks for no permission
                  "I consent to the use of my personal information for other jobs by subscribing to marketing emails",
                  "Receive marketing emails (we may use your personal information for other jobs)",  # an aside adds a second authorisation
                  "Receive marketing emails: we may keep your data for other jobs",  # a colon starts a second statement
                  "Receive marketing emails - we may keep your data for other jobs",  # so does a dash
                  "Contact me about marketing roles",  # marketing names the job area, not the messages received
                  "Contact me about roles in marketing",
                  "Contact me about jobs in marketing communications",  # asking to be contacted is not subscribing, and the job area is not the object
                  "Receive marketing emails and job offers",  # a job offer is the talent-pool permission, saved apart
                  "Receive job offers and marketing emails",  # in either order: every object is judged the same
                  "Send me alerts about jobs in marketing communications",  # the topic of the alerts is not their object
                  "Get our newsletter"):  # no act of receiving or subscribing the saved subscription names
        assert one(label, standing={"consents": {"marketing": "yes"}})["action"] == "leave", label
    for label in ("Receive SMS updates and job offers", "Receive job offers and SMS updates", "Notify me by SMS about my application and job offers",
                  "Notify me by SMS about job offers", "Send me promotions by SMS", "Send me news about WhatsApp", "Receive SMS updates about job offers", "Receive news about WhatsApp"):  # the purpose or the topic after «about» is not the permission  # the job offer is the talent-pool permission, saved apart from SMS
        assert one(label, standing={"consents": {"sms": "yes"}})["action"] == "leave", label
    for label in ("I agree to receive SMS updates about my application", "Receive updates by SMS about my application", "Notify me by SMS about my application", "Receive SMS updates about my application status", "Receive updates through SMS about my application"):
        assert one(label, standing={"consents": {"sms": "yes"}})["action"] == "tick", label
    assert one("Receive marketing emails from Marketing Jobs", standing={"consents": {"marketing": "yes"}}, company="Marketing Jobs")["action"] == "tick"  # the vacancy's own company, whatever its name
    for label in ("Receive marketing emails from Selected Partners", "Receive marketing emails from Third Parties",
                  "Receive marketing emails from Affiliates", "Sign me up for newsletters from Partners",
                  "Receive marketing emails from Marketing Jobs"):  # any company but the vacancy's own would receive the person's data
        assert one(label, standing={"consents": {"marketing": "yes"}}, company="Example Co")["action"] == "leave", label
    assert one("Receive marketing emails from us", standing={"consents": {"marketing": "yes"}})["action"] == "tick"
    for label in ("Join our talent community", "Keep my application on file for future opportunities", "Stay in our talent pool",
                  "Keep me informed about future opportunities", "Receive job alerts"):
        assert one(label, standing={"consents": {"talent_pool": "yes"}})["action"] == "tick", label
    for label in ("Sign me up for the newsletter", "Receive newsletters", "Receive promotions"):
        assert fijas.consent_kind(label) == "marketing", label  # the plan's own consent words decide which labels reach the post-pass
    assert one("Receive text messages about my application", standing={"consents": {"sms": "yes"}})["action"] == "tick"
    for label in ("Privacy Policy *", "Terms and Conditions", "I have read the privacy policy*", "He leído la política de privacidad*"):
        assert one(label, standing=yes)["action"] == "leave", label  # a policy named without the act of accepting it is no statement
    assert one("I certify that the information in this application is true and complete.", standing=yes)["action"] == "tick"
    assert one("Certifico que la información de esta solicitud es verdadera y completa", standing=yes)["action"] == "tick"


def test_a_second_statement_after_a_colon_or_a_dash_is_not_covered_by_the_saved_subscription():
    """Intent (plan: one saved answer per type): words that are each allowed in a subscription still form a second statement
    once a colon or a dash starts it; only the separator tells these apart from «Receive marketing emails»."""
    marketing = {"consents": {"marketing": "yes"}}
    for label in ("Receive marketing emails: you may also receive other offers", "Receive marketing emails: stay in touch about new jobs",
                  "Receive marketing emails - you may also receive other offers", "Receive marketing emails \u2013 stay in touch about new jobs"):
        assert one(label, standing=marketing)["action"] == "leave", label
    assert one("Receive marketing emails", standing=marketing)["action"] == "tick"


def test_a_required_consent_is_the_whole_statement_and_the_control_says_it_is_required():
    yes = {"consents": {"consent_required": "yes"}}
    both = "I agree to the Privacy Policy and certify that I hold a valid licence*"  # one «yes» would swear to the licence too
    assert one("I agree to the Privacy Policy and that I hold a valid licence*", standing=yes)["action"] == "leave"
    assert one(both, standing=yes)["action"] == "leave"
    assert one("I accept the Privacy Policy and the Terms of Use (required to continue)", standing=yes)["action"] == "leave"
    assert one("I accept the Terms of Use and Data Processing Policy*", standing=yes)["action"] == "tick"  # «Use and Data» is a title, not a use of the person's data
    assert one("I have read and accept the Privacy Policy", standing=yes)["action"] == "leave"  # nothing marks it required
    raw = [{"id": "f0", "kind": "checkbox", "type": "checkbox", "name": "q", "label": "I have read and accept the Privacy Policy",
            "options": [], "required": True}]
    form = prefill.descriptors(raw)  # the control's own required attribute, as describe() reads it
    assert fijas.apply(form, prefill.plan(form, {**ANA, "answers": []}, "k", "greenhouse"), yes, "k")[0]["action"] == "tick"


def test_a_question_about_something_else_than_the_persons_own_status_stays_left():
    options = ["Yes", "No", "Prefer not to say"]
    assert one("Do you work with veterans?", "select", options, {"demographic": {"veteran": "yes"}})["action"] == "leave"
    assert one("Veteran Status", "select", options, {"demographic": {"veteran": "yes"}})["value"] == "Yes"
    menu = ["MXN 90,000 per month"]
    standing = {"salary": {"k": menu[0]}}
    assert one("What is your expected salary for a future role?", "select", menu, standing)["action"] == "leave"
    assert one("What is your expected salary?", "select", menu, standing)["value"] == menu[0]


def test_an_option_list_the_page_cut_is_never_matched_as_if_it_were_whole():
    standing = {"demographic": {"gender": "Woman"}}
    options = [f"Option {n}" for n in range(100)] + ["Woman"]  # the 101st option is outside what is described
    assert one("Gender", "select", options, standing)["action"] == "leave"
    assert one("Gender", "select", ["x" * 201, "Woman"], standing)["action"] == "leave"


def test_a_rule_and_an_ordinary_answer_to_the_same_question_live_side_by_side(tmp_path):
    path = tmp_path / "postular.yaml"
    question = "Are you legally authorized to work in Mexico?"
    prefill.save_answer(question, "Yes", "all", "choice", path=path)
    prefill.save_answer(question, "No", "all", "choice", path=path, origin="regla")
    saved = prefill.load_data(path)["answers"]
    assert [(a["answer"], a.get("origin")) for a in saved] == [("Yes", None), ("No", "regla")]
    assert prefill.answer_id(saved[0]) != prefill.answer_id(saved[1])


def test_a_consent_names_an_act_and_an_object_and_a_subcategory_is_not_the_saved_status():
    assert one("Do you have marketing experience?", "select", ["Yes", "No"], {"consents": {}})["action"] == "leave"
    assert one("Do you have marketing experience?", standing={"consents": {"marketing": "no"}})["action"] == "leave"
    assert one("Would you like to work in marketing?", standing={"consents": {"marketing": "no"}})["action"] == "leave"
    assert one("Would you like to be in marketing?", standing={"consents": {"marketing": "no"}})["action"] == "leave"
    assert one("I agree to the marketing strategy", standing={"consents": {"marketing": "no"}})["action"] == "leave"  # agreeing is not receiving
    assert one("Receive marketing with the partner arbitration", standing={"consents": {"marketing": "no"}})["action"] == "leave"
    for label in ("I agree to receive communications about my application status", "I agree to receive communications about my application",
                  "I agree to receive marketing communications about my application status"):  # the object is not the saved type
        assert one(label, standing={"consents": {"marketing": "no"}})["action"] == "leave", label
    for label in ("Contact me about my application", "Subscribe to updates about my application", "Keep me updated about my application",
                  "Opt in to updates about my application"):  # a verb alone names no saved type
        assert one(label, standing={"consents": {"marketing": "no", "talent_pool": "no"}})["action"] == "leave", label
    assert one("Receive updates about my application from Example Marketing", standing={"consents": {"marketing": "no"}})["action"] == "leave"
    assert one("I agree to receive marketing emails from Example Marketing", standing={"consents": {"marketing": "no"}}, company="Example Marketing")["action"] != "leave"
    assert one("Receive marketing emails from us alongside phone calls", standing={"consents": {"marketing": "no"}})["action"] == "leave"
    assert one("Receive marketing updates from us by phone", standing={"consents": {"marketing": "no"}})["action"] == "leave"
    assert one("Receive SMS and email updates", standing={"consents": {"sms": "no"}})["action"] == "leave"
    assert one("Receive marketing emails from us including automated calls", standing={"consents": {"marketing": "no"}})["action"] == "leave"
    assert one("Receive marketing emails and calls", standing={"consents": {"marketing": "no"}})["action"] == "leave"
    assert one("Receive marketing emails from Us For A Fee", standing={"consents": {"marketing": "no"}})["action"] == "leave"
    assert one("Receive marketing emails and use my application for other jobs", standing={"consents": {"marketing": "no"}})["action"] == "leave"
    assert one("I agree to receive marketing emails and promotional offers", standing={"consents": {"marketing": "no"}})["action"] != "leave"
    assert one("Send me marketing emails and keep my application", standing={"consents": {"marketing": "no"}})["action"] == "leave"
    assert one("Receive marketing emails and allow you to keep my application", standing={"consents": {"marketing": "no"}})["action"] == "leave"
    assert one("I agree to receive marketing emails from Example Marketing", standing={"consents": {"marketing": "no"}}, company="Example Marketing")["action"] != "leave"
    assert one("Receive marketing emails from us for a fee", standing={"consents": {"marketing": "no"}})["action"] == "leave"
    assert one("Receive marketing emails from us plus automated calls", standing={"consents": {"marketing": "no"}})["action"] == "leave"
    assert one("Receive marketing emails from us and SMS alerts", standing={"consents": {"marketing": "no", "sms": "no"}})["action"] == "leave"
    assert one("Receive marketing emails. Use my application for other jobs", standing={"consents": {"marketing": "no"}})["action"] == "leave"
    assert one("Keep my application to receive marketing emails", standing={"consents": {"marketing": "no"}})["action"] == "leave"
    assert one("I agree to receive marketing emails.", standing={"consents": {"marketing": "no"}})["action"] != "leave"
    assert one("Receive marketing emails. Use my personal information for other jobs", standing={"consents": {"marketing": "no"}})["action"] == "leave"
    assert one("Have you received marketing emails?", standing={"consents": {"marketing": "no"}})["action"] == "leave"  # the past, not a permission
    assert one("I agree to receive marketing emails from Example Marketing or Example Sales", standing={"consents": {"marketing": "no"}})["action"] == "leave"
    assert one("I agree to receive marketing communications about new roles", standing={"consents": {"marketing": "no"}})["action"] != "leave"
    assert one("I acknowledge*", standing={"consents": {"consent_required": "yes"}})["action"] == "leave"  # an act without an object
    options = ["Yes", "No", "Prefer not to say"]
    assert one("Are you a protected veteran?", "select", options, {"demographic": {"veteran": "yes"}})["action"] == "leave"


def test_an_ordinary_answer_and_a_different_rule_for_one_question_are_announced():
    question = "Are you legally authorized to work in Mexico?"
    form = prefill.descriptors([{"id": "f0", "kind": "select", "type": "select", "name": "q", "label": question,
                                 "options": ["Yes", "No"]}])
    plain = {"question": question, "answer": "Yes", "scope": "all", "kind": "choice"}
    rule = {**plain, "answer": "No", "origin": "regla"}
    plan = prefill.plan(form, {**ANA, "answers": [plain, rule]}, "k", "greenhouse")
    assert plan[0]["value"] == "Yes" and fijas.conflicts(form, plan, [rule]) == [question]
    assert fijas.conflicts(form, plan, [{**rule, "answer": "Yes"}]) == []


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
    assert one("Gender", "select", ["?", "Man"], {"demographic": {"gender": "?"}})["action"] == "leave"  # empty once normalised
    pay = ["- 10,000 MXN", "10,000 MXN"]  # a leading minus is a different amount, not a space
    assert one("What is your expected salary range?", "select", pay, {"salary": {"k": "10,000 MXN"}})["value"] == "10,000 MXN"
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


def test_eligibility_answers_apply_only_in_the_post_pass_and_only_for_the_same_question_with_one_equal_option():
    question = "Are you legally authorized to work in Mexico?"
    form = prefill.descriptors([{"id": "f0", "kind": "select", "type": "select", "name": "q", "label": question,
                                 "options": ["Yes", "No"]}])
    rule = {"question": question, "answer": "Yes", "scope": "all", "kind": "choice", "origin": "regla"}
    data = {**ANA, "answers": [rule]}
    plan = prefill.plan(form, data, "k", "greenhouse")
    assert plan[0]["action"] == "leave"  # prefill.plan never reads a rule's answer: the extension cannot get it
    got = fijas.apply(form, plan, {}, "k", [rule])[0]
    assert (got["action"], got["value"], got["origin"], got["category"]) == ("fill", "Yes", "regla", "elegibilidad")
    other = prefill.descriptors([{**form[0], "label": "Do you need sponsorship to work in Mexico?"}])
    assert fijas.apply(other, prefill.plan(other, data, "k", "greenhouse"), {}, "k", [rule])[0]["action"] == "leave"
    twice = prefill.descriptors([{**form[0], "options": ["Yes", "yes", "No"]}])
    assert fijas.apply(twice, prefill.plan(twice, data, "k", "greenhouse"), {}, "k", [rule])[0]["action"] == "leave"
    legal = prefill.descriptors([{**form[0], "label": question + " Includes a background check"}])
    saved = {**rule, "question": legal[0]["label"]}
    assert fijas.apply(legal, prefill.plan(legal, {**ANA, "answers": [saved]}, "k", "greenhouse"), {}, "k", [saved])[0]["action"] == "leave"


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
    assert fijas.form_to_standing({"demo_race": fijas.PREFER_NOT, "demo_race_text": "Mestizo"}, {"demographic": {"race": "Mestizo"}}, set())["demographic"] == {"race": fijas.PREFER_NOT}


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
