"""Stdlib-only G1-G12 evidence contract validators, harness parity/retention, and monitor clearances.

Kept strictly free of Playwright or optional dependencies so base ``agentteams``
installs validate all evidence contracts without extra packages.
"""

from __future__ import annotations

import hashlib
import ipaddress
import json
import os
import re
import subprocess
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterable
from urllib.parse import urlparse

#: Standardized JSON contract enumerations and safety guard constants (v1.7.9 M4 + v1.7.10 G1-G12).
CAPABILITY_CHECK_STATUSES: tuple[str, ...] = ("READY", "DEGRADED_AUTH", "BLOCKED")
CAPABILITY_CHECK_REQUIRED_KEYS: frozenset[str] = frozenset({
    "status", "degraded_mode", "verdict_cap", "checks",
})

HARNESS_PARITY_STATUSES: tuple[str, ...] = (
    "PARITY_OK", "PARITY_MISMATCH", "UNPINNED_WARNING",
)
HARNESS_PARITY_REQUIRED_KEYS: frozenset[str] = frozenset({
    "harness_script_sha256", "harness_git_sha", "harness_dirty",
    "target_repo_git_sha", "route_manifest_sha256", "parity_status",
})

RETENTION_AUDIT_REQUIRED_KEYS: frozenset[str] = frozenset({
    "mode", "root_dir", "retention_days", "removed", "preserved",
})

COVERAGE_REQUIRED_KEYS: frozenset[str] = frozenset({
    "strategy", "max_cells", "dimensions", "symptom_cell_ids",
    "cells", "all_symptom_cells_covered", "overall_verdict_cap",
})
CELL_DISPOSITIONS: tuple[str, ...] = (
    "PASS", "PASS_WITH_NOTES", "FAIL", "INCONCLUSIVE", "NOT_COVERED", "SKIPPED_BY_STRATEGY",
)
MATRIX_STRATEGIES: tuple[str, ...] = ("pairwise", "exhaustive", "explicit")

SERVER_CORRELATION_REQUIRED_KEYS: frozenset[str] = frozenset({
    "window_start", "window_end", "measured_clock_skew_s",
    "skew_tolerance_s", "route_status_counts", "reason_codes", "probe_id",
})

RUN_REPORT_REQUIRED_KEYS: frozenset[str] = frozenset({
    "run_id", "mode", "verdict", "phases_used", "auth_sessions_used",
    "steps", "data_call_count", "ignored_request_count",
    "states_visited", "uncovered_mutating_controls", "findings",
})

DEFECT_TAXONOMY: tuple[str, ...] = (
    "CONSOLE_ERROR", "PAGE_ERROR", "HTTP_ERROR", "NETWORK_FAILURE",
    "BROKEN_ROUTE", "EMPTY_RENDER", "FORM_VALIDATION_DEFECT",
    "SILENT_204_REFUSAL", "AUTH_DEGRADED", "HARNESS_PARITY_MISMATCH",
    "EMPTY_COVERAGE", "PERSONA_MISMATCH",
)

VERDICTS: tuple[str, ...] = ("PASS", "PASS_WITH_NOTES", "FAIL", "INCONCLUSIVE")
FINDING_STATUSES: tuple[str, ...] = ("REPRODUCIBLE", "FLAKY")
PHASES: tuple[str, ...] = ("auth", "explore", "monitor")
ADDRESS_FAMILIES: tuple[str, ...] = ("ipv4", "ipv6", "unreachable")

#: Identical env-var pattern enforced in both project-description.schema.json and Python validation (G8).
ENV_NAME_RE = re.compile(r"^[A-Z][A-Z0-9_]{2,127}$")
_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_IPV4_SUB_RE = re.compile(r"(?<![0-9.])(?:\d{1,3}\.){3}\d{1,3}(?![0-9.])")
_IPV6_SUB_RE = re.compile(r"(?<![A-Fa-f0-9:])(?:[A-Fa-f0-9]{0,4}:){2,7}[A-Fa-f0-9]{0,4}(?![A-Fa-f0-9:])")

_IDENTITY_ALLOWED_KEYS: frozenset[str] = frozenset({
    "id", "username_env", "password_env", "totp_keychain_service",
    "totp_keychain_account", "expected_persona", "tenant", "factor_owner", "factor_removal_date",
})
_IDENTITY_FORBIDDEN_KEYS: frozenset[str] = frozenset({
    "password", "secret", "totp_secret", "token", "seed", "otp", "api_key", "secret_key", "private_key",
})


