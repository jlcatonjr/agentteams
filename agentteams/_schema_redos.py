"""_schema_redos.py — In-process ReDoS-bounded JSON Schema subset validator (``v1.5.0`` Phase 2).

Fail-closed rules:

- Every keyword's value is type-checked before validation. A keyword outside the subset, or a
  valid-JSON-Schema form the subset does not implement (``items`` as a list, ``additionalProperties``
  as a schema, ``type`` as a list, boolean subschemas) raises :class:`NotImplementedError` so the
  caller falls back to the ``multiprocessing`` V5 guard (``handoff_payloads.validate``). A value
  of the wrong type (``enum`` or ``required`` as a string, a negative ``minLength``, an unknown
  ``type`` name, ...) raises :class:`SchemaSubsetError`. Nothing is accepted-and-ignored.
- ``pattern`` must pass :func:`is_redos_safe_pattern`, and a string longer than
  :data:`MAX_MATCH_INPUT_LEN` is refused before any pattern is matched against it.

IMPORTANT: the static ReDoS check is a first filter, not a guarantee. It rejects the known
catastrophic shapes it can recognise in the parsed pattern, but static analysis of regex
backtracking is incomplete (see :func:`is_redos_safe_pattern`), and even accepted patterns can
be polynomial under ``re.search``. The V5 ``multiprocessing`` wall-clock timeout guard remains
the mandatory fallback for any regex matching of untrusted input; do not remove or bypass it on
the strength of this module.
"""

from __future__ import annotations

import math
import re
from typing import Any

try:  # CPython's own regex parser (``re._parser`` since 3.11). Absent => every pattern is refused.
    import re._constants as _sre_c
    import re._parser as _sre_parse
except ImportError:  # pragma: no cover - other interpreters
    _sre_c = None  # type: ignore[assignment]
    _sre_parse = None  # type: ignore[assignment]

MAX_PATTERN_LEN = 256
MAX_SCHEMA_DEPTH = 16
MAX_NODE_BUDGET = 256
MAX_MATCH_INPUT_LEN = 1024

_SUPPORTED_KEYWORDS = frozenset({
    "type",
    "properties",
    "required",
    "additionalProperties",
    "items",
    "enum",
    "minLength",
    "maxLength",
    "minimum",
    "maximum",
    "pattern",
    "description",
    "title",
    "default",
})
_TYPE_NAMES = frozenset({"object", "array", "string", "integer", "number", "boolean", "null"})


class SchemaSubsetError(ValueError):
    """A supported keyword carries a value of the wrong type or range (invalid schema)."""


# ---------------------------------------------------------------- ReDoS static filter

_LATIN = range(256)
_ALL = (frozenset(_LATIN), True)
_EMPTY: tuple[frozenset[int], bool] = (frozenset(), False)
_CATEGORY_RE = {
    "CATEGORY_DIGIT": re.compile(r"\d"),
    "CATEGORY_NOT_DIGIT": re.compile(r"\D"),
    "CATEGORY_SPACE": re.compile(r"\s"),
    "CATEGORY_NOT_SPACE": re.compile(r"\S"),
    "CATEGORY_WORD": re.compile(r"\w"),
    "CATEGORY_NOT_WORD": re.compile(r"\W"),
}


class _Reject(Exception):
    pass


_ANALYSIS_ERRORS = (RecursionError, AttributeError, TypeError, ValueError, IndexError, KeyError)


def _op(name: str) -> Any:
    return getattr(_sre_c, name)


def _fold(chars: set[int], icase: bool) -> frozenset[int]:
    if icase:
        chars |= {ord(chr(c).swapcase()) for c in list(chars) if len(chr(c).swapcase()) == 1}
        chars = {c for c in chars if c < 256}
    return frozenset(chars)


def _in_charset(av: list[Any], icase: bool) -> tuple[frozenset[int], bool]:
    negate = False
    wide = False
    tests: list[Any] = []
    for op, val in av:
        if op is _op("NEGATE"):
            negate = True
        elif op is _op("LITERAL"):
            wide |= val >= 256
            tests.append(lambda c, v=val: c == v)
        elif op is _op("RANGE"):
            wide |= val[1] >= 256
            tests.append(lambda c, lo=val[0], hi=val[1]: lo <= c <= hi)
        elif op is _op("CATEGORY"):
            wide = True
            rx = _CATEGORY_RE.get(str(val))
            tests.append((lambda c: True) if rx is None else (lambda c, r=rx: r.match(chr(c)) is not None))
        else:
            return _ALL
    chars = {c for c in _LATIN if any(t(c) for t in tests)}
    if negate:
        return frozenset(set(_LATIN) - set(_fold(chars, icase))), True
    return _fold(chars, icase), wide


