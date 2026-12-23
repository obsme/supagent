"""Every safety net tried: `try: ... except Exception: log.warning(...)` says "this part may fail, the rest goes on". While a whole
question, learning or page runs, each try of supagent it goes through fails once, on purpose; the whole must still end well.

How: the functions of the modules get a copy of their own code (same lines) in which each try begins by asking whether it must fail
now. Nothing of the product changes; the code is put back at the end."""
from __future__ import annotations

import ast
import builtins
import copy
import gc
import importlib
import json
import os
import sys
import traceback
import types

HERE = "/supagent/"


def _type_of(handler: ast.ExceptHandler, body: list) -> ast.expr | None:
    """The exception to raise for this handler to catch it (None: not one that can be made here)."""
    t = handler.type
    if t is None:
        return ast.Name("RuntimeError", ast.Load())
    options = t.elts if isinstance(t, ast.Tuple) else [t]
    inside = {a.asname or a.name.split(".")[0] for n in body for x in ast.walk(n) if isinstance(x, (ast.Import, ast.ImportFrom)) for a in x.names}
    for o in options:
        if isinstance(o, ast.Name) and o.id in ("Exception", "BaseException"):
            return ast.Name("RuntimeError", ast.Load())
        if isinstance(o, ast.Name) and isinstance(getattr(builtins, o.id, None), type) and not o.id.startswith("Unicode") and o.id not in ("SyntaxError", "ImportError", "ModuleNotFoundError"):
            return ast.Name(o.id, ast.Load())
    for o in options:
        base = o
        while isinstance(base, ast.Attribute):
            base = base.value
        if (o.attr if isinstance(o, ast.Attribute) else getattr(o, "id", "")) == "IntegrityError":
            return None                                           # "another process wrote the same row": that row would have to be there
        if isinstance(base, ast.Name) and base.id not in inside and not hasattr(builtins, base.id):
            return copy.deepcopy(o)
    return None


class _Ask(ast.NodeTransformer):
    def __init__(self, name: str) -> None:
        self.name, self.ids = name, []

    def visit_Try(self, node: ast.Try) -> ast.AST:
        self.generic_visit(node)
        asks = []
        for h in node.handlers:
            if isinstance(h.body[-1], ast.Raise):                 # said again to the caller: no net
                continue
            kind = _type_of(h, node.body)
            if kind is None:
                continue
            key = f"{self.name}:{h.lineno}"
            self.ids.append(key)
            asks.append(ast.If(ast.Call(ast.Name("__net__", ast.Load()), [ast.Constant(key)], []),
                               [ast.Raise(ast.Call(ast.Name("__net_error__", ast.Load()), [kind, ast.Constant(key)], []), None)], []))
        for a in asks:
            for x in ast.walk(a):                                 # counted as the line of the try, not of what it tries
                if "lineno" in getattr(x, "_attributes", ()):
                    x.lineno = x.end_lineno = node.lineno
                    x.col_offset, x.end_col_offset = node.col_offset, node.col_offset + 3
        node.body[:0] = asks
        return node


def _codes(code: types.CodeType, out: dict) -> dict:
    for c in code.co_consts:
        if isinstance(c, types.CodeType):
            out[(c.co_qualname, c.co_firstlineno)] = c
            _codes(c, out)
    return out


class Nets:
    """with Nets(skip) as n: n.trip(flow) -> [(net, the error that escaped)]."""

    def __init__(self, only: tuple[str, ...] = (), skip: tuple[str, ...] = ()) -> None:
        self.only, self.skip = only, skip
        self.done: list[str] = []
        self.armed = False
        self.kept: list = []
        self.ids: list[str] = []

    def _ask(self, key: str) -> bool:
        if not self.armed or key in self._seen:
            return False
        self._seen.add(key)
        self.done.append(key)
        return True

    @staticmethod
    def _error(kind, key):
        if issubclass(kind, json.JSONDecodeError):
            return kind(f"tried on purpose ({key})", "x", 0)
        try:
            return kind(f"tried on purpose ({key})")
        except TypeError:                                         # SQLAlchemy's: the statement, its parameters, the driver's error
            return kind(f"tried on purpose ({key})", {}, RuntimeError("tried on purpose"))

    def __enter__(self) -> "Nets":
        self._seen: set[str] = set()
        new: dict = {}
        import supagent

        root = os.path.dirname(supagent.__file__)                            # the modules are loaded when first used: now
        for here, _d, files in os.walk(root):
            for f in sorted(files):
                if f.endswith(".py") and not f.startswith("__"):
                    try:
                        importlib.import_module("supagent" + os.path.join(here, f)[len(root):-3].replace(os.sep, "."))
                    except ImportError:
                        pass
        for name, module in list(sys.modules.items()):
            path = getattr(module, "__file__", None) or ""
            if not name.startswith("supagent") or not path.endswith(".py"):
                continue
            short = path.split(HERE, 1)[-1] if HERE in path else path
            short = path[path.rindex("/supagent/") + len("/supagent/"):]
            if (self.only and not short.startswith(self.only)) or (self.skip and short.startswith(self.skip)):
                continue
            with open(path, encoding="utf-8") as fh:
                ask = _Ask(short)
                tree = ask.visit(ast.parse(fh.read(), path))
            self.ids += ask.ids
            new[path] = _codes(compile(ast.fix_missing_locations(tree), path, "exec", dont_inherit=True), {})
            module.__dict__["__net__"], module.__dict__["__net_error__"] = self._ask, self._error
        for f in gc.get_objects():
            if isinstance(f, types.FunctionType) and f.__code__.co_filename in new:
                code = new[f.__code__.co_filename].get((f.__code__.co_qualname, f.__code__.co_firstlineno))
                if code is not None and code.co_freevars == f.__code__.co_freevars:
                    self.kept.append((f, f.__code__))
                    f.__code__ = code
        return self

    def __exit__(self, *_a) -> None:
        self.armed = False
        for f, code in self.kept:
            f.__code__ = code

    def trip(self, flow, times: int = 12) -> list[tuple[str, str]]:
        """The flow again and again until no new net is met: what escaped, each with the nets tried just before."""
        lost = []
        for _ in range(times):
            before = len(self.done)
            self.armed = True
            try:
                flow()
            except Exception as ex:  # pylint: disable=broad-except
                where = [f"{x.filename.rsplit('/supagent/', 1)[-1]}:{x.lineno}" for x in traceback.extract_tb(ex.__traceback__) if "/supagent/" in x.filename][-3:]
                lost.append((" > ".join(where), f"{type(ex).__name__}: {str(ex)[:300]} | after {self.done[-3:]}"))
            finally:
                self.armed = False
            if len(self.done) == before:
                break
        return lost
