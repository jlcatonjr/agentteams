"""_coord_daemon_receiver.py — D2/D3/Mode 2B safe-reception poll-loop helper for ``coord_daemon``."""

from __future__ import annotations

import re
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Callable

from agentteams import (
    _coord_dispatch,
    _coord_mode2b,
    _coord_receiver,
    _coord_router,
    _coord_runtime,
    _coord_worker_sandbox,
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
    if _coord_dispatch.is_unsigned_ack_reply_envelope(envelope):
        return None

    msg_id = str(envelope.get("id") or "").strip()
    if not dry_run:
        _coord_receiver.reap_expired_handoffs(bus_dir, team=team, now=now)

    if age < receiver_grace_seconds:
        return {
            "team": team, "action": "grace-wait", "decision": "skipped_policy",
            "message_id": msg_id, "age_seconds": round(age, 2),
            "grace_seconds": receiver_grace_seconds, "reason": "receiver-grace-window",
        }

    # Skip envelopes already staged in active handoff_pending OR sharing an active (team, thread_key) handoff (G2).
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
        if corr_id and active_thread == corr_id:
            return {
                "team": team, "action": "skipped_policy", "decision": "skipped_policy",
                "message_id": msg_id, "coalesced_with": active_mid,
                "conversation_id": str(active_entry.get("spawned_conversation_id") or ""),
                "reason": "coalesced-active-handoff-pending",
            }

    post_fn = http_post or default_http_post
    resolved_ls, resolved_csrf, _ = _coord_runtime.resolve_wakeup_endpoint(bus_dir, team=team, now=now)
    project_id = _coord_receiver._lookup_verified_project_id(
        bus_dir, team, workspace_root, team_projects_file=team_projects_file
    )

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
    allow_continuation = bool(ranked.get("allow_thread_continuation"))

    # Gate 1: Unconditional fail-closed cryptographic authentication.
    g1 = _coord_router.verify_gate1_crypto_auth(
        envelope, team_roots=team_roots, workspace_root=workspace_root, keyring_dir=keyring_dir,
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

    # D3C: Resolve dual-option policy (C-3 non-widening + write_policy == "orchestrator-only" guard).
    # H4: Option 1 (mode2b_sandboxed_branch_worker) is always the host default; GUI handoff is opt-in only.
    host_gui_handoff = receiver_mode == "operator-gated-handoff"
    host_mode2b = receiver_mode in ("readonly-only", "operator-gated-handoff")
    host_default = "mode2b_sandboxed_branch_worker"
    policy = _coord_router.resolve_receiver_policy(
        workspace_root,
        host_mode2b=host_mode2b,
        host_gui_handoff=host_gui_handoff,
        host_default=host_default,
    )
    if policy["selected_mode"] == "passive":
        return {
            "team": team, "action": "skipped_policy", "decision": "skipped_policy",
            "message_id": msg_id, "reason": "receiver policy resolved to passive",
            "policy": policy,
        }

    explicit_gui = bool(policy.get("explicit_gui_opt_in"))

    # Option 1 (Mode 2B): OS-sandboxed headless worker (writable branch for directives,
    # read-only/proposal for orchestrator-only repos or non-directive ML-DSA-87 messages).
    if not explicit_gui and (policy["mode2b_sandboxed_branch_worker"] or policy["orchestrator_only_guarded"]):
        m2b = _coord_mode2b.check_mode2b_eligibility(
            workspace_root, envelope, team_roots=team_roots,
            host_mode2b=host_mode2b, host_gui_handoff=host_gui_handoff,
            keyring_dir=keyring_dir,
        )
        if policy["mode2b_sandboxed_branch_worker"] and m2b["eligible"]:
            try:
                prompt = _coord_receiver.build_handoff_static_prompt(
                    msg_id=msg_id, sender=str(envelope.get("from") or ""), team=team,
                    correlation_id=corr_id, to_agent=receiver_out["target_agent"],
                    task_category=receiver_out["task_category"],
                    execution_mode="feature-branch",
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
                safe_id = re.sub(r"[^A-Za-z0-9._-]+", "-", msg_id)[:64] or "msg"
                wt_dir = workspace_root / ".agentteams" / "worktrees" / f"coord-{safe_id}"
                wt_dir.parent.mkdir(parents=True, exist_ok=True)
                if not wt_dir.exists():
                    wt_res = subprocess.run(
                        ["git", "-C", str(workspace_root), "worktree", "add", "-b", f"coord/{safe_id}", str(wt_dir)],
                        capture_output=True, text=True, check=False, timeout=30,
                    )
                    if wt_res.returncode != 0:
                        return {
                            "team": team, "action": "mode2b-error", "decision": "gate_failed",
                            "message_id": msg_id, "reason": f"git worktree add failed: {wt_res.stderr.strip()[:200]}",
                            "policy": policy,
                        }
                tmp_dir = Path(tempfile.mkdtemp(prefix=f"coord-m2b-{safe_id}-"))
                sandbox_argv = _coord_mode2b.build_mode2b_sandbox_argv(
                    inner_argv, workspace_root=workspace_root, worktree_dir=wt_dir,
                    tmp_dir=tmp_dir, bus_dir=bus_dir,
                    keyring_dir=Path(keyring_dir) if keyring_dir is not None else None,
                )
                popen_fn = mode2b_popen or subprocess.Popen
                popen_kw: dict[str, Any] = {"cwd": str(wt_dir), "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
                if mode2b_popen is None:
                    popen_kw["env"] = _coord_worker_sandbox.scrub_worker_env(tmp_dir=tmp_dir)
                proc = popen_fn(sandbox_argv, **popen_kw)
                return {
                    "team": team, "action": "mode2b-spawned", "decision": "mode2b_spawned",
                    "spawned": True, "pid": getattr(proc, "pid", None), "provider": prov_name,
                    "worktree": str(wt_dir), "message_id": msg_id, "policy": policy,
                }
            return {
                "team": team, "action": "skipped_policy", "decision": "skipped_policy",
                "message_id": msg_id, "reason": f"mode2b provider {worker_provider!r} unavailable",
                "policy": policy,
            }

        # Headless read-only/proposal mode (orchestrator-only repos or non-directive ML-DSA-87 messages).
        try:
            ro_prompt = _coord_receiver.build_handoff_static_prompt(
                msg_id=msg_id, sender=str(envelope.get("from") or ""), team=team,
                correlation_id=corr_id, to_agent=receiver_out["target_agent"],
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
                "reason": m2b.get("reason") or f"mode2b readonly provider {worker_provider!r} unavailable",
                "policy": policy,
            }
        ro_prov, ro_inner_argv = ro_resolved
        if dry_run:
            return {
                "team": team, "action": "mode2b-readonly-dry-run", "decision": "mode2b_spawned",
                "spawned": False, "dry_run": True, "readonly": True, "provider": ro_prov,
                "message_id": msg_id, "policy": policy,
            }
        safe_id = re.sub(r"[^A-Za-z0-9._-]+", "-", msg_id)[:64] or "msg"
        tmp_dir = Path(tempfile.mkdtemp(prefix=f"coord-m2b-ro-{safe_id}-"))
        ro_sandbox_argv = _coord_worker_sandbox.build_worker_sandbox_argv(
            ro_inner_argv, workspace_root=workspace_root, tmp_dir=tmp_dir,
            bus_dir=bus_dir, keyring_dir=Path(keyring_dir) if keyring_dir is not None else None,
            deny_network=True,
        )
        popen_fn = mode2b_popen or subprocess.Popen
        popen_kw = {"cwd": str(workspace_root), "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
        if mode2b_popen is None:
            popen_kw["env"] = _coord_worker_sandbox.scrub_worker_env(tmp_dir=tmp_dir)
        proc = popen_fn(ro_sandbox_argv, **popen_kw)
        return {
            "team": team, "action": "mode2b-readonly-spawned", "decision": "mode2b_spawned",
            "spawned": True, "readonly": True, "pid": getattr(proc, "pid", None),
            "provider": ro_prov, "message_id": msg_id, "policy": policy,
        }

    # Option 2 (operator-gated-handoff): explicit opt-in fallback only (6 gates + ConversationService spawn).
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
            return {
                "team": team, "action": "receiver-gate-failed", "decision": "gate_failed",
                "gate": gate_res.get("gate", 0), "message_id": msg_id,
                "reason": gate_res.get("reason", ""), "policy": policy,
            }
        if dry_run:
            return {
                "team": team, "action": "operator-gated-handoff-dry-run", "decision": "handoff_spawned",
                "spawned": False, "dry_run": True, "message_id": msg_id,
                "project_id": gate_res["project_id"], "policy": policy,
            }
        ordered_endpoints: list[tuple[str, str]] = []
        if resolved_ls:
            ordered_endpoints.append((resolved_ls, resolved_csrf))
        for cand_ls, cand_csrf in endpoints:
            if cand_ls != resolved_ls:
                ordered_endpoints.append((cand_ls, cand_csrf))
        if not ordered_endpoints:
            ordered_endpoints = [("", "")]

        ho: dict[str, Any] = {}
        for try_ls, try_csrf in ordered_endpoints:
            ho = _coord_receiver.execute_operator_gated_handoff(
                bus_dir, team=team, workspace_root=workspace_root, envelope=envelope,
                receiver_output=receiver_out, team_roots=team_roots,
                ls_address=try_ls, csrf_token=try_csrf,
                receiver_mode=receiver_mode, http_post=post_fn,
                keyring_dir=keyring_dir, team_projects_file=team_projects_file,
                global_agy_mcp_path=global_agy_mcp_path,
                allow_thread_continuation=allow_continuation, now=now,
            )
            if ho.get("spawned") or not (ho.get("action") == "handoff-error" and ho.get("http_status") == 0):
                break
        decision = "handoff_spawned" if ho.get("spawned") else "gate_failed"
        return {"team": team, "decision": decision, "message_id": msg_id, "policy": policy, **ho}

    return {
        "team": team, "action": "skipped_policy", "decision": "skipped_policy",
        "message_id": msg_id, "reason": f"receiver_mode={receiver_mode!r} skipped",
        "policy": policy,
    }
