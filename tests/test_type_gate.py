"""Which tooling modules pyright checks, read from pyrightconfig.json (stdlib only).

Intent: pyright checks all of tooling/ except the modules that still fail it, listed in
the config's `exclude`. That list only shrinks: a module that starts passing leaves
EXCLUDED and the config in the same change, and no module joins the list. CI runs
`pyright` with the config (.github/workflows/pruebas.yml), so a new type error in an
included module fails CI; this test pins which modules the config leaves out.
"""
import json
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONFIG = os.path.join(ROOT, "pyrightconfig.json")

# Modules that fail pyright today, written as the config names them. Only shrinks.
EXCLUDED = {
    "tooling/agente_key.py",
    "tooling/agente_ui.py",
    "tooling/app.py",
    "tooling/capture.py",
    "tooling/capture_mail.py",
    "tooling/cards_html.py",
    "tooling/career_sites.py",
    "tooling/claude_code.py",
    "tooling/conversacion.py",
    "tooling/conversacion_ui.py",
    "tooling/copiloto.py",
    "tooling/datos.py",
    "tooling/datos_zip.py",
    "tooling/decision_cards.py",
    "tooling/decision_cards_html.py",
    "tooling/documents.py",
    "tooling/documents_ui.py",
    "tooling/drafting.py",
    "tooling/fit_compare.py",
    "tooling/fit_ui.py",
    "tooling/flow_html.py",
    "tooling/funnel_metrics.py",
    "tooling/grouping.py",
    "tooling/historial_ui.py",
    "tooling/home_ui.py",
    "tooling/interview_coach.py",
    "tooling/linkedin_alerts.py",
    "tooling/lista_versiones.py",
    "tooling/mail_replies.py",
    "tooling/outreach.py",
    "tooling/panels_html.py",
    "tooling/paquete.py",
    "tooling/prefill.py",
    "tooling/prefill_ui.py",
    "tooling/prep_llm.py",
    "tooling/prep_ui.py",
    "tooling/process_lock.py",
    "tooling/providers.py",
    "tooling/publicar.py",
    "tooling/recordings.py",
    "tooling/recordings_ui.py",
    "tooling/referrals.py",
    "tooling/role_fit.py",
    "tooling/second_reader.py",
    "tooling/survey.py",
    "tooling/survey_ui.py",
    "tooling/ui_base.py",
    "tooling/vacante_ui.py",
    "tooling/voz.py",
    "tooling/workflow.py",
}


def gate(config=CONFIG):
    """(include, exclude) as pyright reads them from the config file."""
    with open(config, encoding="utf-8") as f:
        cfg = json.load(f)
    return cfg.get("include"), set(cfg.get("exclude", []))


def changes(exclude, baseline=EXCLUDED):
    """(modules added to the exclude list, modules removed from it, both against the baseline)."""
    return exclude - baseline, baseline - exclude


def test_pyright_checks_tooling_except_the_frozen_exclude_list():
    include, exclude = gate()
    assert include == ["tooling"]
    added, removed = changes(exclude)
    assert added == set(), "a module was added to pyrightconfig.json exclude; fix its type errors instead"
    assert removed == set(), "a module left the exclude list; remove it from EXCLUDED in this test too"


def test_every_excluded_module_is_a_tooling_file():
    _, exclude = gate()
    missing = [name for name in exclude if not os.path.isfile(os.path.join(ROOT, name))]
    assert missing == []


def test_the_check_flags_an_added_module_and_a_removed_one():
    added, removed = changes({"tooling/app.py", "tooling/new_module.py"}, {"tooling/app.py", "tooling/old.py"})
    assert added == {"tooling/new_module.py"}
    assert removed == {"tooling/old.py"}
