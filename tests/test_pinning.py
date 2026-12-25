"""Every install is pinned and reproducible, and no package from PyPI runs beside the release's update signing key.

Intent source: the request that no unpinned package runs beside the key that signs Hunter's update lists and that every
install is reproducible: requirement files pinned by hash and taken only as wheels for the app, CI and the bundle; the
signing in a step that runs the standard library alone; every action pinned by commit with its tag in a comment; the
bundled Python's hash kept in the repository; and a test that fails when a requirement has no hash or an action is not
pinned. The files read here are the ones pip, the packaging script and GitHub Actions read.
"""
import base64
import re
import stat
import subprocess
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
WORKFLOWS = ROOT / ".github" / "workflows"
REQUIREMENTS = sorted(ROOT.glob("requirements*.txt")) + sorted((ROOT / "tooling").glob("requirements*.txt"))
KEY_SECRET = "secrets.HUNTER_LLAVE_ACTUALIZACIONES"
SIGNATURE = base64.b64encode(bytes(range(64))).decode()

PINNED = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*==[A-Za-z0-9.!+_-]+(?: ?; [^\\]+?)?((?:\s+--hash=sha256:[0-9a-f]{64})+)")
# `pip install`, `pip3 install` and the packaging script's "${PIP[@]}" install, up to the end of that shell command.
PIP_INSTALL = re.compile(r"\bpip3?\b(?:\[@\]\}\"?)?\s+install\b([^\n;|&>]*)", re.IGNORECASE)
# pip options whose next word is their value, not a package to install.
VALUE_OPTIONS = {"-r", "--requirement", "-t", "--target", "--only-binary", "--prefix", "--root"}
ACTION = re.compile(r"[\w.-]+/[\w.-]+(?:/[\w./-]+)?@[0-9a-f]{40}")
USES_LINE = re.compile(r"^\s*(?:-\s+)?uses:\s*['\"]?([^\s'\"#]+)['\"]?\s*(#.*)?$")
TAG_COMMENT = re.compile(r"#\s*v\d+(?:\.\d+)*\s*$")


def _logical_lines(path):
    """A requirements file's lines as pip reads them: continuations joined, comments and blank lines dropped."""
    text = path.read_text(encoding="utf-8").replace("\\\n", " ")
    return [line.split(" #", 1)[0].strip() for line in text.splitlines()
            if line.strip() and not line.lstrip().startswith("#")]


def _workflows():
    return {path.name: yaml.safe_load(path.read_text(encoding="utf-8")) for path in sorted(WORKFLOWS.glob("*.yml"))}


def _steps(workflow):
    for name, job in workflow["jobs"].items():
        for step in job.get("steps", []):
            yield name, job, step


def _scripts():
    """(where, text) of every shell text that could install a package: workflow steps and the repository's scripts."""
    for file, workflow in _workflows().items():
        for job, _, step in _steps(workflow):
            if "run" in step:
                yield f"{file} {job}", step["run"]
    for path in sorted((ROOT / "tooling").rglob("*.sh")):
        yield str(path.relative_to(ROOT)), path.read_text(encoding="utf-8")


def _bare_packages(arguments):
    """The words after `pip install` that name a package or a file pip would read without hashes."""
    bad, words = [], [w.strip("\"'") for w in arguments.split()]
    for i, word in enumerate(words):
        previous = words[i - 1] if i else ""
        if previous in ("-r", "--requirement"):
            if Path(word).name not in {p.name for p in REQUIREMENTS}:
                bad.append(word)
        elif not word.startswith("-") and previous not in VALUE_OPTIONS:
            bad.append(word)
    if not any(w in ("-r", "--requirement") for w in words):
        bad.append("(no requirements file)")
    return bad


