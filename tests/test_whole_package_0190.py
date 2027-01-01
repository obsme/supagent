"""(0.19.0) The package is whole: every file it imports, at once or inside a function, is in it."""
from __future__ import annotations

import ast
import builtins
import importlib
import pathlib
import symtable

import pytest

ROOT = pathlib.Path(__file__).resolve().parent.parent / "supagent"
FILES = sorted(ROOT.rglob("*.py"))
FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef)


def _imports(path):
    """(module, name or None, line) of each import of supagent, wherever it is written."""
    for n in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(n, ast.Import):
            yield from ((a.name, None, n.lineno) for a in n.names if a.name.split(".")[0] == "supagent")
        elif isinstance(n, ast.ImportFrom) and not n.level and (n.module or "").split(".")[0] == "supagent":
            yield from ((n.module, a.name, n.lineno) for a in n.names)


def test_the_tests_read_this_tree():
    import supagent

    assert pathlib.Path(supagent.__file__).resolve().parent == ROOT
    with pytest.raises(ModuleNotFoundError):
        importlib.import_module("supagent.no_such_part")


@pytest.mark.parametrize("path", FILES, ids=lambda p: str(p.relative_to(ROOT)))
def test_every_import_is_in_the_package(app, path):
    lost = []
    with app.app_context():
        for module, name, line in _imports(path):
            try:
                m = importlib.import_module(module)
                if name and name != "*" and not hasattr(m, name):
                    importlib.import_module(f"{module}.{name}")
            except ImportError as ex:
                lost.append(f"line {line}: {ex}")
            else:
                where = m.__file__ or list(m.__path__)[0]       # (a folder without __init__.py)
                if not str(pathlib.Path(where).resolve()).startswith(str(ROOT)):
                    lost.append(f"line {line}: {module} is read from {where}")
    assert not lost, lost


# ---- every name used is defined: Python only says it on the day the line runs, and some lines run once a month
BUILT_IN = set(dir(builtins)) | {"__name__", "__file__", "__doc__", "__path__", "__dict__", "__annotations__", "__class__", "__module__", "__qualname__"}


def _module(path):
    parts = ["supagent", *path.relative_to(ROOT).with_suffix("").parts]
    return ".".join(parts[:-1] if parts[-1] == "__init__" else parts)


def _undefined(text):
    """(function, name) of the names read in a function or at the top that nothing defines."""
    table, out = symtable.symtable(text, "x", "exec"), []
    own = {s.get_name() for s in table.get_symbols() if s.is_assigned() or s.is_imported() or s.is_namespace()} | BUILT_IN
    own |= {x for n in ast.walk(ast.parse(text)) if isinstance(n, ast.Global) for x in n.names}

    def look(t):
        out.extend((t.get_name(), s.get_name()) for s in t.get_symbols() if s.is_referenced() and (s.is_global() or t is table) and s.get_name() not in own)
        for c in t.get_children():
            look(c)
    look(table)
    return out


def _attributes(tree):
    """(function's or file's imports, name, attribute, line) of each `module.name` read, where `module` was imported from supagent."""
    def imported(node):
        found, stack = {}, list(ast.iter_child_nodes(node))
        while stack:
            n = stack.pop()
            if isinstance(n, FUNCTIONS):
                continue
            if isinstance(n, ast.ImportFrom) and not n.level and (n.module or "").split(".")[0] == "supagent":
                found.update({a.asname or a.name: f"{n.module}.{a.name}" for a in n.names})
            elif isinstance(n, (ast.Import, ast.ImportFrom)):
                found.update({(a.asname or a.name).split(".")[0]: "" for a in n.names})
            elif isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store):
                found.setdefault(n.id, "")
            stack.extend(ast.iter_child_nodes(n))
        return found

    def scan(node, known):
        known = {**known, **imported(node)}
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
            known.update({a.arg: "" for a in [*node.args.posonlyargs, *node.args.args, *node.args.kwonlyargs, node.args.vararg, node.args.kwarg] if a is not None})
        stack = list(ast.iter_child_nodes(node))
        while stack:
            n = stack.pop()
            if isinstance(n, FUNCTIONS):
                yield from scan(n, known)
                continue
            if isinstance(n, ast.Attribute) and isinstance(n.ctx, ast.Load) and isinstance(n.value, ast.Name) and known.get(n.value.id):
                yield known[n.value.id], n.attr, n.lineno
            stack.extend(ast.iter_child_nodes(n))
    yield from scan(tree, {})


def test_every_name_used_is_defined():
    lost = [f"{p.relative_to(ROOT)}: {f}: {name}" for p in FILES for f, name in _undefined(p.read_text(encoding="utf-8"))]
    assert not lost, lost


def _twice(text: str) -> list[str]:
    """The functions, classes and constants that a file defines two times at its top: the second one hides the first."""
    seen, out = set(), []
    for node in ast.parse(text).body:
        targets = node.targets if isinstance(node, ast.Assign) else [node.target] if isinstance(node, ast.AnnAssign) else []
        names = [node.name] if isinstance(node, (ast.FunctionDef, ast.ClassDef)) else [a.asname or a.name.partition(".")[0] for a in node.names] if isinstance(node, (ast.Import, ast.ImportFrom)) else [
            n.id for t in targets for n in ast.walk(t) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)]      # (A, B = 1, 2 too: a second LONG hid the 400 days of "since when")
        used = {n.id for n in ast.walk(node) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load)}
        out += [n for n in names if n in seen and n not in used]      # (X = X + more: on purpose)
        seen |= set(names)
    return out


def test_no_name_is_defined_twice():
    """Seen while writing: a new function named as an older one of the same file; the older one was gone, without a word."""
    twice = [f"{p.relative_to(ROOT)}: {n}" for p in FILES for n in _twice(p.read_text(encoding="utf-8"))]
    assert not twice, twice
    assert _twice("def a(): pass\nB = 1\ndef a(x): pass\nB = B + 1\n") == ["a"]
    assert _twice("A, B = 1, 2\nB = 3\nfrom x import c\ndef c(): pass\n") == ["B", "c"]


def test_every_function_of_another_file_exists(app):
    modules, lost = {_module(p) for p in FILES}, []
    with app.app_context():
        for p in FILES:
            for module, name, line in _attributes(ast.parse(p.read_text(encoding="utf-8"))):
                if module in modules and not hasattr(importlib.import_module(module), name) and f"{module}.{name}" not in modules:
                    lost.append(f"{p.relative_to(ROOT)}, line {line}: {module}.{name}")
    assert not lost, lost


def test_these_checks_see_a_fault():
    assert _undefined("import os\ndef f(a):\n    b = 1\n    return a, b, os, lost\n") == [("f", "lost")]
    assert _undefined("X = 1\ndef f():\n    return [X + y for y in (1, 2)]\n") == []
    text = "from supagent.light import say\ndef f(q):\n    return say.no_such(q), q.other\ndef g(say):\n    return say.mine\n"
    assert list(_attributes(ast.parse(text))) == [("supagent.light.say", "no_such", 3)]