def _union(a: tuple[frozenset[int], bool], b: tuple[frozenset[int], bool]) -> tuple[frozenset[int], bool]:
    return a[0] | b[0], a[1] or b[1]


def _charset(item: Any, icase: bool) -> tuple[frozenset[int], bool]:
    raw = _charset_raw(item, icase)
    # Unicode case folding crosses the Latin-1 boundary (U+212A KELVIN -> k, U+017F -> s,
    # U+00B5 <-> U+03BC, U+212B -> U+00E5), so under IGNORECASE every non-empty set is
    # treated as overlapping every other.
    if icase and (raw[0] or raw[1]):
        return _ALL
    return raw


def _charset_raw(item: Any, icase: bool) -> tuple[frozenset[int], bool]:
    op, av = item
    if op is _op("LITERAL"):
        # A literal above Latin-1 is never given an empty set: it overlaps everything.
        return (_fold({av}, icase), False) if av < 256 else _ALL
    if op in (_op("NOT_LITERAL"), _op("ANY")):
        return _ALL
    if op is _op("IN"):
        return _in_charset(av, icase)
    if op is _op("AT"):
        return _EMPTY
    if op in (_op("MAX_REPEAT"), _op("MIN_REPEAT")):
        return _seq_charset(av[2], icase)
    if op is _op("SUBPATTERN"):
        return _seq_charset(av[3], icase)
    if op is _op("BRANCH"):
        out = _EMPTY
        for alt in av[1]:
            out = _union(out, _seq_charset(alt, icase))
        return out
    raise _Reject("pattern contains an unanalysable construct")


def _seq_charset(seq: Any, icase: bool) -> tuple[frozenset[int], bool]:
    out = _EMPTY
    for item in seq:
        out = _union(out, _charset(item, icase))
    return out


def _can_be_empty(item: Any) -> bool:
    op, av = item
    if op is _op("AT"):
        return True
    if op in (_op("MAX_REPEAT"), _op("MIN_REPEAT")):
        return av[0] == 0 or all(_can_be_empty(i) for i in av[2])
    if op is _op("SUBPATTERN"):
        return all(_can_be_empty(i) for i in av[3])
    if op is _op("BRANCH"):
        return any(all(_can_be_empty(i) for i in alt) for alt in av[1])
    return False


def _is_variable(item: Any) -> bool:
    op, av = item
    if op in (_op("MAX_REPEAT"), _op("MIN_REPEAT")):
        return av[0] != av[1] or any(_is_variable(i) for i in av[2])
    if op is _op("SUBPATTERN"):
        return any(_is_variable(i) for i in av[3])
    return op is _op("BRANCH")


def _contains(seq: Any, ops: tuple[Any, ...]) -> bool:
    for op, av in seq:
        if op in ops:
            return True
        if op is _op("SUBPATTERN") and _contains(av[3], ops):
            return True
        if op in (_op("MAX_REPEAT"), _op("MIN_REPEAT")) and _contains(av[2], ops):
            return True
        if op is _op("BRANCH") and any(_contains(alt, ops) for alt in av[1]):
            return True
    return False


def _flatten(seq: Any) -> list[Any]:
    out: list[Any] = []
    for item in seq:
        if item[0] is _op("SUBPATTERN"):
            out.extend(_flatten(item[1][3]))
        else:
            out.append(item)
    return out


def _check_adjacent(seq: Any, icase: bool) -> None:
    flat = _flatten(seq)
    for i, item in enumerate(flat):
        if not _is_variable(item):
            continue
        ci = _charset(item, icase)
        for nxt in flat[i + 1:]:
            cj = _charset(nxt, icase)
            if _is_variable(nxt) and ((ci[0] & cj[0]) or (ci[1] and cj[1])):
                raise _Reject("pattern contains forbidden overlapping adjacent quantifiers (ReDoS risk)")
            if _can_be_empty(nxt) or (cj[0] <= ci[0] and (ci[1] or not cj[1])):
                continue
            break