def test_every_requirement_is_one_version_with_the_hash_of_each_of_its_wheels():
    assert ROOT / "requirements.txt" in REQUIREMENTS
    for path in REQUIREMENTS:
        lines = _logical_lines(path)
        assert "--require-hashes" in lines, f"{path.name} does not turn on pip's hash checking"
        assert "--only-binary :all:" in lines, f"{path.name} lets pip build a package from source"
        for line in lines:
            if line in ("--require-hashes", "--only-binary :all:"):
                continue
            if line.startswith("-r "):
                assert (ROOT / line[3:].strip()) in REQUIREMENTS, f"{path.name} includes an unknown file: {line}"
                continue
            assert PINNED.fullmatch(line), f"{path.name}: not one exact version with its sha256 hashes: {line[:80]}"


def test_every_pip_install_reads_only_the_hashed_requirement_files():
    found = set()
    for where, text in _scripts():
        for m in PIP_INSTALL.finditer(text.replace("\\\n", " ")):
            found.add(where)
            assert not _bare_packages(m.group(1)), f"{where}: pip install outside the hashed files: {m.group(0).strip()}"
    # the bundle's install and the CI jobs' must be among those read, or the rule above checked nothing
    assert "tooling/empaquetar.sh" in found and any(".yml " in where for where in found), found


def test_every_action_is_pinned_to_a_commit_with_its_tag_beside_it():
    for path in sorted(WORKFLOWS.glob("*.yml")):
        raw = [m for m in map(USES_LINE.match, path.read_text(encoding="utf-8").splitlines()) if m]
        workflow = yaml.safe_load(path.read_text(encoding="utf-8"))
        parsed = [step["uses"] for _, _, step in _steps(workflow) if "uses" in step]
        parsed += [job["uses"] for job in workflow["jobs"].values() if "uses" in job]
        # every uses the runner reads is on a line of its own, so its comment can be checked
        assert sorted(m.group(1) for m in raw) == sorted(parsed), path.name
        for m in raw:
            uses, comment = m.group(1), m.group(2) or ""
            if uses.startswith("./"):
                continue
            assert ACTION.fullmatch(uses), f"{path.name}: {uses} is not pinned to a 40-character commit"
            assert TAG_COMMENT.search(comment), f"{path.name}: {uses} does not name its tag in a comment"


def test_the_jobs_that_hold_the_signing_key_install_nothing_and_run_python_alone():
    holders = []
    for file, workflow in _workflows().items():
        for name, job in workflow["jobs"].items():
            if KEY_SECRET not in str(job):
                continue
            holders.append(f"{file} {name}")
            for step in job["steps"]:
                assert not step.get("uses", "").startswith("actions/setup-python"), f"{file} {name}: {step['uses']}"
                run = step.get("run", "")
                for tool in ("pip", "venv", "pytest", "brew", "npm"):
                    assert not re.search(rf"\b{tool}\b", run), f"{file} {name} runs {tool}"
                for m in re.finditer(r"\bpython3?\b(.{0,7})", run):
                    assert m.group(0) == "python3 -E -S ", f"{file} {name}: {m.group(0)!r} may load site-packages"
    assert holders, f"no job reads {KEY_SECRET}: the rule above checked nothing"


def _sign_update(folder):
    """Stands in for Sparkle's sign_update: prints its documented line for whatever file it is given."""
    script = folder / "sign_update"
    script.write_text(f"#!{sys.executable}\nprint('sparkle:edSignature=\"{SIGNATURE}\" length=\"1234\"')\n")
    script.chmod(script.stat().st_mode | stat.S_IEXEC)
    return script


def _alone(script, *args):
    """Runs a tooling script the way the signing job does: python3 -E -S, no site-packages and no PYTHON* variables."""
    return subprocess.run([sys.executable, "-E", "-S", str(ROOT / "tooling" / script), *map(str, args)],
                          capture_output=True, text=True, cwd=ROOT, timeout=60)


