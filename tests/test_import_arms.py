"""Both arms of each dual import block bind the same names, read with ast (stdlib only).

Intent: a tooling module imports its siblings twice. The bare arm (`import x`) runs when
the app starts from tooling/; the `from tooling import x` arm runs when the module is
imported as a package, which is how pyright and the tests load it. A name bound by one
arm and not the other breaks only in one of the two ways of running, so nothing else
would catch it. A dual block is a `try` whose body imports and whose `except ImportError`
handler imports; its names are those the import statements of each arm bind.
"""
import ast
import os

TOOLING = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tooling")


def bound(statements):
    """Names bound by the import statements directly in a block."""
    names = set()
    for statement in statements:
        if isinstance(statement, ast.Import):
            names.update(alias.asname or alias.name.split(".")[0] for alias in statement.names)
        elif isinstance(statement, ast.ImportFrom):
            names.update(alias.asname or alias.name for alias in statement.names)
    return names


def catches_import_error(handler):
    return isinstance(handler.type, ast.Name) and handler.type.id == "ImportError"


def dual_blocks(source):
    """(line, bare-arm names, package-arm names) for every dual import block in a source."""
    blocks = []
    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, ast.Try):
            continue
        for handler in node.handlers:
            if not catches_import_error(handler):
                continue
            bare, package = bound(node.body), bound(handler.body)
            if bare and package:
                blocks.append((node.lineno, bare, package))
    return blocks


def mismatches(folder=TOOLING):
    """{module: [(line, names only the bare arm binds, names only the package arm binds)]} for differing blocks."""
    out = {}
    for name in sorted(os.listdir(folder)):
        if not name.endswith(".py"):
            continue
        with open(os.path.join(folder, name), encoding="utf-8") as f:
            found = [(line, bare - package, package - bare) for line, bare, package in dual_blocks(f.read())]
        differing = [item for item in found if item[1] or item[2]]
        if differing:
            out[name] = differing
    return out


def test_both_arms_of_every_dual_import_block_bind_the_same_names():
    with open(os.path.join(TOOLING, "discover.py"), encoding="utf-8") as f:
        assert dual_blocks(f.read()), "the reader must see the dual blocks it checks"
    assert mismatches() == {}


def test_a_block_whose_arms_differ_is_reported(tmp_path):
    (tmp_path / "drift.py").write_text(
        "try:\n"
        "    import alpha\n"
        "    from beta import gamma\n"
        "except ImportError:\n"
        "    from tooling import alpha\n"
    )
    (tmp_path / "same.py").write_text(
        "try:\n"
        "    import alpha as a\n"
        "except ImportError:  # pragma: no cover\n"
        "    from tooling import alpha as a\n"
    )
    assert mismatches(str(tmp_path)) == {"drift.py": [(1, {"gamma"}, set())]}