def _walk(seq: Any, icase: bool) -> None:
    repeats = (_op("MAX_REPEAT"), _op("MIN_REPEAT"))
    for op, av in seq:
        if op in (_op("GROUPREF"), _op("GROUPREF_EXISTS")) or str(op).startswith("GROUPREF"):
            raise _Reject("pattern contains forbidden backreference")
        if op in (_op("ASSERT"), _op("ASSERT_NOT")):
            raise _Reject("pattern contains forbidden lookaround")
        if op in repeats:
            lo, hi, body = av
            if hi > 1:
                if _contains(body, repeats):
                    raise _Reject("pattern contains forbidden nested quantifier (ReDoS risk)")
                if _contains(body, (_op("BRANCH"),)):
                    raise _Reject("pattern contains forbidden alternation under a quantifier (ReDoS risk)")
                if all(_can_be_empty(i) for i in body):
                    raise _Reject("pattern quantifies an empty-matching group (ReDoS risk)")
            _walk(body, icase)
        elif op is _op("SUBPATTERN"):
            _walk(av[3], icase)
        elif op is _op("BRANCH"):
            for alt in av[1]:
                _walk(alt, icase)
        elif op not in (_op("LITERAL"), _op("NOT_LITERAL"), _op("ANY"), _op("IN"), _op("AT")):
            raise _Reject(f"pattern contains an unanalysable construct ({op})")
    # Forbidden constructs anywhere in this sequence were rejected above; now the sequence itself.
    _check_adjacent(seq, icase)


def _uses_icase(seq: Any) -> bool:
    for op, av in seq:
        if op is _op("SUBPATTERN") and ((av[1] or 0) & re.IGNORECASE or _uses_icase(av[3])):
            return True
        if op in (_op("MAX_REPEAT"), _op("MIN_REPEAT")) and _uses_icase(av[2]):
            return True
        if op is _op("BRANCH") and any(_uses_icase(alt) for alt in av[1]):
            return True
    return False


def is_redos_safe_pattern(pattern: str) -> tuple[bool, str]:
    """Return ``(ok, reason)`` for whether *pattern* passes the fail-closed static ReDoS filter.

    The pattern is parsed with CPython's own regex parser and rejected when it contains:

    1. a backreference (numbered ``\\1`` or named ``(?P=x)``) or a conditional group;
    2. a lookahead or lookbehind;
    3. any construct outside literals, classes, ``.``, anchors, groups, alternation and
       greedy/lazy repeats (atomic groups and possessive repeats are refused as unanalysed);
    4. a repeat allowing more than one iteration whose body contains *any* quantifier or
       *any* alternation, at any group depth (``(a+)+``, ``((a+))+``, ``(a|a)*``, ``(a|aa)+``);
    5. a repeat allowing more than one iteration whose body can match the empty string;
    6. in any sequence (groups flattened), two variable-length items whose character sets
       overlap, when everything between them can match empty or consists only of characters
       the first item can also match (``a*a*``, ``\\w+\\s*\\w+``, ``a+aa+``).

    This is a first filter, not a guarantee: see the module docstring. Character sets are
    over-approximated (any category or negated class is treated as overlapping any other).

    Args:
        pattern: Regular expression source.

    Returns:
        ``(True, "ok")`` or ``(False, reason)``.

    Raises:
        Nothing; every failure is returned as ``(False, reason)``.
    """
    if not isinstance(pattern, str):
        return False, "pattern must be a string"
    if len(pattern) > MAX_PATTERN_LEN:
        return False, f"pattern exceeds {MAX_PATTERN_LEN} chars"
    if _sre_parse is None or _sre_c is None:
        return False, "pattern cannot be analysed on this interpreter"
    try:
        parsed = _sre_parse.parse(pattern)
    except re.error as exc:
        return False, f"invalid regex: {exc}"
    # Guards against changes in the private re._parser API: fail closed.
    except (RecursionError, OverflowError, ValueError, TypeError) as exc:
        return False, f"pattern cannot be analysed: {exc}"
    try:
        icase = bool(parsed.state.flags & re.IGNORECASE) or _uses_icase(parsed)
        _walk(parsed, icase)
    except _Reject as exc:
        return False, str(exc)
    # Guards against changes in the private re._parser API: fail closed.
    except _ANALYSIS_ERRORS as exc:
        return False, f"pattern cannot be analysed: {exc}"
    try:
        re.compile(pattern)
    except re.error as exc:
        return False, f"invalid regex: {exc}"
    return True, "ok"


