"""What leaves this computer for the public Hunter repository carries nothing of the person's.

Intent sources: the approved plan for making Hunter public ("el árbol versionado ya es el público; el escaneo
revisa rangos de commits; una guardia pre-push rechaza raíz privada, nombre real y términos privados y nunca
imprime un término"). Every test builds small synthetic repositories; none touches the network. Leak samples are
assembled from pieces so this file passes the scan it tests.
"""
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from tooling import publicar

HERE = Path(__file__).resolve().parent.parent
PUBLIC = "DeepFlowCoder"
TERMS = "# terms\nPersona Ejemplo\nproyecto-hermano\n"
TASK_KEY = "HUNT-" + "40"
VOCABULARY = "lo pidió el capi" + "tán"
OTHER_PROJECT = "built like Infini" + "tary"
HOME_PATH = "see /Users/" + "someone/Library/x"
FINDINGS = "Detalle de docs/" + "findings.md"
OLD_NAME = "cd ~/ruta/a/job-search-as-a-" + "process"


def _env(name=PUBLIC, **extra):
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    mail = f"{name.replace(' ', '').lower()}@users.noreply.example.invalid"
    env.update(GIT_AUTHOR_NAME=name, GIT_AUTHOR_EMAIL=mail, GIT_COMMITTER_NAME=name, GIT_COMMITTER_EMAIL=mail,
               GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_SYSTEM=os.devnull)
    env.update(extra)
    return {k: v for k, v in env.items() if v is not None}


def _git(cwd, *args, check=True, **env):
    return subprocess.run(["git", *args], cwd=cwd, env=_env(**env), check=check, capture_output=True, text=True)


def _commit(r, files, message="change", name=PUBLIC, parent=True, **env):
    if not parent:
        _git(r, "checkout", "-q", "--orphan", "private-line")
        _git(r, "rm", "-rqf", "--ignore-unmatch", ".")
    for path, text in files.items():
        (r / path).parent.mkdir(parents=True, exist_ok=True)
        (r / path).write_text(text, encoding="utf-8")
    _git(r, "add", "-A")
    _git(r, "commit", "-q", "-m", message, **{"GIT_AUTHOR_NAME": name, "GIT_COMMITTER_NAME": name, **env})
    return _git(r, "rev-parse", "HEAD").stdout.strip()


@pytest.fixture
def repo(tmp_path, monkeypatch):
    r = tmp_path / "work"
    r.mkdir()
    _git(r, "init", "-q", "-b", "main")
    root = _commit(r, {"README.md": "# Hunter\n", "docs/app.md": "Hunter abre en tu Mac.\n"}, "Hunter 1.0")
    monkeypatch.setattr(publicar, "ROOT", r)
    priv = tmp_path / "privado.txt"
    priv.write_text(TERMS, encoding="utf-8")
    monkeypatch.setenv(publicar.ROOT_ENV, root)
    monkeypatch.setenv(publicar.TERMS_ENV, str(priv))
    return r, root, priv


def _problems(r, terms_path, *revs):
    shas = _git(r, "rev-list", *revs).stdout.split()
    return publicar.scan_range(shas, publicar.private_terms(terms_path))


@pytest.mark.parametrize("text,why", [
    (f"Task {TASK_KEY} decided this\n", "task key"),
    (f"{VOCABULARY}\n", "tool vocabulary"),
    (f"{OTHER_PROJECT}\n", "another project"),
    (f"{HOME_PATH}\n", "home path"),
    (f"{FINDINGS}\n", "private findings"),
    (f"{OLD_NAME}\n", "old repository name"),
    ("`job-search-as-a-" + "process` is the repository.\n", "old repository name"),
    ("escríbele a persona.real@" + "gmail.com\n", "personal email"),
    ("de Persona Ejemplo, con cariño\n", "private term #1"),
])
def test_a_leak_in_a_file_of_the_range_is_found_with_its_line(repo, text, why):
    r, root, priv = repo
    _commit(r, {"docs/app.md": "fine\n" + text})
    hits = _problems(r, priv, f"{root}..HEAD")
    assert [(place, n) for _, place, n, w in hits if why in w] == [("docs/app.md", 2)]


def test_a_leak_in_a_message_author_or_committer_is_found(repo):
    r, root, priv = repo
    _commit(r, {"a.txt": "x\n"}, f"fix: {VOCABULARY}")
    _commit(r, {"b.txt": "x\n"}, "ok", name="Persona Ejemplo", GIT_COMMITTER_NAME=PUBLIC)
    _commit(r, {"c.txt": "x\n"}, "ok", GIT_COMMITTER_NAME="Persona Ejemplo")
    places = sorted((place, why) for _, place, _, why in _problems(r, priv, f"{root}..HEAD"))
    assert places == [("author", "private term #1"), ("committer", "private term #1"),
                      ("message", "tool vocabulary")]


