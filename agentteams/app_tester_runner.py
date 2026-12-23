"""Lazy-Playwright field-hardened runtime harness for ``application-tester`` (G1-G12).

Stdlib-only at import time: ``playwright.sync_api`` is imported lazily inside
execution functions so base ``agentteams`` installs without ``agentteams[browser]``
remain importable and fail closed with ``capability_check.status = "BLOCKED"``.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
import dataclasses
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlparse

from agentteams import _application_tester as at
from agentteams import _application_tester_contracts as atc

_utc_now_iso = atc.utc_now_iso
_sha256_file = atc.sha256_file
_write_json_0600 = atc.write_json_0600
build_retention_audit = atc.build_retention_audit
_check_and_record_monitor_clearance = atc.check_and_record_monitor_clearance
_probe_auth_endpoint = atc.probe_auth_endpoint


def build_harness_parity(cfg: dict[str, Any], *, strict_parity: bool = False) -> dict[str, Any]:
    """Compute ``harness_parity.json`` payload against this runner and optional route manifest."""
    return atc.build_harness_parity(cfg, strict_parity=strict_parity, runner_path=Path(__file__).resolve())


def _evaluate_matrix_against_env(
    matrix_cfg: dict[str, Any], env_info: dict[str, Any],
) -> tuple[dict[str, Any], bool]:
    return atc.evaluate_matrix_against_env(at.select_matrix_cells(matrix_cfg), env_info)


def _pw_errors() -> tuple[type[BaseException], ...]:
    mod = sys.modules.get("playwright.sync_api")
    err = getattr(mod, "Error", None) if mod else None
    base: tuple[type[BaseException], ...] = (RuntimeError, TimeoutError, ValueError, OSError)
    return base + (err,) if isinstance(err, type) else base


def _load_playwright_sync() -> Any | None:
    """Import ``playwright.sync_api.sync_playwright`` lazily; return None if absent."""
    try:
        mod = importlib.import_module("playwright.sync_api")
    except (ImportError, ModuleNotFoundError):
        return None
    return getattr(mod, "sync_playwright", None)


@dataclass
class _RunTracker:
    base_url: str
    mode: str
    api_origins: tuple[str, ...]
    idp_origins: tuple[str, ...]
    idp_form_actions: tuple[str, ...]
    get_denylist: tuple[str, ...]
    ignore_paths: tuple[str, ...]
    silent_204_prefixes: tuple[str, ...]
    mutating_allowlist: tuple[str, ...]
    auth_max_posts: int
    auth_timeout_s: int
    auth_max_sessions: int
    tenant: str
    expected_persona: str | None
    privilege_markers: dict[str, Any]
    phase: str = "explore"
    auth_sessions_used: int = 0
    auth_posts_used: int = 0
    auth_started_monotonic: float = 0.0
    otp_attempts_in_session: int = 0
    otp_pending: bool = False
    phases_used: list[str] = field(default_factory=list)
    data_call_count: int = 0
    ignored_request_count: int = 0
    ignored_by_prefix: dict[str, int] = field(default_factory=dict)
    uncovered_mutating_controls: list[str] = field(default_factory=list)
    degraded_auth_reasons: list[str] = field(default_factory=list)
    inconclusive_reasons: list[str] = field(default_factory=list)
    advisory_notes: list[str] = field(default_factory=list)
    raw_defects: list[dict[str, Any]] = field(default_factory=list)
    steps: list[dict[str, Any]] = field(default_factory=list)
    states_visited: list[str] = field(default_factory=list)

    def note_phase(self, name: str) -> None:
        if name not in self.phases_used:
            self.phases_used.append(name)


def _make_tracker(cfg: dict[str, Any], base_url: str, mode: str) -> _RunTracker:
    return _RunTracker(
        base_url=base_url, mode=mode, api_origins=tuple(cfg.get("api_origins") or ()),
        idp_origins=tuple(cfg.get("idp_origins") or ()), idp_form_actions=tuple(cfg.get("idp_form_actions") or ()),
        get_denylist=tuple(cfg.get("get_denylist") or at.DEFAULT_GET_DENYLIST),
        ignore_paths=at.resolve_ignore_paths(cfg),
        silent_204_prefixes=tuple(cfg.get("silent_204_api_prefixes") or at.DEFAULT_SILENT_204_PREFIXES),
        mutating_allowlist=tuple(cfg.get("mutating_allowlist") or ()),
        auth_max_posts=int(cfg.get("auth_max_posts") or at.DEFAULT_AUTH_MAX_POSTS),
        auth_timeout_s=int(cfg.get("auth_timeout_s") or at.DEFAULT_AUTH_TIMEOUT_S),
        auth_max_sessions=int(cfg.get("auth_max_sessions") or 1), tenant=str(cfg.get("tenant") or "default"),
        expected_persona=cfg.get("expected_persona"), privilege_markers=dict(cfg.get("privilege_markers") or {}),
        phase="monitor" if mode == "monitor" else "explore",
    )


def _inspect_dom_persona(page: Any, tracker: _RunTracker) -> tuple[bool, bool]:
    """Evaluate visible G7/G12 privilege markers; return ``(staff_ui_visible, persona_mismatch)``."""
    markers = tracker.privilege_markers or {}
    persona_cfg = (
        markers.get(tracker.expected_persona, {})
        if tracker.expected_persona and isinstance(markers.get(tracker.expected_persona), dict)
        else markers
    )
    forbidden = [str(s) for s in (persona_cfg.get("forbidden_selectors") or []) if isinstance(s, str)]
    required = [str(s) for s in (persona_cfg.get("required_selectors") or []) if isinstance(s, str)]
    staff_sel = [str(s) for s in (persona_cfg.get("staff_selectors") or forbidden) if isinstance(s, str)]

    def _visible(selectors: list[str]) -> list[str]:
        hits: list[str] = []
        for sel in selectors:
            try:
                loc = page.locator(sel)
                if loc.count() > 0 and loc.first.is_visible():
                    hits.append(sel)
            except (RuntimeError, ValueError, TimeoutError) as exc:
                tracker.advisory_notes.append(f"persona_probe:{type(exc).__name__}")
        return hits

    staff_hits = _visible(staff_sel)
    forbidden_hits = _visible(forbidden)
    missing_req = [sel for sel in required if sel not in _visible([sel])]
    mismatch = bool(forbidden_hits or missing_req)
    return bool(staff_hits), mismatch


def _capture_snapshot(page: Any) -> dict[str, Any]:
    """Extract deterministic normalized UI snapshot for state_hash deduplication."""
    parsed = urlparse(page.url or "")
    try:
        data = page.evaluate(
            """() => {
                const heading = (document.querySelector('h1,h2,[role="heading"]') || {}).innerText || '';
                const controls = Array.from(document.querySelectorAll('a[href],button,[role="button"],[role="tab"],[aria-expanded]'))
                    .slice(0, 40)
                    .map(el => (el.tagName + ':' + (el.innerText || el.getAttribute('aria-label') || '').trim().slice(0, 60)));
                const regions = Array.from(document.querySelectorAll('[data-view],[role="main"],main'))
                    .slice(0, 10)
                    .map(el => el.getAttribute('data-view') || el.tagName);
                return {heading: heading.trim().slice(0, 120), controls, regions};
            }"""
        )
    except (RuntimeError, ValueError, TimeoutError):
        data = {"heading": "", "controls": [], "regions": []}
    return {"path": parsed.path or "/", **data}


def _attach_listeners(page: Any, tracker: _RunTracker) -> None:
    """Attach route guard and telemetry listeners BEFORE first ``page.goto()`` (G1-G4)."""
    def _on_route(route: Any) -> None:
        req = route.request
        method = (req.method or "GET").upper()
        is_nav = bool(req.is_navigation_request()) or req.resource_type == "document"
        elapsed = (time.monotonic() - tracker.auth_started_monotonic) if tracker.phase == "auth" else 0.0
        dec = at.evaluate_request(
            req.url, base_url=tracker.base_url, method=method, kind="navigation" if is_nav else "subrequest",
            phase=tracker.phase, api_origins=tracker.api_origins, idp_origins=tracker.idp_origins,
            idp_form_actions=tracker.idp_form_actions, get_denylist=tracker.get_denylist,
            ignore_paths=tracker.ignore_paths, mutating_allowlist=tracker.mutating_allowlist,
            auth_posts_used=tracker.auth_posts_used, auth_max_posts=tracker.auth_max_posts,
            auth_elapsed_s=elapsed, auth_timeout_s=tracker.auth_timeout_s,
            auth_sessions_used=tracker.auth_sessions_used, auth_max_sessions=tracker.auth_max_sessions,
            otp_attempts_in_session=tracker.otp_attempts_in_session,
            is_otp_submission=(tracker.phase == "auth" and method == "POST" and tracker.otp_pending),
        )
        if dec.classification == "ignored":
            tracker.ignored_request_count += 1
            tracker.ignored_by_prefix[dec.reason] = tracker.ignored_by_prefix.get(dec.reason, 0) + 1
            route.continue_()
            return
        if not dec.allowed:
            if "mutating method " in dec.reason:
                tracker.uncovered_mutating_controls.append(f"{method} {urlparse(req.url).path or '/'}")
            elif tracker.phase == "auth":
                tracker.degraded_auth_reasons.append(dec.reason)
            route.abort("blockedbyclient")
            return
        if tracker.phase == "auth" and method == "POST" and dec.classification == "auth_post":
            tracker.auth_posts_used += 1
            if tracker.otp_pending:
                tracker.otp_attempts_in_session += 1
                tracker.otp_pending = False
        route.continue_()

    def _on_response(resp: Any) -> None:
        req = resp.request
        url = resp.url
        if at.matches_origin_or_path_prefix(
            url, base_url=tracker.base_url, prefixes=tracker.ignore_paths, extra_origins=tracker.api_origins,
        ):
            return
        is_api = req.resource_type in ("fetch", "xhr") or (
            at.matches_origin_or_path_prefix(
                url, base_url=tracker.base_url, prefixes=tracker.silent_204_prefixes, extra_origins=tracker.api_origins,
            ) is not None
        ) or (urlparse(url).scheme + "://" + urlparse(url).netloc in tracker.api_origins)
        if is_api:
            tracker.data_call_count += 1
        if resp.status == 204 and at.matches_origin_or_path_prefix(
            url, base_url=tracker.base_url, prefixes=tracker.silent_204_prefixes, extra_origins=tracker.api_origins,
        ):
            tracker.raw_defects.append({"code": "SILENT_204_REFUSAL", "url": url, "status": resp.status})
        elif resp.status >= 400 and tracker.phase == "explore":
            tracker.raw_defects.append({"code": "HTTP_ERROR", "url": url, "status": resp.status})

    def _on_console(msg: Any) -> None:
        if msg.type == "error":
            tracker.raw_defects.append({"code": "CONSOLE_ERROR", "detail": str(msg.text)[:160]})

    def _on_pageerror(err: Any) -> None:
        tracker.raw_defects.append({"code": "PAGE_ERROR", "detail": str(err)[:160]})

    def _on_req_failed(req: Any) -> None:
        if at.matches_origin_or_path_prefix(
            req.url, base_url=tracker.base_url, prefixes=tracker.ignore_paths, extra_origins=tracker.api_origins,
        ):
            return
        failure = str(getattr(req, "failure", "") or "")
        if "blocked" in failure.lower() or "aborted" in failure.lower():
            return
        tracker.raw_defects.append({"code": "NETWORK_FAILURE", "url": req.url, "detail": failure[:120]})

    page.route("**/*", _on_route)
    page.on("response", _on_response)
    page.on("console", _on_console)
    page.on("pageerror", _on_pageerror)
    page.on("requestfailed", _on_req_failed)


def _record_step(
    page: Any,
    tracker: _RunTracker,
    steps_dir: Path,
    *,
    action: str,
) -> dict[str, Any]:
    """Capture masked screenshot, SHA-256 digest, normalized state hash, and G7/G12 tags."""
    idx = len(tracker.steps) + 1
    steps_dir.mkdir(parents=True, exist_ok=True)
    snap = _capture_snapshot(page)
    shash = at.normalize_state_hash(snap)
    if shash not in tracker.states_visited:
        tracker.states_visited.append(shash)
    slug = "".join(ch if ch.isalnum() else "_" for ch in snap["path"]).strip("_") or "root"
    shot_path = steps_dir / f"step_{idx:03d}_{slug[:24]}.png"
    masks = [
        page.locator("input[type='password']"), page.locator("input[name*='otp' i]"),
        page.locator("input[name*='totp' i]"), page.locator("[data-mask-secret]"),
    ]
    page.screenshot(path=str(shot_path), mask=masks)
    shot_sha = _sha256_file(shot_path)
    staff_ui_visible, mismatch = _inspect_dom_persona(page, tracker)
    if mismatch and "PERSONA_MISMATCH" not in tracker.inconclusive_reasons:
        tracker.inconclusive_reasons.append("PERSONA_MISMATCH")
    entry = {
        "step_index": idx, "action": action, "url": page.url, "phase": tracker.phase,
        "auth_session_index": tracker.auth_sessions_used, "state_hash": shash,
        "screenshot_path": str(shot_path.name), "screenshot_sha256": shot_sha,
        "staff_ui_visible": staff_ui_visible, "tenant": tracker.tenant,
    }
    tracker.steps.append(entry)
    return entry


def _uncheck_remember_device(page: Any, tracker: _RunTracker) -> None:
    """Ensure any 'remember this device' checkbox stays unchecked during ephemeral auth (G8)."""
    boxes = page.locator("input[type='checkbox'][name*='remember' i],input[type='checkbox'][id*='remember' i]")
    for idx in range(boxes.count()):
        try:
            box = boxes.nth(idx)
            if box.is_checked():
                box.uncheck()
        except _pw_errors() as exc:
            tracker.advisory_notes.append(f"remember_checkbox:{type(exc).__name__}")


def _enter_auth_phase(
    page: Any,
    tracker: _RunTracker,
    steps_dir: Path,
    cfg: dict[str, Any],
    *,
    vault_backend: Callable[[str, str], str] | None = None,
) -> bool:
    """Explicit bounded hosted-IdP auth phase (G1 + G8); closes immediately upon return to base_url."""
    if tracker.auth_sessions_used >= tracker.auth_max_sessions:
        tracker.degraded_auth_reasons.append("auth_max_sessions_exceeded")
        return False

    auth_cfg = cfg.get("auth_entry") if isinstance(cfg.get("auth_entry"), dict) else {}
    identities = cfg.get("test_identities") if isinstance(cfg.get("test_identities"), list) else []
    ident_id = auth_cfg.get("identity_id")
    ident = next((i for i in identities if i.get("id") == ident_id), identities[0] if identities else {})
    if not isinstance(ident, dict) or not ident:
        tracker.degraded_auth_reasons.append("missing_test_identity")
        return False

    user_env = str(ident.get("username_env") or "")
    pass_env = str(ident.get("password_env") or "")
    username = os.environ.get(user_env, "") if user_env else ""
    password = os.environ.get(pass_env, "") if pass_env else ""
    if not username or not password:
        tracker.degraded_auth_reasons.append("missing_env_credentials")
        return False

    tracker.auth_sessions_used += 1
    tracker.auth_posts_used = 0
    tracker.otp_attempts_in_session = 0
    tracker.auth_started_monotonic = time.monotonic()
    tracker.phase = "auth"
    tracker.note_phase("auth")

    base_origin = f"{urlparse(tracker.base_url).scheme}://{urlparse(tracker.base_url).netloc}"
    login_url = str(auth_cfg.get("login_url") or tracker.base_url.rstrip("/") + "/login")
    try:
        page.goto(login_url, wait_until="domcontentloaded", timeout=min(15000, tracker.auth_timeout_s * 1000))
        _record_step(page, tracker, steps_dir, action="auth_login_open")

        u_sel = str(auth_cfg.get("username_selector") or "input[name='username'],input[type='email'],input[name='user']")
        p_sel = str(auth_cfg.get("password_selector") or "input[type='password']")
        s_sel = str(auth_cfg.get("submit_selector") or "button[type='submit'],input[type='submit']")
        _uncheck_remember_device(page, tracker)
        page.locator(u_sel).first.fill(username)
        page.locator(p_sel).first.fill(password)
        with page.expect_navigation(wait_until="domcontentloaded", timeout=10000):
            page.locator(s_sel).first.click()
        _record_step(page, tracker, steps_dir, action="auth_password_submitted")

        cur_origin = f"{urlparse(page.url).scheme}://{urlparse(page.url).netloc}"
        if cur_origin != base_origin:
            otp_sel = str(auth_cfg.get("otp_selector") or "input[name='otp'],input[name='totp'],input[name='code']")
            if page.locator(otp_sel).count() > 0:
                svc = str(ident.get("totp_keychain_service") or "")
                acct = str(ident.get("totp_keychain_account") or "")
                try:
                    secret = at.read_totp_secret_from_keychain(svc, acct, backend=vault_backend)
                    code = at.generate_totp(secret)
                except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
                    tracker.degraded_auth_reasons.append(f"totp_unavailable:{type(exc).__name__}")
                    tracker.phase = "explore"
                    return False
                _uncheck_remember_device(page, tracker)
                page.locator(otp_sel).first.fill(code)
                tracker.otp_pending = True
                otp_btn = str(auth_cfg.get("otp_submit_selector") or s_sel)
                with page.expect_navigation(wait_until="domcontentloaded", timeout=10000):
                    page.locator(otp_btn).first.click()
                _record_step(page, tracker, steps_dir, action="auth_otp_submitted")
    except _pw_errors() as exc:
        tracker.degraded_auth_reasons.append(f"auth_flow_error:{type(exc).__name__}")
        tracker.phase = "explore"
        return False

    tracker.phase = "explore"
    tracker.note_phase("explore")
    cur_origin = f"{urlparse(page.url).scheme}://{urlparse(page.url).netloc}"
    if cur_origin != base_origin:
        tracker.degraded_auth_reasons.append("did_not_return_to_base_origin")
        return False
    return True


def _explore_state_graph(
    page: Any,
    tracker: _RunTracker,
    steps_dir: Path,
    cfg: dict[str, Any],
    replay_steps: list[dict[str, Any]],
) -> None:
    """Walk reachable links and button/tab controls within crawl budgets (G11)."""
    max_steps = int(cfg.get("max_steps") or at.DEFAULT_MAX_STEPS)
    max_duration_s = int(cfg.get("max_duration_s") or at.DEFAULT_MAX_DURATION_S)
    start_t = time.monotonic()

    start_path = str(cfg.get("start_path") or "/")
    start_url = tracker.base_url.rstrip("/") + "/" + start_path.lstrip("/")
    before_start = len(tracker.raw_defects)
    page.goto(start_url, wait_until="domcontentloaded")
    page.wait_for_timeout(150)
    _record_step(page, tracker, steps_dir, action="goto_start")
    replay_steps.append({"kind": "goto", "target": start_url})
    if len(tracker.raw_defects) > before_start:
        tracker.raw_defects[-1].setdefault("replay_at", list(replay_steps))

    if cfg.get("single_page_only"):
        return

    clicked_labels: set[str] = set()
    visited_urls: set[str] = {page.url}
    while len(tracker.steps) < max_steps and (time.monotonic() - start_t) < max_duration_s:
        buttons = page.locator("button:not([type='submit']),[role='button'],[role='tab'],[aria-expanded]")
        progressed = False
        count = min(buttons.count(), 15)
        for idx in range(count):
            btn = buttons.nth(idx)
            label = ""
            visible = False
            try:
                visible = btn.is_visible()
                if visible:
                    label = (btn.inner_text() or btn.get_attribute("aria-label") or f"btn_{idx}").strip()
            except (RuntimeError, ValueError, TimeoutError) as exc:
                tracker.advisory_notes.append(f"control_inspect:{type(exc).__name__}")
            if not visible or not label or label in clicked_labels:
                continue
            if any(word.lower() in label.lower() for word in at.DESTRUCTIVE_BUTTON_LABELS):
                tracker.uncovered_mutating_controls.append(f"button:{label}")
                continue
            clicked_labels.add(label)
            before_count = len(tracker.raw_defects)
            try:
                btn.click(timeout=5000)
                page.wait_for_timeout(150)
            except (RuntimeError, TimeoutError) as exc:
                tracker.raw_defects.append({
                    "code": "BROKEN_ROUTE",
                    "detail": f"click:{label}:{type(exc).__name__}",
                    "replay_at": list(replay_steps) + [{"kind": "click", "selector": f"text={label}"}],
                })
                break
            replay_steps.append({"kind": "click", "selector": f"text={label}"})
            _record_step(page, tracker, steps_dir, action=f"click:{label[:40]}")
            if len(tracker.raw_defects) > before_count:
                tracker.raw_defects[-1].setdefault("replay_at", list(replay_steps))
            progressed = True
            break

        if progressed:
            continue

        links = page.locator("a[href]")
        link_moved = False
        lcount = min(links.count(), 20)
        for idx in range(lcount):
            link = links.nth(idx)
            href = ""
            try:
                href = link.get_attribute("href") or ""
            except (RuntimeError, ValueError) as exc:
                tracker.advisory_notes.append(f"link_inspect:{type(exc).__name__}")
            if not href or href.startswith("#"):
                continue
            target = href if "://" in href else (tracker.base_url.rstrip("/") + "/" + href.lstrip("/"))
            if target in visited_urls:
                continue
            dec = at.evaluate_request(
                target, base_url=tracker.base_url, method="GET", kind="navigation", phase="explore",
                api_origins=tracker.api_origins, idp_origins=tracker.idp_origins,
                idp_form_actions=tracker.idp_form_actions, get_denylist=tracker.get_denylist,
                ignore_paths=tracker.ignore_paths,
            )
            if not dec.allowed:
                continue
            visited_urls.add(target)
            before_count = len(tracker.raw_defects)
            replay_steps.append({"kind": "goto", "target": target})
            page.goto(target, wait_until="domcontentloaded")
            page.wait_for_timeout(100)
            _record_step(page, tracker, steps_dir, action=f"goto:{urlparse(target).path}")
            if len(tracker.raw_defects) > before_count:
                tracker.raw_defects[-1].setdefault("replay_at", list(replay_steps))
            link_moved = True
            break

        if not link_moved:
            break


def _replay_findings(
    context: Any,
    tracker: _RunTracker,
    raw_defects: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Replay shortest path >= 2 times per defect to classify REPRODUCIBLE vs FLAKY (G11)."""
    if not raw_defects:
        return []
    grouped: list[dict[str, Any]] = []
    seen_keys: set[tuple[str, str]] = set()
    for d in raw_defects:
        code = str(d.get("code") or "HTTP_ERROR")
        detail = str(d.get("url") or d.get("detail") or "")
        key = (code, detail)
        if key in seen_keys:
            continue
        seen_keys.add(key)
        path_steps = d.get("replay_at") or [{"kind": "goto", "target": tracker.base_url}]
        reproduced = 0
        attempts = 2
        for _ in range(attempts):
            rpage = context.new_page()
            rtracker = dataclasses.replace(
                tracker, expected_persona=None, privilege_markers={}, phase="explore",
                phases_used=[], data_call_count=0, ignored_request_count=0,
                ignored_by_prefix={}, uncovered_mutating_controls=[], degraded_auth_reasons=[],
                inconclusive_reasons=[], advisory_notes=[], raw_defects=[], steps=[], states_visited=[],
            )
            _attach_listeners(rpage, rtracker)
            try:
                for step in path_steps:
                    if step["kind"] == "goto":
                        rpage.goto(step["target"], wait_until="domcontentloaded")
                        rpage.wait_for_timeout(100)
                    elif step["kind"] == "click":
                        rpage.locator(step["selector"]).first.click(timeout=3000)
                        rpage.wait_for_timeout(100)
            except _pw_errors():
                reproduced += 1
            else:
                if any(rd.get("code") == code and str(rd.get("url") or rd.get("detail") or "") == detail for rd in rtracker.raw_defects):
                    reproduced += 1
            finally:
                rpage.close()
        grouped.append({
            "code": code, "status": "REPRODUCIBLE" if reproduced >= attempts else "FLAKY",
            "detail": detail, "replay_attempts": attempts, "reproduced_count": reproduced,
        })
    return grouped


