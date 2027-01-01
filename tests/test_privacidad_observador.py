"""The privacy observers of the window tests, run on synthetic data anywhere (the window tests themselves need macOS)."""
import base64
import json
import subprocess
import sys
from pathlib import Path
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
    # A log that mixes text lines with JSON rows: the row's decoded value is still examined, and a clean one passes.
    (tmp_path / "mixed.log").write_text("[INFO] started\n" + json.dumps({"campos": {"password": TYPED}}) + "\n[INFO] done\n")
    with pytest.raises(AssertionError):
        assert_files_clean([tmp_path / "mixed.log"], TYPED)
    (tmp_path / "clean.log").write_text("[INFO] started\n" + json.dumps({"campos": {"password": ""}}) + "\n")
    assert_files_clean([tmp_path / "clean.log"], TYPED)


def test_a_failing_check_prints_neither_the_value_nor_its_encodings():
    for call in (lambda: assert_no_leak([{"clave": TYPED, "nota": [TYPED]}], TYPED), lambda: assert_no_leak([], TYPED)):
        with pytest.raises(AssertionError) as caught:
            call()
        shown = str(caught.value)
        assert not carries(shown, TYPED) and "Correct Horse" not in shown


SYNTHETIC = """
from tests.support_privacidad import assert_files_clean, assert_no_leak

TYPED = 'Correct Horse "9" Battery!'
got = {"claveTrasGuardar": TYPED, "estado": "x"}
store = {"k": TYPED}


def test_naive():
    assert got["claveTrasGuardar"] == "" and store == {}


def test_bodies():
    assert_no_leak([{"clave": TYPED}], TYPED)


def test_plain_facts():
    cleared = got["claveTrasGuardar"] == "" and store == {}
    assert cleared


def test_outer(tmp_path):
    from tests.support_privacidad import carries
    report = "a report holding " + TYPED
    clean = not carries(report, TYPED)
    assert clean


def test_files(tmp_path):
    (tmp_path / "a.log").write_text("[INFO] x\\n" + '{"p": "Correct Horse \\\\"9\\\\" Battery!"}' + "\\n")
    assert_files_clean([tmp_path / "a.log"], TYPED)
"""


def test_the_formatted_report_of_a_failing_check_never_carries_the_value(tmp_path):
    """What pytest prints for a failed assert, not only the exception's message: a direct comparison shows its operands, a boolean does not."""
    (tmp_path / "test_synthetic.py").write_text(SYNTHETIC)
    root = Path(__file__).resolve().parent.parent
    done = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "--rootdir", str(tmp_path), str(tmp_path / "test_synthetic.py")],
                          cwd=tmp_path, env={"PATH": "/usr/bin:/bin", "PYTHONPATH": str(root), "PYTHONDONTWRITEBYTECODE": "1"},
                          capture_output=True, text=True, timeout=120)
    report = done.stdout + done.stderr
    failed_all = all(name in report for name in ("test_naive", "test_bodies", "test_plain_facts", "test_outer", "test_files"))
    naive, rest = report.split("test_bodies", 1)
    rest = rest.split("short test summary info")[0]  # the summary line repeats the naive assertion's first words
    naive_shows = carries(naive, TYPED)  # the direct comparison does show its operands: that is what the tests must never do
    others_quiet = not carries(rest, TYPED)
    # Facts only, so that this very test's own failure shows `assert False` and never the report it examined.
    assert failed_all  # every synthetic check failed, so each report was printed
    assert naive_shows
    assert others_quiet
