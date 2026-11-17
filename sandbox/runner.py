"""Runs one piece of model-written pandas code against one spreadsheet, in a child process.

Started by server.py for every request with resource limits already applied. Reads a JSON
job from stdin and writes a JSON result to stdout. The code is checked before it runs:
  - no import statements and no access to modules other than pandas (pd) and numpy (np),
  - no file, network, process or reflection functions (open, eval, exec, getattr, ...),
  - no attribute starting with "_" (blocks the usual __class__/__subclasses__ escapes),
  - no pandas I/O (read_*, to_csv, to_excel, ...) and no string-evaluating methods
    (DataFrame.eval / query).
This check is the second line of defence; the container (no network, read-only
filesystem, no capabilities, unprivileged user, memory/CPU limits) is the first.
"""

import ast
import contextlib
import importlib
import io
import json
import math
import sys
import types

import numpy as np
import pandas as pd

MAX_OUTPUT = 20000
MAX_ROWS = 50

BANNED_NAMES = {
    "__import__", "eval", "exec", "compile", "open", "input", "globals", "locals", "vars", "dir",
    "getattr", "setattr", "delattr", "hasattr", "breakpoint", "exit", "quit", "help", "memoryview",
    "type", "object", "super", "classmethod", "staticmethod", "property",
    "os", "sys", "subprocess", "socket", "shutil", "pathlib", "importlib", "builtins", "io",
}
ALLOWED_TO = {"to_dict", "to_list", "to_string", "to_frame", "to_numpy", "to_datetime", "to_numeric",
              "to_timedelta", "to_period", "to_timestamp"}
BANNED_ATTRIBUTES = {
    "eval", "query", "pipe", "applymap",
    # "{.__class__}".format(x) reaches internals through format strings.
    "format", "format_map",
    # pandas / numpy file and low-level access
    "ExcelFile", "ExcelWriter", "HDFStore", "io", "load", "save", "savez", "savez_compressed", "savetxt",
    "loadtxt", "genfromtxt", "fromfile", "tofile", "memmap", "ctypeslib", "lib", "testing", "f2py", "distutils",
}

SAFE_BUILTINS = {name: __builtins__[name] if isinstance(__builtins__, dict) else getattr(__builtins__, name)
                 for name in ("abs", "all", "any", "bool", "dict", "enumerate", "float", "int", "len", "list",
                              "max", "min", "range", "round", "set", "sorted", "str", "sum", "tuple", "zip",
                              "map", "filter", "isinstance", "print", "reversed", "divmod", "pow", "True",
                              "False", "None", "ValueError", "KeyError", "Exception")
                 if (name in __builtins__ if isinstance(__builtins__, dict) else hasattr(__builtins__, name))}


# "Run" on a code block in a chat answer (exec mode): these imports work, as flat namespaces with
# no submodules, so e.g. json.codecs (and its open) can't be reached.
SAFE_MODULES = {"math", "statistics", "json", "re", "datetime", "itertools", "collections", "functools", "random",
                "string", "decimal", "fractions", "heapq", "bisect", "pandas", "numpy"}
EXEC_BUILTINS = {"chr", "ord", "hex", "bin", "oct", "iter", "next", "slice", "repr", "frozenset", "bytes",
                 "callable", "TypeError", "IndexError", "ZeroDivisionError", "StopIteration", "AttributeError",
                 "RuntimeError", "ArithmeticError", "AssertionError", "NotImplementedError", "LookupError"}


class UnsafeCode(Exception):
    pass


def check_code(code: str, exec_mode: bool = False) -> None:
    try:
        tree = ast.parse(code)
    except SyntaxError as exc:
        raise UnsafeCode(f"Syntax error on line {exc.lineno}: {exc.msg}") from exc
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            if not exec_mode:
                raise UnsafeCode("Imports are not allowed; pandas is available as pd and numpy as np.")
            names = [node.module or ""] if isinstance(node, ast.ImportFrom) else [a.name for a in node.names]
            if (isinstance(node, ast.ImportFrom) and node.level) or any(n not in SAFE_MODULES for n in names):
                raise UnsafeCode(f"Only these imports work here: {', '.join(sorted(SAFE_MODULES))}.")
        banned = (ast.Global, ast.Nonlocal, ast.AsyncFunctionDef, ast.Await, ast.AsyncFor, ast.AsyncWith)
        if isinstance(node, banned) or (isinstance(node, ast.ClassDef) and not exec_mode):
            raise UnsafeCode(f"{type(node).__name__} is not allowed.")
        if isinstance(node, ast.ClassDef) and (node.keywords or node.decorator_list
                                               or not all(isinstance(b, ast.Name) for b in node.bases)):
            raise UnsafeCode("Classes here can't take keywords (like metaclass) or be decorated.")
        if isinstance(node, ast.Name) and node.id in BANNED_NAMES:
            raise UnsafeCode(f"'{node.id}' is not allowed.")
        if isinstance(node, ast.Name) and node.id.startswith("__"):
            raise UnsafeCode(f"'{node.id}' is not allowed.")
        if isinstance(node, ast.Attribute):
            name = node.attr
            if name.startswith("_"):
                raise UnsafeCode(f"Attribute '{name}' is not allowed.")
            if name.startswith("read_") or (name.startswith("to_") and name not in ALLOWED_TO):
                raise UnsafeCode(f"'{name}' is not allowed: no file input or output.")
            if name in BANNED_ATTRIBUTES:
                raise UnsafeCode(f"'{name}' is not allowed; use boolean indexing instead.")


