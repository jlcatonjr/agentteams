"""application-tester archetype opt-in selection, placeholders, G1-G12 guards, TOTP, and contract validators.

Stdlib only: base ``agentteams`` installs carry zero Playwright or cryptography dependencies.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import ipaddress
import itertools
import json
import os
import platform
import re
import socket
import struct
import subprocess
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Callable, Iterable
from urllib.parse import urlparse

from agentteams._application_tester_contracts import (  # noqa: F401 - re-exported contract constants & validators
    ADDRESS_FAMILIES,
    CAPABILITY_CHECK_REQUIRED_KEYS,
    CAPABILITY_CHECK_STATUSES,
    CELL_DISPOSITIONS,
    COVERAGE_REQUIRED_KEYS,
    DEFECT_TAXONOMY,
    ENV_NAME_RE,
    FINDING_STATUSES,
    HARNESS_PARITY_REQUIRED_KEYS,
    HARNESS_PARITY_STATUSES,
    MATRIX_STRATEGIES,
    PHASES,
    RETENTION_AUDIT_REQUIRED_KEYS,
    RUN_REPORT_REQUIRED_KEYS,
    SERVER_CORRELATION_REQUIRED_KEYS,
    VERDICTS,
    _find_ip_literals,
    compute_verdict,
    validate_capability_check,
    validate_coverage,
    validate_harness_parity,
    validate_retention_audit,
    validate_run_report,
    validate_server_correlation,
    validate_test_identities,
)

REDACTED_HEADERS: tuple[str, ...] = ("authorization", "cookie", "set-cookie")
DEFAULT_GET_DENYLIST: tuple[str, ...] = ("/logout", "/signout", "/export")
DEFAULT_SILENT_204_PREFIXES: tuple[str, ...] = ("/api/",)
DEFAULT_IGNORE_PATHS: tuple[str, ...] = ("/csp-report",)
MUTATING_HTTP_METHODS: tuple[str, ...] = ("POST", "PUT", "PATCH", "DELETE")
DESTRUCTIVE_BUTTON_LABELS: tuple[str, ...] = ("Delete", "Remove", "Drop", "Reset")
ALLOWED_TOOLS: tuple[str, ...] = ("read", "search", "execute")

DEFAULT_MAX_STEPS: int = 200
DEFAULT_MAX_DEPTH: int = 4
DEFAULT_MAX_DURATION_S: int = 300
DEFAULT_RETENTION_DAYS: int = 30
DEFAULT_AUTH_MAX_POSTS: int = 4
DEFAULT_AUTH_TIMEOUT_S: int = 60
DEFAULT_AUTH_MAX_SESSIONS: int = 1
DEFAULT_MAX_CELLS: int = 32
DEFAULT_MONITOR_INTERVAL_S: int = 60

_VOLATILE_HASH_KEYS: frozenset[str] = frozenset({
    "nonce", "timestamp", "ts", "request_id", "trace_id", "csrf_token", "session_id",
})

#: Cloud metadata & link-local SSRF targets always denied by default.
_BLOCKED_SSRF_HOSTS: frozenset[str] = frozenset({
    "169.254.169.254", "metadata.google.internal", "metadata.goog",
})


@dataclass(frozen=True)
class RequestDecision:
    """Result of evaluating a URL/HTTP request against G1-G3 origin, phase, beacon, and mutation rules."""

    allowed: bool
    reason: str
    classification: str  # "ignored" | "navigation" | "subrequest" | "auth_post" | "blocked"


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


def _clean_str_tuple(items: Any) -> tuple[str, ...]:
    if not isinstance(items, (list, tuple)):
        return ()
    return tuple(str(x).strip() for x in items if isinstance(x, str) and str(x).strip())


def resolve_ignore_paths(cfg: dict[str, Any]) -> tuple[str, ...]:
    """Return G3 ignore_paths: absent/None defaults to ``('/csp-report',)``, explicit ``[]`` turns it off."""
    if "ignore_paths" not in cfg or cfg.get("ignore_paths") is None:
        return DEFAULT_IGNORE_PATHS
    return _clean_str_tuple(cfg.get("ignore_paths"))


def _format_list(items: Any, default: tuple[str, ...]) -> str:
    cleaned = _clean_str_tuple(items)
    chosen = cleaned if cleaned else default
    return ", ".join(f"`{x}`" for x in chosen) if chosen else "`(none)`"


def _origin_tuple(url: str) -> tuple[str, str, int | None] | None:
    parsed = urlparse(url)
    scheme = (parsed.scheme or "").lower()
    host = (parsed.hostname or "").lower()
    if scheme not in ("http", "https") or not host:
        return None
    port = parsed.port
    if port is None:
        port = 443 if scheme == "https" else 80
    return (scheme, host, port)


def _origin_and_path(prefix: str) -> tuple[tuple[str, str, int | None] | None, str]:
    text = prefix.strip()
    if "://" in text:
        parsed = urlparse(text)
        return _origin_tuple(text), (parsed.path or "/")
    return None, text if text.startswith("/") else f"/{text}"


def matches_origin_or_path_prefix(
    candidate_url: str,
    *,
    base_url: str,
    prefixes: Iterable[str],
    extra_origins: Iterable[str] = (),
) -> str | None:
    """Match *candidate_url* against path prefixes (on base/extra origins) or explicit ``origin+path`` prefixes."""
    cand_origin = _origin_tuple(candidate_url)
    if cand_origin is None:
        return None
    cand_path = urlparse(candidate_url).path or "/"
    allowed_origins = {o for u in (base_url, *extra_origins) if (o := _origin_tuple(u)) is not None}

    for raw in prefixes:
        if not raw or not str(raw).strip():
            continue
        pref_origin, pref_path = _origin_and_path(str(raw))
        if pref_origin is not None:
            if cand_origin == pref_origin and cand_path.startswith(pref_path):
                return raw
        elif cand_origin in allowed_origins and cand_path.startswith(pref_path):
            return raw
    return None


def _render_monitor_section(cfg: dict[str, Any]) -> str:
    mm = cfg.get("monitor_mode")
    if not isinstance(mm, dict) or not mm.get("enabled", False):
        return ""
    target_id = str(mm.get("target_path_id") or "(unset)")
    interval_s = int(mm.get("interval_s") or DEFAULT_MONITOR_INTERVAL_S)
    clearance_id = str(mm.get("clearance_id") or "{MANUAL:APP_TESTER_MONITOR_CLEARANCE_ID}")
    max_uses = mm.get("max_uses", "(unset)")
    expires_at = str(mm.get("expires_at") or "(unset)")
    return (
        "\n\n### 5. Post-Deploy Monitor Mode (`--mode monitor`, G10)\n\n"
        f"- **Configured Target Path:** `{target_id}` · **Min Interval:** `{interval_s}s` · "
        f"**Clearance ID:** `{clearance_id}` (max_uses: `{max_uses}`, expires: `{expires_at}`).\n"
        "- Execute **one fixed path** only (never state-graph exploration), obey `--interval-s`, verify "
        "atomic `0o600` usage ledger (`outputs/app-tester/monitor-usage/<clearance_id>.jsonl`), and exit "
        "`0` (`HEALTHY`), `1` (`WARNING`), or `2` (`BROKEN` / expired or exhausted clearance)."
    )


def placeholders(description: dict[str, Any], archetypes: list[str]) -> dict[str, str]:
    """Return conditional application-tester placeholders (empty hooks when not selected)."""
    if "application-tester" not in archetypes:
        return {
            "APPLICATION_TESTER_ROUTING_ROWS": "",
            "APPLICATION_TESTER_TERSE_ROLE": "",
            "APP_TESTER_MONITOR_SECTION": "",
        }
    cfg = _config_dict(description)
    base_url = str(cfg.get("base_url") or "").strip() or "{MANUAL:APP_TESTER_BASE_URL}"
    manifest_path = str(cfg.get("manifest_path") or "").strip() or "{MANUAL:APP_TESTER_MANIFEST_PATH}"
    auth_probe_url = (
        str(cfg.get("auth_probe_url") or "").strip()
        or "(configure `auth_probe_url` in `brief.json` or the route manifest)"
    )
    ignore_paths = resolve_ignore_paths(cfg)
    matrix = cfg.get("matrix") if isinstance(cfg.get("matrix"), dict) else {}
    strategy = str(matrix.get("strategy") or "pairwise")
    max_cells = int(matrix.get("max_cells") or DEFAULT_MAX_CELLS)
    identities = cfg.get("test_identities") if isinstance(cfg.get("test_identities"), list) else []
    min_dc = cfg.get("min_data_calls")

    return {
        "APPLICATION_TESTER_ROUTING_ROWS": (
            "\n| End-to-end UI / web application testing & debugging | `@application-tester` "
            "| Headless Playwright explore/monitor harness, bounded IdP `auth`, parity/env preflight, and read-only defect detection |"
        ),
        "APPLICATION_TESTER_TERSE_ROLE": ", `@application-tester`",
        "APP_TESTER_BASE_URL": base_url,
        "APP_TESTER_MANIFEST_PATH": manifest_path,
        "APP_TESTER_AUTH_PROBE_URL": auth_probe_url,
        "APP_TESTER_IDP_ORIGINS": _format_list(cfg.get("idp_origins"), ()),
        "APP_TESTER_API_ORIGINS": _format_list(cfg.get("api_origins"), ()),
        "APP_TESTER_IGNORE_PATHS": ", ".join(f"`{p}`" for p in ignore_paths) if ignore_paths else "`(disabled: [])`",
        "APP_TESTER_MIN_DATA_CALLS": str(int(min_dc)) if isinstance(min_dc, int) else "`(unset)`",
        "APP_TESTER_SILENT_204_PREFIXES": _format_list(
            cfg.get("silent_204_api_prefixes"), DEFAULT_SILENT_204_PREFIXES
        ),
        "APP_TESTER_GET_DENYLIST": _format_list(cfg.get("get_denylist"), DEFAULT_GET_DENYLIST),
        "APP_TESTER_MAX_STEPS": str(int(cfg.get("max_steps") or DEFAULT_MAX_STEPS)),
        "APP_TESTER_MAX_DEPTH": str(int(cfg.get("max_depth") or DEFAULT_MAX_DEPTH)),
        "APP_TESTER_MAX_DURATION_S": str(int(cfg.get("max_duration_s") or DEFAULT_MAX_DURATION_S)),
        "APP_TESTER_RETENTION_DAYS": str(int(cfg.get("retention_days") or DEFAULT_RETENTION_DAYS)),
        "APP_TESTER_MATRIX_SUMMARY": f"strategy=`{strategy}`, max_cells=`{max_cells}`",
        "APP_TESTER_IDENTITIES_COUNT": str(len(identities)),
        "APP_TESTER_MONITOR_SECTION": _render_monitor_section(cfg),
    }


def _check_scheme_and_ssrf(candidate_url: str) -> tuple[bool, str, Any]:
    parsed = urlparse(candidate_url)
    scheme = (parsed.scheme or "").lower()
    if scheme not in ("http", "https"):
        return False, f"blocked scheme: {scheme or '(empty)'}", parsed
    host = (parsed.hostname or "").lower()
    if not host:
        return False, "missing hostname", parsed
    if host in _BLOCKED_SSRF_HOSTS:
        return False, f"blocked SSRF metadata host: {host}", parsed
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        ip = None
    if ip is not None and ip.is_link_local:
        return False, f"blocked link-local SSRF IP: {host}", parsed
    return True, "ok", parsed


def evaluate_request(
    candidate_url: str,
    *,
    base_url: str,
    method: str = "GET",
    kind: str = "navigation",
    phase: str = "explore",
    api_origins: Iterable[str] = (),
    idp_origins: Iterable[str] = (),
    idp_form_actions: Iterable[str] = (),
    get_denylist: Iterable[str] = DEFAULT_GET_DENYLIST,
    ignore_paths: Iterable[str] | None = DEFAULT_IGNORE_PATHS,
    mutating_allowlist: Iterable[str] = (),
    auth_posts_used: int = 0,
    auth_max_posts: int = DEFAULT_AUTH_MAX_POSTS,
    auth_elapsed_s: float = 0.0,
    auth_timeout_s: int = DEFAULT_AUTH_TIMEOUT_S,
    auth_sessions_used: int = 0,
    auth_max_sessions: int = DEFAULT_AUTH_MAX_SESSIONS,
    otp_attempts_in_session: int = 0,
    is_otp_submission: bool = False,
) -> RequestDecision:
    """Phase-aware URL/method/navigation/subrequest/beacon guard implementing G1, G2, and G3."""
    if phase not in PHASES:
        return RequestDecision(False, f"invalid phase: {phase!r}", "blocked")
    if kind not in ("navigation", "subrequest"):
        return RequestDecision(False, f"invalid request kind: {kind!r}", "blocked")

    ok, reason, parsed = _check_scheme_and_ssrf(candidate_url)
    if not ok:
        return RequestDecision(False, reason, "blocked")

    cand_origin = _origin_tuple(candidate_url)
    base_origin = _origin_tuple(base_url)
    if base_origin is None or cand_origin is None:
        return RequestDecision(False, "invalid origin", "blocked")

    api_set = {o for u in api_origins if (o := _origin_tuple(u)) is not None}
    idp_set = {o for u in idp_origins if (o := _origin_tuple(u)) is not None}
    method_upper = (method or "GET").upper()

    # G3 Precedence: evaluate ignore_paths BEFORE explore-phase non-GET blocking and GET denylist.
    eff_ignores = tuple(DEFAULT_IGNORE_PATHS if ignore_paths is None else ignore_paths)
    matched_ignore = matches_origin_or_path_prefix(
        candidate_url, base_url=base_url, prefixes=eff_ignores, extra_origins=(*api_origins, *idp_origins)
    )
    if matched_ignore is not None:
        return RequestDecision(True, f"ignored_beacon: {matched_ignore}", "ignored")

    path_lower = (parsed.path or "/").lower()
    if method_upper in ("GET", "HEAD"):
        for denied in get_denylist:
            if denied and denied.lower() in path_lower:
                return RequestDecision(False, f"GET denylist match: {denied}", "blocked")

    if phase == "auth":
        if auth_sessions_used > auth_max_sessions:
            return RequestDecision(False, f"auth_max_sessions exceeded ({auth_sessions_used} > {auth_max_sessions})", "blocked")
        if auth_elapsed_s > auth_timeout_s:
            return RequestDecision(False, f"auth_timeout_s exceeded ({auth_elapsed_s}s > {auth_timeout_s}s)", "blocked")
        allowed_nav = {base_origin} | idp_set
        allowed_sub = allowed_nav | api_set
        if kind == "navigation" and cand_origin not in allowed_nav:
            return RequestDecision(False, f"off-origin auth navigation blocked: {cand_origin}", "blocked")
        if kind == "subrequest" and cand_origin not in allowed_sub:
            return RequestDecision(False, f"off-origin auth subrequest blocked: {cand_origin}", "blocked")
        if method_upper == "POST":
            if auth_posts_used >= auth_max_posts:
                return RequestDecision(False, f"auth_max_posts reached ({auth_posts_used} >= {auth_max_posts})", "blocked")
            if is_otp_submission and otp_attempts_in_session >= 1:
                return RequestDecision(False, "at most 1 OTP submission allowed per auth session", "blocked")
            matched_action = matches_origin_or_path_prefix(
                candidate_url, base_url=base_url, prefixes=idp_form_actions, extra_origins=idp_origins
            )
            if matched_action is None:
                return RequestDecision(False, "auth POST target not in idp_form_actions", "blocked")
            return RequestDecision(True, f"auth_post allowed: {matched_action}", "auth_post")
        if method_upper in MUTATING_HTTP_METHODS:
            return RequestDecision(False, f"non-POST mutating method {method_upper} blocked in auth", "blocked")
        return RequestDecision(True, "ok", kind)

    # Explore / monitor phases
    if kind == "navigation" and cand_origin != base_origin:
        return RequestDecision(False, f"off-origin navigation blocked in {phase}: {cand_origin} != {base_origin}", "blocked")
    if kind == "subrequest" and cand_origin not in ({base_origin} | api_set):
        return RequestDecision(False, f"off-origin subrequest blocked in {phase}: {cand_origin}", "blocked")
    if method_upper in MUTATING_HTTP_METHODS:
        allowed_mut = matches_origin_or_path_prefix(
            candidate_url, base_url=base_url, prefixes=mutating_allowlist, extra_origins=api_origins
        )
        if allowed_mut is None:
            return RequestDecision(False, f"mutating method {method_upper} blocked in {phase}", "blocked")
    return RequestDecision(True, "ok", kind)


def is_request_allowed(candidate_url: str, **kwargs: Any) -> tuple[bool, str]:
    """Boolean + reason facade over :func:`evaluate_request`."""
    dec = evaluate_request(candidate_url, **kwargs)
    return dec.allowed, dec.reason


def is_url_allowed(
    candidate_url: str,
    *,
    base_url: str,
    get_denylist: tuple[str, ...] = DEFAULT_GET_DENYLIST,
) -> tuple[bool, str]:
    """Backward-compatible same-origin, scheme, SSRF, and GET-denylist check."""
    return is_request_allowed(
        candidate_url, base_url=base_url, get_denylist=get_denylist, ignore_paths=(),
    )


def redact_headers(headers: dict[str, str]) -> dict[str, str]:
    """Return a copy of *headers* with sensitive auth/cookie headers redacted (S-1/S-14)."""
    return {k: ("[REDACTED]" if k.lower() in REDACTED_HEADERS else v) for k, v in headers.items()}


def _stable_cell_id(coords: dict[str, str]) -> str:
    payload = json.dumps(coords, sort_keys=True, separators=(",", ":"))
    return "cell-" + hashlib.sha256(payload.encode("utf-8")).hexdigest()[:12]


def select_matrix_cells(matrix_cfg: dict[str, Any]) -> dict[str, Any]:
    """Deterministically select mandatory symptom cells plus pairwise/exhaustive/explicit cells (G5)."""
    dims_raw = matrix_cfg.get("dimensions") or {}
    dimensions: dict[str, list[str]] = {
        str(k): [str(v) for v in vals] for k, vals in dims_raw.items() if isinstance(vals, list) and vals
    }
    strategy = str(matrix_cfg.get("strategy") or "pairwise")
    max_cells = int(matrix_cfg.get("max_cells") or DEFAULT_MAX_CELLS)
    symptom_raw = [dict(sorted((str(k), str(v)) for k, v in c.items()))
                   for c in (matrix_cfg.get("symptom_cells") or []) if isinstance(c, dict)]

    # Deduplicate mandatory symptom cells preserving order
    unique_symptoms: list[dict[str, str]] = []
    seen_ids: set[str] = set()
    for sc in symptom_raw:
        cid = _stable_cell_id(sc)
        if cid not in seen_ids:
            seen_ids.add(cid)
            unique_symptoms.append(sc)

    if len(unique_symptoms) > max_cells:
        return {
            "status": "CONFIG_ERROR",
            "reason": "symptom_cells_exceed_max_cells",
            "verdict_cap": "INCONCLUSIVE",
            "strategy": strategy,
            "max_cells": max_cells,
            "dimensions": dimensions,
            "symptom_cell_ids": [_stable_cell_id(sc) for sc in unique_symptoms],
            "cells": [],
        }

    dim_names = sorted(dimensions)
    if not dim_names:
        candidates: list[dict[str, str]] = []
    else:
        candidates = [
            dict(zip(dim_names, combo))
            for combo in itertools.product(*(dimensions[name] for name in dim_names))
        ]

    selected_coords: list[dict[str, str]] = list(unique_symptoms)
    if strategy == "explicit":
        pass  # only explicit symptom cells
    elif strategy == "exhaustive":
        for c in candidates:
            cid = _stable_cell_id(c)
            if cid not in seen_ids and len(selected_coords) < max_cells:
                seen_ids.add(cid)
                selected_coords.append(c)
    else:  # deterministic greedy 2-way pairwise coverage
        uncovered_pairs: set[tuple[str, str, str, str]] = set()
        for i in range(len(dim_names)):
            for j in range(i + 1, len(dim_names)):
                d1, d2 = dim_names[i], dim_names[j]
                for v1 in dimensions[d1]:
                    for v2 in dimensions[d2]:
                        uncovered_pairs.add((d1, v1, d2, v2))
        if len(dim_names) == 1:
            d1 = dim_names[0]
            uncovered_pairs = {(d1, v1, d1, v1) for v1 in dimensions[d1]}

        def _pairs_of(cell: dict[str, str]) -> set[tuple[str, str, str, str]]:
            if len(dim_names) == 1 and dim_names[0] in cell:
                d1 = dim_names[0]
                return {(d1, cell[d1], d1, cell[d1])}
            out: set[tuple[str, str, str, str]] = set()
            for i in range(len(dim_names)):
                for j in range(i + 1, len(dim_names)):
                    d1, d2 = dim_names[i], dim_names[j]
                    if d1 in cell and d2 in cell:
                        out.add((d1, cell[d1], d2, cell[d2]))
            return out

        for sc in selected_coords:
            uncovered_pairs -= _pairs_of(sc)

        remaining = [c for c in candidates if _stable_cell_id(c) not in seen_ids]
        while uncovered_pairs and len(selected_coords) < max_cells and remaining:
            best = max(remaining, key=lambda c: len(uncovered_pairs & _pairs_of(c)))
            gain = len(uncovered_pairs & _pairs_of(best))
            if gain == 0:
                break
            selected_coords.append(best)
            seen_ids.add(_stable_cell_id(best))
            uncovered_pairs -= _pairs_of(best)
            remaining = [c for c in remaining if _stable_cell_id(c) not in seen_ids]

    symptom_id_set = {_stable_cell_id(sc) for sc in unique_symptoms}
    cells: list[dict[str, Any]] = []
    for coords in selected_coords:
        cid = _stable_cell_id(coords)
        cells.append({
            "cell_id": cid,
            "coordinates": coords,
            "mandatory": cid in symptom_id_set,
            "disposition": "NOT_COVERED",
            "reason": "pending",
        })
    for c in candidates:
        cid = _stable_cell_id(c)
        if cid not in seen_ids:
            cells.append({
                "cell_id": cid,
                "coordinates": c,
                "mandatory": False,
                "disposition": "SKIPPED_BY_STRATEGY",
                "reason": f"omitted by {strategy} strategy (max_cells={max_cells})",
            })

    return {
        "status": "OK",
        "reason": "ok",
        "strategy": strategy,
        "max_cells": max_cells,
        "dimensions": dimensions,
        "symptom_cell_ids": [_stable_cell_id(sc) for sc in unique_symptoms],
        "cells": cells,
    }


def probe_environment(
    origins_by_role: dict[str, str],
    *,
    browser: str = "chromium",
    locale: str = "en-US",
    timezone_name: str = "UTC",
    resolver: Callable[..., list[Any]] = socket.getaddrinfo,
) -> dict[str, Any]:
    """Probe address families per configured origin using booleans/family enums only (S-8)."""
    ipv4_any = False
    ipv6_any = False
    origins_out: dict[str, str] = {}

    for role, url in origins_by_role.items():
        if not url:
            origins_out[role] = "unreachable"
            continue
        parsed = urlparse(url)
        host = parsed.hostname
        port = parsed.port or (443 if (parsed.scheme or "").lower() == "https" else 80)
        if not host:
            origins_out[role] = "unreachable"
            continue
        has_v4 = False
        has_v6 = False
        try:
            infos = resolver(host, port, 0, socket.SOCK_STREAM)
        except OSError:
            infos = []
        for entry in infos:
            fam = entry[0]
            if fam == socket.AF_INET:
                has_v4 = True
            elif fam == socket.AF_INET6:
                has_v6 = True
        ipv4_any = ipv4_any or has_v4
        ipv6_any = ipv6_any or has_v6
        if has_v6:
            origins_out[role] = "ipv6"
        elif has_v4:
            origins_out[role] = "ipv4"
        else:
            origins_out[role] = "unreachable"

    return {
        "ipv4_available": ipv4_any,
        "ipv6_available": ipv6_any,
        "origins": origins_out,
        "browser": browser,
        "locale": locale,
        "timezone": timezone_name,
    }


def generate_totp(
    secret_b32: str,
    *,
    timestamp: float | None = None,
    period: int = 30,
    digits: int = 6,
    digest: str = "sha1",
) -> str:
    """Compute an RFC 6238 TOTP code from a base32 secret using Python stdlib only (G8)."""
    if period < 1:
        raise ValueError("period must be >= 1")
    if not (1 <= digits <= 10):
        raise ValueError("digits must be between 1 and 10")
    algo = digest.lower()
    if algo not in ("sha1", "sha256", "sha512"):
        raise ValueError(f"unsupported TOTP digest: {digest!r}")
    normalized = re.sub(r"\s+", "", secret_b32 or "").upper()
    if not normalized:
        raise ValueError("TOTP secret must not be empty")
    padded = normalized + ("=" * ((-len(normalized)) % 8))
    try:
        key = base64.b32decode(padded, casefold=True)
    except binascii.Error as exc:
        raise ValueError(f"invalid base32 TOTP secret: {exc}") from exc
    if not key:
        raise ValueError("decoded TOTP key must not be empty")

    ts = time.time() if timestamp is None else float(timestamp)
    counter = int(ts) // period
    msg = struct.pack(">Q", counter)
    mac = hmac.new(key, msg, getattr(hashlib, algo)).digest()
    offset = mac[-1] & 0x0F
    binary = (
        ((mac[offset] & 0x7F) << 24)
        | ((mac[offset + 1] & 0xFF) << 16)
        | ((mac[offset + 2] & 0xFF) << 8)
        | (mac[offset + 3] & 0xFF)
    )
    return f"{binary % (10 ** digits):0{digits}d}"


def read_totp_secret_from_keychain(
    service: str,
    account: str,
    *,
    backend: Callable[[str, str], str] | None = None,
    platform_name: str | None = None,
) -> str:
    """Read a TOTP base32 secret from OS keychain or an injectable vault callable (never logged/saved)."""
    if not service or not account:
        raise ValueError("keychain service and account must be non-empty")
    if backend is not None:
        secret = backend(service, account).strip()
        if not secret:
            raise ValueError("vault backend returned empty secret")
        return secret

    sysname = (platform_name or platform.system()).lower()
    if sysname == "darwin":
        cmd = ["/usr/bin/security", "find-generic-password", "-w", "-s", service, "-a", account]
    elif sysname == "linux":
        cmd = ["secret-tool", "lookup", "service", service, "account", account]
    else:
        raise RuntimeError(f"no default keychain backend for platform {sysname!r}; supply vault callable")

    proc = subprocess.run(cmd, capture_output=True, text=True, check=False, timeout=15)
    if proc.returncode != 0 or not proc.stdout.strip():
        raise RuntimeError(f"keychain lookup failed for service={service!r} account={account!r} (rc={proc.returncode})")
    return proc.stdout.strip()


def normalize_state_hash(snapshot: dict[str, Any]) -> str:
    """Strip volatile fields (nonces, timestamps, IDs) and hash visible UI state deterministically (G11)."""
    def _clean(val: Any) -> Any:
        if isinstance(val, dict):
            return {
                str(k): _clean(v)
                for k, v in sorted(val.items())
                if str(k).lower() not in _VOLATILE_HASH_KEYS
            }
        if isinstance(val, list):
            return [_clean(item) for item in val]
        return val

    encoded = json.dumps(_clean(snapshot), sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()
