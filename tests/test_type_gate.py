"""Which tooling modules pyright checks, read from pyrightconfig.json (stdlib only).

Intent: pyright checks all of tooling/ except the modules listed in the config's `exclude`.
That list only shrinks, and it is empty now: a module that starts failing is fixed, not
excluded. CI runs `pyright` with the config (.github/workflows/pruebas.yml), so a new type
error in an included module fails CI; this test pins which modules the config leaves out.
"""
import json
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONFIG = os.path.join(ROOT, "pyrightconfig.json")

# Modules pyright leaves out, written as the config names them. Empty: every module of tooling/ passes basic mode.
EXCLUDED: set[str] = set()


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
