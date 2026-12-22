import re
from collections import Counter

SKILL = "i18n-parity"
EXT = "json"

_FIELD = re.compile(r"\{([A-Za-z_][A-Za-z_0-9]*|[0-9]+)\}")
_OTHER_FORMAT = re.compile(r"[$%#@]\{(?!\{)|%[A-Za-z0-9(]")
_KINDS = {
    dict: "object", list: "array", str: "string", bool: "boolean",
    type(None): "null", int: "number", float: "number",
}


def _fields(text):
    if _OTHER_FORMAT.search(text):
        return None
    fields = Counter()
    index = 0
    while index < len(text):
        if text.startswith(("{{", "}}"), index):
            index += 2
        elif text[index] in "{}":
            match = _FIELD.match(text, index)
            if not match:
                return None
            fields[match[1]] += 1
            index = match.end()
        else:
            index += 1
    return fields


def compare(before, after) -> list[tuple[str, str, str]]:
    if not isinstance(before, dict) or not isinstance(after, dict):
        raise ValueError("Supply two locale JSON objects.")
    findings = []
    missing = object()
    path = []
    remaining = 4_000_000

    def report(code, message):
        nonlocal remaining
        pointer = "/" + "/".join(path)
        remaining -= len(pointer)
        if remaining < 0:
            raise ValueError("Too many long finding paths; compare smaller locale sections.")
        findings.append((code, pointer, message))

    def visit(source, target):
        if len(path) > 128:
            raise ValueError("Locale nesting exceeds 128 levels.")
        if target is missing:
            report("missing-key", "Source entry is absent; lookup may fall back or fail.")
        elif source is missing:
            report("extra-key", "Translation has an entry with no source counterpart.")
        elif _KINDS[type(source)] != _KINDS[type(target)]:
            report("type-changed", f"Expected {_KINDS[type(source)]} but found {_KINDS[type(target)]}.")
        elif isinstance(source, dict):
            for key in sorted(source.keys() | target.keys()):
                path.append(key.replace("~", "~0").replace("/", "~1"))
                visit(source.get(key, missing), target.get(key, missing))
                path.pop()
        elif isinstance(source, list):
            for index in range(max(len(source), len(target))):
                path.append(str(index))
                visit(source[index] if index < len(source) else missing,
                      target[index] if index < len(target) else missing)
                path.pop()
        elif isinstance(source, str):
            original = _fields(source)
            translated = _fields(target)
            if original is None or translated is None:
                report("format-review", "Check both messages with the application's formatter; syntax is ambiguous or unsupported.")
            elif original != translated:
                report("placeholder-changed", "Interpolation names, indices or occurrence counts differ.")

    visit(before, after)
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
