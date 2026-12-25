"""Import boundaries between tooling modules, read with ast (stdlib only).

Intent: the screens (`*_ui`, `*_html`, `ui_base`) are the top layer, `app.py` is the
only entry point, and import cycles may not grow. Every rule is a shrink-only
baseline: an exception or cycle member that no longer exists fails the test, so
the list is deleted down as the code is fixed, like tests/test_file_length.py.
Both import forms count, at module level and inside functions: `import x` and
`from tooling import x`, plus the bare fallback `from x import y`.
"""
import ast
import os

TOOLING = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tooling")

SCREENS = {
    "agente_tarjeta_ui", "bank_ui", "cards_html", "caso_ui", "consent_ui", "copiloto_ui", "cv_ui", "datos_ui", "deck_ui", "decidir_ui", "decision_cards_html",
    "correo_proceso_ui", "documents_ui", "drafting_ui", "ensayo_ui", "oferta_ui",
    "fit_review_ui", "fit_ui", "flow_html", "gmail_guide_ui", "home_ui", "inicio_ui", "intake_ui", "memoria_ui", "perfil_publico_ui", "phone_guide_ui", "phone_ui",
    "historial_ui", "panels_html", "por_enviar_ui", "prefill_ui", "prep_ui", "proceso_ui", "profile_summary_ui", "profile_ui", "recordings_ui",
    "referrals_ui", "settings_ui", "sources_rows_ui", "sources_ui", "survey_ui", "ui_base", "vacante_html", "vacante_ui", "voz_ui",
}

# Logic modules that still import a screen, written (importer, screen). Only shrinks.
EXCEPTIONS = {
    ("app_core", "ui_base"),
    ("copiloto", "flow_html"),
    ("llm_jobs", "bank_ui"),
    ("profile_edit", "fit_ui"),
    ("profile_edit", "ui_base"),
    ("survey", "fit_ui"),
    ("targets_edit", "ui_base"),
}

# Modules in an import cycle once function-level imports count. Only shrinks.
LAZY_CYCLES = [
    {
        "applications", "bank", "board_discovery", "capture", "career_sites", "claims", "datos",
        "discover", "documents", "drafting", "getonboard", "gmail_alerts", "interview_coach",
        "interviews", "linkedin_alerts", "mail_replies", "outreach", "prefill",
        "prep", "providers", "recordings", "second_reader", "workflow",
    },
    {"report", "triage"},
]


def read_imports(folder=TOOLING):
    """({module: modules it imports at any depth}, {module: same at module level only})."""
    names = {f[:-3] for f in os.listdir(folder) if f.endswith(".py")}
    every, top = {}, {}
    for name in names:
        with open(os.path.join(folder, name + ".py"), encoding="utf-8") as f:
            tree = ast.parse(f.read())
        every[name], top[name] = set(), set()

        def add(target, depth):
            if target in names and target != name:
                every[name].add(target)
                if depth == 0:
                    top[name].add(target)

        def walk(node, depth):
            for child in ast.iter_child_nodes(node):
                if isinstance(child, ast.Import):
                    for alias in child.names:
                        parts = alias.name.split(".")
                        add(parts[1] if parts[0] == "tooling" and len(parts) > 1 else parts[0], depth)
                elif isinstance(child, ast.ImportFrom):
                    parts = (child.module or "").split(".")
                    if parts == ["tooling"] or (child.level and not child.module):
                        for alias in child.names:
                            add(alias.name, depth)
                    elif parts[0] == "tooling" and len(parts) > 1:
                        add(parts[1], depth)
                    else:
                        add(parts[0], depth)
                inner = isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
                walk(child, depth + (1 if inner else 0))

        walk(tree, 0)
    return every, top


