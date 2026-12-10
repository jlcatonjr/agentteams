"""_schema_redos.py — In-process ReDoS-bounded JSON Schema subset validator (``v1.5.0`` Phase 2).

Enforces fail-closed ReDoS rejection on ``pattern`` keywords (forbidding nested
quantifiers, backreferences, lookarounds, and excessive pattern length) while
retaining caller fallback to the ``multiprocessing`` V5 timeout guard when
unsupported JSON Schema keywords appear.
"""

from __future__ import annotations

import re
from typing import Any

MAX_PATTERN_LEN = 256
MAX_SCHEMA_DEPTH = 16
MAX_NODE_BUDGET = 256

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

# Detect backreferences (\1..\9) and lookarounds ((?=...), (?!...), (?<=...), (?<!...))
_BACKREF_OR_LOOKAROUND_RE = re.compile(r"(?:\\[1-9]|\(\?[=!<])")
# Detect nested quantifiers such as (a+)+, (a*)*, (a+)*, (a{1,5})+, ([a-z]+)+
_NESTED_QUANTIFIER_RE = re.compile(r"\([^()]*[+*\}][^()]*\)\s*[+*{]")


def is_redos_safe_pattern(pattern: str) -> tuple[bool, str]:
    """Return ``(ok, reason)`` for whether *pattern* passes fail-closed ReDoS rules."""
    if not isinstance(pattern, str):
        return False, "pattern must be a string"
    if len(pattern) > MAX_PATTERN_LEN:
        return False, f"pattern exceeds {MAX_PATTERN_LEN} chars"
    if _BACKREF_OR_LOOKAROUND_RE.search(pattern):
        return False, "pattern contains forbidden backreference or lookaround"
    if _NESTED_QUANTIFIER_RE.search(pattern):
        return False, "pattern contains forbidden nested quantifier (ReDoS risk)"
    try:
        re.compile(pattern)
    except re.error as exc:
        return False, f"invalid regex: {exc}"
    return True, "ok"


def schema_uses_only_supported_keywords(schema: Any, *, depth: int = 0) -> bool:
    """Return ``True`` if *schema* uses only the in-process supported subset."""
    if depth > MAX_SCHEMA_DEPTH or not isinstance(schema, dict):
        return False
    if not set(schema.keys()).issubset(_SUPPORTED_KEYWORDS):
        return False
    props = schema.get("properties")
    if isinstance(props, dict):
        for sub in props.values():
            if not schema_uses_only_supported_keywords(sub, depth=depth + 1):
                return False
    items = schema.get("items")
    if isinstance(items, dict):
        if not schema_uses_only_supported_keywords(items, depth=depth + 1):
            return False
    return True


def validate_bounded_schema(instance: Any, schema: dict[str, Any]) -> tuple[bool, list[str]]:
    """Validate *instance* against *schema* in-process with fail-closed ReDoS & budget bounds.

    Returns ``(True, [])`` on success or ``(False, errors)`` on failure.
    Raises ``NotImplementedError`` if *schema* contains keywords outside the
    verified subset so the caller can fall back to the ``multiprocessing`` V5 guard.
    """
    if not schema_uses_only_supported_keywords(schema):
        raise NotImplementedError("schema uses keywords outside in-process bounded subset; use V5 fallback")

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

        if "enum" in sch and val not in sch["enum"]:
            errors.append(f"{path}: value not in enum")

        if isinstance(val, str):
            if "minLength" in sch and len(val) < int(sch["minLength"]):
                errors.append(f"{path}: shorter than minLength {sch['minLength']}")
            if "maxLength" in sch and len(val) > int(sch["maxLength"]):
                errors.append(f"{path}: longer than maxLength {sch['maxLength']}")
            if "pattern" in sch:
                ok, reason = is_redos_safe_pattern(sch["pattern"])
                if not ok:
                    errors.append(f"{path}: unsafe pattern rejected ({reason})")
                elif not re.search(sch["pattern"], val):
                    errors.append(f"{path}: string does not match pattern")

        if isinstance(val, (int, float)) and not isinstance(val, bool):
            if "minimum" in sch and val < sch["minimum"]:
                errors.append(f"{path}: below minimum {sch['minimum']}")
            if "maximum" in sch and val > sch["maximum"]:
                errors.append(f"{path}: above maximum {sch['maximum']}")

        if isinstance(val, dict):
            for req in sch.get("required") or ():
                if req not in val:
                    errors.append(f"{path}: missing required key {req!r}")
            props = sch.get("properties") or {}
            if sch.get("additionalProperties") is False:
                extra = sorted(set(val.keys()) - set(props.keys()))
                if extra:
                    errors.append(f"{path}: unexpected additionalProperties {extra}")
            for k, sub_sch in props.items():
                if k in val and isinstance(sub_sch, dict):
                    _check(val[k], sub_sch, f"{path}.{k}", depth + 1)

        if isinstance(val, list) and isinstance(sch.get("items"), dict):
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
        return isinstance(val, int) and not isinstance(val, bool)
    if expected == "number":
        return isinstance(val, (int, float)) and not isinstance(val, bool)
    if expected == "boolean":
        return isinstance(val, bool)
    if expected == "null":
        return val is None
    return False


__all__ = [
    "MAX_NODE_BUDGET",
    "MAX_PATTERN_LEN",
    "MAX_SCHEMA_DEPTH",
    "is_redos_safe_pattern",
    "schema_uses_only_supported_keywords",
    "validate_bounded_schema",
]
