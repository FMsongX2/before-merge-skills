import re
from collections import namedtuple
from urllib.parse import unquote

SKILL = "openapi-breaks"
EXT = "json"

_METHODS = {"get", "put", "post", "delete", "options", "head", "patch", "trace"}
_TYPES = {"object", "array", "integer", "number", "string", "boolean", "null"}
_Schema = namedtuple("_Schema", "types enum required children excluded")


def _object(value):
    if not isinstance(value, dict):
        raise ValueError("Expected an OpenAPI object")
    return value


def _flag(obj, key):
    value = obj.get(key, False)
    if not isinstance(value, bool):
        raise ValueError("Expected a boolean OpenAPI flag")
    return value


def _names(values):
    if not isinstance(values, list) or not all(isinstance(v, str) for v in values):
        raise ValueError("Expected an array of strings")
    names = set(values)
    if len(names) != len(values):
        raise ValueError("Duplicate name in schema array")
    return names


def _segment(name):
    return name.replace("~", "~0").replace("/", "~1")


class _Snapshot:
    def __init__(self, doc, report):
        self.doc = _object(doc)
        version = doc.get("openapi")
        if not isinstance(version, str) or not re.fullmatch(r"3\.[01]\.[0-9]+", version):
            raise ValueError("Expected an OpenAPI 3.0.x or 3.1.x document")
        self.modern = version.startswith("3.1.")
        info = _object(doc.get("info"))
        if not all(isinstance(info.get(k), str) for k in ("title", "version")):
            raise ValueError("Expected info.title and info.version strings")
        _object(doc.get("components", {}))
        self.report = report
        self.remaining = 4_000_000
        self.paths = {}
        for route, item in _object(doc.get("paths")).items():
            if route.startswith("x-"):
                continue
            if not route.startswith("/"):
                raise ValueError("OpenAPI path must start with a slash")
            self.paths[route] = self.path_item(item, route)

    def spend(self, size):
        # Bound work even when many aliases expand a small reference graph.
        self.remaining -= 32 + size
        if self.remaining < 0:
            raise ValueError("Expanded OpenAPI contract too large; supply a smaller snapshot")

    def pointer(self, ref):
        if re.search(r"%(?![0-9a-fA-F]{2})", ref):
            raise ValueError("Invalid percent escape in local reference")
        try:
            pointer = unquote(ref[1:], errors="strict")
        except UnicodeError:
            raise ValueError("Invalid UTF-8 in local reference") from None
        if not pointer.startswith("/") or re.search(r"~(?![01])", pointer):
            raise ValueError("Invalid local JSON Pointer")
        node = self.doc
        for part in pointer[1:].split("/"):
            key = part.replace("~1", "/").replace("~0", "~")
            if isinstance(node, dict) and key in node:
                node = node[key]
            elif (isinstance(node, list) and re.fullmatch(r"0|[1-9][0-9]{0,8}", key)
                  and int(key) < len(node)):
                node = node[int(key)]
            else:
                raise ValueError("Local OpenAPI reference has no target")
        return node

    def resolve(self, obj, at, trail=(), schema=False):
        self.spend(len(at))
        while True:
            if schema and self.modern and isinstance(obj, bool):
                self.report.add(("schema-review", at, "Review boolean schema manually."))
                return None
            _object(obj)
            if "$ref" not in obj:
                return obj
            ref = obj["$ref"]
            if not isinstance(ref, str) or not ref:
                raise ValueError("Expected a nonempty reference string")
            self.spend(len(ref))
            if not ref.startswith("#"):
                self.report.add(("external-ref", at, "External reference not loaded; compare the referenced contract manually."))
                return None
            if ref == "#" or (self.modern and not ref.startswith(("#/", "#%2F", "#%2f"))):
                self.report.add(("reference-review", at, "Review root or anchor reference manually."))
                return None
            if len(obj) > 1 and any(k not in ("$ref", "summary", "description") for k in obj):
                self.report.add(("reference-review", at, "Review reference siblings and their effective constraints manually."))
            if any(parent is obj for parent in trail):
                self.report.add(("recursive-ref", at, "Review recursive contract beyond this reference."))
                return None
            if len(trail) >= 64:
                raise ValueError("OpenAPI reference nesting exceeds 64 levels")
            trail += (obj,)
            obj = self.pointer(ref)

    def schema(self, raw, at, request, trail=()):
        obj = self.resolve(raw, at, trail, schema=True)
        if obj is None:
            return None
        if any(parent is obj for parent in trail):
            self.report.add(("recursive-ref", at, "Review recursive contract beyond this reference."))
            return None
        if len(trail) >= 64:
            raise ValueError("Schema nesting exceeds 64 levels")
        trail += (obj,)
        if any(k in obj for k in ("allOf", "oneOf", "anyOf", "not", "$id", "$dynamicRef")):
            self.report.add(("schema-review", at, "Review composed or scoped schema; only direct constraints compared."))
        types = set()
        if "type" in obj:
            kind = obj["type"]
            types = _names(kind) if self.modern and isinstance(kind, list) else _names([kind])
            if not types or types - _TYPES or (not self.modern and "null" in types):
                raise ValueError("Invalid OpenAPI schema type")
            if "number" in types:
                types.add("integer")
            if not self.modern and _flag(obj, "nullable"):
                types.add("null")
        names = obj.get("required", [])
        if isinstance(names, list):
            self.spend(32 * len(names))
        required = _names(names)
        for name in required:
            self.spend(len(at) + len(name))
        allowed = None
        if "enum" in obj:
            values = obj["enum"]
            if not isinstance(values, list) or not values:
                raise ValueError("Expected a nonempty enum array")
            self.spend(16 * len(values))
            if any(isinstance(v, (list, dict)) for v in values):
                self.report.add(("schema-review", at, "Review non-scalar enum manually."))
            else:
                # JSON booleans are distinct from numbers; 1 and 1.0 are equal.
                allowed = {(isinstance(v, bool), v) for v in values}
        children = {}
        for name, prop in _object(obj.get("properties", {})).items():
            suffix = "/properties/" + _segment(name)
            child = self.schema(prop, at + suffix, request, trail)
            children[suffix] = child
            if child is not None and child.excluded:
                required.discard(name)
        if "items" in obj:
            children["/items"] = self.schema(obj["items"], at + "/items", request, trail)
        excluded = _flag(obj, "readOnly" if request else "writeOnly")
        return _Schema(types, allowed, required, children, excluded)

    def parameters(self, obj, at):
        params = obj.get("parameters", [])
        if not isinstance(params, list):
            raise ValueError("Expected a parameters array")
        result = {}
        known = True
        for i, raw in enumerate(params):
            param = self.resolve(raw, f"{at}/parameters/{i}")
            if param is None:
                known = False
                continue
            name, place = param.get("name"), param.get("in")
            if not isinstance(name, str) or not name or place not in ("query", "header", "path", "cookie"):
                raise ValueError("Invalid parameter name or location")
            self.spend(len(name))
            key = (place, name.lower() if place == "header" else name)
            required = _flag(param, "required")
            if key in result or (place == "path" and not required):
                raise ValueError("Duplicate parameter or optional path parameter")
            if ("schema" in param) == ("content" in param):
                raise ValueError("Parameter must specify either schema or content")
            where = f"{at}/parameters/{place}/{_segment(key[1])}"
            if "schema" in param:
                schema = self.schema(param["schema"], where, True)
            else:
                schema = self.content(param, where, True)
            result[key] = (required, schema)
        return result if known else None

    def content(self, obj, at, request):
        media = _object(obj.get("content", None if request else {}))
        if request and not media:
            raise ValueError("Expected nonempty request content")
        for name, entry in media.items():
            self.spend(len(name))
            _object(entry)
        if "application/json" not in media:
            return False
        return self.schema(media["application/json"].get("schema", {}), at + "/json", request)

    def path_item(self, raw, route):
        item = self.resolve(raw, route)
        if item is None:
            return None
        common = self.parameters(item, route)
        operations = {}
        for method in sorted(_METHODS.intersection(item)):
            op = _object(item[method])
            at = method.upper() + " " + route
            local = self.parameters(op, at)
            params = None if common is None or local is None else common | local
            body = (False, False)
            if "requestBody" in op:
                where = at + "/requestBody"
                obj = self.resolve(op["requestBody"], where)
                body = None if obj is None else (_flag(obj, "required"), self.content(obj, where, True))
            results = {}
            found = False
            for code, raw_response in _object(op.get("responses")).items():
                if code.startswith("x-"):
                    continue
                if code != "default" and not re.fullmatch(r"[1-5](?:[0-9]{2}|XX)", code):
                    raise ValueError("Invalid OpenAPI response status")
                found = True
                where = at + "/responses/" + code
                response = self.resolve(raw_response, where)
                if response is not None and not isinstance(response.get("description"), str):
                    raise ValueError("Expected a response description")
                if code.startswith("2"):
                    results[code] = None if response is None else self.content(response, where, False)
            if not found:
                raise ValueError("Expected at least one response per operation")
            operations[method] = params, body, results
        return operations


