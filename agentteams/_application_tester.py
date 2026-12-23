"""application-tester archetype opt-in selection, placeholders, and contract constants."""

from __future__ import annotations

import ipaddress
from typing import Any
from urllib.parse import urlparse

#: Standardized JSON contract enumerations and safety guard constants (v1.7.9 M4).
CAPABILITY_CHECK_STATUSES: tuple[str, ...] = ("READY", "DEGRADED_AUTH", "BLOCKED")
CAPABILITY_CHECK_REQUIRED_KEYS: frozenset[str] = frozenset({
    "status",
    "degraded_mode",
    "verdict_cap",
    "checks",
})

HARNESS_PARITY_STATUSES: tuple[str, ...] = (
    "PARITY_OK",
    "PARITY_MISMATCH",
    "UNPINNED_WARNING",
)
HARNESS_PARITY_REQUIRED_KEYS: frozenset[str] = frozenset({
    "harness_script_sha256",
    "harness_git_sha",
    "harness_dirty",
    "target_repo_git_sha",
    "route_manifest_sha256",
    "parity_status",
})

RETENTION_AUDIT_REQUIRED_KEYS: frozenset[str] = frozenset({
    "mode",
    "root_dir",
    "retention_days",
    "removed",
    "preserved",
})

DEFECT_TAXONOMY: tuple[str, ...] = (
    "CONSOLE_ERROR",
    "PAGE_ERROR",
    "HTTP_ERROR",
    "NETWORK_FAILURE",
    "BROKEN_ROUTE",
    "EMPTY_RENDER",
    "FORM_VALIDATION_DEFECT",
    "SILENT_204_REFUSAL",
    "AUTH_DEGRADED",
    "HARNESS_PARITY_MISMATCH",
)

VERDICTS: tuple[str, ...] = ("PASS", "PASS_WITH_NOTES", "FAIL", "INCONCLUSIVE")

REDACTED_HEADERS: tuple[str, ...] = ("authorization", "cookie", "set-cookie")
DEFAULT_GET_DENYLIST: tuple[str, ...] = ("/logout", "/signout", "/export")
DEFAULT_SILENT_204_PREFIXES: tuple[str, ...] = ("/api/",)
MUTATING_HTTP_METHODS: tuple[str, ...] = ("POST", "PUT", "PATCH", "DELETE")
DESTRUCTIVE_BUTTON_LABELS: tuple[str, ...] = ("Delete", "Remove", "Drop", "Reset")
ALLOWED_TOOLS: tuple[str, ...] = ("read", "search", "execute")

DEFAULT_MAX_STEPS: int = 200
DEFAULT_MAX_DEPTH: int = 4
DEFAULT_MAX_DURATION_S: int = 300
DEFAULT_RETENTION_DAYS: int = 30

#: Cloud metadata & link-local SSRF targets always denied by default.
_BLOCKED_SSRF_HOSTS: frozenset[str] = frozenset({
    "169.254.169.254",
    "metadata.google.internal",
    "metadata.goog",
})


def is_enabled(description: dict[str, Any]) -> bool:
    """Return True only when ``application_tester`` is explicitly opted in (default False)."""
    val = description.get("application_tester")
    if isinstance(val, bool):
        return val
    if isinstance(val, dict):
        return bool(val.get("enabled", True))
    return False


def should_select_application_tester(description: dict[str, Any]) -> bool:
    """Return True when the brief explicitly opts into ``application-tester``."""
    return is_enabled(description)


def _config_dict(description: dict[str, Any]) -> dict[str, Any]:
    val = description.get("application_tester")
    return val if isinstance(val, dict) else {}


def _format_list(items: Any, default: tuple[str, ...]) -> str:
    if isinstance(items, list):
        cleaned = [str(x).strip() for x in items if isinstance(x, str) and x.strip()]
        if cleaned:
            return ", ".join(f"`{x}`" for x in cleaned)
    return ", ".join(f"`{x}`" for x in default)


def placeholders(description: dict[str, Any], archetypes: list[str]) -> dict[str, str]:
    """Return conditional application-tester placeholders (empty hooks when not selected)."""
    if "application-tester" not in archetypes:
        return {
            "APPLICATION_TESTER_ROUTING_ROWS": "",
            "APPLICATION_TESTER_TERSE_ROLE": "",
        }
    cfg = _config_dict(description)
    base_url = str(cfg.get("base_url") or "").strip() or "{MANUAL:APP_TESTER_BASE_URL}"
    manifest_path = str(cfg.get("manifest_path") or "").strip() or "{MANUAL:APP_TESTER_MANIFEST_PATH}"
    auth_probe_url = (
        str(cfg.get("auth_probe_url") or "").strip()
        or "(configure `auth_probe_url` in `brief.json` or the route manifest)"
    )
    max_steps = int(cfg.get("max_steps") or DEFAULT_MAX_STEPS)
    max_depth = int(cfg.get("max_depth") or DEFAULT_MAX_DEPTH)
    max_duration_s = int(cfg.get("max_duration_s") or DEFAULT_MAX_DURATION_S)
    retention_days = int(cfg.get("retention_days") or DEFAULT_RETENTION_DAYS)

    return {
        "APPLICATION_TESTER_ROUTING_ROWS": (
            "\n| End-to-end UI / web application testing & debugging | `@application-tester` "
            "| Headless Playwright route/form discovery, auth-degradation preflight (`capability_check.json`), "
            "harness-commit parity (`harness_parity.json`), and read-only defect detection |"
        ),
        "APPLICATION_TESTER_TERSE_ROLE": ", `@application-tester`",
        "APP_TESTER_BASE_URL": base_url,
        "APP_TESTER_MANIFEST_PATH": manifest_path,
        "APP_TESTER_AUTH_PROBE_URL": auth_probe_url,
        "APP_TESTER_SILENT_204_PREFIXES": _format_list(
            cfg.get("silent_204_api_prefixes"), DEFAULT_SILENT_204_PREFIXES
        ),
        "APP_TESTER_GET_DENYLIST": _format_list(
            cfg.get("get_denylist"), DEFAULT_GET_DENYLIST
        ),
        "APP_TESTER_MAX_STEPS": str(max_steps),
        "APP_TESTER_MAX_DEPTH": str(max_depth),
        "APP_TESTER_MAX_DURATION_S": str(max_duration_s),
        "APP_TESTER_RETENTION_DAYS": str(retention_days),
    }


