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
