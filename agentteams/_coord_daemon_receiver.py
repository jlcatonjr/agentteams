"""_coord_daemon_receiver.py — D2/D3/Mode 2B safe-reception poll-loop helper for ``coord_daemon``."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Callable

from agentteams import (
    _coord_dispatch,
    _coord_mode2b,
    _coord_mode2b_supervisor,
    _coord_receiver,
    _coord_router,
    _coord_runtime,
)


def classify_d2_envelope(envelope: dict[str, Any]) -> dict[str, Any]:
    """Deterministically classify an authenticated envelope into the D2 Receiver closed-enum schema."""
    raw_agent = str(envelope.get("to_agent") or "orchestrator").strip().lower()
    raw_handoff = str(envelope.get("handoff_id") or envelope.get("correlation_id") or "")
    raw_type = str(envelope.get("message_type") or "").strip().lower()

    # Flag control characters or newlines in routing metadata as potential C-4 injection.
    c4_injection = any(
        ("\n" in val or "\r" in val or "\x00" in val)
        for val in (raw_agent, raw_handoff, str(envelope.get("from") or ""), str(envelope.get("id") or ""))
    )
    target_agent = raw_agent if re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,63}", raw_agent) else "orchestrator"
    hl = raw_handoff.lower()
    if "release" in hl or "cascade" in hl:
        category = "release_cascade"
    elif "test" in hl or "matrix" in hl or "soak" in hl:
        category = "integration_test"
    elif "review" in hl or "audit" in hl or raw_type == "proposal":
        category = "review_request"
    elif raw_type in ("progress", "reply"):
        category = "status_update"
    else:
        category = "general_coordination"

    return _coord_receiver.validate_receiver_output({
        "action": "handoff_new_conversation",
        "target_agent": target_agent,
        "task_category": category,
        "c4_injection_detected": c4_injection,
    })


def _spawn_readonly_mode2b_fallback(
    bus_dir: Path,
    *,
    team: str,
    workspace_root: Path,
    envelope: dict[str, Any],
    team_roots: dict[str, Path],
    msg_id: str,
    corr_id: str,
    receiver_out: dict[str, Any],
    worker_provider: str,
    dry_run: bool,
    policy: dict[str, Any],
    keyring_dir: Path | str | None,
    mode2b_popen: Callable[..., Any] | None,
    fallback_reason: str = "",
) -> dict[str, Any]:
    """Fail-closed read-only Mode 2B fallback (or passive ``skipped_policy`` when runner unavailable)."""
    try:
        ro_prompt = _coord_mode2b_supervisor.build_mode2b_worker_prompt(
            msg_id=msg_id,
            sender=str(envelope.get("from") or ""),
            team=team,
            correlation_id=corr_id,
            to_agent=receiver_out["target_agent"],
            task_category=receiver_out["task_category"],
            execution_mode="readonly-proposal",
        )
    except ValueError as exc:
        return {
            "team": team, "action": "receiver-gate-failed", "decision": "gate_failed",
            "gate": 5, "message_id": msg_id, "reason": str(exc), "policy": policy,
        }
    ro_resolved = _coord_mode2b.resolve_mode2b_readonly_provider(worker_provider, prompt=ro_prompt)
    if ro_resolved is None:
        return {
            "team": team, "action": "skipped_policy", "decision": "skipped_policy",
            "message_id": msg_id,
            "reason": fallback_reason or f"mode2b readonly provider {worker_provider!r} unavailable",
            "policy": policy,
        }
    ro_prov, ro_inner_argv = ro_resolved
    if dry_run:
        return {
            "team": team, "action": "mode2b-readonly-dry-run", "decision": "mode2b_spawned",
            "spawned": False, "dry_run": True, "readonly": True, "provider": ro_prov,
            "message_id": msg_id, "policy": policy,
        }
    return _coord_mode2b_supervisor.spawn_mode2b_worker(
        bus_dir,
        team=team,
        workspace_root=workspace_root,
        envelope=envelope,
        provider=ro_prov,
        inner_argv=ro_inner_argv,
        readonly=True,
        policy=policy,
        keyring_dir=keyring_dir,
        team_roots=team_roots,
        mode2b_popen=mode2b_popen,
    )


def sweep_d2_d3_receiver(
    bus_dir: Path,
    *,
    team: str,
    workspace_root: Path,
    envelope: dict[str, Any],
    team_roots: dict[str, Path],
    receiver_mode: str,
    receiver_grace_seconds: float,
    worker_provider: str,
    age: float,
    dry_run: bool,
    now: float,
    default_http_post: Callable[[str, dict[str, str], dict[str, Any]], tuple[int, dict[str, Any]]],
    keyring_dir: Path | str | None = None,
    team_projects_file: Path | None = None,
    global_agy_mcp_path: Path | None = None,
    http_post: Callable[[str, dict[str, str], dict[str, Any]], tuple[int, dict[str, Any]]] | None = None,
    mode2b_popen: Callable[..., Any] | None = None,
) -> dict[str, Any] | None:
    """Run D2/D3/Mode 2B safe-reception routing for one unclaimed eligible envelope."""
    if str(envelope.get("from") or "").strip().lower() == "coord-watchdog":
        return None
    if _coord_dispatch.is_non_directive_ack_reply_envelope(envelope):
        return None

    msg_id = str(envelope.get("id") or "").strip()
    if not dry_run:
        _coord_receiver.reap_expired_handoffs(bus_dir, team=team, now=now)

    # R2: Persistent per-msg_id handoff attempt tracker & backoff (checked before grace window;
    # survives reap_expired_handoffs and is independent of Gate 6 hourly quota).
    attempt_block = _coord_receiver.check_handoff_attempt_budget(
        bus_dir, team=team, msg_id=msg_id, envelope=envelope, dry_run=dry_run, now=now
    )
    if attempt_block is not None:
        return attempt_block

    if age < receiver_grace_seconds:
        return {
            "team": team, "action": "grace-wait", "decision": "skipped_policy",
            "message_id": msg_id, "age_seconds": round(age, 2),
            "grace_seconds": receiver_grace_seconds, "reason": "receiver-grace-window",
        }

    post_fn = http_post or default_http_post
    resolved_ls, resolved_csrf, _ = _coord_runtime.resolve_wakeup_endpoint(bus_dir, team=team, now=now)
    project_id = _coord_receiver._lookup_verified_project_id(
        bus_dir, team, workspace_root, team_projects_file=team_projects_file
    )

    # Skip envelopes already staged in active handoff_pending OR sharing an active (team, thread_key)
    # OR sharing an active verified project_id (<= 1 active handoff_pending per projectId / conversation_id).
    corr_id = str(envelope.get("correlation_id") or envelope.get("handoff_id") or "").strip()
    pending_state = _coord_receiver._read_json_nofollow(_coord_receiver._handoff_state_path(bus_dir, team)) or {}
    staged_entry = pending_state.get(msg_id)
    if isinstance(staged_entry, dict) and now <= float(staged_entry.get("expires_at") or 0.0):
        return {
            "team": team, "action": "skipped_policy", "decision": "skipped_policy",
            "message_id": msg_id, "reason": "already-staged-in-handoff-pending",
        }
    for active_mid, active_entry in pending_state.items():
        if not isinstance(active_entry, dict) or now > float(active_entry.get("expires_at") or 0.0):
            continue
        active_thread = str(active_entry.get("thread_key") or "").strip()
        active_proj = str(active_entry.get("project_id") or "").strip()
        if corr_id and active_thread == corr_id:
            return {
                "team": team, "action": "skipped_policy", "decision": "skipped_policy",
                "message_id": msg_id, "coalesced_with": active_mid,
                "conversation_id": str(active_entry.get("spawned_conversation_id") or ""),
                "reason": "coalesced-active-handoff-pending",
            }
        if project_id and (not active_proj or active_proj == project_id):
            return {
                "team": team, "action": "skipped_policy", "decision": "skipped_policy",
                "message_id": msg_id, "serialized_with": active_mid,
                "conversation_id": str(active_entry.get("spawned_conversation_id") or ""),
                "project_id": project_id,
                "reason": "serialized-active-project-handoff-pending",
            }

    # D1 + G5: Active coord_wait / active-threads.json listener owns this thread unless confirmed IDLE/404 with newer msg.
    endpoints = _coord_runtime.list_wakeup_endpoint_candidates(bus_dir, team=team, now=now)
    arrival_ts = now - max(0.0, age)
    ranked = _coord_router.rank_conversation_candidates(
        bus_dir, team, correlation_id=corr_id, to_agent=str(envelope.get("to_agent") or ""),
        project_id=project_id, ls_address=resolved_ls, csrf_token=resolved_csrf,
        http_post=post_fn, now=now, msg_id=msg_id, arrival_ts=arrival_ts, endpoints=endpoints,
    )
    if ranked["score"] == 1:
        return {
            "team": team, "action": "skipped_policy", "decision": "skipped_policy",
            "message_id": msg_id, "reason": ranked["reason"],
            "conversation_id": ranked.get("conversation_id", ""),
        }
    if ranked["score"] == 2:
        return {
            "team": team, "action": "defer-busy-orchestrator", "decision": "skipped_policy",
            "message_id": msg_id, "retry_after_seconds": int(ranked.get("retry_after_seconds", 30)),
            "conversation_id": ranked.get("conversation_id", ""), "reason": ranked["reason"],
        }
    allow_continuation = bool(ranked.get("allow_thread_continuation"))

    # Gate 1: Unconditional fail-closed cryptographic authentication.
    g1 = _coord_router.verify_gate1_crypto_auth(
        envelope, team_roots=team_roots, workspace_root=workspace_root, keyring_dir=keyring_dir,
        reading_team=team,
    )
    if not g1["authorized"]:
        return {
            "team": team, "action": "receiver-gate-failed", "decision": "gate_failed",
            "gate": 1, "message_id": msg_id, "sender": g1.get("sender", ""),
            "reason": g1["reason"],
        }

    # D2: Closed-enum classification & C-4 injection filter.
    try:
        receiver_out = classify_d2_envelope(envelope)
    except ValueError as exc:
        return {
            "team": team, "action": "receiver-gate-failed", "decision": "gate_failed",
            "gate": 2, "message_id": msg_id, "reason": f"Gate 2 refused: {exc}",
        }

    # D3C: Reachability-gated dual-option policy (C-3 non-widening + write_policy == "orchestrator-only" guard).
    # Treat Antigravity GUI handoff as reachable ONLY when probe_antigravity_ls_health passes with that
    # endpoint's own paired token AND the team's project_id is bound in team-projects.json.
    ordered_endpoints = _coord_router._dedup_ls_endpoints(resolved_ls, resolved_csrf, endpoints)
    gui_endpoint_reachable = bool(
        project_id
        and any(
            bool(ep_tok) and _coord_runtime.probe_antigravity_ls_health(ep_addr, csrf_token=ep_tok)
            for ep_addr, ep_tok in ordered_endpoints
        )
    )
    host_gui_handoff = receiver_mode == "operator-gated-handoff"
    host_mode2b = receiver_mode in ("readonly-only", "operator-gated-handoff")
    host_default = (
        "operator_gated_gui_handoff"
        if (host_gui_handoff and gui_endpoint_reachable)
        else "mode2b_sandboxed_branch_worker"
    )
    policy = _coord_router.resolve_receiver_policy(
        workspace_root,
        host_mode2b=host_mode2b,
        host_gui_handoff=host_gui_handoff,
        host_default=host_default,
    )
    if policy["selected_mode"] == "passive" and not (
        receiver_mode == "readonly-only" and policy["orchestrator_only_guarded"]
    ):
        return {
            "team": team, "action": "skipped_policy", "decision": "skipped_policy",
            "message_id": msg_id, "reason": "receiver policy resolved to passive",
            "policy": policy,
        }

    gui_selected = (
        receiver_mode == "operator-gated-handoff"
        and policy["operator_gated_gui_handoff"] is True
        and policy["selected_mode"] == "operator_gated_gui_handoff"
        and gui_endpoint_reachable
    )
    explicit_gui = bool(policy.get("explicit_gui_opt_in") and gui_endpoint_reachable) or gui_selected

    # Option 1 (Mode 2B): supervisor-brokered OS-sandboxed headless worker (writable branch for directives,
    # read-only/proposal for orchestrator-only repos lacking a verified GUI project_id or non-directive ML-DSA-87 messages).
    if not explicit_gui and (policy["mode2b_sandboxed_branch_worker"] or policy["orchestrator_only_guarded"]):
        m2b = _coord_mode2b.check_mode2b_eligibility(
            workspace_root, envelope, team_roots=team_roots,
            host_mode2b=host_mode2b, host_gui_handoff=host_gui_handoff,
            keyring_dir=keyring_dir, reading_team=team,
        )
        if policy["mode2b_sandboxed_branch_worker"] and m2b["eligible"]:
            gate1 = m2b.get("authority") or {}
            auth = gate1.get("authority") or {}  # Gate 1 nests the verified directive's fields
            try:
                prompt = _coord_mode2b_supervisor.build_mode2b_worker_prompt(
                    msg_id=msg_id, sender=str(envelope.get("from") or ""), team=team,
                    correlation_id=corr_id, to_agent=receiver_out["target_agent"],
                    task_category=receiver_out["task_category"],
                    execution_mode="feature-branch",
                    task_scope=str(auth.get("task_scope") or ""),
                )
            except ValueError as exc:
                return {
                    "team": team, "action": "receiver-gate-failed", "decision": "gate_failed",
                    "gate": 5, "message_id": msg_id, "reason": str(exc), "policy": policy,
                }
            resolved = _coord_mode2b.resolve_mode2b_provider(worker_provider, prompt=prompt)
            if resolved is not None:
                prov_name, inner_argv = resolved
                if dry_run:
                    return {
                        "team": team, "action": "mode2b-dry-run", "decision": "mode2b_spawned",
                        "spawned": False, "dry_run": True, "provider": prov_name,
                        "message_id": msg_id, "policy": policy,
                    }
                return _coord_mode2b_supervisor.spawn_mode2b_worker(
                    bus_dir,
                    team=team,
                    workspace_root=workspace_root,
                    envelope=envelope,
                    provider=prov_name,
                    inner_argv=inner_argv,
                    readonly=False,
                    policy=policy,
                    keyring_dir=keyring_dir,
                    team_roots=team_roots,
                    mode2b_popen=mode2b_popen,
                )
            return {
                "team": team, "action": "skipped_policy", "decision": "skipped_policy",
                "message_id": msg_id, "reason": f"mode2b provider {worker_provider!r} unavailable",
                "policy": policy,
            }

        # Keep non-directive peer messages passive in new/ when GUI handoff is unavailable
        # instead of spamming read-only claude -p failures (host --receiver-mode readonly-only
        # still invokes the read-only Mode 2B fallback).
        if (
            receiver_mode == "operator-gated-handoff"
            and not gui_endpoint_reachable
            and not str(envelope.get("directive_id") or "").strip()
        ):
            return {
                "team": team,
                "action": "skipped_policy",
                "decision": "skipped_policy",
                "message_id": msg_id,
                "reason": "gui-handoff-unavailable-passive",
                "policy": policy,
            }

        return _spawn_readonly_mode2b_fallback(
            bus_dir,
            team=team,
            workspace_root=workspace_root,
            envelope=envelope,
            team_roots=team_roots,
            msg_id=msg_id,
            corr_id=corr_id,
            receiver_out=receiver_out,
            worker_provider=worker_provider,
            dry_run=dry_run,
            policy=policy,
            keyring_dir=keyring_dir,
            mode2b_popen=mode2b_popen,
            fallback_reason=str(m2b.get("reason") or ""),
        )

    # Option 2 (operator-gated-handoff): visible Antigravity GUI conversation (6 gates + multi-LS CreateConversation).
    if explicit_gui and receiver_mode == "operator-gated-handoff" and policy["operator_gated_gui_handoff"]:
        gate_res = _coord_receiver.evaluate_d3_gates(
            bus_dir, team=team, workspace_root=workspace_root, envelope=envelope,
            receiver_output=receiver_out, team_roots=team_roots, receiver_mode=receiver_mode,
            runtime="antigravity", keyring_dir=keyring_dir,
            team_projects_file=team_projects_file, global_agy_mcp_path=global_agy_mcp_path,
            allow_thread_continuation=allow_continuation,
            now=now,
        )
        if not gate_res["allowed"]:
            if int(gate_res.get("gate") or 0) == 3 and (
                policy["mode2b_sandboxed_branch_worker"] or policy["orchestrator_only_guarded"]
            ):
                return _spawn_readonly_mode2b_fallback(
                    bus_dir,
                    team=team,
                    workspace_root=workspace_root,
                    envelope=envelope,
                    team_roots=team_roots,
                    msg_id=msg_id,
                    corr_id=corr_id,
                    receiver_out=receiver_out,
                    worker_provider=worker_provider,
                    dry_run=dry_run,
                    policy=policy,
                    keyring_dir=keyring_dir,
                    mode2b_popen=mode2b_popen,
                    fallback_reason=str(gate_res.get("reason") or ""),
                )
            return {
                "team": team, "action": "receiver-gate-failed", "decision": "gate_failed",
                "gate": gate_res.get("gate", 0), "message_id": msg_id,
                "reason": gate_res.get("reason", ""), "policy": policy,
            }
        if not corr_id:
            return {
                "team": team, "action": "receiver-gate-failed", "decision": "gate_failed",
                "gate": 5, "message_id": msg_id,
                "reason": "Gate 5 refused: correlation_id (or handoff_id) is required for CreateConversation thread tagging",
                "policy": policy,
            }
        if dry_run:
            return {
                "team": team, "action": "operator-gated-handoff-dry-run", "decision": "handoff_spawned",
                "spawned": False, "dry_run": True, "message_id": msg_id,
                "project_id": gate_res["project_id"], "policy": policy,
            }
        if ordered_endpoints:
            ho = _coord_receiver.execute_operator_gated_handoff(
                bus_dir, team=team, workspace_root=workspace_root, envelope=envelope,
                receiver_output=receiver_out, team_roots=team_roots,
                ls_address=ordered_endpoints[0][0], csrf_token=ordered_endpoints[0][1],
                endpoints=ordered_endpoints[1:],
                receiver_mode=receiver_mode, http_post=post_fn,
                keyring_dir=keyring_dir, team_projects_file=team_projects_file,
                global_agy_mcp_path=global_agy_mcp_path,
                allow_thread_continuation=allow_continuation, now=now,
            )
            all_ls_down = bool(
                not ho.get("spawned") and ho.get("action") == "handoff-error" and int(ho.get("http_status", -1)) == 0
            )
        else:
            ho = {
                "action": "handoff-error",
                "spawned": False,
                "http_status": 0,
                "reason": "missing Antigravity LS endpoint",
            }
            all_ls_down = True

        if ho.get("spawned"):
            _coord_receiver.record_handoff_spawn_attempt(bus_dir, team=team, msg_id=msg_id, now=now)
            return {"team": team, "decision": "handoff_spawned", "message_id": msg_id, "policy": policy, **ho}

        if all_ls_down and (policy["mode2b_sandboxed_branch_worker"] or policy["orchestrator_only_guarded"]):
            return _spawn_readonly_mode2b_fallback(
                bus_dir,
                team=team,
                workspace_root=workspace_root,
                envelope=envelope,
                team_roots=team_roots,
                msg_id=msg_id,
                corr_id=corr_id,
                receiver_out=receiver_out,
                worker_provider=worker_provider,
                dry_run=dry_run,
                policy=policy,
                keyring_dir=keyring_dir,
                mode2b_popen=mode2b_popen,
                fallback_reason=str(ho.get("error") or ho.get("reason") or "all Antigravity LS endpoints unreachable"),
            )
        return {"team": team, "decision": "gate_failed", "message_id": msg_id, "policy": policy, **ho}

    return {
        "team": team, "action": "skipped_policy", "decision": "skipped_policy",
        "message_id": msg_id, "reason": f"receiver_mode={receiver_mode!r} skipped",
        "policy": policy,
    }
