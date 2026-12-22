from collections import Counter
from itertools import count

SKILL = "json-shape"
EXT = "json"

_TYPES = {dict: "object", list: "array", str: "string", int: "number",
          float: "number", bool: "boolean", type(None): "null"}


class _Node:
    def __init__(self):
        self.counts = Counter()
        self.children = {}

    def observe(self, value, depth, budget):
        if depth > 128:
            raise ValueError("Sample nesting exceeds 128 levels.")
        kind = _TYPES[type(value)]
        self.counts[kind] += 1
        if kind == "object":
            entries = value.items()
        elif kind == "array":
            # None cannot be a decoded JSON object key.
            entries = ((None, item) for item in value)
        else:
            return
        for key, item in entries:
            if key not in self.children:
                if next(budget) > 20000:
                    raise ValueError("Sample exceeds 20,000 distinct paths.")
                self.children[key] = _Node()
            self.children[key].observe(item, depth + 1, budget)

    def types(self):
        return sorted(self.counts.keys() - {"null"})


def _profile(value):
    root = _Node()
    root.observe(value, 0, count(1))
    return root


def _segment(key):
    if key is None:
        return "*"
    return key.replace("~", "~0").replace("/", "~1").replace("*", "~2")


def _coverage(count, total):
    if not count:
        return "none"
    return "all" if count == total else "some"


def compare(before, after) -> list[tuple[str, str, str]]:
    findings = []
    path_size = 0

    def report(code, path, message):
        nonlocal path_size
        path_size += len(path)
        if path_size > 500000:
            raise ValueError("Combined finding paths too large; compare smaller samples.")
        findings.append((code, path, message))

    def visit(old, new, path):
        a, b = old.counts, new.counts
        left, right = old.types(), new.types()
        if left and right and left != right:
            report("type-changed", path,
                   f"Non-null types: {', '.join(left)} -> {', '.join(right)}. Check decoder branches.")
        x, y = a["null"], b["null"]
        if _coverage(x, a.total()) != _coverage(y, b.total()):
            report("null-changed", path,
                   f"Null observations: {x}/{a.total()} -> {y}/{b.total()}. Check null handling.")

        if None in old.children and None in new.children:
            visit(old.children[None], new.children[None], path + "/*")
        if not a["object"] or not b["object"]:
            return
        keys = (old.children.keys() | new.children.keys()) - {None}
        for key in sorted(keys):
            segment = _segment(key)
            if len(path) + 1 + len(segment) > 8192:
                raise ValueError("Comparison path exceeds 8,192 characters.")
            location = path + "/" + segment
            prev, curr = old.children.get(key), new.children.get(key)
            m = prev.counts.total() if prev else 0
            n = curr.counts.total() if curr else 0
            counts = f"Observed in {m}/{a['object']} -> {n}/{b['object']} parent objects."
            if not prev:
                report("key-added", location, counts + " Check strict readers.")
            elif not curr:
                report("key-missing", location, counts + " Check required lookups.")
            else:
                if (m == a["object"]) != (n == b["object"]):
                    report("presence-changed", location, counts + " Check missing-key defaults.")
                visit(prev, curr, location)

    visit(_profile(before), _profile(after), "$")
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
