#!/usr/bin/env python3
"""Keeps what is published of Hunter free of the person's own data.

    python3 tooling/publicar.py rango origin/main..HEAD    # scan a range of commits
    python3 tooling/publicar.py guardia REMOTO URL         # the pre-push guard (reads git's stdin)

The repository itself is public, so the scan runs on every commit that would leave this
computer, and on the whole tree of each pushed tip:
- Each commit's files (names and text), its message, its author and its committer are scanned
  for built-in leaks (task keys, the words the maker's tools use, absolute home paths, personal
  email addresses, the old repository name) and for each line of the private terms file
  (`data/publicar_privado.txt`, gitignored: the person's own name, contacts, other projects).
  The scan refuses to run without that file.
- The tree of each pushed tip is scanned the same way, so a leak already in the public history
  is still refused. Continuous integration (`pruebas`) runs the built-in part of that tree scan
  through `tests/test_publicar.py`; the private terms exist only on this computer.
- Pushing to the public repository also requires every pushed commit to descend from the public
  root and to have the public name as author and committer (`guardia`, called by
  `.githooks/pre-push`).
- Output names a commit, a place and a reason, never the text that matched.
Nothing here talks to GitHub: the guard only reads the local repository.
"""
import argparse
import os
import re
import subprocess
import sys
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

PUBLIC_ROOT = "379deb1e6747f72fb5ddfb885d68cbd769a0f493"
PUBLIC_NAME = "DeepFlowCoder"
PUBLIC_REPO = re.compile(r"[:/]DeepFlowCoder/hunter(\.git)?/?$", re.I)
ROOT_ENV = "HUNTER_RAIZ_PUBLICA"
TERMS_ENV = "HUNTER_TERMINOS_PRIVADOS"
MAX_SHOWN = 20


def _default_private():
    """data/ is gitignored, so a worktree has none: always read the main checkout's list, never a worktree's own."""
    try:
        common = Path(subprocess.run(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"], cwd=ROOT,
                                     check=True, capture_output=True, text=True).stdout.strip())
        return common.parent / "data" / "publicar_privado.txt"
    except (subprocess.CalledProcessError, OSError):
        return ROOT / "data" / "publicar_privado.txt"


PRIVATE = _default_private()

# A bracketed letter keeps this file from matching its own patterns when it is scanned.
BUILTIN = [
    (re.compile(r"\bHUNT-\d+\b"), "task key"),
    (re.compile(r"captai[n]|capit[aá]n|first[ ]mate|crewmat[e]", re.I), "tool vocabulary"),
    (re.compile(r"infinitar[y]", re.I), "another project"),
    (re.compile(r"/Users/[A-Za-z0-9._-]+"), "home path"),
    (re.compile(r"docs/finding[s]\.md"), "private findings"),
    # Only the repository's old name: Keychain services, bundle ids and the user agent keep it as a prefix or suffix.
    (re.compile(r"(?<![.\w-])job-search-as-a-proces[s](?![\w-]|\.\w)"), "old repository name"),
]
# Test fixtures use invented mail domains, so only addresses at free personal providers are
# suspect; the two generic placeholders the Gmail guide teaches with are the exception.
PERSONAL_MAIL = re.compile(r"[A-Za-z0-9._%+-]+@(gmail|googlemail|outlook|hotmail|live|icloud|me|yahoo|proton|protonmail)\.[a-z.]+", re.I)
MAIL_PLACEHOLDERS = {"nombre.apellido@gmail.com", "nombreapellido@gmail.com"}


class Refused(Exception):
    pass


def git(*args):
    return subprocess.run(["git", *args], cwd=ROOT, check=True, capture_output=True, text=True).stdout


def tracked_files(ref="HEAD"):
    return [f for f in git("ls-tree", "-r", "--name-only", ref).splitlines() if f]


def tree_blobs(ref):
    """{path: bytes} of the files tracked at ref, read in two git processes. -z keeps each name as git stores it and
    quotePath=false keeps accented names unquoted, so a name is never printed quoted. Gitlinks hold no file here."""
    listed = subprocess.run(["git", "-c", "core.quotePath=false", "ls-tree", "-r", "-z", ref], cwd=ROOT, check=True,
                            capture_output=True).stdout.decode("utf-8")
    ids = {}
    for entry in filter(None, listed.split("\0")):
        meta, path = entry.split("\t", 1)
        _, kind, oid = meta.split()
        if kind == "blob":
            ids[path] = oid
    blobs = _read_blobs(sorted(set(ids.values())))
    return {path: blobs[oid] for path, oid in ids.items()}


def blob(path, ref="HEAD"):
    return subprocess.run(["git", "show", f"{ref}:{path}"], cwd=ROOT, check=True, capture_output=True).stdout