def is_url_allowed(
    candidate_url: str,
    *,
    base_url: str,
    get_denylist: tuple[str, ...] = DEFAULT_GET_DENYLIST,
) -> tuple[bool, str]:
    """Pure-Python same-origin, scheme, SSRF, and GET-denylist check for unit verification."""
    parsed = urlparse(candidate_url)
    base = urlparse(base_url)

    scheme = (parsed.scheme or "").lower()
    if scheme not in ("http", "https"):
        return False, f"blocked scheme: {scheme or '(empty)'}"

    host = (parsed.hostname or "").lower()
    if not host:
        return False, "missing hostname"
    if host in _BLOCKED_SSRF_HOSTS:
        return False, f"blocked SSRF metadata host: {host}"

    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        ip = None
    if ip is not None and ip.is_link_local:
        return False, f"blocked link-local SSRF IP: {host}"

    base_origin = ((base.scheme or "").lower(), (base.hostname or "").lower(), base.port)
    cand_origin = (scheme, host, parsed.port)
    if cand_origin != base_origin:
        return False, f"off-origin URL blocked: {cand_origin} != {base_origin}"

    path_lower = (parsed.path or "/").lower()
    for denied in get_denylist:
        if denied and denied.lower() in path_lower:
            return False, f"GET denylist match: {denied}"

    return True, "ok"


def redact_headers(headers: dict[str, str]) -> dict[str, str]:
    """Return a copy of *headers* with sensitive auth/cookie headers redacted (S-1/S-14)."""
    redacted: dict[str, str] = {}
    for k, v in headers.items():
        if k.lower() in REDACTED_HEADERS:
            redacted[k] = "[REDACTED]"
        else:
            redacted[k] = v
    return redacted


def validate_capability_check(payload: dict[str, Any]) -> list[str]:
    """Validate a ``capability_check.json`` contract dict and return any errors."""
    errors: list[str] = []
    missing = sorted(CAPABILITY_CHECK_REQUIRED_KEYS - set(payload))
    if missing:
        errors.append(f"missing keys: {missing}")
    status = payload.get("status")
    if status not in CAPABILITY_CHECK_STATUSES:
        errors.append(f"invalid status: {status!r}")
    if not isinstance(payload.get("degraded_mode"), bool):
        errors.append("degraded_mode must be bool")
    if payload.get("degraded_mode") and payload.get("verdict_cap") != "INCONCLUSIVE":
        errors.append("degraded_mode=True must set verdict_cap='INCONCLUSIVE'")
    if not isinstance(payload.get("checks"), (list, dict)):
        errors.append("checks must be list or dict")
    return errors


def validate_harness_parity(payload: dict[str, Any]) -> list[str]:
    """Validate a ``harness_parity.json`` contract dict and return any errors."""
    errors: list[str] = []
    missing = sorted(HARNESS_PARITY_REQUIRED_KEYS - set(payload))
    if missing:
        errors.append(f"missing keys: {missing}")
    status = payload.get("parity_status")
    if status not in HARNESS_PARITY_STATUSES:
        errors.append(f"invalid parity_status: {status!r}")
    if not isinstance(payload.get("harness_dirty"), bool):
        errors.append("harness_dirty must be bool")
    return errors


def validate_retention_audit(payload: dict[str, Any]) -> list[str]:
    """Validate a ``retention_audit.json`` contract dict and return any errors."""
    errors: list[str] = []
    missing = sorted(RETENTION_AUDIT_REQUIRED_KEYS - set(payload))
    if missing:
        errors.append(f"missing keys: {missing}")
    if payload.get("mode") not in ("dry-run", "prune"):
        errors.append(f"invalid mode: {payload.get('mode')!r}")
    root_dir = str(payload.get("root_dir") or "")
    if not root_dir.startswith("outputs/app-tester"):
        errors.append(f"root_dir must be confined to outputs/app-tester/: {root_dir!r}")
    if not isinstance(payload.get("retention_days"), int) or payload["retention_days"] < 1:
        errors.append("retention_days must be positive int")
    return errors
