"""Every JSON schema Hunter sends as output_config.format must stay inside what Anthropic's structured outputs accept."""
import importlib

import pytest

# Anthropic's structured-outputs documentation ("JSON Schema limitations") lists numerical constraints
# (minimum, maximum, multipleOf) and string length constraints as unsupported and answers them with a 400.
UNSUPPORTED = {"minimum", "maximum", "exclusiveMinimum", "exclusiveMaximum", "multipleOf", "minLength", "maxLength"}

OWNERS = {"cv_gen": ["SCHEMA"], "drafting": ["APPLICATION_SCHEMA", "ANSWERS_SCHEMA", "NUDGE_SCHEMA"],
          "evaluator": ["SCHEMA"], "prep_llm": ["SCHEMA"], "survey_ai": ["SCHEMA"], "page_extract": ["SCHEMA"],
          "perfil_publico": ["SCHEMA"], "second_reader": ["SCHEMA"], "voz": ["SCHEMA"]}


def _keywords(node, path=""):
    """Schema keywords below `node`; the keys of a `properties` object are field names, not keywords."""
    if isinstance(node, dict):
        for key, value in node.items():
            yield path + "/" + key, key
            if key == "properties" and isinstance(value, dict):
                for name, sub in value.items():
                    yield from _keywords(sub, f"{path}/properties/{name}")
            else:
                yield from _keywords(value, path + "/" + key)
    elif isinstance(node, list):
        for i, item in enumerate(node):
            yield from _keywords(item, f"{path}[{i}]")


@pytest.mark.parametrize("module,name", [(m, n) for m, names in OWNERS.items() for n in names])
def test_no_schema_uses_a_keyword_anthropic_rejects(module, name):
    schema = getattr(importlib.import_module("tooling." + module), name)
    assert [p for p, k in _keywords(schema) if k in UNSUPPORTED] == []


def test_the_contract_test_sees_a_forbidden_keyword():
    bad = {"type": "object", "properties": {"points": {"type": "number", "minimum": 0, "maximum": 30}}}
    assert [k for _, k in _keywords(bad) if k in UNSUPPORTED] == ["minimum", "maximum"]