def private_terms(path=None):
    p = Path(path or os.environ.get(TERMS_ENV) or PRIVATE)
    if not p.is_file():
        raise Refused(f"private terms file missing: {p}. Put one name, contact or other-project word per line; "
                      "it stays on this Mac and the scan will not run without it.")
    terms = [t.strip() for t in p.read_text(encoding="utf-8").splitlines() if t.strip() and not t.startswith("#")]
    if not terms:
        raise Refused(f"{p} has no terms; an empty list proves nothing")
    return terms


def fold(text):
    """Lowercase without accents, composed or not: 'José' and 'Jose' meet."""
    return "".join(c for c in unicodedata.normalize("NFKD", text.lower()) if not unicodedata.combining(c))


def _fold_terms(terms):
    return [fold(t) for t in terms]


def scan_text(text, folded_terms):
    """[(line number, why)] for one text; never echoes a private term's text. Folding is per character, so a term
    (one line of the terms file) is in the folded text exactly when some folded line holds it: the text is checked
    once per term, and only the terms it holds are searched line by line."""
    hits = []
    whole = fold(text)
    present = [(i, term) for i, term in enumerate(folded_terms) if term in whole]
    for n, line in enumerate(text.splitlines(), 1):
        for rx, why in BUILTIN:
            if rx.search(line):
                hits.append((n, why))
        for m in PERSONAL_MAIL.finditer(line):
            if m.group(0).lower() not in MAIL_PLACEHOLDERS:
                hits.append((n, "personal email address"))
        line_folded = fold(line)
        for i, term in present:
            if term in line_folded:
                hits.append((n, f"private term #{i + 1}"))
    return hits


def scan(files, terms):
    """files: {path: bytes}. Returns [(path, line number, why)]. A file whose name holds a private term or a built-in leak is
    reported as '(file name)' on every hit, so the report never repeats the name."""
    hits = []
    folded_terms = _fold_terms(terms)
    for path, data in sorted(files.items()):
        name_hits = scan_text(path, folded_terms)
        hits += [("(file name)", 0, why) for _, why in name_hits]
        shown = "(file name)" if name_hits else path
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            continue
        hits += [(shown, n, why) for n, why in scan_text(text, folded_terms)]
    return hits


def _commit(sha):
    an, ae, cn, ce, body = git("show", "-s", "--format=%an%x00%ae%x00%cn%x00%ce%x00%B", sha).split("\0", 4)
    return {"author": (an, ae), "committer": (cn, ce), "message": body}


def _changed_blobs(shas):
    """{blob id: (commit, path)} of every file version the commits introduce, first sighting wins."""
    seen = {}
    for sha in shas:
        out = git("-c", "core.quotePath=false", "diff-tree", "-r", "-m", "--root", "--no-commit-id", "--raw", sha)
        for line in out.splitlines():
            meta, _, path = line.partition("\t")
            _, new_mode, _, new_id, status = meta.split()[:5]
            if status[0] != "D" and new_mode != "160000":
                seen.setdefault(new_id, (sha, path))
    return seen


def _read_blobs(ids):
    """Blob contents by id, in one git process."""
    if not ids:
        return {}
    raw = subprocess.run(["git", "cat-file", "--batch"], cwd=ROOT, input="".join(f"{i}\n" for i in ids).encode(),
                         check=True, capture_output=True).stdout
    out, pos = {}, 0
    for i in ids:
        eol = raw.index(b"\n", pos)
        size = int(raw[pos:eol].split()[2])
        out[i] = raw[eol + 1:eol + 1 + size]
        pos = eol + 1 + size + 1
    return out


def scan_range(shas, terms):
    """[(commit, place, line number, why)] over the files, message, author and committer of each commit."""
    folded_terms = _fold_terms(terms)
    hits = []
    for sha in shas:
        facts = _commit(sha)
        for place, text in (("message", facts["message"]), ("author", "\n".join(facts["author"])),
                            ("committer", "\n".join(facts["committer"]))):
            hits += [(sha, place, n, why) for n, why in scan_text(text, folded_terms)]
    blobs = _changed_blobs(shas)
    contents = _read_blobs(list(blobs))
    for bid, (sha, path) in blobs.items():
        hits += [(sha, p, n, why) for p, n, why in scan({path: contents[bid]}, terms)]
    return hits


def not_public(shas, root):
    """[(commit, why)] for commits outside the public line: not descended from the public root, or under another name."""
    try:
        git("cat-file", "-e", f"{root}^{{commit}}")
    except subprocess.CalledProcessError:
        raise Refused("the public root commit is not in this repository, so nothing can be shown to descend from it")
    problems = []
    for sha in shas:
        facts = _commit(sha)
        if sha != root and subprocess.run(["git", "merge-base", "--is-ancestor", root, sha], cwd=ROOT).returncode:
            problems.append((sha, "does not descend from the public root"))
        for role in ("author", "committer"):
            if facts[role][0] != PUBLIC_NAME:
                problems.append((sha, f"{role} is not {PUBLIC_NAME}"))
    return problems


