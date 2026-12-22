import re

SKILL = "npm-exports"
EXT = "json"

_PROFILES = {
    "import": {"node", "import"},
    "require": {"node", "require"},
    "browser import": {"browser", "import"},
    "browser require": {"browser", "require"},
    "types import": {"types", "node", "import"},
    "types require": {"types", "node", "require"},
    "default": set(),
}
_SEGMENT = re.compile(r"[A-Za-z0-9_@.*+~-]+")
_BLOCKED = (False, False)
_OPEN = (True, False)


def _relative(path):
    if not path.startswith("./") or len(path) > 512:
        raise ValueError("Expected a short package-relative export path starting with ./")
    for part in path[2:].split("/"):
        if not _SEGMENT.fullmatch(part) or part.lower() in (".", "..", "node_modules"):
            raise ValueError("Invalid or unsupported export path segment")


def _validate(value, depth=0):
    if depth > 32:
        raise ValueError("Export conditions nested too deeply")
    if value is None:
        return
    if isinstance(value, str):
        _relative(value)
    elif isinstance(value, list):
        for item in value:
            _validate(item, depth + 1)
    elif isinstance(value, dict):
        for key, item in value.items():
            if not key or key.startswith(".") or key.isdecimal():
                raise ValueError("Expected named conditions, not subpaths or numeric keys")
            _validate(item, depth + 1)
    else:
        raise ValueError("Expected export target string, null, condition object or array")


def _resolve(value, conditions):
    # Distinguish a selected null from no matching condition. Arrays try the
    # next candidate on null; a selected null in a condition map is terminal.
    if value is None:
        return _BLOCKED
    if isinstance(value, str):
        return _OPEN
    if isinstance(value, list):
        result = _BLOCKED if not value else None
        for item in value:
            candidate = _resolve(item, conditions)
            if candidate is not None:
                result = candidate
                if candidate[0]:
                    break
        return result
    for key, item in value.items():
        if key == "default" or key in conditions:
            result = _resolve(item, conditions)
            if result is not None:
                return (True, True) if key == "types" and result[0] else result
    return None


def _entries(data):
    if not isinstance(data, dict) or not data.keys() & {"name", "version", "main", "types", "exports"}:
        raise ValueError("Expected package.json with package identity or entry fields")
    for field in ("name", "version", "main", "types"):
        if field in data and (not isinstance(data[field], str) or not data[field].strip()):
            raise ValueError("Expected nonempty package identity and entry strings")
    exports = data.get("exports")
    if exports is None:
        return None
    if not isinstance(exports, dict) or not any(key.startswith(".") for key in exports):
        exports = {".": exports}
    entries = {}
    for key, target in exports.items():
        if key != ".":
            _relative(key)
            if key.count("*") > 1:
                raise ValueError("Expected at most one wildcard per export key")
        _validate(target)
        entries[key] = tuple(_resolve(target, conditions) or _BLOCKED for conditions in _PROFILES.values())
    return entries


def _patterns(entries):
    # Node ranks by longest literal prefix, then longest complete pattern.
    return sorted((key.split("*") for key in entries if "*" in key),
                  key=lambda pair: (-len(pair[0]), -len(pair[1])))


def _lookup(entries, patterns, key):
    if key in entries:
        return entries[key]
    for prefix, suffix in patterns:
        if len(key) > len(prefix) + len(suffix) and key.startswith(prefix) and key.endswith(suffix):
            return entries[prefix + "*" + suffix]
    return (_BLOCKED,) * len(_PROFILES)


def _loss(key, previous, current):
    lost, declarations = [], []
    for label, old, new in zip(_PROFILES, previous, current):
        if old[0] and not new[0]:
            lost.append(label)
        elif old[1] and not new[1]:
            declarations.append(label)
    if lost:
        code = "condition-lost" if any(state[0] for state in current) else "entry-lost"
        yield code, key, "No export target remains for: " + ", ".join(lost) + "."
    if declarations:
        yield "types-fallback", key, "Explicit declarations no longer selected; verify inferred types for: " + ", ".join(declarations) + "."


def compare(before, after) -> list[tuple[str, str, str]]:
    old, new = _entries(before), _entries(after)
    findings = []
    if new is None:
        if old is not None:
            findings.append(("exports-removed", "exports", "Legacy lookup replaces the export map; verify root and deep imports against published files."))
        elif before.get("main") and not after.get("main"):
            findings.append(("main-removed", "main", "Verify the legacy root resolves through an index file."))
        if before.get("types") and not after.get("types"):
            findings.append(("types-removed", "types", "Verify declaration lookup without the explicit types entry."))
        return findings
    if old is None:
        findings.append(("exports-added", "exports", "An explicit map now restricts legacy access; check published deep imports and the package root."))
        if not any(state[0] for state in new.get(".", ())):
            findings.append(("root-blocked", ".", "The new map exposes no package root under the checked profiles."))
        return findings

    prior, current = _patterns(old), _patterns(new)
    keys = old.keys() | new.keys()
    if len(keys) * (len(prior) + len(current)) > 2_000_000:
        raise ValueError("Too many export pattern comparisons; supply a smaller map")
    for key in sorted(keys):
        if "*" not in key:
            findings.extend(_loss(key, _lookup(old, prior, key), _lookup(new, current, key)))
        elif key in old and key in new:
            findings.extend(_loss(key, old[key], new[key]))
        elif key in old:
            if any(state[0] for state in old[key]):
                findings.append(("pattern-review", key, "Pattern removed or replaced; verify concrete imports against the remaining map."))
        else:
            prefix, suffix = key.split("*")
            for left, right in prior:
                if (prefix.startswith(left) and (suffix.endswith(right) or right.endswith(suffix))
                        and (len(prefix), len(suffix)) > (len(left), len(right))):
                    previous = old[left + "*" + right]
                    if any(_loss(key, previous, new[key])):
                        findings.append(("pattern-review", key, "A more specific pattern may shadow prior access; verify matching imports."))
                        break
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
