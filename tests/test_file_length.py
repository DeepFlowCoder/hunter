"""Cap on the length of every file in tooling/.

Intent: app.py had grown to 3,651 lines
and was split by screen; no tooling file may pass 1,000 lines. Files that were already
over when the cap began are listed in EXCEPTIONS with their size then; an exception can
only go down, and is deleted once its file fits.
"""
import glob
import os

CAP = 1000
TOOLING = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tooling")
EXCEPTIONS = {"discover.py": 1100}


def lengths(folder=TOOLING):
    out = {}
    for path in glob.glob(os.path.join(folder, "*.py")):
        with open(path, encoding="utf-8") as f:
            out[os.path.basename(path)] = len(f.read().splitlines())
    return out


def violations(sizes, exceptions=EXCEPTIONS, cap=CAP):
    bad = {n: s for n, s in sizes.items() if s > exceptions.get(n, cap)}
    bad.update({n: sizes.get(n) for n in exceptions if sizes.get(n, 0) <= cap})  # stale exception
    return bad


def test_no_tooling_file_passes_the_cap_or_its_exception():
    sizes = lengths()
    assert {"app.py", "decidir_ui.py", "discover.py"} <= set(sizes)
    assert violations(sizes) == {}


def test_the_check_flags_growth_over_cap_over_exception_and_stale_exceptions(tmp_path):
    (tmp_path / "ok.py").write_text("x = 1\n" * CAP)
    (tmp_path / "long.py").write_text("x = 1\n" * (CAP + 1))
    (tmp_path / "grown.py").write_text("x = 1\n" * 1301)
    (tmp_path / "fits.py").write_text("x = 1\n" * 10)
    sizes = lengths(str(tmp_path))
    assert violations(sizes, {"grown.py": 1300, "fits.py": 1200}) == {"long.py": CAP + 1, "grown.py": 1301, "fits.py": 10}