# ---------------------------------------------------------------- schema keyword typing

def _is_int(v: Any) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def _is_number(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def check_schema_subset(schema: Any, *, depth: int = 0) -> None:
    """Fail closed unless *schema* uses only the in-process subset with correctly typed values.

    Args:
        schema: The (sub)schema to check.
        depth: Current nesting depth.

    Returns:
        None.

    Raises:
        NotImplementedError: For a keyword outside the subset, or a valid JSON Schema form the
            subset does not implement (``items`` list, ``additionalProperties`` schema,
            ``type`` list, boolean subschema); the caller should use the V5 guard.
        SchemaSubsetError: For a wrongly typed or out-of-range keyword value, a non-object
            schema, or a schema deeper than :data:`MAX_SCHEMA_DEPTH`.
    """
    if depth > MAX_SCHEMA_DEPTH:
        raise SchemaSubsetError(f"schema exceeds max depth {MAX_SCHEMA_DEPTH}")
    if isinstance(schema, bool):
        raise NotImplementedError("boolean schemas are outside the in-process subset; use V5 fallback")
    if not isinstance(schema, dict):
        raise SchemaSubsetError("schema must be a JSON object")
    unknown = sorted(set(schema) - _SUPPORTED_KEYWORDS, key=str)
    if unknown:
        raise NotImplementedError(f"schema keywords {unknown} are outside the in-process subset; use V5 fallback")
    if "type" in schema:
        t = schema["type"]
        if isinstance(t, list):
            raise NotImplementedError("type as a list is outside the in-process subset; use V5 fallback")
        if not isinstance(t, str) or t not in _TYPE_NAMES:
            raise SchemaSubsetError(f"type must be one of {sorted(_TYPE_NAMES)}, got {t!r}")
    if "required" in schema:
        req = schema["required"]
        if not isinstance(req, list) or not all(isinstance(r, str) for r in req):
            raise SchemaSubsetError("required must be a list of strings")
    if "enum" in schema and not isinstance(schema["enum"], list):
        raise SchemaSubsetError("enum must be a list")
    for key in ("minLength", "maxLength"):
        if key in schema and (not _is_int(schema[key]) or schema[key] < 0):
            raise SchemaSubsetError(f"{key} must be a non-negative integer")
    for key in ("minimum", "maximum"):
        if key in schema and (not _is_number(schema[key]) or not math.isfinite(schema[key])):
            raise SchemaSubsetError(f"{key} must be a finite number")
    for key in ("pattern", "description", "title"):
        if key in schema and not isinstance(schema[key], str):
            raise SchemaSubsetError(f"{key} must be a string")
    if "additionalProperties" in schema:
        ap = schema["additionalProperties"]
        if isinstance(ap, dict):
            raise NotImplementedError("additionalProperties as a schema is outside the subset; use V5 fallback")
        if not isinstance(ap, bool):
            raise SchemaSubsetError("additionalProperties must be a boolean")
    if "properties" in schema:
        props = schema["properties"]
        if not isinstance(props, dict):
            raise SchemaSubsetError("properties must be an object")
        for sub in props.values():
            check_schema_subset(sub, depth=depth + 1)
    if "items" in schema:
        items = schema["items"]
        if isinstance(items, (list, bool)):
            raise NotImplementedError("items as a list or boolean is outside the subset; use V5 fallback")
        if not isinstance(items, dict):
            raise SchemaSubsetError("items must be a schema object")
        check_schema_subset(items, depth=depth + 1)


def schema_uses_only_supported_keywords(schema: Any, *, depth: int = 0) -> bool:
    """Return ``True`` if *schema* passes :func:`check_schema_subset` (subset and value types).

    Args:
        schema: The schema to check.
        depth: Starting depth.

    Returns:
        ``True`` when the schema is fully inside the typed in-process subset.

    Raises:
        Nothing.
    """
    try:
        check_schema_subset(schema, depth=depth)
    except (NotImplementedError, SchemaSubsetError):
        return False
    return True


def _json_equal(a: Any, b: Any) -> bool:
    if isinstance(a, bool) or isinstance(b, bool):
        return isinstance(a, bool) and isinstance(b, bool) and a == b
    if _is_number(a) or _is_number(b):
        return _is_number(a) and _is_number(b) and a == b
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(_json_equal(x, y) for x, y in zip(a, b))
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(_json_equal(a[k], b[k]) for k in a)
    return type(a) is type(b) and a == b


def validate_bounded_schema(instance: Any, schema: dict[str, Any]) -> tuple[bool, list[str]]:
    """Validate *instance* against *schema* in-process with fail-closed ReDoS & budget bounds.

    Args:
        instance: The JSON value to validate.
        schema: A schema inside the typed in-process subset.

    Returns:
        ``(True, [])`` on success or ``(False, errors)`` on failure.

    Raises:
        NotImplementedError: If *schema* uses keywords or forms outside the subset, so the
            caller can fall back to the ``multiprocessing`` V5 guard.
        SchemaSubsetError: If a keyword value has the wrong type (invalid schema).
    """
    check_schema_subset(schema)

    errors: list[str] = []
    budget = [MAX_NODE_BUDGET]

    def _check(val: Any, sch: dict[str, Any], path: str, depth: int) -> None:
        if depth > MAX_SCHEMA_DEPTH:
            errors.append(f"{path}: exceeded max schema depth {MAX_SCHEMA_DEPTH}")
            return
        budget[0] -= 1
        if budget[0] < 0:
            errors.append(f"{path}: exceeded node budget {MAX_NODE_BUDGET}")
            return

        expected_type = sch.get("type")
        if expected_type is not None and not _matches_type(val, expected_type):
            errors.append(f"{path}: expected type {expected_type!r}")
            return

        if "enum" in sch and not any(_json_equal(val, e) for e in sch["enum"]):
            errors.append(f"{path}: value not in enum")

        if isinstance(val, str):
            if "minLength" in sch and len(val) < sch["minLength"]:
                errors.append(f"{path}: shorter than minLength {sch['minLength']}")
            if "maxLength" in sch and len(val) > sch["maxLength"]:
                errors.append(f"{path}: longer than maxLength {sch['maxLength']}")
            if "pattern" in sch:
                ok, reason = is_redos_safe_pattern(sch["pattern"])
                if not ok:
                    errors.append(f"{path}: unsafe pattern rejected ({reason})")
                elif len(val) > MAX_MATCH_INPUT_LEN:
                    errors.append(f"{path}: string longer than {MAX_MATCH_INPUT_LEN} refused before pattern match")
                elif not re.search(sch["pattern"], val):
                    errors.append(f"{path}: string does not match pattern")

        if isinstance(val, float) and not math.isfinite(val):
            errors.append(f"{path}: non-finite number refused")
            return

        if _is_number(val):
            if "minimum" in sch and val < sch["minimum"]:
                errors.append(f"{path}: below minimum {sch['minimum']}")
            if "maximum" in sch and val > sch["maximum"]:
                errors.append(f"{path}: above maximum {sch['maximum']}")

        if isinstance(val, dict):
            for req in sch.get("required", ()):
                if req not in val:
                    errors.append(f"{path}: missing required key {req!r}")
            props = sch.get("properties", {})
            if sch.get("additionalProperties") is False:
                extra = sorted(set(val.keys()) - set(props.keys()))
                if extra:
                    errors.append(f"{path}: unexpected additionalProperties {extra}")
            for k, sub_sch in props.items():
                if k in val:
                    _check(val[k], sub_sch, f"{path}.{k}", depth + 1)

        if isinstance(val, list) and "items" in sch:
            for idx, item in enumerate(val):
                _check(item, sch["items"], f"{path}[{idx}]", depth + 1)

    _check(instance, schema, "$", 0)
    return (len(errors) == 0), errors


def _matches_type(val: Any, expected: str) -> bool:
    if expected == "object":
        return isinstance(val, dict)
    if expected == "array":
        return isinstance(val, list)
    if expected == "string":
        return isinstance(val, str)
    if expected == "integer":
        return _is_int(val)
    if expected == "number":
        return _is_number(val)
    if expected == "boolean":
        return isinstance(val, bool)
    if expected == "null":
        return val is None
    return False


__all__ = [
    "MAX_MATCH_INPUT_LEN",
    "MAX_NODE_BUDGET",
    "MAX_PATTERN_LEN",
    "MAX_SCHEMA_DEPTH",
    "SchemaSubsetError",
    "check_schema_subset",
    "is_redos_safe_pattern",
    "schema_uses_only_supported_keywords",
    "validate_bounded_schema",
]