def load_frame(path: str, sheet: str | None = None) -> pd.DataFrame:
    lower = path.lower()
    if lower.endswith((".xlsx", ".xlsm")):
        return pd.read_excel(path, sheet_name=sheet or 0, engine="openpyxl")
    return pd.read_csv(path, sep=None, engine="python")  # sniff , ; tab


def serialise(value) -> dict:
    if isinstance(value, pd.DataFrame):
        frame = value.head(MAX_ROWS)
        return {"kind": "table", "rows": len(value), "columns": [str(c) for c in frame.columns],
                "data": json.loads(frame.to_json(orient="values", date_format="iso", default_handler=str)),
                "text": frame.to_string(max_rows=MAX_ROWS)[:MAX_OUTPUT]}
    if isinstance(value, pd.Series):
        frame = value.head(MAX_ROWS)
        return {"kind": "table", "rows": len(value), "columns": [str(value.index.name or "index"), str(value.name or "value")],
                "data": [[str(k), _scalar(v)] for k, v in frame.items()],
                "text": frame.to_string()[:MAX_OUTPUT]}
    if isinstance(value, (list, tuple, set)):
        items = list(value)[:MAX_ROWS]
        return {"kind": "list", "data": [_scalar(v) for v in items], "text": str(items)[:MAX_OUTPUT]}
    if isinstance(value, dict):
        items = dict(list(value.items())[:MAX_ROWS])
        return {"kind": "dict", "data": {str(k): _scalar(v) for k, v in items.items()}, "text": str(items)[:MAX_OUTPUT]}
    return {"kind": "value", "data": _scalar(value), "text": str(value)[:MAX_OUTPUT]}


def _scalar(value):
    if isinstance(value, (np.integer,)):
        return int(value)
    if isinstance(value, (np.floating, float)):
        return None if math.isnan(value) else round(float(value), 6)
    if isinstance(value, (np.bool_,)):
        return bool(value)
    if isinstance(value, (int, str, bool)) or value is None:
        return value
    return str(value)


def inspect(path: str) -> dict:
    sheets = None
    if path.lower().endswith((".xlsx", ".xlsm")):
        sheets = pd.ExcelFile(path, engine="openpyxl").sheet_names
    frame = load_frame(path)
    columns = []
    for name in frame.columns:
        series = frame[name]
        columns.append({"name": str(name), "dtype": str(series.dtype),
                        "examples": [_scalar(v) for v in series.dropna().unique()[:3]],
                        "missing": int(series.isna().sum())})
    return {"rows": int(len(frame)), "columns": columns, "sheets": sheets,
            "preview": serialise(frame.head(5))}


def run(path: str, code: str) -> dict:
    check_code(code)
    frame = load_frame(path)
    scope = {"__builtins__": SAFE_BUILTINS, "pd": pd, "np": np, "df": frame}
    stdout = io.StringIO()
    with contextlib.redirect_stdout(stdout):
        exec(compile(code, "<analysis>", "exec"), scope)  # noqa: S102 - checked above, sandboxed process
    if "result" not in scope:
        raise UnsafeCode("The code must assign its answer to a variable named result.")
    return {"result": serialise(scope["result"]), "stdout": stdout.getvalue()[:MAX_OUTPUT]}


def flat_module(name: str) -> types.SimpleNamespace:
    """A module's public functions, classes and constants, without its submodules or private names."""
    module = importlib.import_module(name)
    return types.SimpleNamespace(**{key: value for key, value in vars(module).items()
                                    if not key.startswith("_") and not isinstance(value, types.ModuleType)})


def safe_import(name, globals=None, locals=None, fromlist=(), level=0):
    if level or name not in SAFE_MODULES:
        raise ImportError(f"Only these imports work here: {', '.join(sorted(SAFE_MODULES))}.")
    # pandas and numpy are already given whole to spreadsheet code; the attribute check covers them.
    return {"pandas": pd, "numpy": np}.get(name) or flat_module(name)


def run_snippet(code: str) -> dict:
    """Run a code block from a chat answer: printed output, plus `result` if it sets one."""
    check_code(code, exec_mode=True)
    builtins = {**SAFE_BUILTINS, **{name: getattr(__builtins__, name, None) if not isinstance(__builtins__, dict)
                                    else __builtins__.get(name) for name in EXEC_BUILTINS}}
    builtins.update({"__import__": safe_import, "__build_class__": __build_class__, "__name__": "snippet"})
    scope = {"__builtins__": builtins, "__name__": "__main__", "pd": pd, "np": np}
    stdout = io.StringIO()
    with contextlib.redirect_stdout(stdout):
        exec(compile(code, "<snippet>", "exec"), scope)  # noqa: S102 - checked above, sandboxed process
    output = {"stdout": stdout.getvalue()[:MAX_OUTPUT]}
    if "result" in scope:
        output["result"] = serialise(scope["result"])
    return output


def main() -> None:
    job = json.loads(sys.stdin.read())
    try:
        if job["action"] == "inspect":
            output = {"ok": True, **inspect(job["path"])}
        elif job["action"] == "exec":
            output = {"ok": True, **run_snippet(job["code"])}
        else:
            output = {"ok": True, **run(job["path"], job["code"])}
    except UnsafeCode as exc:
        output = {"ok": False, "error": str(exc), "kind": "rejected"}
    except Exception as exc:  # pandas errors are expected feedback for the model
        output = {"ok": False, "error": f"{type(exc).__name__}: {exc}"[:2000], "kind": "error"}
    sys.stdout.write(json.dumps(output, default=str))


if __name__ == "__main__":
    main()
