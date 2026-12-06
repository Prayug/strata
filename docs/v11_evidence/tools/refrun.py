"""Run a reference program with the tool's own code out of its reach.

    <python> -I refrun.py <program.py> [--start YYYY-MM-DD] [--end YYYY-MM-DD]

The interpreter the reference calculators are given is the tool's own virtual environment (it has polars, numpy and
duckdb; pandas is not installed in it), and the tool is installed in it: a program could import it and repeat the
tool's own calculation, and a mark of "same" would then mean nothing. This runner does three things before the program runs:

- it refuses (exit 3, a line on stderr beginning "refused:") a program whose source names the tool's code. The source is
  read as Python (its syntax tree), not as lines of text: it is refused for an `import strata...` or
  `from strata... import` (also `import backend.strata...`), for a call of `import_module` or `__import__` whose first
  argument is a string beginning `strata`, or for a string that contains `backend/strata`, `backend\\strata`,
  `backend.strata` or `site-packages`, unless that string is a docstring or another bare string statement. A comment or
  a docstring that merely mentions these words is not refused (the price files live under a folder named strata, so the
  word itself is in every honest program). A source that does not parse is not refused here: it fails when it runs;
- it removes from `sys.path` every entry that holds the tool's package (a folder with `strata/__init__.py`), so that
  neither the package nor anything else in its folder can be imported by a bare name;
- it makes `import strata` (and `strata.anything`) fail in this process, whatever is installed.

Nothing else changes: the program runs as `__main__` with its own arguments, in the directory it was started from, and
what it prints is its own. Worker processes started with `multiprocessing` receive this process's `sys.path`, so they
do not find the package either.

It guards against a calculator using the tool by mistake or for convenience. It is not a sandbox. The limit that
remains: a program that starts another interpreter (`subprocess` with `sys.executable`, say), or worker processes that
build their own `sys.path` afresh, runs that code without these guards, and could import the tool there."""
import ast
import importlib.abc
import os
import sys
from pathlib import Path

PATHS = ("backend/strata", "backend\\strata", "backend.strata", "site-packages")
LOADERS = ("import_module", "__import__")


def _strata(name: str | None) -> bool:
    return bool(name) and (name == "strata" or name.startswith("strata.") or name == "backend.strata" or name.startswith("backend.strata."))


def names_the_tool(source: str) -> str | None:
    """The first place where a program's source refers to the tool's own code, or None (also for a source that does not
    parse). Read from the program's syntax tree: imports, calls of import_module / __import__ with a string, and strings
    that are not docstrings or other bare string statements."""
    try:
        tree = ast.parse(source)
    except Exception:  # noqa: BLE001  (SyntaxError, ValueError for a null byte, RecursionError)
        return None
    bare = set()  # string statements (docstrings among them): prose, not code
    for n in ast.walk(tree):
        if isinstance(n, ast.Expr) and isinstance(n.value, (ast.Constant, ast.JoinedStr)):
            bare |= {id(c) for c in ast.walk(n.value) if isinstance(c, ast.Constant)}
    hits = []
    for n in ast.walk(tree):
        where = (getattr(n, "lineno", 0), getattr(n, "col_offset", 0))
        if isinstance(n, ast.Import):
            hits += [(where, f"import {a.name}") for a in n.names if _strata(a.name)]
        elif isinstance(n, ast.ImportFrom):
            if n.level == 0 and _strata(n.module):
                hits.append((where, f"from {n.module} import"))
        elif isinstance(n, ast.Call):
            f = n.func
            name = f.id if isinstance(f, ast.Name) else f.attr if isinstance(f, ast.Attribute) else None
            first = n.args[0] if n.args else next((k.value for k in n.keywords if k.arg == "name"), None)
            if name in LOADERS and isinstance(first, ast.Constant) and isinstance(first.value, str) and first.value.startswith("strata"):
                hits.append((where, f"{name}({first.value!r})"))
        elif isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in bare:
            p = next((p for p in PATHS if p in n.value), None)
            if p:
                hits.append((where, f"a string naming {p}"))
    return min(hits)[1] if hits else None


def holds_the_tool(entry: str) -> bool:
    """Does this entry of sys.path hold the tool's package?"""
    try:
        return (Path(entry or os.curdir) / "strata" / "__init__.py").is_file()
    except (OSError, ValueError):
        return False


class _NoTool(importlib.abc.MetaPathFinder):
    def find_spec(self, name, path=None, target=None):
        if name == "strata" or name.startswith("strata."):
            raise ImportError("the tool's own code is not available to a reference program")
        return None


if __name__ == "__main__":
    import runpy

    if len(sys.argv) < 2:
        sys.exit("usage: refrun.py <program.py> [arguments of the program]")
    prog = os.path.abspath(sys.argv[1])
    hit = names_the_tool(open(prog, encoding="utf-8", errors="replace").read())
    if hit:
        sys.stderr.write(f"refused: the program refers to the tool's own code ({hit}); a reference must be worked out from the price files alone\n")
        sys.exit(3)
    sys.path[:] = [p for p in sys.path if not holds_the_tool(p)]
    sys.path_importer_cache.clear()
    sys.modules["strata"] = None  # `import strata` now fails, whatever is installed
    sys.meta_path.insert(0, _NoTool())
    sys.argv = [prog] + sys.argv[2:]
    runpy.run_path(prog, run_name="__main__")