def test_only_commits_in_the_range_are_scanned(repo):
    r, root, priv = repo
    old = _commit(r, {"docs/app.md": f"{HOME_PATH}\n"})
    _commit(r, {"docs/app.md": "clean again\n"})
    assert _problems(r, priv, f"{old}..HEAD") == []
    assert [w for _, _, _, w in _problems(r, priv, f"{root}..HEAD")] == ["home path"]


def test_a_private_term_in_a_file_name_is_reported_without_the_name(repo):
    r, root, priv = repo
    _commit(r, {"docs/proyecto-hermano.md": "x\n"})
    (hit,) = _problems(r, priv, f"{root}..HEAD")
    assert hit[1:] == ("(file name)", 0, "private term #2")


def test_every_hit_of_a_file_with_a_private_term_in_its_name_hides_the_name(repo):
    r, root, priv = repo
    _commit(r, {"docs/proyecto-hermano.md": "de Persona Ejemplo\n"})
    hits = _problems(r, priv, f"{root}..HEAD")
    assert sorted((place, n) for _, place, n, _ in hits) == [("(file name)", 0), ("(file name)", 1)]


def test_a_built_in_leak_in_a_file_name_is_reported_without_the_name(repo):
    r, root, priv = repo
    _commit(r, {f"docs/{TASK_KEY}.md": "fine\n"})
    (hit,) = _problems(r, priv, f"{root}..HEAD")
    assert hit[1:] == ("(file name)", 0, "task key")


def test_deleted_and_binary_files_do_not_stop_the_scan(repo):
    r, root, priv = repo
    (r / "docs/app.md").unlink()
    (r / "blob.bin").write_bytes(b"\xff\xfe\x00")
    _commit(r, {})
    assert _problems(r, priv, f"{root}..HEAD") == []


def test_the_gmail_guide_placeholders_and_technical_names_are_not_leaks(repo):
    r, root, priv = repo
    _commit(r, {"docs/app.md": "nombre.apellido@gmail.com, nombreapellido@gmail.com\n"
                               "Keychain `job-search-as-a-process.gmail`, local.job-search-as-a-process.busqueda, "
                               "job-search-as-a-process-discover/1.0\n"})
    assert _problems(r, priv, f"{root}..HEAD") == []


@pytest.mark.parametrize("term,text", [
    ("Zoe Quinteros", "Con cariño, Zoé Quinteros\n"),
    ("Zoé Quinteros", "con cariño, zoe quinteros\n"),
    ("Zoe Quinteros", "Zoe\u0301 Quinteros, decomposed accent: Zoe Quinterós\n"),
])
def test_private_terms_match_across_accents_and_case(repo, tmp_path, term, text):
    r, root, _ = repo
    _commit(r, {"docs/app.md": text})
    terms = tmp_path / "t.txt"
    terms.write_text(term + "\n", encoding="utf-8")
    assert {w for _, _, _, w in _problems(r, terms, f"{root}..HEAD")} == {"private term #1"}


def test_scan_refuses_to_run_without_the_private_terms_file(tmp_path):
    with pytest.raises(publicar.Refused, match="private terms file missing"):
        publicar.private_terms(tmp_path / "nope.txt")


def test_scan_refuses_an_empty_terms_file(tmp_path):
    empty = tmp_path / "empty.txt"
    empty.write_text("# nothing\n", encoding="utf-8")
    with pytest.raises(publicar.Refused, match="no terms"):
        publicar.private_terms(empty)


def test_private_list_is_the_main_checkouts_never_a_worktrees_own(repo, tmp_path, monkeypatch):
    main = repo[0]
    wt = tmp_path / "wt"
    _git(main, "worktree", "add", "-q", "-b", "side", str(wt))
    (wt / "data").mkdir()
    (wt / "data" / "publicar_privado.txt").write_text("a guess\n", encoding="utf-8")
    monkeypatch.setattr(publicar, "ROOT", wt)
    assert publicar._default_private() == main.resolve() / "data" / "publicar_privado.txt"


def test_range_command_prints_places_and_reasons_but_never_the_term(repo, capsys):
    r, root, _ = repo
    _commit(r, {"docs/app.md": "de Persona Ejemplo\n"})
    assert publicar.main(["rango", f"{root}..HEAD"]) == 1
    err = capsys.readouterr().err
    assert "docs/app.md" in err and "private term #1" in err and "Persona" not in err


