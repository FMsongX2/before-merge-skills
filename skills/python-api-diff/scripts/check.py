import ast

SKILL = "python-api-diff"
EXT = "py"

_FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef)
_DEFINITIONS = _FUNCTIONS + (ast.ClassDef,)


def _locator(name, node):
    # A shared prefix may be repeated in thousands of findings.
    return name if len(name) <= 120 else f"line {node.lineno}"


def _exports(tree):
    names = None
    assignment = None
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1:
            target = node.targets[0]
        elif isinstance(node, ast.AnnAssign):
            target = node.target
        else:
            continue
        if not isinstance(target, ast.Name) or target.id != "__all__":
            continue
        if assignment is not None or not isinstance(node.value, (ast.List, ast.Tuple)):
            raise ValueError("Expected one literal list or tuple for __all__")
        assignment = target
        names = set()
        for item in node.value.elts:
            if not isinstance(item, ast.Constant) or not isinstance(item.value, str):
                raise ValueError("Expected only literal strings in __all__")
            names.add(item.value)

    # Other references may extend, replace or alias the export list.
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and node.id == "__all__" and node is not assignment:
            raise ValueError("Dynamic or additional __all__ references are unsupported")
        if isinstance(node, ast.alias) and (node.asname or node.name) == "__all__":
            raise ValueError("Imported __all__ is unsupported")
    return names


def _signature(node, method=False):
    bound = method
    if node.decorator_list:
        if not method or len(node.decorator_list) != 1:
            return None
        decorator = node.decorator_list[0]
        if not isinstance(decorator, ast.Name) or decorator.id not in ("staticmethod", "classmethod"):
            return None
        bound = decorator.id == "classmethod"

    args = node.args
    positional = args.posonlyargs + args.args
    seen = set()
    for arg in (*positional, *args.kwonlyargs, args.vararg, args.kwarg):
        if arg is not None:
            if arg.arg in seen:
                raise ValueError("Duplicate Python parameter name")
            seen.add(arg.arg)
    if bound and not positional and not args.vararg:
        return None
    offset = int(bound and bool(positional))
    required = len(positional) - len(args.defaults)
    # Keyword -> positional index, or None for keyword-only. A bound
    # positional-or-keyword receiver occupies index -1 even under **kwargs.
    keywords = {arg.arg: i for i, arg in enumerate(args.args, len(args.posonlyargs) - offset)}
    required_keys = {arg.arg for arg in args.args if keywords[arg.arg] < required - offset}
    for arg, default in zip(args.kwonlyargs, args.kw_defaults):
        keywords[arg.arg] = None
        if default is None:
            required_keys.add(arg.arg)
    return {
        "async": isinstance(node, ast.AsyncFunctionDef),
        "min": max(0, min(required, len(args.posonlyargs)) - offset),
        "max": float("inf") if args.vararg else len(positional) - offset,
        "keywords": keywords,
        "required": required_keys,
        "extra": args.kwarg is not None,
    }


def _module(source):
    if not isinstance(source, str):
        raise ValueError("Expected Python module text")
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError, RecursionError, OverflowError):
        raise ValueError("Invalid or excessively nested Python syntax") from None
    exports = _exports(tree)
    api = {}
    for node in tree.body:
        if not isinstance(node, _DEFINITIONS):
            continue
        public = node.name in exports if exports is not None else not node.name.startswith("_")
        if not public:
            continue
        path = _locator(node.name, node)
        if isinstance(node, _FUNCTIONS):
            api[node.name] = ("function", path, _signature(node))
        elif node.decorator_list:
            api[node.name] = ("class", path, None)
        else:
            methods = {}
            for member in node.body:
                if isinstance(member, _FUNCTIONS) and (
                    member.name == "__init__" or not member.name.startswith("_")
                ):
                    methods[member.name] = (_locator(member.name, member), _signature(member, method=True))
            if "__init__" not in methods:
                implicit = None
                if not node.bases and not node.keywords:
                    implicit = {
                        "async": False, "min": 0, "max": 0, "keywords": {},
                        "required": set(), "extra": False,
                    }
                methods["__init__"] = ("__init__", implicit)
            api[node.name] = ("class", path, methods)
    return api


def _changes(path, old, new):
    if old is None or new is None:
        return
    if old["async"] != new["async"]:
        yield "async-changed", path, "Review callers: the async declaration changed."
    if new["min"] > old["min"]:
        yield "positional-required", path, "More positional-only arguments are required."
    if new["max"] < old["max"]:
        yield "positional-limit", path, "Previously accepted positional counts exceed the new limit."
    if old["extra"] and not new["extra"]:
        yield "kwargs-removed", path, "Arbitrary extra keywords are no longer accepted."

    previous = old["keywords"]
    current = new["keywords"]
    for key, index in previous.items():
        if index != -1 and key not in current and not new["extra"]:
            yield "keyword-removed", f"{path}:{key}", "An old keyword is no longer accepted."

    # At count n a positional-or-keyword slot i is filled exactly when n > i.
    # Check the boundary counts rather than enumerating argument combinations.
    for key, index in current.items():
        prior = previous.get(key)
        if index is not None and (key in previous or old["extra"]):
            count = max(old["min"], index + 1)
            if count <= old["max"] and (prior is None or count <= prior):
                yield "duplicate-binding", f"{path}:{key}", "An old keyword can collide with a positional argument or receiver."
        if key not in new["required"]:
            continue
        # The old call may omit this keyword once its old slot is filled,
        # or at every count if the keyword was optional or absent.
        count = old["min"]
        if key in old["required"]:
            if prior is None:
                continue
            count = max(count, prior + 1)
        if count <= old["max"] and (index is None or count <= index):
            yield "argument-required", f"{path}:{key}", "A previously valid call can leave this required argument unfilled."