def test_the_list_of_versions_is_written_and_signed_on_the_standard_library_alone(tmp_path):
    notes = tmp_path / "novedades" / "1.1.md"
    notes.parent.mkdir()
    notes.write_text("## Qué hay de nuevo\n\n- Un cambio explicado para una persona.\n", encoding="utf-8")
    dmg = tmp_path / "Hunter-apple-silicon.dmg"
    dmg.write_bytes(b"imagen")
    out = tmp_path / "lista.xml"
    done = _alone("lista_versiones.py", "--sign-update", _sign_update(tmp_path), "--key-file", tmp_path / "llave",
                  "--version", "1.1", "--dmg", dmg, "--notas", notes, "--salida", out,
                  "--url", "https://github.com/DeepFlowCoder/hunter/releases/download/v1.1/Hunter-apple-silicon.dmg")
    assert done.returncode == 0, done.stderr
    xml = out.read_text(encoding="utf-8")
    assert "<sparkle:shortVersionString>1.1</sparkle:shortVersionString>" in xml
    assert f'sparkle:edSignature="{SIGNATURE}"' in xml


def test_the_key_check_reaches_its_verdict_on_the_standard_library_alone(tmp_path):
    # A signature that is not the built-in public key's: the check must get as far as comparing, not fail importing.
    done = _alone("verificar_llave.py", "--sign-update", _sign_update(tmp_path),
                  "--key-file", tmp_path / "llave")
    assert (done.returncode, done.stdout.strip()) == (1, "no coincide: el secreto no es la llave de CLAVE_PUBLICA")
    assert "Traceback" not in done.stderr


def test_the_kept_runtime_hashes_are_for_the_python_the_bundle_downloads():
    script = (ROOT / "tooling" / "empaquetar.sh").read_text(encoding="utf-8")
    tag = re.search(r'^PBS_TAG="([^"]+)"$', script, re.M).group(1)
    py = re.search(r'^PBS_PY="([^"]+)"$', script, re.M).group(1)
    kept = (ROOT / "tooling" / "python" / "SHA256SUMS").read_text(encoding="utf-8").splitlines()
    assert sorted(line.split()[1] for line in kept) == [
        f"cpython-{py}+{tag}-{arch}-apple-darwin-install_only.tar.gz" for arch in ("aarch64", "x86_64")]
    assert all(re.fullmatch(r"[0-9a-f]{64}", line.split()[0]) for line in kept)


def test_the_transcription_setups_install_only_from_their_hashed_files_and_never_upgrade_pip_by_name():
    sys.path.insert(0, str(ROOT))
    from tooling import recordings
    texts = {"ENV_STEPS": recordings.ENV_STEPS, "DIAR_STEPS": recordings.DIAR_STEPS,
             "docs/interview-recordings.md": (ROOT / "docs" / "interview-recordings.md").read_text(encoding="utf-8")}
    for where, text in texts.items():
        installs = list(PIP_INSTALL.finditer(text))
        assert installs, f"{where} installs nothing: the rule checked nothing"
        for m in installs:
            assert not _bare_packages(m.group(1)), f"{where}: pip install outside the hashed files: {m.group(0).strip()}"
            assert not re.search(r"\s(-U|--upgrade)\b", m.group(1)), f"{where}: pip is upgraded unpinned: {m.group(0).strip()}"
    assert recordings.REQUIREMENTS_ENV in REQUIREMENTS and recordings.REQUIREMENTS_DIAR in REQUIREMENTS
    env = recordings.REQUIREMENTS_ENV.read_text(encoding="utf-8")
    for name in ("pip", "mlx-audio", "huggingface-hub"):
        assert re.search(rf"^{name}==", env, re.M), f"{name} is not pinned in the transcription requirements"


def test_the_requirement_files_are_found_wherever_the_app_runs():
    from tooling import recordings
    for path in (recordings.REQUIREMENTS_ENV, recordings.REQUIREMENTS_DIAR):
        assert path.is_absolute() and path.is_file()
        assert str(path) in recordings.ENV_STEPS + recordings.DIAR_STEPS