def _schemas(old, new, at, request, report):
    if old is None or new is None:
        return
    if old is False or new is False:
        if old is not False:
            report.add(("json-removed", at, "Previously documented application/json content is absent."))
        return
    if old.excluded or new.excluded:
        return
    accepted, offered = (new.types, old.types) if request else (old.types, new.types)
    if accepted and (not offered or not offered <= accepted):
        report.add(("request-type" if request else "response-type", at,
                    "Previously valid input types may be rejected." if request else "Clients may receive an unexpected type."))
    if request:
        if new.enum is not None and (old.enum is None or not old.enum <= new.enum):
            report.add(("request-enum", at, "The request enum may reject previously accepted values."))
        for name in new.required - old.required:
            report.add(("required-field", at + "/properties/" + _segment(name), "Existing requests may omit this newly required field."))
    else:
        for name in old.required - new.required:
            report.add(("response-field", at + "/properties/" + _segment(name), "The response no longer guarantees this field."))
    for key in old.children.keys() & new.children.keys():
        _schemas(old.children[key], new.children[key], at + key, request, report)


def compare(before, after) -> list[tuple[str, str, str]]:
    report = set()
    old = _Snapshot(before, report).paths
    new = _Snapshot(after, report).paths
    for route, operations in old.items():
        if route not in new:
            report.add(("path-removed", route, "Clients can no longer rely on this documented path."))
            continue
        if operations is None or new[route] is None:
            continue
        for method, (params, body, results) in operations.items():
            at = method.upper() + " " + route
            if method not in new[route]:
                report.add(("operation-removed", at, "This method is no longer documented on the path."))
                continue
            updated, payload, responses = new[route][method]
            if params is not None and updated is not None:
                for key, (required, schema) in updated.items():
                    where = f"{at}/parameters/{key[0]}/{_segment(key[1])}"
                    if required and (key not in params or not params[key][0]):
                        report.add(("required-parameter", where, "Existing calls may omit this newly required parameter."))
                    if key in params:
                        _schemas(params[key][1], schema, where, True, report)
            if body is not None and payload is not None:
                where = at + "/requestBody"
                if payload[0] and not body[0]:
                    report.add(("required-body", where, "Calls without a request body may fail."))
                _schemas(body[1], payload[1], where + "/json", True, report)
            for code, schema in results.items():
                where = at + "/responses/" + code
                if code not in responses:
                    report.add(("status-removed", where, "Clients may depend on this previously explicit success status."))
                else:
                    _schemas(schema, responses[code], where + "/json", False, report)
    return sorted(report, key=lambda row: (row[1], row[0], row[2]))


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
