import re

SKILL = "bundle-budget"
EXT = "json"

GROWTH_BYTES = 16 * 1024
NEW_BYTES = 100 * 1024


def _size(value):
    if type(value) is not int or not 0 <= value < 2**63:
        raise ValueError("Expected a nonnegative integer byte count below 2^63.")
    return value


def _assets(entries):
    if not isinstance(entries, dict):
        raise ValueError("Expected an object mapping logical asset paths to bytes.")
    for path, size in entries.items():
        if not re.fullmatch(r"[A-Za-z0-9@_./-]+", path) or any(
            part in ("", ".", "..") for part in path.split("/")
        ):
            raise ValueError("Use relative logical asset paths without empty or dot segments.")
        _size(size)
    return entries


def _manifest(data):
    if not isinstance(data, dict) or "assets" not in data or data.keys() - {"assets", "budget"}:
        raise ValueError("Expected assets and optionally budget in the build manifest.")
    budget = data.get("budget", {})
    if not isinstance(budget, dict) or budget.keys() - {"total", "assets"}:
        raise ValueError("Budget supports only total and assets.")
    total = _size(budget["total"]) if "total" in budget else None
    return _assets(data["assets"]), _assets(budget.get("assets", {})), total


def compare(before, after) -> list[tuple[str, str, str]]:
    old, old_caps, old_total = _manifest(before)
    new, new_caps, new_total = _manifest(after)
    results = []
    for path in sorted(old.keys() - new.keys()):
        results.append(("asset-removed", path, "Asset absent from candidate; check references or a logical rename."))
    for path in sorted(new):
        size = new[path]
        if path not in old:
            if size >= NEW_BYTES:
                results.append(("large-addition", path, f"New asset adds {size} bytes to build output."))
        else:
            delta = size - old[path]
            if delta >= GROWTH_BYTES and delta * 10 >= old[path]:
                results.append(("asset-growth", path, f"Asset grew by {delta} bytes to {size} bytes."))
        cap = min(old_caps.get(path, size), new_caps.get(path, size))
        if size > cap:
            results.append(("asset-over-budget", path, f"Asset exceeds its {cap}-byte budget by {size - cap} bytes."))
    limits = [value for value in (old_total, new_total) if value is not None]
    if limits:
        total = sum(new.values())
        limit = min(limits)
        if total > limit:
            results.append(("total-over-budget", "assets", f"Build exceeds its {limit}-byte budget by {total - limit} bytes."))
    return results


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
