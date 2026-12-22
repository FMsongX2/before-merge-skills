import math
import re
from decimal import Decimal
from statistics import median

SKILL = "benchmark-diff"
EXT = "json"

_MIN_SAMPLES = 5
_FRACTION = Decimal("0.10")


def _timings(report):
    if not isinstance(report, dict):
        raise ValueError("Expected an object keyed by benchmark ID.")
    result = {}
    for name, entry in report.items():
        if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_.-]{0,63}", name):
            raise ValueError("Use short ASCII benchmark IDs starting with a letter.")
        if not isinstance(entry, dict) or entry.keys() != {"unit", "measurements"}:
            raise ValueError("Each benchmark requires exactly unit and measurements.")
        if entry["unit"] not in ("ns", "us", "ms", "s"):
            raise ValueError("Expected elapsed time in ns, us, ms or s.")
        samples = entry["measurements"]
        if not isinstance(samples, list) or not samples:
            raise ValueError("Measurements must be a nonempty array of elapsed times.")
        for value in samples:
            if type(value) not in (int, float) or value <= 0 or (
                isinstance(value, float) and not math.isfinite(value)
            ):
                raise ValueError("Elapsed times must be positive finite numbers.")
        result[name] = (entry["unit"], samples)
    return result


def _summary(samples):
    # Decimal keeps even-sized medians finite and decimal cutoffs inclusive of ties.
    values = [Decimal(str(x)) if isinstance(x, float) else Decimal(x) for x in samples]
    center = median(values)
    return center, median(abs(x - center) for x in values)


def compare(before, after) -> list[tuple[str, str, str]]:
    baseline = _timings(before)
    candidate = _timings(after)
    findings = []
    for name in sorted(baseline.keys() | candidate.keys()):
        if name not in candidate:
            findings.append(("removed", name, "Benchmark absent; its prior timing is no longer tracked."))
            continue
        unit, current = candidate[name]
        if name in baseline:
            old_unit, prior = baseline[name]
            if unit != old_unit:
                findings.append(("unit-changed", name, "Elapsed time units differ; normalize before comparing."))
                continue
            if len(prior) < _MIN_SAMPLES:
                findings.append(("too-few", name, "Baseline has fewer than five measurements."))
                continue
        if len(current) < _MIN_SAMPLES:
            findings.append(("too-few", name, "Candidate has fewer than five measurements."))
            continue
        new, new_mad = _summary(current)
        if new_mad > new * _FRACTION:
            findings.append(("noisy", name, "Candidate median absolute deviation exceeds 10% of its median."))
            continue
        if name not in baseline:
            continue
        old, old_mad = _summary(prior)
        if old_mad > old * _FRACTION:
            findings.append(("noisy", name, "Baseline median absolute deviation exceeds 10% of its median."))
            continue
        change = new - old
        if abs(change) > max(old * _FRACTION, 3 * max(old_mad, new_mad)):
            code, direction = ("slower", "increased") if change > 0 else ("faster", "decreased")
            percent = abs(change) * 100 / old
            amount = f"{percent:.1f}%" if percent < 1000 else "at least 1000%"
            findings.append((code, name, f"Median elapsed time {direction} by {amount}, beyond the noise margin."))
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
