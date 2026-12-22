import re
import xml.etree.ElementTree as ET
from urllib.parse import urlsplit

SKILL = "sitemap-diff"
EXT = "xml"

_NAMESPACE = "{http://www.sitemaps.org/schemas/sitemap/0.9}"
_LABEL = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?")


def _route(text):
    if not text.isascii() or not 0 < len(text) < 2048 or re.search(
        r'[^A-Za-z0-9._~:/?#\[\]@!$&\'()*+,;=%-]|%(?![0-9a-fA-F]{2})', text
    ):
        raise ValueError("Use an ASCII, percent-encoded location shorter than 2048 characters.")
    try:
        parsed = urlsplit(text)
        port = parsed.port
    except ValueError:
        raise ValueError("Invalid sitemap location or port.") from None
    host = parsed.hostname or ""
    if (parsed.scheme not in ("http", "https") or len(host) > 253
            or not all(_LABEL.fullmatch(part) for part in host.split("."))
            or parsed.netloc.endswith(":") or parsed.netloc.count("@") > 1
            or "[" in parsed.netloc or port == 0):
        raise ValueError("Expected an absolute HTTP(S) location with a DNS host and valid port.")
    if port is not None and port != (443 if parsed.scheme == "https" else 80):
        host += f":{port}"
    return parsed.scheme, host, parsed.path or "/"


def _routes(xml):
    if "\x00" in xml or re.search(r"<!\s*(?:DOCTYPE|ENTITY)", xml, re.IGNORECASE):
        raise ValueError("DTD, entity declarations and null bytes are unsupported.")
    try:
        root = ET.fromstring(xml)
    except ET.ParseError:
        raise ValueError("Invalid sitemap XML.") from None
    ns = _NAMESPACE if root.tag == _NAMESPACE + "urlset" else ""
    if root.tag != ns + "urlset" or (root.text or "").strip():
        raise ValueError("Expected a sitemap urlset, not an index or another XML format.")
    routes = set()
    for node in root:
        if node.tag != ns + "url" or (node.tail or "").strip() or (node.text or "").strip():
            raise ValueError("Expected url elements directly under urlset.")
        locs = node.findall(ns + "loc")
        if len(locs) != 1 or len(locs[0]) or any((item.tail or "").strip() for item in node):
            raise ValueError("Each url needs exactly one plain-text loc.")
        routes.add(_route((locs[0].text or "").strip()))
    return routes


def _group(routes):
    groups = {}
    for route in routes:
        path = route[2]
        key = path[:-1] if path.endswith("/") and path != "/" else path
        groups.setdefault(key, []).append(route)
    return groups


def compare(before, after) -> list[tuple[str, str, str]]:
    old = _routes(before)
    new = _routes(after)
    missing = _group(old - new)
    added = _group(new - old)
    results = []
    for key in sorted(missing.keys() | added.keys()):
        left = missing.get(key, [])
        right = added.get(key, [])
        if len(left) == len(right) == 1:
            scheme, host, path = left[0]
            next_scheme, next_host, next_path = right[0]
            locator = host + path
            if scheme != next_scheme:
                results.append(("scheme-changed", locator, f"Scheme changed from {scheme} to {next_scheme}; check redirects."))
            if host != next_host:
                results.append(("host-changed", locator, f"Destination changed to {next_host}; check canonical ownership."))
            if path != next_path:
                change = "added" if len(next_path) > len(path) else "removed"
                results.append(("slash-changed", locator, f"Trailing slash {change}; check canonical links."))
        else:
            for _, host, path in sorted(left):
                results.append(("route-removed", host + path, "Route missing from candidate; check intended index coverage."))
            for _, host, path in sorted(right):
                results.append(("route-added", host + path, "New sitemap route; verify it is intended for indexing."))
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
