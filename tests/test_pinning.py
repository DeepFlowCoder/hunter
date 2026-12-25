"""Every install is pinned and reproducible, and no package from PyPI runs beside the release's update signing key.

Intent source: the request that no unpinned package runs beside the key that signs Hunter's update lists and that every
install is reproducible: requirement files pinned by hash and taken only as wheels for the app, CI and the bundle; the
signing in a step that runs the standard library alone; every action pinned by commit with its tag in a comment; the
bundled Python's hash kept in the repository; and a test that fails when a requirement has no hash or an action is not
pinned. Then the follow-up that the iPhone workflow, which still ran `brew install xcodegen` by name, take XcodeGen at a
fixed version with a checked hash. Then that the transcription setup install its pinned pip alone before the rest,
because the pip a new venv brings stopped on mlx-audio's metadata before installing anything. Then that Dependabot's
weekly pip update leave the transcription setup's uv-compiled files alone, since it bumped their version lines, kept
some old hashes and proposed tokenizers 1.0 against a transformers that needs it below 0.24. The files read here are
the ones pip, the packaging script, Dependabot and GitHub Actions read.
"""
import base64
import hashlib
import os
import re
import shlex
import shutil
import stat
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
WORKFLOWS = ROOT / ".github" / "workflows"
REQUIREMENTS = sorted(ROOT.glob("requirements*.txt")) + sorted((ROOT / "tooling").glob("requirements*.txt"))
KEY_SECRET = "secrets.HUNTER_LLAVE_ACTUALIZACIONES"
SIGNATURE = base64.b64encode(bytes(range(64))).decode()

PINNED = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*==[A-Za-z0-9.!+_-]+(?: ?; [^\\]+?)?((?:\s+--hash=sha256:[0-9a-f]{64})+)")
# `pip install`, `pip3 install` and the packaging script's "${PIP[@]}" install, up to the end of that shell command.
# A quoted run counts whole, so a quoted path may hold a space; a quote left open ends the text, as in an echo message.
PIP_INSTALL = re.compile(r"\bpip3?\b(?:\[@\]\}\"?)?\s+install\b((?:[^\n;|&>\"']|\"[^\"\n]*\"|'[^'\n]*')*)",
                         re.IGNORECASE)