# --- the pre-push guard, through real git pushes ---------------------------------------------------------------

@pytest.fixture
def pushing(repo, tmp_path):
    """The working repository wired like Hunter's: its own hooks, the guard's script, a bare remote named like the
    public one."""
    r, root, priv = repo
    shutil.copytree(HERE / ".githooks", r / ".githooks")
    (r / "tooling").mkdir()
    for script in ("publicar.py", "ganchos.sh"):
        shutil.copy(HERE / "tooling" / script, r / "tooling" / script)
    subprocess.run(["sh", "tooling/ganchos.sh"], cwd=r, env=_env(), check=True, capture_output=True)
    public = tmp_path / "DeepFlowCoder" / "hunter.git"
    public.parent.mkdir()
    _git(tmp_path, "init", "-q", "--bare", str(public))
    _git(r, "remote", "add", "public", str(public))
    _git(r, "remote", "add", "elsewhere", str(tmp_path / "elsewhere.git"))
    _git(tmp_path, "init", "-q", "--bare", str(tmp_path / "elsewhere.git"))
    env = {publicar.ROOT_ENV: root, publicar.TERMS_ENV: str(priv)}

    def push(remote="public", ref="HEAD:refs/heads/main"):
        return _git(r, "push", remote, ref, check=False, **env)

    def remote_head(remote="public"):
        out = _git(r, "ls-remote", remote, "refs/heads/main").stdout.split()
        return out[0] if out else None

    return r, root, push, remote_head


def test_a_clean_descendant_of_the_public_root_is_pushed(pushing):
    r, root, push, remote_head = pushing
    tip = _commit(r, {"docs/app.md": "Hunter abre en tu Mac, de nuevo.\n"}, "feat: nueva pantalla")
    done = push()
    assert done.returncode == 0, done.stderr
    assert remote_head() == tip


def test_a_commit_of_the_private_line_is_refused(pushing):
    r, root, push, remote_head = pushing
    _commit(r, {"README.md": "# Hunter\n"}, "private line", parent=False)
    done = push()
    assert done.returncode != 0 and "does not descend from the public root" in done.stderr
    assert remote_head() is None


def test_a_commit_under_the_real_name_is_refused_without_printing_it(pushing):
    r, root, push, remote_head = pushing
    _commit(r, {"docs/app.md": "otro cambio\n"}, "feat: algo", name="Persona Ejemplo")
    done = push()
    assert done.returncode != 0 and "author is not DeepFlowCoder" in done.stderr
    assert "Persona" not in done.stderr + done.stdout
    assert remote_head() is None


def test_a_private_term_in_a_pushed_file_is_refused_without_printing_it(pushing):
    r, root, push, remote_head = pushing
    _commit(r, {"docs/app.md": "gracias a proyecto-hermano\n"}, "docs: gracias")
    done = push()
    assert done.returncode != 0 and "docs/app.md line 1: private term #2" in done.stderr
    assert "hermano" not in done.stderr + done.stdout
    assert remote_head() is None


def test_a_leak_hidden_in_an_earlier_commit_of_the_push_is_refused(pushing):
    r, root, push, remote_head = pushing
    _commit(r, {"docs/app.md": f"{HOME_PATH}\n"}, "docs: una")
    _commit(r, {"docs/app.md": "limpio\n"}, "docs: dos")
    assert push().returncode != 0 and remote_head() is None


def test_a_rebased_branch_is_not_answerable_for_commits_the_remote_already_has(pushing):
    r, root, push, remote_head = pushing
    _commit(r, {"docs/app.md": "uno\n"}, "feat: uno")
    assert push("public", "HEAD:refs/heads/feature").returncode == 0
    _git(r, "checkout", "-q", "-b", "other", root)
    # a merge made by the host, under its own committer name: the guard would refuse it if it were in the push
    _commit(r, {"docs/other.md": "otro\n"}, "Merge pull request", GIT_COMMITTER_NAME="GitHub")
    assert _git(r, "push", "--no-verify", "public", "other:refs/heads/main").returncode == 0
    _git(r, "checkout", "-q", "main")
    _git(r, "rebase", "-q", "--onto", "other", root, "main")
    done = _git(r, "push", "--force", "public", "main:refs/heads/feature", check=False,
                **{publicar.ROOT_ENV: root, publicar.TERMS_ENV: str(r.parent / "privado.txt")})
    assert done.returncode == 0, done.stderr


