import re

SKILL = "env-parity"
EXT = "env"

_KEY = re.compile(r"(?:export[ \t]+)?([A-Za-z_][A-Za-z0-9_]*)")
_COMMENT = re.compile(r"[ \t]#")


def _empty_assignment(raw):
    value = raw.lstrip(" \t")
    if not value or (value.startswith("#") and value != raw):
        return True
    if value[0] not in "'\"":
        comment = _COMMENT.search(value)
        if comment:
            value = value[:comment.start()]
        if "'" in value or '"' in value or value.rstrip(" \t").endswith("\\"):
            raise ValueError("Use one unquoted or fully quoted value per line.")
        return False

    quote = value[0]
    index = 1
    while index < len(value):
        if value[index] == quote:
            tail = value[index + 1:]
            if tail and not tail.startswith((" ", "\t")):
                break
            if tail.strip(" \t") and not tail.lstrip(" \t").startswith("#"):
                break
            return not value[1:index].strip()
        index += 2 if value[index] == "\\" else 1
    raise ValueError("Check for an unclosed quote or trailing text after a quoted value.")


def _parse_template(text):
    if not isinstance(text, str) or "\x00" in text:
        raise ValueError("Supply a text template or key list.")
    keys = set()
    duplicates = set()
    empty = set()
    for line in text.replace("\r\n", "\n").split("\n"):
        if "\r" in line:
            raise ValueError("Use LF or CRLF line endings.")
        line = line.strip(" \t")
        if not line or line.startswith("#"):
            continue
        match = _KEY.match(line)
        if not match:
            raise ValueError("Expected a portable environment key at the start of a line.")
        key = match[1]
        tail = line[match.end():]
        rest = tail.lstrip(" \t")
        if rest.startswith("="):
            if _empty_assignment(rest[1:]):
                empty.add(key)
        elif rest and not (tail != rest and rest.startswith("#")):
            raise ValueError("Expected one key or key assignment per line.")
        if key in keys:
            duplicates.add(key)
        keys.add(key)
    return keys, duplicates, empty


def compare(before, after) -> list[tuple[str, str, str]]:
    required, repeated, _ = _parse_template(before)
    supplied, duplicates, empty = _parse_template(after)
    findings = []
    for keys, code, message in (
        (repeated, "duplicate-reference", "Repeated reference key makes the contract ambiguous."),
        (required - supplied, "missing-key", "Required key is absent from the candidate."),
        (duplicates, "duplicate-key", "Repeated candidate key may shadow another declaration."),
        (supplied - required, "extra-key", "Candidate key is not declared in the reference."),
        (required & empty, "empty-required", "A required candidate assignment is blank."),
    ):
        findings.extend((code, key, message) for key in sorted(keys))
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
