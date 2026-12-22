import re
from collections import Counter
from xml.etree.ElementTree import ParseError, fromstring

SKILL = "junit-diff"
EXT = "xml"

_RETRIES = {"flakyFailure", "flakyError", "rerunFailure", "rerunError"}
_LABELS = {
    "error": "Test errors",
    "failure": "Test failures",
    "skipped": "Skipped results",
    "retry": "Results with failed attempts",
}


def _local(element):
    return element.tag.rsplit("}", 1)[-1]


def _record(case, counts):
    tags = {_local(child) for child in case}
    retry = bool(tags & _RETRIES)
    counts["total"] += 1
    counts["retry"] += retry
    if "error" in tags:
        counts["error"] += 1
    elif "failure" in tags:
        counts["failure"] += 1
    elif "skipped" in tags:
        counts["skipped"] += 1
    elif not retry:
        counts["clean"] += 1


def _report(text, suites):
    if "\x00" in text or re.search(r"<!\s*(?:DOCTYPE|ENTITY)", text, re.IGNORECASE):
        raise ValueError("Use UTF-8 JUnit XML without DTD or entity declarations.")
    try:
        root = fromstring(text)
    except (ParseError, ValueError, LookupError, OverflowError):
        raise ValueError("Malformed JUnit XML.") from None
    if _local(root) not in {"testsuite", "testsuites"}:
        raise ValueError("Expected a testsuite or testsuites root.")

    groups = {}
    ordinal = 0

    def visit(node, parent, depth):
        nonlocal ordinal
        if depth > 64:
            raise ValueError("JUnit suite nesting exceeds 64 levels.")
        is_suite = _local(node) == "testsuite"
        if is_suite:
            # Share ancestry IDs across reports without copying paths per test.
            parent = suites.setdefault((parent, node.get("name", "")), len(suites) + 1)
        start = ordinal
        for child in node:
            kind = _local(child)
            if kind in {"testsuite", "testsuites"}:
                visit(child, parent, depth + 1)
            elif kind == "testcase":
                name = child.get("name", "")
                if not is_suite or not name.strip():
                    raise ValueError("Each testcase needs a suite and a nonblank name.")
                ordinal += 1
                key = (parent, child.get("classname", ""), name)
                if key not in groups:
                    groups[key] = (ordinal, Counter())
                _record(child, groups[key][1])
        if ordinal == start and node.get("tests", "0").strip() != "0":
            raise ValueError("Supply testcase records, not a suite summary.")

    visit(root, 0, 1)
    return groups


def compare(before, after) -> list[tuple[str, str, str]]:
    suites = {}
    baseline = _report(before, suites)
    candidate = _report(after, suites)
    findings = []
    empty = Counter()
    for key, (index, old) in baseline.items():
        new = candidate.get(key, (None, empty))[1]
        if new["total"] < old["total"]:
            findings.append(("missing", f"baseline testcase #{index}",
                             f"Matching results fell from {old['total']} to {new['total']}; check collection."))
    for key, (index, new) in candidate.items():
        old = baseline.get(key, (None, empty))[1]
        path = f"candidate testcase #{index}"
        for status, label in _LABELS.items():
            if new[status] > old[status]:
                findings.append((status, path, f"{label} rose from {old[status]} to {new[status]}."))
        recovered = min(new["clean"] - old["clean"],
                        old["total"] - old["clean"] - (new["total"] - new["clean"]))
        if recovered > 0:
            findings.append(("recovered", path, f"{recovered} more clean result(s) replaced non-clean outcomes."))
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