def test_a_stale_tracking_ref_of_the_private_line_does_not_exempt_its_commits(pushing):
    r, root, push, remote_head = pushing
    # after `git remote set-url` the old remote's refs stay behind and point at the private line
    private = _commit(r, {"README.md": "# Hunter\n"}, "private line", name="Persona Ejemplo", parent=False)
    _git(r, "update-ref", "refs/remotes/public/old", private)
    done = push("public", "HEAD:refs/heads/feature")
    assert done.returncode != 0 and "does not descend from the public root" in done.stderr
    assert "Persona" not in done.stderr + done.stdout


def test_a_pushed_branch_or_tag_name_with_a_private_term_is_refused_without_printing_it(pushing):
    r, root, push, remote_head = pushing
    tip = _git(r, "rev-parse", "HEAD").stdout.strip()
    _git(r, "tag", "-a", "proyecto-hermano-1", "-m", "release")
    tag = _git(r, "rev-parse", "proyecto-hermano-1").stdout.strip()
    report = publicar.guard("public", "git@example.invalid:DeepFlowCoder/hunter.git",
                            [f"HEAD {tip} refs/heads/proyecto-hermano {'0' * 40}",
                             f"refs/tags/x {tag} refs/tags/proyecto-hermano-1 {'0' * 40}"])
    assert report.count("ref name: private term #2") == 2
    assert "hermano" not in "\n".join(report)


def test_a_later_leaky_push_is_still_refused(pushing):
    r, root, push, remote_head = pushing
    _commit(r, {"docs/app.md": "uno\n"}, "docs: uno")
    assert push().returncode == 0
    _commit(r, {"docs/app.md": "gracias a Persona Ejemplo\n"}, "docs: dos")
    assert push().returncode != 0


def test_a_linked_worktree_on_a_branch_without_the_hooks_is_still_guarded(pushing):
    r, root, push, remote_head = pushing
    wt = r.parent / "wt"
    _git(r, "worktree", "add", "-q", "-b", "old-line", str(wt), root)
    assert not (wt / ".githooks").exists()
    _commit(wt, {"README.md": "# Hunter\n"}, "private line", parent=False)
    done = _git(wt, "push", "public", "HEAD:refs/heads/main", check=False,
                **{publicar.ROOT_ENV: root, publicar.TERMS_ENV: str(r.parent / "privado.txt")})
    assert done.returncode != 0 and "does not descend from the public root" in done.stderr
    assert remote_head() is None


def test_the_guard_refuses_when_the_private_terms_file_is_missing(pushing, tmp_path):
    r, root, push, remote_head = pushing
    _commit(r, {"docs/app.md": "uno\n"}, "docs: uno")
    done = _git(r, "push", "public", "HEAD:refs/heads/main", check=False,
                **{publicar.ROOT_ENV: root, publicar.TERMS_ENV: str(tmp_path / "nope.txt")})
    assert done.returncode != 0 and "private terms file missing" in done.stderr
    assert remote_head() is None


def test_the_guard_refuses_when_the_public_root_is_not_in_the_repository(pushing):
    r, root, push, remote_head = pushing
    done = _git(r, "push", "public", "HEAD:refs/heads/main", check=False,
                **{publicar.ROOT_ENV: "1" * 40, publicar.TERMS_ENV: str(r.parent / "privado.txt")})
    assert done.returncode != 0 and "public root commit is not in this repository" in done.stderr


def test_a_push_to_another_remote_is_not_checked(pushing):
    r, root, push, remote_head = pushing
    _commit(r, {"docs/app.md": "de Persona Ejemplo\n"}, "docs: privado", name="Persona Ejemplo")
    done = push("elsewhere")
    assert done.returncode == 0, done.stderr


def test_an_annotated_tag_under_the_real_name_is_refused(pushing):
    r, root, push, remote_head = pushing
    _git(r, "tag", "-a", "v1", "-m", "release", GIT_COMMITTER_NAME="Persona Ejemplo")
    done = _git(r, "push", "public", "refs/tags/v1", check=False,
                **{publicar.ROOT_ENV: root, publicar.TERMS_ENV: str(r.parent / "privado.txt")})
    assert done.returncode != 0 and "tagger is not DeepFlowCoder" in done.stderr


