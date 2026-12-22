import re

SKILL = "dependency-diff"
EXT = "json"

_GROUPS = ("dependencies", "optionalDependencies", "peerDependencies", "devDependencies")
_HOOKS = ("preinstall", "install", "postinstall", "prepublish", "preprepare", "prepare", "postprepare")
_NAME = re.compile(r"(?:@[A-Za-z0-9~-][A-Za-z0-9._~-]*/)?[A-Za-z0-9~-][A-Za-z0-9._~-]*")
_NUM = r"(0|[1-9][0-9]{0,14})"
_SIMPLE = re.compile(rf"([~^]?){_NUM}(?:\.{_NUM}(?:\.{_NUM})?)?")


def _name(value):
    if not isinstance(value, str) or len(value) > 214 or not _NAME.fullmatch(value):
        raise ValueError("Expected a simple npm package name")


def _manifest(data):
    fields = (*_GROUPS, "peerDependenciesMeta", "scripts")
    if not isinstance(data, dict) or not data.keys() & {*fields, "name", "version"}:
        raise ValueError("Expected package.json with package identity, dependencies or scripts")
    if "name" in data:
        _name(data["name"])
    if "version" in data and (not isinstance(data["version"], str) or not data["version"].strip()):
        raise ValueError("Expected a nonempty version string")
    for field in fields:
        group = data.get(field, {})
        if not isinstance(group, dict):
            raise ValueError("Expected package dependency and script sections to be objects")
        for name, value in group.items():
            if field == "scripts":
                if not name.strip() or not isinstance(value, str):
                    raise ValueError("Expected named scripts with string values")
                continue
            _name(name)
            if field == "peerDependenciesMeta":
                if not isinstance(value, dict) or not isinstance(value.get("optional", False), bool):
                    raise ValueError("Expected peer metadata with a boolean optional flag when present")
            elif not isinstance(value, str) or not value.strip():
                raise ValueError("Expected nonempty dependency specifier strings")

    roles = {}
    for field, role in zip(_GROUPS, ("runtime", "optional", "peer", "development")):
        for name, spec in data.get(field, {}).items():
            entry = roles.setdefault(name, {})
            if role == "optional":
                entry.pop("runtime", None)  # npm's optionalDependencies override
            if role == "peer" and data.get("peerDependenciesMeta", {}).get(name, {}).get("optional"):
                entry["optional peer"] = spec
            else:
                entry[role] = spec
    return roles


def _interval(spec):
    # Half-open intervals for stable releases only. Partial carets such as ^0.0
    # stop at the first nonzero component or the last specified component.
    match = _SIMPLE.fullmatch(spec)
    if not match:
        return None
    op, *parts = match.groups()
    size = 3 - parts.count(None)
    low = tuple(int(part or 0) for part in parts)
    if op == "^":
        index = next((i for i in range(size) if low[i]), size - 1)
    elif op == "~":
        index = min(size - 1, 1)
    else:
        index = size - 1
    high = low[:index] + (low[index] + 1,) + (0,) * (2 - index)
    return low, high


def _review_spec(old, new, path):
    if old == new:
        return
    current = _interval(new)
    previous = _interval(old) if old is not None else None
    if current is None or (old is not None and previous is None):
        yield "spec-review", path, "Verify source and allowed versions manually; this spec change is outside simple stable ranges."
    elif previous is not None:
        if previous[0][0] != current[0][0]:
            yield "major-change", path, "Allowed releases moved to another major; check consumers and migration requirements."
        elif current[0] > previous[0] or current[1] < previous[1]:
            yield "range-loss", path, "Some previously allowed stable releases are excluded; check existing resolutions."


def compare(before, after) -> list[tuple[str, str, str]]:
    old, new = _manifest(before), _manifest(after)
    findings = []
    for name in sorted(old.keys() | new.keys()):
        prior, current = old.get(name, {}), new.get(name, {})
        if prior.keys() != current.keys():
            if "runtime" in current and "runtime" not in prior:
                code, impact = "runtime-added", "Check required install footprint and provenance."
            elif "peer" in current and "peer" not in prior:
                code, impact = "peer-required", "Consumers must satisfy a peer constraint."
            elif not current:
                code, impact = "dependency-removed", "Check for remaining references."
            elif not prior:
                code, impact = "dependency-added", "Check availability and provenance."
            else:
                code, impact = "role-change", "Verify availability in production and consumer installs."
            start = ", ".join(prior) or "absent"
            end = ", ".join(current) or "absent"
            findings.append((code, name, f"Roles: {start} to {end}. {impact}"))
        for role, spec in current.items():
            previous = prior.get(role)
            if previous is None:
                if role in ("peer", "optional peer"):
                    previous = prior.get("peer", prior.get("optional peer"))
                elif role in ("runtime", "optional"):
                    previous = prior.get("runtime", prior.get("optional"))
                if previous is None and len(prior) == 1 and len(current) == 1:
                    previous = next(iter(prior.values()))
            findings.extend(_review_spec(previous, spec, f"{name} ({role})"))
    scripts = before.get("scripts", {})
    for hook in _HOOKS:
        body = after.get("scripts", {}).get(hook)
        if body and body.strip() and body != scripts.get(hook):
            findings.append(("install-hook", f"scripts.{hook}", "New or changed install lifecycle script; inspect its behavior and privileges manually."))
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
