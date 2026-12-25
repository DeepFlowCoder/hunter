"""AGENTS.md has a byte cap that only goes down, and every file, route and test it names exists.

Intent: the maintainer's request that AGENTS.md cost less on every agent session and stop growing unchecked: prune it to
at most 40 KB by moving detail into docs/ and keeping the rule and a pointer, with a byte-cap test that only lowers and a
test that every file, route and test it names exists. Every session loads the whole file, so each byte is paid on every
task, and a rule that names something gone misleads the next session without anyone noticing.
"""
import ast
import fnmatch
import re
import subprocess
from pathlib import Path

from tests.test_app import running  # noqa: F401 (fixture)
from tests.test_discover import env  # noqa: F401 (fixture)
from tests.test_local_fonts import fetch

ROOT = Path(__file__).resolve().parents[1]
AGENTS = ROOT / "AGENTS.md"

# Shrink-only. When AGENTS.md ends up more than SLACK below CAP, lower CAP to the new size plus SLACK at most; never
# raise it: move a feature's detail into its docs/ page instead. CAP started under the 40 KB ceiling the maintainer set.
CAP = 32_000
SLACK = 4_000

# Gitignored and absent from a clone: a path under them names the person's data, never a repository file.
PRIVATE = {"data", "Opportunities", "recordings"}
# A bare name with one of these endings names a repository file; any other dotted word (`app.lock`, `uso.jsonl`) is an
# attribute or a private file and is not checked.
FILE_ENDINGS = (".py", ".sh", ".swift", ".js", ".yml", ".md", ".txt", ".toml", ".ini", ".json", ".html", ".css")


def _text():
    return AGENTS.read_text(encoding="utf-8")


def _tokens():
    return re.findall(r"`([^`\n]+)`", _text())


def _tracked():
    out = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, check=True).stdout
    return [p for p in out.decode("utf-8").split("\0") if p]


def _top_dirs():
    return {p.name for p in ROOT.iterdir() if p.is_dir()} - {".git"} - PRIVATE


def _named():
    """(paths, bare file names, tests, routes) that AGENTS.md names inside backticks."""
    paths, bare, tests, routes = set(), set(), set(), set()
    tops = _top_dirs()
    for token in _tokens():
        method, _, rest = token.partition(" ")
        if method in ("GET", "POST") and rest.startswith("/") and " " not in rest:
            routes.add((method, rest))
            continue
        if token.startswith("/") and " " not in token:
            routes.add((None, token))
            continue
        words = token.split()
        for i, word in enumerate(words):
            if i and words[i - 1] == "-m" and word.split(".")[0] in tops:
                word = word.replace(".", "/") + ".py"  # python3 -m tests.eval_caso
            path, _, name = word.partition("::")
            if "/" in path and path.split("/")[0] in tops:
                paths.add(path)
                if name:
                    tests.add((path, name))
            elif "/" not in path and path.endswith(FILE_ENDINGS):
                bare.add(path)
            elif re.fullmatch(r"test_\w+", path):
                tests.add((None, path))
    return paths, bare, tests, routes


def _exists(path):
    pattern = re.sub(r"<[^>]*>", "*", path)
    if "*" in pattern:
        return bool(list(ROOT.glob(pattern.rstrip("/"))))
    target = ROOT / pattern
    return target.is_dir() if pattern.endswith("/") else target.exists()


def _defines(source, name):
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and node.name == name:
            return True
    return False


def test_agents_md_stays_under_its_cap():
    size = len(AGENTS.read_bytes())
    assert size <= CAP, (f"AGENTS.md is {size} bytes, over its cap of {CAP}: move a feature's detail into its docs/ page "
                         "and keep here the rule and the pointer")


def test_the_cap_follows_the_file_down():
    size = len(AGENTS.read_bytes())
    assert size >= CAP - SLACK, f"AGENTS.md shrank to {size} bytes: lower CAP in this file to {size + SLACK} or less"


def test_every_file_and_test_agents_md_names_exists():
    paths, bare, tests, _ = _named()
    assert paths and bare, "found no file names in AGENTS.md: the reader no longer understands its backticks"
    tracked = _tracked()
    missing = sorted(p for p in paths if not _exists(p))
    missing += sorted(name for name in bare
                      if not any(fnmatch.fnmatch(f, name) or fnmatch.fnmatch(f, "*/" + name) for f in tracked))
    for path, name in sorted(tests, key=str):
        files = [ROOT / path] if path else sorted((ROOT / "tests").rglob("*.py"))
        if not any(f.is_file() and _defines(f.read_text(encoding="utf-8"), name) for f in files):
            missing.append(f"{path or 'tests/'}::{name}")
    assert not missing, f"AGENTS.md names what the repository does not have: {missing}"


def test_every_route_agents_md_names_is_served(running):
    _, _, _, routes = _named()
    assert routes, "found no routes in AGENTS.md: the reader no longer understands its backticks"
    handler = running.app.server.RequestHandlerClass
    tables = {"GET": set(handler.GET), "POST": set(handler.POST)}
    # A cookie-less request outside every door gets the session refusal; a door answers before the session check.
    refusal = fetch(running.app.port, "/agents-md-no-such-route")[::2]
    missing = []
    for method, route in sorted(routes, key=str):
        route = route.split("?")[0]
        head, _, last = route.rpartition("/")
        for path in (f"{head}/{alt}" for alt in last.split("|")):
            keys = tables[method] if method else tables["GET"] | tables["POST"]
            if path.endswith("*"):
                prefix = path[:-1]
                served = (any(k.startswith(prefix) for k in keys)
                          or fetch(running.app.port, prefix + "agents-md-probe")[::2] != refusal)
            else:
                served = path in keys
            if not served:
                missing.append(f"{method or ''} {path}".strip())
    assert not missing, f"AGENTS.md names routes the app does not serve: {missing}"