def cycles(edges):
    """Strongly connected components with more than one module (iterative Tarjan)."""
    index, low, stack, on, out = {}, {}, [], set(), []
    for root in sorted(edges):
        if root in index:
            continue
        work = [(root, iter(sorted(edges[root])))]
        index[root] = low[root] = len(index)
        stack.append(root)
        on.add(root)
        while work:
            node, it = work[-1]
            for nxt in it:
                if nxt not in index:
                    index[nxt] = low[nxt] = len(index)
                    stack.append(nxt)
                    on.add(nxt)
                    work.append((nxt, iter(sorted(edges.get(nxt, ())))))
                    break
                if nxt in on:
                    low[node] = min(low[node], index[nxt])
            else:
                work.pop()
                if work:
                    low[work[-1][0]] = min(low[work[-1][0]], low[node])
                if low[node] == index[node]:
                    comp = set()
                    while True:
                        member = stack.pop()
                        on.discard(member)
                        comp.add(member)
                        if member == node:
                            break
                    if len(comp) > 1:
                        out.append(comp)
    return out


def upward_imports(every, screens=SCREENS):
    """(importer, screen) pairs where a module outside the screens and app.py reaches a screen."""
    return {(m, t) for m, ts in every.items() for t in ts if t in screens and m not in screens and m != "app"}


def grown_cycles(found, allowed):
    """Modules in a cycle that no allowed cycle holds, plus allowed members that left every cycle."""
    now = set().union(*found) if found else set()
    ever = set().union(*allowed)
    return {"new": sorted(now - ever), "stale": sorted(ever - now)}


def test_screens_are_imported_only_by_app_other_screens_or_the_listed_exceptions():
    every, _ = read_imports()
    assert SCREENS <= set(every)
    # Logic below the screens must not depend on rendering; a screen import from logic couples them.
    assert upward_imports(every) - EXCEPTIONS == set()


def test_an_exception_for_an_import_that_no_longer_exists_fails():
    every, _ = read_imports()
    assert EXCEPTIONS - upward_imports(every) == set()


def test_no_tooling_module_imports_app():
    every, _ = read_imports()
    # app.py is the entry point that wires every screen; importing it back would run the server's setup twice.
    assert sorted(m for m, ts in every.items() if "app" in ts) == []


def test_module_level_imports_have_no_cycles():
    _, top = read_imports()
    # A cycle among top-level imports breaks on import order; function-level ones are the only tolerated kind.
    assert cycles(top) == []


def test_function_level_cycles_only_shrink():
    every, _ = read_imports()
    # Function-level imports hide the cycle until runtime; the set may lose modules, never gain them.
    assert grown_cycles(cycles(every), LAZY_CYCLES) == {"new": [], "stale": []}


def test_the_checks_see_planted_violations_in_both_import_forms(tmp_path):
    files = {
        "ui_base.py": "",
        "logic.py": "from tooling import ui_base\n",
        "other.py": "def f():\n    import ui_base\n",
        "backwards.py": "import tooling.app\n",
        "a.py": "from tooling import b\n",
        "b.py": "try:\n    import c\nexcept ImportError:\n    from tooling import c\n",
        "c.py": "from tooling.a import x\n",
        "lazy_a.py": "def f():\n    from tooling import lazy_b\n",
        "lazy_b.py": "import lazy_a\n",
        "app.py": "from tooling import ui_base\n",
    }
    for name, body in files.items():
        (tmp_path / name).write_text(body)
    every, top = read_imports(str(tmp_path))
    assert upward_imports(every, {"ui_base"}) == {("logic", "ui_base"), ("other", "ui_base")}
    assert [m for m, ts in every.items() if "app" in ts] == ["backwards"]
    assert cycles(top) == [{"a", "b", "c"}]
    assert sorted(map(sorted, cycles(every))) == [["a", "b", "c"], ["lazy_a", "lazy_b"]]
    assert grown_cycles([{"a", "b"}], [{"a", "b", "z"}]) == {"new": [], "stale": ["z"]}
    assert grown_cycles([{"a", "b", "y"}], [{"a", "b"}]) == {"new": ["y"], "stale": []}


def test_the_conftest_guard_names_a_bare_tooling_module_and_a_tooling_path():
    from conftest import TOOLING as folder, leaked_tooling

    class Loaded:
        __file__ = os.path.join(folder, "triage.py")

    class Elsewhere:
        __file__ = "/usr/lib/python3/report.py"

    now = {"triage": Loaded(), "report": Elsewhere(), "tooling.triage": Loaded()}
    assert leaked_tooling({}, [], now, [folder]) == (["triage"], [folder])
    assert leaked_tooling(now, [folder], now, [folder]) == ([], [])