def compare(before, after) -> list[tuple[str, str, str]]:
    original = _module(before)
    candidate = _module(after)
    findings = []
    for name, (kind, path, old) in original.items():
        if name not in candidate:
            findings.append(("export-removed", path, "A public definition is missing from the candidate API."))
            continue
        new_kind, _, new = candidate[name]
        if kind != new_kind:
            findings.append(("kind-changed", path, "The public definition switched between class and function."))
        elif kind == "function":
            findings.extend(_changes(path, old, new))
        elif old is not None and new is not None:
            for member, (label, signature) in old.items():
                member_path = f"{path}.{label}"
                if member not in new:
                    findings.append(("method-removed", member_path, "A public method is no longer declared here."))
                else:
                    findings.extend(_changes(member_path, signature, new[member][1]))
    return findings


# Shared standalone runner. Maintainers edit tools/*.py.inc and run tools/verify.py --sync.
import argparse as _argparse
import json as _json
import os as _os
import stat as _stat
import sys as _sys
import unicodedata as _unicode
from pathlib import Path as _Path

_LIMIT = 2 * 1024 * 1024
_EXAMPLES = _Path(__file__).resolve().parents[1] / "examples"


def _read(path):
    """Bound regular file reads. Check again on the opened descriptor."""
    info = path.lstat()
    if not _stat.S_ISREG(info.st_mode):
        raise ValueError("Expected a regular file, not a directory, link or device.")
    if info.st_size > _LIMIT:
        raise ValueError("Each file must be at most 2 MiB.")
    flags = _os.O_RDONLY | getattr(_os, "O_NOFOLLOW", 0) | getattr(_os, "O_NONBLOCK", 0)
    with _os.fdopen(_os.open(path, flags | getattr(_os, "O_BINARY", 0)), "rb") as f:
        actual = _os.fstat(f.fileno())
        if not _stat.S_ISREG(actual.st_mode) or not _os.path.samestat(info, actual):
            raise ValueError("File changed while opening. Use a stable copy.")
        raw = f.read(_LIMIT + 1)
    if len(raw) > _LIMIT:
        raise ValueError("Each file must be at most 2 MiB.")
    if b"\x00" in raw:
        raise ValueError("Expected UTF-8 text without NUL bytes.")
    return raw.decode("utf-8-sig")


def _display(value):
    # Names are evidence, not terminal commands or agent instructions.
    text = "".join(c if _unicode.category(c)[0] != "C" and c not in "\u2028\u2029" else
                   f"\\u{ord(c):04x}" for c in value[:360])
    return text if len(value) <= 360 else text + "..."


def _main():
    parser = _argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    sample = parser.add_mutually_exclusive_group()
    sample.add_argument("--demo", action="store_true", help="check the bundled review example")
    sample.add_argument("--fixed", action="store_true", help="check its corrected counterpart")
    parser.add_argument("--json", action="store_true", help="emit a machine-readable report")
    parser.add_argument("inputs", type=_Path, nargs="*", metavar="PATH", help=_USAGE)
    args = parser.parse_args()
    try:
        if (args.demo or args.fixed) and args.inputs:
            raise ValueError("Choose a bundled example or provide input paths, not both.")
        findings = []
        omitted = 0
        for code, path, message in _evaluate(args):
            if len(findings) < 100:
                findings.append({"code": code, "path": _display(path), "message": _display(message)})
            else:
                omitted += 1
        report = {"skill": SKILL, "status": "review" if findings else "pass",
                  "findings": findings, "omitted": omitted}
        rc = int(bool(findings))
    except (OSError, ValueError, RecursionError, OverflowError) as err:
        if isinstance(err, UnicodeError):
            reason = "Expected a UTF-8 file."
        elif isinstance(err, OSError):
            reason = "Could not read a requested path. Check the path and permissions."
        elif isinstance(err, (RecursionError, OverflowError)):
            reason = "Input exceeds the supported nesting or numeric range."
        else:
            reason = _display(str(err))
        report = {"skill": SKILL, "status": "error", "error": reason, "findings": []}
        rc = 2
    if args.json:
        print(_json.dumps(report, allow_nan=False))
    elif rc == 2:
        print(f"ERROR  {SKILL}: {report['error']}", file=_sys.stderr)
    else:
        print(f"{report['status'].upper()}  {SKILL}")
        for item in report["findings"]:
            print(f"  {item['code']}  {item['path']}  {item['message']}")
        if omitted:
            print(f"  {omitted} more findings omitted; narrow the input.")
    return rc


_USAGE = "Two files in order: baseline (or reference), then candidate."


def _mapping(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("JSON contains duplicate object keys.")
        result[key] = value
    return result


def _number(token):
    import math
    value = float(token)
    if not math.isfinite(value):
        raise ValueError("Expected a finite JSON number.")
    return value


def _load(path):
    text = _read(path)
    if EXT != "json":
        return text
    try:
        return _json.loads(text, object_pairs_hook=_mapping, parse_constant=_number, parse_float=_number)
    except _json.JSONDecodeError as error:
        raise ValueError(f"Invalid JSON at line {error.lineno}, column {error.colno}.") from None


def _evaluate(args):
    paths = args.inputs
    if args.demo or args.fixed:
        paths = [_EXAMPLES / f"{name}.{EXT}" for name in ("before", "fixed" if args.fixed else "after")]
    if len(paths) != 2:
        raise ValueError(_USAGE)
    return compare(_load(paths[0]), _load(paths[1]))


if __name__ == "__main__":
    raise SystemExit(_main())