def run_app_tester(
    cfg: dict[str, Any], *, mode: str = "explore", output_dir: Path | None = None,
    clearance_file: Path | None = None, monitor_ledger_dir: Path | None = None,
    server_correlation_path: Path | None = None, strict_parity: bool = False,
    vault_backend: Callable[[str, str], str] | None = None,
    env_resolver: Callable[..., list[Any]] | None = None, force_blocked: bool = False,
) -> dict[str, Any]:
    """Execute field-hardened G1-G12 run and emit all validated JSON/Markdown artifacts."""
    base_url = str(cfg.get("base_url") or "https://app.example.test")
    run_id = str(cfg.get("run_id") or (datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + hashlib.sha256(base_url.encode()).hexdigest()[:8]))
    out_dir = Path(output_dir) if output_dir else (Path("outputs/app-tester") / run_id)
    out_dir.mkdir(parents=True, exist_ok=True)
    steps_dir = out_dir / "steps"
    run_start_iso = _utc_now_iso()

    # G8: validate reference-only test identities upfront
    id_errors = at.validate_test_identities(cfg.get("test_identities") or [])
    if id_errors:
        raise ValueError("Invalid test_identities: " + "; ".join(id_errors))

    # G10: authoritative clearance check for monitor mode
    ledger_dir = monitor_ledger_dir or Path("outputs/app-tester/monitor-usage")
    clearance_ok = True
    clearance_note = ""
    if mode == "monitor":
        clearance_ok, clearance_note = _check_and_record_monitor_clearance(
            clearance_file=clearance_file, cfg=cfg, base_url=base_url, run_id=run_id, ledger_dir=ledger_dir,
        )

    origins_by_role: dict[str, str] = {"base": base_url}
    if cfg.get("idp_origins"):
        origins_by_role["idp"] = list(cfg["idp_origins"])[0]
    if cfg.get("api_origins"):
        origins_by_role["api"] = list(cfg["api_origins"])[0]
    env_info = at.probe_environment(origins_by_role, **({"resolver": env_resolver} if env_resolver is not None else {}))

    matrix_cfg = cfg.get("matrix") if isinstance(cfg.get("matrix"), dict) else {}
    coverage_payload, matrix_config_error = _evaluate_matrix_against_env(matrix_cfg, env_info)
    parity_payload = build_harness_parity(cfg, strict_parity=strict_parity)
    retention_payload = build_retention_audit(retention_days=int(cfg.get("retention_days") or at.DEFAULT_RETENTION_DAYS), output_dir=out_dir)

    pw_sync = None if force_blocked else _load_playwright_sync()
    browser_missing = pw_sync is None
    tracker = _make_tracker(cfg, base_url, mode)
    tracker.note_phase(tracker.phase)
    checks: list[dict[str, Any]] = [_probe_auth_endpoint(cfg.get("auth_probe_url"))]
    findings: list[dict[str, Any]] = []
    blocked_runtime = browser_missing or (mode == "monitor" and not clearance_ok)

    if mode == "monitor" and not clearance_ok:
        tracker.inconclusive_reasons.append(f"monitor_clearance:{clearance_note}")
        checks.append({"name": "monitor_clearance", "status": "FAIL", "detail": clearance_note})
    elif pw_sync is not None and not matrix_config_error and not force_blocked:
        storage_path = out_dir / "storage_state.json"
        try:
            with pw_sync() as p:
                if not Path(p.chromium.executable_path).is_file():
                    blocked_runtime = True
                    checks.append({"name": "playwright_chromium", "status": "FAIL", "detail": "chromium_binary_missing"})
                else:
                    checks.append({"name": "playwright_chromium", "status": "PASS"})
                    browser = p.chromium.launch(headless=True)
                    context = browser.new_context()
                    page = context.new_page()
                    _attach_listeners(page, tracker)
                    replay_steps: list[dict[str, Any]] = []
                    try:
                        if cfg.get("auth_entry"):
                            _enter_auth_phase(page, tracker, steps_dir, cfg, vault_backend=vault_backend)
                        if mode == "monitor":
                            mon_cfg = cfg.get("monitor_mode") if isinstance(cfg.get("monitor_mode"), dict) else {}
                            target = str(mon_cfg.get("target_path_id") or cfg.get("start_path") or "/")
                            if not target.startswith(("http://", "https://")):
                                target = base_url.rstrip("/") + "/" + target.lstrip("/")
                            page.goto(target, wait_until="domcontentloaded")
                            page.wait_for_timeout(150)
                            _record_step(page, tracker, steps_dir, action="monitor_fixed_path")
                        else:
                            _explore_state_graph(page, tracker, steps_dir, cfg, replay_steps)
                        if tracker.raw_defects:
                            findings = _replay_findings(context, tracker, tracker.raw_defects)
                        if cfg.get("auth_entry"):
                            _write_json_0600(storage_path, context.storage_state())
                    finally:
                        browser.close()
        finally:
            if storage_path.exists():
                storage_path.unlink()
    elif force_blocked or browser_missing:
        checks.append({"name": "playwright_chromium", "status": "FAIL", "detail": "playwright_unavailable"})

    run_end_iso = _utc_now_iso()

    # G4: min_data_calls floor
    min_calls = cfg.get("min_data_calls")
    if isinstance(min_calls, int) and min_calls >= 1 and not blocked_runtime and not matrix_config_error:
        if tracker.data_call_count < min_calls:
            tracker.inconclusive_reasons.append("EMPTY_COVERAGE")

    # G5: uncovered mandatory symptom cell
    if not coverage_payload["all_symptom_cells_covered"]:
        tracker.inconclusive_reasons.append("uncovered_symptom_cell")

    # G1: degraded auth
    if tracker.degraded_auth_reasons:
        tracker.inconclusive_reasons.append("AUTH_DEGRADED")

    # Harness strict parity
    if strict_parity and parity_payload["parity_status"] != "PARITY_OK":
        tracker.inconclusive_reasons.append("HARNESS_PARITY_MISMATCH")

    # G9: server correlation verification
    sc_path = server_correlation_path or (Path(cfg["server_correlation_path"]) if cfg.get("server_correlation_path") else None)
    if cfg.get("verify_server_fix"):
        if sc_path is None or not sc_path.is_file():
            tracker.inconclusive_reasons.append("missing_server_correlation")
        else:
            try:
                sc_payload = json.loads(sc_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                tracker.inconclusive_reasons.append("unreadable_server_correlation")
            else:
                sc_errs = at.validate_server_correlation(
                    sc_payload,
                    run_start=run_start_iso,
                    run_end=run_end_iso,
                    expected_reason=cfg.get("expected_server_reason"),
                )
                if sc_errs:
                    tracker.inconclusive_reasons.extend(sc_errs)

    if tracker.uncovered_mutating_controls:
        tracker.advisory_notes.append("mutating_controls_not_covered")

    cap_status = "BLOCKED" if blocked_runtime else ("DEGRADED_AUTH" if tracker.degraded_auth_reasons else "READY")
    degraded = cap_status != "READY"
    cap_payload: dict[str, Any] = {
        "status": cap_status,
        "degraded_mode": degraded,
        "verdict_cap": "INCONCLUSIVE" if degraded else "PASS",
        "checks": checks,
        "environment": env_info,
    }

    verdict = at.compute_verdict(
        config_error=matrix_config_error,
        blocked=blocked_runtime,
        findings=findings,
        inconclusive_reasons=tracker.inconclusive_reasons,
        advisory_notes=tracker.advisory_notes,
    )

    run_report: dict[str, Any] = {
        "run_id": run_id,
        "mode": mode,
        "verdict": verdict,
        "phases_used": tracker.phases_used,
        "auth_sessions_used": tracker.auth_sessions_used,
        "steps": tracker.steps,
        "data_call_count": tracker.data_call_count,
        "ignored_request_count": tracker.ignored_request_count,
        "ignored_by_prefix": tracker.ignored_by_prefix,
        "states_visited": tracker.states_visited,
        "uncovered_mutating_controls": sorted(set(tracker.uncovered_mutating_controls)),
        "inconclusive_reasons": tracker.inconclusive_reasons,
        "findings": findings,
    }

    # Self-validate every contract before writing
    contracts = (
        ("capability_check.json", at.validate_capability_check, cap_payload),
        ("harness_parity.json", at.validate_harness_parity, parity_payload),
        ("retention_audit.json", at.validate_retention_audit, retention_payload),
        ("coverage.json", at.validate_coverage, coverage_payload),
        ("run_report.json", at.validate_run_report, run_report),
    )
    for name, validator, data in contracts:
        errs = validator(data)
        if errs:
            raise ValueError(f"Generated {name} failed contract validation: {errs}")
        _write_json_0600(out_dir / name, data)

    flaky = [f for f in findings if f.get("status") == "FLAKY"]
    summary_lines = [
        f"# Application Tester Summary ({run_id})", "",
        f"- **Mode:** `{mode}`", f"- **Verdict:** `{verdict}`",
        f"- **Data calls:** `{tracker.data_call_count}` (ignored beacons: `{tracker.ignored_request_count}`)",
        f"- **States visited:** `{len(tracker.states_visited)}`",
        f"- **Uncovered mutating controls (`NOT_COVERED`):** `{len(run_report['uncovered_mutating_controls'])}`",
        f"- **Inconclusive caps:** {', '.join(tracker.inconclusive_reasons) or 'none'}",
        f"- **Flaky findings (`FLAKY`):** `{len(flaky)}`",
        f"- **Reproducible findings (`REPRODUCIBLE`):** `{len(findings) - len(flaky)}`",
    ]
    (out_dir / "summary.md").write_text("\n".join(summary_lines) + "\n", encoding="utf-8")

    return {
        "run_id": run_id, "output_dir": str(out_dir), "verdict": verdict,
        "capability_check": cap_payload, "coverage": coverage_payload, "run_report": run_report,
    }


def monitor_exit_code(verdict: str) -> int:
    """Map monitor-mode verdict to G10 process exit code: 0 HEALTHY, 1 WARNING, 2 BROKEN."""
    return 0 if verdict == "PASS" else (1 if verdict == "PASS_WITH_NOTES" else 2)


def main(argv: list[str] | None = None) -> int:
    """CLI entry point for ``python -m agentteams.app_tester_runner``."""
    parser = argparse.ArgumentParser(prog="python -m agentteams.app_tester_runner", description="Field-hardened read-only Playwright application tester (G1-G12).")
    parser.add_argument("--mode", choices=("explore", "monitor"), default="explore")
    parser.add_argument("--config", required=True, type=Path, help="Path to JSON application_tester config")
    parser.add_argument("--output-dir", type=Path, default=None)
    parser.add_argument("--clearance-file", type=Path, default=None)
    parser.add_argument("--monitor-ledger-dir", type=Path, default=None)
    parser.add_argument("--server-correlation", type=Path, default=None)
    parser.add_argument("--strict-parity", action="store_true")
    parser.add_argument("--interval-s", type=int, default=None, help="Monitor polling interval floor (>= 10s)")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    cfg = json.loads(args.config.read_text(encoding="utf-8"))
    if isinstance(cfg.get("application_tester"), dict):
        cfg = cfg["application_tester"]
    if args.interval_s is not None and args.interval_s < 10:
        print("interval-s must be >= 10", file=sys.stderr)
        return 2
    result = run_app_tester(
        cfg, mode=args.mode, output_dir=args.output_dir, clearance_file=args.clearance_file,
        monitor_ledger_dir=args.monitor_ledger_dir, server_correlation_path=args.server_correlation,
        strict_parity=args.strict_parity,
    )
    if args.json:
        print(json.dumps({"run_id": result["run_id"], "verdict": result["verdict"], "output_dir": result["output_dir"]}))
    return monitor_exit_code(result["verdict"]) if args.mode == "monitor" else (1 if result["verdict"] == "FAIL" else 0)


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
