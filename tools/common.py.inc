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