# pip options whose next word is their value, not a package to install.
VALUE_OPTIONS = {"-r", "--requirement", "-t", "--target", "--only-binary", "--prefix", "--root"}
ACTION = re.compile(r"[\w.-]+/[\w.-]+(?:/[\w./-]+)?@[0-9a-f]{40}")
USES_LINE = re.compile(r"^\s*(?:-\s+)?uses:\s*['\"]?([^\s'\"#]+)['\"]?\s*(#.*)?$")
TAG_COMMENT = re.compile(r"#\s*v\d+(?:\.\d+)*\s*$")
BREW_INSTALL = re.compile(r"\bbrew\s+(?:install|reinstall|upgrade)\b")
XCODEGEN_SUMS = ROOT / "ios" / "xcodegen" / "SHA256SUMS"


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
    # split as the shell does: the setups quote their absolute paths, and a checkout under Application Support has a space
    bad, words = [], shlex.split(arguments)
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
    """Runs a tooling module the way the signing job does: python3 -E -S -m, no site-packages and no PYTHON* variables."""
    return subprocess.run([sys.executable, "-E", "-S", "-m", f"tooling.{Path(script).stem}", *map(str, args)],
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
    assert {recordings.REQUIREMENTS_PIP, recordings.REQUIREMENTS_ENV, recordings.REQUIREMENTS_DIAR} <= set(REQUIREMENTS)
    env = recordings.REQUIREMENTS_ENV.read_text(encoding="utf-8")
    for name in ("mlx-audio", "huggingface-hub"):
        assert re.search(rf"^{name}==", env, re.M), f"{name} is not pinned in the transcription requirements"


def test_the_requirement_files_are_found_wherever_the_app_runs():
    from tooling import recordings
    for path in (recordings.REQUIREMENTS_PIP, recordings.REQUIREMENTS_ENV, recordings.REQUIREMENTS_DIAR):
        assert path.is_absolute() and path.is_file()
        assert str(path) in recordings.ENV_STEPS + recordings.DIAR_STEPS


def test_dependabot_leaves_out_exactly_the_requirement_files_uv_compiles():
    updates = yaml.safe_load((ROOT / ".github" / "dependabot.yml").read_text(encoding="utf-8"))["updates"]
    pip = next(update for update in updates if update["package-ecosystem"] == "pip")
    compiled = {path.relative_to(ROOT).as_posix() for path in REQUIREMENTS
                if re.search(r"^# Regenerate: uv pip compile ", path.read_text(encoding="utf-8"), re.M)}
    assert compiled, "no requirement file names its uv pip compile line: the rule checked nothing"
    # exclude-paths are relative to `directory`; an exact path only ever matches that one file
    assert pip["directory"] == "/"
    excluded = set(pip.get("exclude-paths", []))
    assert excluded == compiled, f"Dependabot would hand-bump {compiled - excluded} or skip {excluded - compiled}"


def test_the_transcription_setup_installs_the_pinned_pip_alone_before_the_rest(tmp_path):
    from tooling import recordings
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    # python3 -m venv <env> leaves an env whose python only records how pip was asked to install
    _program(bin_dir, "python3", '#!/bin/sh\nmkdir -p "$3/bin"\n'
             'printf \'#!/bin/sh\\necho "$*" >> "$RECORD"\\n\' > "$3/bin/python"\nchmod +x "$3/bin/python"\n')
    record = tmp_path / "record"
    env = {**os.environ, "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}", "RECORD": str(record)}
    subprocess.run(["sh", "-c", recordings.ENV_STEPS.format(data=tmp_path / "data")], env=env, check=True)
    assert record.read_text(encoding="utf-8").splitlines() == [
        f"-m pip install -r {recordings.REQUIREMENTS_PIP}", f"-m pip install -r {recordings.REQUIREMENTS_ENV}"]
    pins = [line for line in _logical_lines(recordings.REQUIREMENTS_PIP) if not line.startswith("--")]
    assert [line.split("==")[0] for line in pins] == ["pip"], pins


def test_no_workflow_or_script_installs_from_homebrew_by_name():
    found = [where for where, text in _scripts() if BREW_INSTALL.search(text)]
    assert not found, f"brew installs whatever version its formula holds that day: {found}"


def test_the_kept_xcodegen_sum_is_one_release_zip_with_its_version():
    text = XCODEGEN_SUMS.read_text(encoding="utf-8")
    # the workflow reads it with `read`, which fails under `bash -e` on a last line without its newline
    assert text.endswith("\n") and len(text.splitlines()) == 1, text
    assert re.fullmatch(r"[0-9a-f]{64}  xcodegen-\d+\.\d+\.\d+\.zip", text.strip()), text


def _program(folder, name, text):
    path = folder / name
    path.write_text(text, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IEXEC)


def _xcodegen_zip(path, line):
    """A release zip laid out like XcodeGen's: its bin/xcodegen writes `line`, where it runs and its arguments."""
    script = f'#!/bin/sh\necho "{line} $(pwd -P) $*" >> "$RECORD"\n'
    info = zipfile.ZipInfo("xcodegen/bin/xcodegen")
    info.external_attr = 0o100755 << 16
    with zipfile.ZipFile(path, "w") as z:
        z.writestr(info, script)
    return path


def _run_xcodegen_step(tmp_path, served):
    """Runs ios/xcodegen/generate.sh, the one script ios.yml and the TestFlight upload call, with the download and the unzip stood in for."""
    script = (ROOT / "ios" / "xcodegen" / "generate.sh").read_text(encoding="utf-8")
    bin_dir, workspace, runner_temp = tmp_path / "bin", tmp_path / "workspace", tmp_path / "runner"
    for folder in (bin_dir, workspace / "ios" / "xcodegen", runner_temp):
        folder.mkdir(parents=True)
    kept = _xcodegen_zip(tmp_path / "kept.zip", "xcodegen")
    sum_line = f"{hashlib.sha256(kept.read_bytes()).hexdigest()}  xcodegen-9.8.7.zip\n"
    (workspace / "ios" / "xcodegen" / "SHA256SUMS").write_text(sum_line, encoding="utf-8")
    (workspace / "ios" / "xcodegen" / "generate.sh").write_text(script, encoding="utf-8")
    other = _xcodegen_zip(tmp_path / "other.zip", "other")
    _program(bin_dir, "curl", f"""#!{sys.executable}
import os, shutil, sys
with open(os.environ["RECORD"], "a") as record:
    record.write("curl " + sys.argv[-1] + "\\n")
shutil.copyfile(os.environ["SERVED"], sys.argv[sys.argv.index("-o") + 1])
""")
    _program(bin_dir, "unzip", f"""#!{sys.executable}
import os, sys, zipfile
with open(os.environ["RECORD"], "a") as record:
    record.write("unzip\\n")
args = sys.argv[1:]
dest = args[args.index("-d") + 1]
archive = next(a for a in args if not a.startswith("-") and a != dest)
with zipfile.ZipFile(archive) as z:
    for info in z.infolist():
        os.chmod(z.extract(info, dest), (info.external_attr >> 16) & 0o777)
""")
    # an xcodegen the runner image might carry on PATH; the step must never run it
    _program(bin_dir, "xcodegen", '#!/bin/sh\necho decoy >> "$RECORD"\n')
    record = tmp_path / "record.txt"
    record.touch()
    env = dict(os.environ, PATH=f"{bin_dir}{os.pathsep}{os.environ['PATH']}", RUNNER_TEMP=str(runner_temp),
               RECORD=str(record), SERVED=str(kept if served == "kept" else other))
    done = subprocess.run(["bash", "-e", "ios/xcodegen/generate.sh", str(runner_temp)], cwd=workspace, env=env, capture_output=True, text=True,
                          timeout=60)
    return done, record.read_text().splitlines(), workspace.resolve(), runner_temp


@pytest.mark.skipif(not shutil.which("shasum"), reason="the step checks the download with shasum")
def test_the_xcodegen_script_runs_the_xcodegen_whose_sum_is_kept_and_never_one_on_path(tmp_path):
    done, record, workspace, _ = _run_xcodegen_step(tmp_path, served="kept")
    assert done.returncode == 0, done.stdout + done.stderr
    assert record == ["curl https://github.com/yonaskolb/XcodeGen/releases/download/9.8.7/xcodegen.zip", "unzip",
                      f"xcodegen {workspace} --version", f"xcodegen {workspace / 'ios'} generate"]


@pytest.mark.skipif(not shutil.which("shasum"), reason="the step checks the download with shasum")
def test_the_xcodegen_script_stops_on_a_download_that_is_not_the_kept_one_before_unpacking_it(tmp_path):
    done, record, _, runner_temp = _run_xcodegen_step(tmp_path, served="other")
    assert done.returncode != 0
    assert record == ["curl https://github.com/yonaskolb/XcodeGen/releases/download/9.8.7/xcodegen.zip"]
    assert not (runner_temp / "xcodegen").exists()


def test_the_iphone_workflow_and_the_testflight_upload_both_generate_the_project_through_the_one_pinned_script():
    """Bug guarded: a second copy of the download step that skips the sha256 check the tests above cover."""
    ios = (WORKFLOWS / "ios.yml").read_text(encoding="utf-8")
    upload = (ROOT / "tooling" / "testflight_upload.sh").read_text(encoding="utf-8")
    assert 'bash ios/xcodegen/generate.sh "$RUNNER_TEMP"' in ios
    assert 'bash ios/xcodegen/generate.sh "$WORK"' in upload
    assert "XcodeGen/releases/download" not in ios + upload
