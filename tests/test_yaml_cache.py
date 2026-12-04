import pytest
import yaml

from tooling import yaml_cache


def test_parses_once_per_content_and_hands_out_copies(tmp_path, monkeypatch):
    path = tmp_path / "targets.yaml"
    path.write_text("- {company: Example Co, aliases: [Example]}\n", encoding="utf-8")
    parses = []
    real = yaml.safe_load
    monkeypatch.setattr(yaml, "safe_load", lambda text: parses.append(1) or real(text))
    first = yaml_cache.safe_load_file(str(path))
    first[0]["aliases"].append("leaked")  # Mi perfil mutates what it loads
    assert yaml_cache.safe_load_file(str(path)) == [{"company": "Example Co", "aliases": ["Example"]}]
    assert len(parses) == 1
    path.write_text("- {company: Other}\n", encoding="utf-8")
    assert yaml_cache.safe_load_file(str(path)) == [{"company": "Other"}] and len(parses) == 2


def test_errors_propagate_and_are_not_cached(tmp_path):
    path = tmp_path / "bad.yaml"
    with pytest.raises(FileNotFoundError):
        yaml_cache.safe_load_file(str(path))
    path.write_text("a: [unclosed\n", encoding="utf-8")
    with pytest.raises(yaml.YAMLError):
        yaml_cache.safe_load_file(str(path))
    path.write_text("a: 1\n", encoding="utf-8")
    assert yaml_cache.safe_load_file(str(path)) == {"a": 1}