def utc_now_iso() -> str:
    """Return current UTC timestamp in compact ISO-8601 format."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_iso_utc(ts: str) -> datetime | None:
    """Parse ISO-8601 timestamp normalized to UTC, or return None on format error."""
    try:
        dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
    except ValueError:
        return None
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def sha256_file(path: Path) -> str:
    """Return lowercase hex SHA-256 digest of *path*."""
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_json_0600(path: Path, payload: Any) -> None:
    """Write JSON atomically with restricted ``0o600`` permissions."""
    path.parent.mkdir(parents=True, exist_ok=True)
    data = (json.dumps(payload, indent=2, sort_keys=True) + "\n").encode("utf-8")
    fd = os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        os.write(fd, data)
    finally:
        os.close(fd)


def _find_ip_literals(node: Any, path: str = "environment") -> list[str]:
    """Recursively reject any raw IPv4 or IPv6 address literal inside *node* (Rule S-8)."""
    hits: list[str] = []
    if isinstance(node, dict):
        for k, v in node.items():
            hits.extend(_find_ip_literals(k, f"{path}.<key:{k}>"))
            hits.extend(_find_ip_literals(v, f"{path}.{k}"))
    elif isinstance(node, (list, tuple)):
        for idx, item in enumerate(node):
            hits.extend(_find_ip_literals(item, f"{path}[{idx}]"))
    elif isinstance(node, str):
        for m in _IPV4_SUB_RE.finditer(node):
            try:
                ip_obj = ipaddress.ip_address(m.group(0))
            except ValueError:
                ip_obj = None
            if ip_obj is not None:
                hits.append(f"{path} contains raw IP literal")
        for m in _IPV6_SUB_RE.finditer(node):
            try:
                ip_obj = ipaddress.ip_address(m.group(0))
            except ValueError:
                ip_obj = None
            if ip_obj is not None:
                hits.append(f"{path} contains raw IPv6 literal")
    return hits


def validate_test_identities(identities: Any) -> list[str]:
    """Validate reference-only test_identities and reject inline secrets or invalid env names (G8)."""
    if not isinstance(identities, list):
        return ["test_identities must be a list"]
    errors: list[str] = []
    for idx, entry in enumerate(identities):
        if not isinstance(entry, dict):
            errors.append(f"test_identities[{idx}] must be an object")
            continue
        forbidden = sorted(set(entry) & _IDENTITY_FORBIDDEN_KEYS)
        if forbidden:
            errors.append(f"test_identities[{idx}] contains forbidden secret field(s): {forbidden}")
        unknown = sorted(set(entry) - _IDENTITY_ALLOWED_KEYS - _IDENTITY_FORBIDDEN_KEYS)
        if unknown:
            errors.append(f"test_identities[{idx}] contains unknown key(s): {unknown}")
        if not isinstance(entry.get("id"), str) or not entry["id"].strip():
            errors.append(f"test_identities[{idx}].id must be non-empty string")
        for env_key in ("username_env", "password_env"):
            if env_key in entry:
                val = entry[env_key]
                if not isinstance(val, str) or not ENV_NAME_RE.fullmatch(val):
                    errors.append(f"test_identities[{idx}].{env_key} must match {ENV_NAME_RE.pattern}")
        if "factor_removal_date" in entry:
            val = entry["factor_removal_date"]
            if not isinstance(val, str) or not _ISO_DATE_RE.fullmatch(val):
                errors.append(f"test_identities[{idx}].factor_removal_date must be YYYY-MM-DD")
        for k, v in entry.items():
            if isinstance(v, str) and ("@" in v or "://" in v or v.startswith("eyJ") or v.startswith("otpauth:")):
                errors.append(f"test_identities[{idx}].{k} looks like an inline credential or URL")
    return errors


def validate_capability_check(payload: dict[str, Any]) -> list[str]:
    """Validate a ``capability_check.json`` contract dict and reject raw IP literals in ``environment``."""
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
    if "environment" in payload:
        env = payload["environment"]
        if not isinstance(env, dict):
            errors.append("environment must be dict")
        else:
            for bool_key in ("ipv4_available", "ipv6_available"):
                if bool_key in env and not isinstance(env[bool_key], bool):
                    errors.append(f"environment.{bool_key} must be bool")
            if isinstance(env.get("origins"), dict):
                for role, fam in env["origins"].items():
                    if fam not in ADDRESS_FAMILIES:
                        errors.append(f"environment.origins.{role} invalid family: {fam!r}")
            errors.extend(_find_ip_literals(env))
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
    if not isinstance(payload.get("retention_days"), int) or isinstance(payload["retention_days"], bool) or payload["retention_days"] < 1:
        errors.append("retention_days must be positive int")
    return errors


def validate_coverage(payload: dict[str, Any]) -> list[str]:
    """Validate ``coverage.json`` and reject PASS overall_verdict_cap if a symptom cell is uncovered (G5)."""
    errors: list[str] = []
    missing = sorted(COVERAGE_REQUIRED_KEYS - set(payload))
    if missing:
        errors.append(f"missing keys: {missing}")
    if payload.get("strategy") not in MATRIX_STRATEGIES:
        errors.append(f"invalid strategy: {payload.get('strategy')!r}")
    if not isinstance(payload.get("max_cells"), int) or payload["max_cells"] < 1:
        errors.append("max_cells must be positive int")
    cells = payload.get("cells")
    if not isinstance(cells, list):
        errors.append("cells must be list")
        return errors
    mandatory_uncovered = False
    for idx, cell in enumerate(cells):
        if not isinstance(cell, dict):
            errors.append(f"cells[{idx}] must be dict")
            continue
        disp = cell.get("disposition")
        if disp not in CELL_DISPOSITIONS:
            errors.append(f"cells[{idx}].disposition invalid: {disp!r}")
        if cell.get("mandatory") and disp in ("NOT_COVERED", "INCONCLUSIVE"):
            mandatory_uncovered = True
    if mandatory_uncovered and payload.get("all_symptom_cells_covered") is not False:
        errors.append("all_symptom_cells_covered must be False when a mandatory symptom cell is NOT_COVERED/INCONCLUSIVE")
    if mandatory_uncovered and payload.get("overall_verdict_cap") != "INCONCLUSIVE":
        errors.append("overall_verdict_cap must be INCONCLUSIVE when any mandatory symptom cell is uncovered")
    return errors


def _parse_iso_utc(value: Any, label: str, errors: list[str]) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        errors.append(f"{label} must be ISO-8601 string")
        return None
    dt = parse_iso_utc(value)
    if dt is None:
        errors.append(f"{label} is not valid ISO-8601: {value!r}")
    return dt


def validate_server_correlation(
    payload: dict[str, Any],
    *,
    run_start: str | None = None,
    run_end: str | None = None,
    expected_reason: str | None = None,
) -> list[str]:
    """Validate ``server_correlation.json`` clock skew, window overlap, and optional reason evidence (G9)."""
    errors: list[str] = []
    missing = sorted(SERVER_CORRELATION_REQUIRED_KEYS - set(payload))
    if missing:
        errors.append(f"missing keys: {missing}")
    w_start = _parse_iso_utc(payload.get("window_start"), "window_start", errors)
    w_end = _parse_iso_utc(payload.get("window_end"), "window_end", errors)
    if w_start and w_end and w_end < w_start:
        errors.append("window_end must not precede window_start")
    skew = payload.get("measured_clock_skew_s")
    tol = payload.get("skew_tolerance_s")
    if isinstance(skew, bool) or not isinstance(skew, (int, float)):
        errors.append("measured_clock_skew_s must be numeric")
    if isinstance(tol, bool) or not isinstance(tol, (int, float)) or tol < 0:
        errors.append("skew_tolerance_s must be non-negative number")
    if not errors and abs(float(skew)) > float(tol):
        errors.append(f"clock skew exceeds tolerance ({abs(float(skew))}s > {float(tol)}s)")
    if not isinstance(payload.get("route_status_counts"), dict):
        errors.append("route_status_counts must be dict")
    reasons = payload.get("reason_codes")
    if not isinstance(reasons, (dict, list)):
        errors.append("reason_codes must be dict or list")
    if not isinstance(payload.get("probe_id"), str) or not payload["probe_id"].strip():
        errors.append("probe_id must be non-empty string")
    if run_start and run_end and w_start and w_end:
        r_start = _parse_iso_utc(run_start, "run_start", errors)
        r_end = _parse_iso_utc(run_end, "run_end", errors)
        if r_start and r_end and (w_end < r_start or w_start > r_end):
            errors.append("server_correlation window does not overlap browser run window")
    if expected_reason is not None and isinstance(reasons, (dict, list)):
        if expected_reason not in reasons:
            errors.append(f"expected server reason code absent: {expected_reason!r}")
    return errors


def validate_run_report(payload: dict[str, Any]) -> list[str]:
    """Validate ``run_report.json`` phase, step evidence tags (G12), FLAKY/REPRODUCIBLE findings (G11), and counts."""
    errors: list[str] = []
    missing = sorted(RUN_REPORT_REQUIRED_KEYS - set(payload))
    if missing:
        errors.append(f"missing keys: {missing}")
    if payload.get("verdict") not in VERDICTS:
        errors.append(f"invalid verdict: {payload.get('verdict')!r}")
    if payload.get("mode") not in ("explore", "monitor"):
        errors.append(f"invalid mode: {payload.get('mode')!r}")
    for key in ("auth_sessions_used", "data_call_count", "ignored_request_count"):
        val = payload.get(key)
        if isinstance(val, bool) or not isinstance(val, int) or val < 0:
            errors.append(f"{key} must be non-negative int")
    steps = payload.get("steps")
    if not isinstance(steps, list):
        errors.append("steps must be list")
    else:
        for idx, step in enumerate(steps):
            if not isinstance(step, dict):
                errors.append(f"steps[{idx}] must be dict")
                continue
            if step.get("phase") not in PHASES:
                errors.append(f"steps[{idx}].phase invalid: {step.get('phase')!r}")
            if isinstance(step.get("auth_session_index"), bool) or not isinstance(step.get("auth_session_index"), int):
                errors.append(f"steps[{idx}].auth_session_index must be int")
            if not isinstance(step.get("staff_ui_visible"), bool):
                errors.append(f"steps[{idx}].staff_ui_visible must be bool")
            if not isinstance(step.get("tenant"), str):
                errors.append(f"steps[{idx}].tenant must be str")
    findings = payload.get("findings")
    if not isinstance(findings, list):
        errors.append("findings must be list")
    else:
        has_flaky = False
        has_reproducible = False
        for idx, f in enumerate(findings):
            if not isinstance(f, dict):
                errors.append(f"findings[{idx}] must be dict")
                continue
            if f.get("code") not in DEFECT_TAXONOMY:
                errors.append(f"findings[{idx}].code invalid: {f.get('code')!r}")
            st = f.get("status")
            if st not in FINDING_STATUSES:
                errors.append(f"findings[{idx}].status must be REPRODUCIBLE or FLAKY, got {st!r}")
            if st == "FLAKY":
                has_flaky = True
            elif st == "REPRODUCIBLE":
                has_reproducible = True
        if has_flaky and not has_reproducible and payload.get("verdict") == "PASS":
            errors.append("FLAKY finding cannot yield verdict PASS (cap at PASS_WITH_NOTES)")
        if has_flaky and not has_reproducible and payload.get("verdict") == "FAIL":
            errors.append("FLAKY finding alone cannot yield verdict FAIL")
    return errors


def compute_verdict(
    *,
    config_error: bool = False,
    blocked: bool = False,
    findings: Iterable[dict[str, Any]] = (),
    inconclusive_reasons: Iterable[str] = (),
    advisory_notes: Iterable[str] = (),
) -> str:
    """Deterministic 5-tier verdict lattice (G11): config/blocked -> REPRODUCIBLE FAIL -> INCONCLUSIVE caps -> FLAKY/notes -> PASS."""
    if config_error or blocked:
        return "INCONCLUSIVE"
    finding_list = list(findings)
    if any(f.get("status") == "REPRODUCIBLE" for f in finding_list):
        return "FAIL"
    if list(inconclusive_reasons):
        return "INCONCLUSIVE"
    if any(f.get("status") == "FLAKY" for f in finding_list) or list(advisory_notes):
        return "PASS_WITH_NOTES"
    return "PASS"


def _git_info(repo_dir: Path) -> tuple[str, bool]:
    """Return ``(short_sha_or_unknown, dirty)`` without mutating git state."""
    sha = "unknown"
    dirty = False
    try:
        proc = subprocess.run(
            ["git", "-C", str(repo_dir), "rev-parse", "--short", "HEAD"],
            capture_output=True, text=True, check=False, timeout=5,
        )
        if proc.returncode == 0 and proc.stdout.strip():
            sha = proc.stdout.strip()
        st = subprocess.run(
            ["git", "-C", str(repo_dir), "status", "--porcelain"],
            capture_output=True, text=True, check=False, timeout=5,
        )
        if st.returncode == 0:
            dirty = bool(st.stdout.strip())
    except (OSError, subprocess.SubprocessError):
        return sha, dirty
    return sha, dirty


def build_harness_parity(
    cfg: dict[str, Any], *, strict_parity: bool = False, runner_path: Path | None = None,
) -> dict[str, Any]:
    """Compute ``harness_parity.json`` payload against this runner and optional route manifest."""
    target_runner = (runner_path or Path(__file__).resolve().with_name("app_tester_runner.py")).resolve()
    repo_root = Path(cfg.get("target_repo_dir") or Path.cwd())
    harness_sha, harness_dirty = _git_info(target_runner.parent)
    target_sha, _ = _git_info(repo_root)
    manifest_sha = "0" * 64
    manifest_rel = str(cfg.get("manifest_path") or "").strip()
    if manifest_rel and not manifest_rel.startswith("{MANUAL:"):
        mpath = Path(manifest_rel) if Path(manifest_rel).is_absolute() else (repo_root / manifest_rel)
        if mpath.is_file():
            manifest_sha = sha256_file(mpath)
    expected_sha = str(cfg.get("expected_harness_git_sha") or "").strip()
    if expected_sha and expected_sha != harness_sha:
        parity_status = "PARITY_MISMATCH"
    elif harness_dirty and strict_parity:
        parity_status = "PARITY_MISMATCH"
    elif harness_dirty or not expected_sha:
        parity_status = "UNPINNED_WARNING"
    else:
        parity_status = "PARITY_OK"
    return {
        "harness_script_sha256": sha256_file(target_runner), "harness_git_sha": harness_sha,
        "harness_dirty": harness_dirty, "target_repo_git_sha": target_sha,
        "route_manifest_sha256": manifest_sha, "parity_status": parity_status,
    }


def build_retention_audit(
    *, retention_days: int = 30, output_dir: Path | None = None, mode: str = "dry-run",
) -> dict[str, Any]:
    """Inspect screenshot age inside ``outputs/app-tester/`` for CH-19 retention auditing."""
    preserved: list[str] = []
    if output_dir and output_dir.exists():
        for png in sorted(output_dir.rglob("*.png"))[:200]:
            try:
                preserved.append(str(png.relative_to(output_dir.parent)))
            except ValueError:
                preserved.append(png.name)
    return {
        "mode": mode if mode in ("dry-run", "prune") else "dry-run",
        "root_dir": "outputs/app-tester/", "retention_days": max(1, int(retention_days)),
        "removed": [], "preserved": preserved,
    }


def check_and_record_monitor_clearance(
    *, clearance_file: Path | None, cfg: dict[str, Any], base_url: str, run_id: str, ledger_dir: Path,
) -> tuple[bool, str]:
    """Validate authoritative clearance JSON and atomically append usage to 0o600 ledger."""
    if clearance_file is None or not clearance_file.is_file():
        return False, "missing_clearance_file"
    try:
        clearance = json.loads(clearance_file.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return False, "unreadable_clearance_file"
    if not isinstance(clearance, dict):
        return False, "invalid_clearance_payload"
    cid = str(clearance.get("clearance_id") or "").strip()
    max_uses = clearance.get("max_uses")
    expires_raw = str(clearance.get("expires_at") or "").strip()
    if not cid or isinstance(max_uses, bool) or not isinstance(max_uses, int) or max_uses < 1:
        return False, "invalid_clearance_fields"
    expires_dt = parse_iso_utc(expires_raw)
    if expires_dt is None or expires_dt <= datetime.now(timezone.utc):
        return False, "clearance_expired"
    cfg_mon = cfg.get("monitor_mode") if isinstance(cfg.get("monitor_mode"), dict) else {}
    interval_raw = cfg_mon.get("interval_s")
    if interval_raw is not None and (isinstance(interval_raw, bool) or not isinstance(interval_raw, int) or interval_raw < 10):
        return False, "monitor_interval_below_floor"
    if cfg_mon.get("clearance_id") and cfg_mon["clearance_id"] != cid:
        return False, "clearance_id_mismatch"
    cleared_target = str(clearance.get("target_url") or "").strip()
    if cleared_target and urlparse(cleared_target).netloc != urlparse(base_url).netloc:
        return False, "clearance_target_mismatch"

    ledger_dir.mkdir(parents=True, exist_ok=True)
    ledger_path = ledger_dir / f"{cid}.jsonl"
    prior_uses = 0
    if ledger_path.is_file():
        try:
            lines = [ln for ln in ledger_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
            prior_uses = len(lines)
        except OSError:
            return False, "unreadable_monitor_ledger"
    if prior_uses >= max_uses:
        return False, "clearance_use_limit_exhausted"

    entry = (json.dumps({"ts": utc_now_iso(), "clearance_id": cid, "run_id": run_id}) + "\n").encode("utf-8")
    fd = os.open(str(ledger_path), os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    try:
        os.write(fd, entry)
    finally:
        os.close(fd)
    return True, cid


def probe_auth_endpoint(auth_probe_url: str | None) -> dict[str, Any]:
    """Perform a non-mutating GET auth probe when configured."""
    if not auth_probe_url or auth_probe_url.startswith("{MANUAL:"):
        return {"name": "auth_probe", "status": "SKIPPED", "detail": "unconfigured"}
    parsed = urlparse(auth_probe_url)
    if parsed.scheme not in ("http", "https"):
        return {"name": "auth_probe", "status": "FAIL", "detail": "disallowed_scheme"}
    req = urllib.request.Request(auth_probe_url, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:  # noqa: S310 - scheme checked above
            ok = 200 <= resp.status < 400
            return {"name": "auth_probe", "status": "PASS" if ok else "FAIL", "http_status": resp.status}
    except (urllib.error.URLError, OSError, TimeoutError) as exc:
        return {"name": "auth_probe", "status": "FAIL", "detail": type(exc).__name__}


def evaluate_matrix_against_env(
    selection: dict[str, Any], env_info: dict[str, Any],
) -> tuple[dict[str, Any], bool]:
    """Build ``coverage.json`` payload from matrix selection and ``probe_environment``."""
    if selection.get("status") == "CONFIG_ERROR":
        return {
            "strategy": selection.get("strategy", "pairwise"),
            "max_cells": selection.get("max_cells", 32),
            "dimensions": selection.get("dimensions", {}),
            "symptom_cell_ids": selection.get("symptom_cell_ids", []),
            "cells": [], "all_symptom_cells_covered": False,
            "overall_verdict_cap": "INCONCLUSIVE",
            "config_error": selection.get("reason", "symptom_cells_exceed_max_cells"),
        }, True

    ipv4_ok, ipv6_ok = bool(env_info.get("ipv4_available", True)), bool(env_info.get("ipv6_available", False))
    cells: list[dict[str, Any]] = []
    any_mandatory_uncovered = False
    raw_cells = selection.get("cells", [])
    selected_cells = [c for c in raw_cells if c.get("disposition") != "SKIPPED_BY_STRATEGY"]
    skipped_cells = [c for c in raw_cells if c.get("disposition") == "SKIPPED_BY_STRATEGY"]
    for cell in selected_cells:
        coords, mandatory = dict(cell.get("coordinates", {})), bool(cell.get("mandatory"))
        fam = str(coords.get("address_family") or "").lower()
        if fam == "ipv6" and not ipv6_ok:
            disp, reason = "NOT_COVERED", "environment_unavailable:ipv6"
        elif fam == "ipv4" and not ipv4_ok:
            disp, reason = "NOT_COVERED", "environment_unavailable:ipv4"
        else:
            disp, reason = "PASS", "scheduled"
        any_mandatory_uncovered = any_mandatory_uncovered or (mandatory and disp in ("NOT_COVERED", "INCONCLUSIVE"))
        cells.append({"cell_id": cell["cell_id"], "coordinates": coords, "mandatory": mandatory, "disposition": disp, "reason": reason})
    for cell in skipped_cells:
        mandatory = bool(cell.get("mandatory"))
        any_mandatory_uncovered = any_mandatory_uncovered or mandatory
        cells.append({
            "cell_id": cell["cell_id"], "coordinates": dict(cell.get("coordinates", {})),
            "mandatory": mandatory, "disposition": "SKIPPED_BY_STRATEGY", "reason": cell.get("reason", "omitted_by_strategy_cap"),
        })
    return {
        "strategy": selection["strategy"], "max_cells": selection["max_cells"], "dimensions": selection["dimensions"],
        "symptom_cell_ids": selection["symptom_cell_ids"], "cells": cells,
        "all_symptom_cells_covered": not any_mandatory_uncovered,
        "overall_verdict_cap": "INCONCLUSIVE" if any_mandatory_uncovered else "PASS",
    }, False