def pushed_commits(remote, local_sha, remote_sha, root):
    """Commits a push would add: what local_sha reaches that the remote already has. The remote has remote_sha (it
    advertised it itself) and the tracking refs that descend from the public root: after a rebase onto a newer public
    main, its commits (merge commits made by the host, other people's work) are already public. A tracking ref that
    does not descend from the root proves nothing: after `git remote set-url` or a recreated repository it still
    points at the old, private line."""
    spec = [local_sha, "--not"]
    refs = git("for-each-ref", "--format=%(objectname)", f"refs/remotes/{remote}/").split()
    spec += [r for r in refs if subprocess.run(["git", "merge-base", "--is-ancestor", root, r], cwd=ROOT,
                                               capture_output=True).returncode == 0]
    if set(remote_sha) != {"0"} and subprocess.run(["git", "cat-file", "-e", f"{remote_sha}^{{commit}}"],
                                                  cwd=ROOT, capture_output=True).returncode == 0:
        spec.append(remote_sha)
    return git("rev-list", *spec).split()


def _tag_problems(sha, folded_terms):
    """A pushed annotated tag exposes its tagger and message as well."""
    text = git("cat-file", "tag", sha)
    tagger = re.search(r"^tagger (.*?) <", text, re.M)
    problems = [why for _, why in scan_text(text, folded_terms)]
    if not tagger or tagger.group(1) != PUBLIC_NAME:
        problems.append(f"tagger is not {PUBLIC_NAME}")
    return problems


def guard(remote, url, lines, root=None, terms_path=None):
    """Pre-push check; lines are git's `<ref> <sha> <remote ref> <remote sha>`. Returns the report lines, [] when clean.
    A push to any other remote passes untouched."""
    if not PUBLIC_REPO.search(url):
        return []
    root = root or os.environ.get(ROOT_ENV) or PUBLIC_ROOT
    terms = private_terms(terms_path)
    folded_terms = _fold_terms(terms)
    report, commits, tips = [], [], []
    for line in lines:
        _, local_sha, ref, remote_sha = line.split()
        if set(local_sha) == {"0"}:
            continue
        report += [f"ref name: {why}" for _, why in scan_text(ref, folded_terms)]
        if git("cat-file", "-t", local_sha).strip() == "tag":
            report += [f"annotated tag: {why}" for why in _tag_problems(local_sha, folded_terms)]
            local_sha = git("rev-parse", f"{local_sha}^{{commit}}").strip()
        tips.append(local_sha)
        commits += [c for c in pushed_commits(remote, local_sha, remote_sha, root) if c not in commits]
    if commits:
        report += [f"{sha[:7]}: {why}" for sha, why in not_public(commits, root)]
        report += [f"{sha[:7]}: {place}" + (f" line {n}" if n else "") + f": {why}"
                   for sha, place, n, why in scan_range(commits, terms)]
    trees = {}
    for tip in tips:
        trees.setdefault(git("rev-parse", f"{tip}^{{tree}}").strip(), tip)
    for tip in trees.values():
        report += [f"{tip[:7]}: {place}" + (f" line {n}" if n else "") + f": {why}"
                   for place, n, why in scan(tree_blobs(tip), terms)]
    return report


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("rango")
    r.add_argument("rango", nargs="+", help="anything git rev-list accepts, such as origin/main..HEAD")
    g = sub.add_parser("guardia")
    g.add_argument("remoto")
    g.add_argument("url")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "rango":
            shas = git("rev-list", *a.rango).split()
            report = [f"{sha[:7]}: {place}" + (f" line {n}" if n else "") + f": {why}"
                      for sha, place, n, why in scan_range(shas, private_terms())]
            ok = f"{len(shas)} commits, nothing found"
        else:
            report = guard(a.remoto, a.url, [l for l in sys.stdin.read().splitlines() if l.strip()])
            ok = ""
    except (Refused, subprocess.CalledProcessError) as e:
        print(f"publicar: {e}", file=sys.stderr)
        return 1
    if report:
        print(f"publicar: {len(report)} problems, nothing was sent" if a.cmd == "guardia" else
              f"publicar: {len(report)} problems", file=sys.stderr)
        print("\n".join(f"  {l}" for l in report[:MAX_SHOWN]), file=sys.stderr)
        if len(report) > MAX_SHOWN:
            print(f"  ... and {len(report) - MAX_SHOWN} more", file=sys.stderr)
        return 1
    if ok:
        print(ok)
    return 0


if __name__ == "__main__":
    sys.exit(main())
