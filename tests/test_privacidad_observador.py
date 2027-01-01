"""The privacy observers of the window tests, run on synthetic data anywhere (the window tests themselves need macOS)."""
import base64
import json
from urllib.parse import quote

import pytest

from tests.support_privacidad import assert_files_clean, assert_no_leak, carries, leaks

TYPED = 'Correct Horse "9" Battery!'


def test_a_value_with_quotes_is_seen_in_a_body_an_argument_list_and_a_json_file(tmp_path):
    body = {"accion": "guardar", "host": "acme.wd1.myworkdayjobs.com", "cuenta": "ana@example.com"}
    for operation in ("guardar", "reemplazar"):
        for form in (TYPED, base64.b64encode(TYPED.encode()).decode(), quote(TYPED)):
            assert leaks([{**body, "accion": operation, "clave": form}], TYPED)
        assert not leaks([{**body, "accion": operation}], TYPED)
    assert leaks([["add-generic-password", "-w", TYPED]], TYPED)  # a process's own arguments, as the stub logs them
    (tmp_path / "log.json").write_text(json.dumps({"campos": {"password": TYPED}}))
    with pytest.raises(AssertionError):
        assert_files_clean([tmp_path / "log.json"], TYPED)
    assert_files_clean([], TYPED)


def test_a_failing_check_prints_neither_the_value_nor_its_encodings():
    for call in (lambda: assert_no_leak([{"clave": TYPED, "nota": [TYPED]}], TYPED), lambda: assert_no_leak([], TYPED)):
        with pytest.raises(AssertionError) as caught:
            call()
        shown = str(caught.value)
        assert not carries(shown, TYPED) and "Correct Horse" not in shown