def test_the_repository_hooks_still_run_the_global_commit_msg_hook(pushing, tmp_path):
    # This machine's layout: ~/.gitconfig exists without hooksPath, which lives in ~/.config/git/config.
    r, *_ = pushing
    home = tmp_path / "home"
    (home / ".config" / "git").mkdir(parents=True)
    hooks = home / "global-hooks"
    hooks.mkdir()
    (hooks / "commit-msg").write_text("#!/bin/sh\ngrep -q BLOCKED \"$1\" && exit 1\nexit 0\n", encoding="utf-8")
    (hooks / "commit-msg").chmod(0o755)
    (home / ".gitconfig").write_text("[init]\n\tdefaultBranch = main\n", encoding="utf-8")
    (home / ".config" / "git" / "config").write_text(f"[core]\n\thooksPath = {hooks}\n", encoding="utf-8")
    layout = dict(HOME=str(home), XDG_CONFIG_HOME=None, GIT_CONFIG_GLOBAL=None)
    (r / "x.txt").write_text("x\n", encoding="utf-8")
    _git(r, "add", "-A")
    blocked = _git(r, "commit", "-q", "-m", "BLOCKED by the global rule", check=False, **layout)
    allowed = _git(r, "commit", "-q", "-m", "docs: fine", check=False, **layout)
    assert (blocked.returncode, allowed.returncode) == (1, 0)


# --- armar: the one-commit copy, kept until the move is finished ------------------------------------------------------

def test_armar_writes_the_committed_tree_as_one_commit_by_the_chosen_identity(repo, tmp_path):
    r, root, priv = repo
    (r / "tooling").mkdir()
    (r / "tooling/app.sh").write_text("#!/bin/sh\necho hi\n", encoding="utf-8")
    (r / "tooling/app.sh").chmod(0o755)
    (r / "tooling/version.py").write_text('VERSION = "1.0"\n', encoding="utf-8")
    _commit(r, {})
    (r / "docs/app.md").write_text("EDITED, NOT COMMITTED\n", encoding="utf-8")
    out = tmp_path / "out"
    publicar.build(out, PUBLIC, f"{PUBLIC}@users.noreply.example.invalid", private_path=priv)
    assert "EDITED" not in (out / "docs/app.md").read_text(encoding="utf-8")
    assert os.access(out / "tooling/app.sh", os.X_OK) and not os.access(out / "docs/app.md", os.X_OK)
    log = _git(out, "log", "--format=%an|%cn|%s").stdout.split("\n")[:-1]
    assert log == [f"{PUBLIC}|{PUBLIC}|Hunter 1.0"]


@pytest.mark.parametrize("nombre,correo,place", [
    (PUBLIC, "persona.real@" + "gmail.com", r"\(--correo\):1 personal email"),
    ("Persona Ejemplo", "a@users.noreply.example.invalid", r"\(--nombre\):1 private term"),
])
def test_armar_refuses_a_private_identity_and_writes_nothing(repo, tmp_path, nombre, correo, place):
    out = tmp_path / "out"
    with pytest.raises(publicar.Refused, match=place):
        publicar.build(out, nombre, correo, private_path=repo[2])
    assert not out.exists()


def test_armar_refuses_a_leak_in_the_tree_and_a_non_empty_folder(repo, tmp_path):
    r, root, priv = repo
    _commit(r, {"docs/app.md": f"{HOME_PATH}\n"})
    with pytest.raises(publicar.Refused, match="docs/app.md:1 home path"):
        publicar.build(tmp_path / "out", PUBLIC, "a@users.noreply.example.invalid", private_path=priv)
    full = tmp_path / "full"
    full.mkdir()
    (full / "keep.txt").write_text("mine\n", encoding="utf-8")
    with pytest.raises(publicar.Refused, match="not empty"):
        publicar.build(full, PUBLIC, "a@users.noreply.example.invalid", private_path=priv)


# --- the tree that is public ------------------------------------------------------------------------------------

def test_the_tracked_tree_is_the_public_one():
    tracked = publicar.tracked_files("HEAD")
    assert "docs/" + "findings.md" not in tracked and "publicacion/README.md" not in tracked
    assert not any(f.startswith(("data/", "Opportunities/", "recordings/")) for f in tracked)
    assert publicar.blob("README.md").decode("utf-8").startswith("# Hunter\n")
    assert f"Copyright (c) 2026 {PUBLIC}" in publicar.blob("LICENSE").decode("utf-8")


def test_the_tracked_tree_has_no_builtin_leak():
    tree = {f: publicar.blob(f) for f in publicar.tracked_files("HEAD")}
    assert publicar.scan(tree, ["qwxv-no-such-" + "term"]) == []


def test_the_hooks_are_tracked_as_executables():
    modes = {line.split("\t", 1)[1]: line.split()[0] for line in publicar.git("ls-tree", "-r", "HEAD").splitlines()}
    assert modes[".githooks/pre-push"] == modes[".githooks/commit-msg"] == modes["tooling/ganchos.sh"] == "100755"
