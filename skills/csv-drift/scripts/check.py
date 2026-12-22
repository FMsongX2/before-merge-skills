import csv
import io
import re

SKILL = "csv-drift"
EXT = "csv"

_NUMBER = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?")
_PADDED = re.compile(r"0[0-9]+")


class _Column:
    def __init__(self):
        self.empty = 0
        self.padded = 0
        self.types = set()

    def observe(self, field):
        if field == "":
            self.empty += 1
        elif field.lower() in ("true", "false"):
            self.types.add("boolean")
        elif _NUMBER.fullmatch(field):
            self.types.add("number")
            if _PADDED.fullmatch(field):
                self.padded += 1
        else:
            self.types.add("text")


def _profile(text):
    reader = csv.reader(io.StringIO(text, newline=""), strict=True)
    try:
        header = next(reader, None)
        if not header or any(not name.strip() for name in header):
            raise ValueError("Expected a CSV header with nonblank column names.")
        if len(header) > 10000:
            raise ValueError("CSV exceeds 10,000 columns.")
        if len(set(header)) != len(header):
            raise ValueError("Duplicate CSV column name.")
        columns = {name: _Column() for name in header}
        rows = 0
        for row in reader:
            if len(row) != len(header):
                raise ValueError(f"CSV record {rows + 2} does not match the header width.")
            for column, field in zip(columns.values(), row):
                column.observe(field)
            rows += 1
    except csv.Error:
        raise ValueError("Malformed CSV quoting or field exceeds reader limit.") from None
    return columns, rows


def _coverage(count, total):
    if not count:
        return 0
    return 2 if count == total else 1


def compare(before, after) -> list[tuple[str, str, str]]:
    old, m = _profile(before)
    new, n = _profile(after)
    findings = []
    for i, name in enumerate(old, 1):
        if name not in new:
            findings.append(("column-removed", name,
                             f"Former column {i} is absent. Check named and positional reads."))
    for i, name in enumerate(new, 1):
        if name not in old:
            findings.append(("column-added", name,
                             f"New column at position {i}. Check fixed-width imports."))
    positions = {name: i for i, name in enumerate(old, 1)}
    for i, name in enumerate(new, 1):
        if name in old and positions[name] != i:
            findings.append(("position-changed", name,
                             f"First shifted shared column: {positions[name]} -> {i}. Check index-based reads."))
            break
    if bool(m) != bool(n):
        findings.append(("rows-changed", "CSV records",
                         f"Data rows: {m} -> {n}. One export has headers only; check extraction filters."))
    if not m or not n:
        return findings
    for name, a in old.items():
        if name not in new:
            continue
        b = new[name]
        if _coverage(a.empty, m) != _coverage(b.empty, n):
            findings.append(("empty-changed", name,
                             f"Empty cells: {a.empty}/{m} -> {b.empty}/{n}. Check missing-value handling."))
        if not a.types or not b.types:
            continue
        if a.types != b.types:
            left, right = ", ".join(sorted(a.types)), ", ".join(sorted(b.types))
            findings.append(("type-changed", name,
                             f"Nonempty forms: {left} -> {right}. Check conversion rules."))
        x, y = m - a.empty, n - b.empty
        if _coverage(a.padded, x) != _coverage(b.padded, y):
            findings.append(("padding-changed", name,
                             f"Leading-zero integers among nonempty cells: {a.padded}/{x} -> {b.padded}/{y}. "
                             "Read identifiers as text to preserve padding."))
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
