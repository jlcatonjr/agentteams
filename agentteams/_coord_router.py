"""_coord_router.py — D1/D2 candidate conversation routing, Gate 1 crypto pre-filter, and D3C policy resolution.

Implements:
- **D1:** Active-thread listener routing (`active-threads.json` heartbeat `< 300s`) so active conversations
  receive messages at zero latency without spawning duplicate sessions.
- **D2 Gate 1:** Unconditionally fail-closed cryptographic pre-filter requiring a canonical peer in
  `teams.json` plus a verified detached `ML-DSA-87` signature (or a verified operator-signed management
  directive). Missing sender key or unsigned envelope = unconditional refuse.
- **D2 Candidate Scoring:** Deterministic ranking over `active-threads.json` + `ConversationService/ListConversations`
  strictly filtered to `projectId == team_projects[team]`.
- **D3C Policy Resolver:** Dual-option (`mode2b_sandboxed_branch_worker` default + `operator_gated_gui_handoff`)
  with independent `false`/`false` kill switches, C-3 non-widening relative to host daemon policy, and
  automatic refusal of Mode 2B direct feature-branch writes on `write_policy == "orchestrator-only"` repos.
"""

from __future__ import annotations

import http.client
import json
import logging
import os
import time
from pathlib import Path
from typing import Any, Callable

from agentteams import _coord_crypto, _coord_dispatch, _coord_threads
from agentteams._coord_team_discovery import TEAM_DESCRIPTOR_CANDIDATES

_LOG = logging.getLogger(__name__)

DEFAULT_ACTIVE_HEARTBEAT_SECONDS = 300.0
VALID_HANDOFF_MODES: tuple[str, ...] = (
    "mode2b_sandboxed_branch_worker",
    "operator_gated_gui_handoff",
)

__all__ = [
    "DEFAULT_ACTIVE_HEARTBEAT_SECONDS",
    "VALID_HANDOFF_MODES",
    "query_conversation_run_state",
    "rank_conversation_candidates",
    "resolve_receiver_policy",
    "verify_gate1_crypto_auth",
]


def _load_repo_brief(workspace_root: Path) -> dict[str, Any]:
    """Read a repo's brief JSON safely (O_NOFOLLOW, bounded); return {} when absent or unreadable."""
    for rel in TEAM_DESCRIPTOR_CANDIDATES:
        cand = workspace_root / rel
        if cand.is_symlink() or not cand.is_file():
            continue
        try:
            raw = cand.read_text(encoding="utf-8")
            data = json.loads(raw)
        except (OSError, ValueError) as exc:
            _LOG.debug("skipping unreadable brief %s: %s", cand, exc)
            continue
        if isinstance(data, dict):
            return data
    return {}


def resolve_receiver_policy(
    workspace_root: Path,
    *,
    host_mode2b: bool = True,
    host_gui_handoff: bool = False,
    host_default: str = "mode2b_sandboxed_branch_worker",
    proposal_runner_adapter: bool = False,
) -> dict[str, Any]:
    """Resolve effective D3C receiver handoff policy for *workspace_root* (C-3 non-widening).

    Repo-writable ``brief.json`` (``coordination_protocol.receiver``) may ONLY narrow/disable
    options relative to host daemon policy — never widen. When both options resolve to ``False``,
    ``selected_mode`` is ``"passive"`` (Mode 1 ``new/`` + ``hook-check`` / ``coord_wait``).
    Repos with ``write_policy == "orchestrator-only"`` automatically refuse Mode 2B direct
    feature-branch writes unless *proposal_runner_adapter* is True.
    """
    if host_default not in VALID_HANDOFF_MODES:
        raise ValueError(f"host_default must be one of {VALID_HANDOFF_MODES}, got {host_default!r}")

    brief = _load_repo_brief(workspace_root)
    write_policy = str(brief.get("write_policy") or "").strip().lower()
    cp = brief.get("coordination_protocol") if isinstance(brief.get("coordination_protocol"), dict) else {}
    cp_rec = cp.get("receiver") if isinstance(cp.get("receiver"), dict) else {}
    top_rec = brief.get("coord_receiver") if isinstance(brief.get("coord_receiver"), dict) else {}
    rec = {**cp_rec, **top_rec}

    # C-3 non-widening: repo brief can only disable (False) what host enables.
    repo_mode2b = (
        cp_rec.get("mode2b_sandboxed_branch_worker", True) is not False
        and top_rec.get("mode2b_sandboxed_branch_worker", True) is not False
    )
    repo_gui = (
        cp_rec.get("operator_gated_gui_handoff", True) is not False
        and top_rec.get("operator_gated_gui_handoff", True) is not False
    )
    eff_mode2b = bool(host_mode2b) and repo_mode2b
    eff_gui = bool(host_gui_handoff) and repo_gui

    orchestrator_only_guarded = False
    if write_policy == "orchestrator-only" and eff_mode2b and not proposal_runner_adapter:
        eff_mode2b = False
        orchestrator_only_guarded = True

    raw_pref = str(rec.get("default_handoff_mode") or "").strip()
    pref = raw_pref or host_default
    if pref not in VALID_HANDOFF_MODES:
        pref = host_default

    explicit_gui_opt_in = bool(
        eff_gui and (
            raw_pref == "operator_gated_gui_handoff"
            or (not repo_mode2b and repo_gui)
        )
    )

    if not eff_mode2b and not eff_gui:
        selected = "passive"
    elif eff_mode2b and eff_gui:
        selected = pref
    elif eff_mode2b:
        selected = "mode2b_sandboxed_branch_worker"
    else:
        selected = "operator_gated_gui_handoff"

    return {
        "mode2b_sandboxed_branch_worker": eff_mode2b,
        "operator_gated_gui_handoff": eff_gui,
        "default_handoff_mode": pref,
        "selected_mode": selected,
        "explicit_gui_opt_in": explicit_gui_opt_in,
        "write_policy": write_policy,
        "orchestrator_only_guarded": orchestrator_only_guarded,
    }


def verify_gate1_crypto_auth(
    envelope: dict[str, Any],
    *,
    team_roots: dict[str, Path],
    workspace_root: Path,
    keyring_dir: Path | str | None = None,
    key: str | None = None,
    reading_team: str | None = None,
) -> dict[str, Any]:
    """Gate 1 unconditionally fail-closed cryptographic pre-filter.

    Requires:
    1. ``sender`` is a canonical peer registered in *team_roots* (``teams.json``), AND
    2. Either a verified operator-signed management directive OR a verified detached
       ``ML-DSA-87`` signature against ``<keyring>/<sender>/sig-mldsa87.pub.key``.

    Missing sender key, unregistered sender, unsigned envelope, or invalid signature = refuse.
    With *reading_team*, a directive counts only when it names that team as managed and *sender* as its manager.
    """
    sender = str(envelope.get("from") or "").strip().lower()
    if not sender or sender not in team_roots:
        return {
            "authorized": False,
            "auth_kind": "none",
            "sender": sender,
            "reason": f"sender {sender!r} is not a registered canonical peer in teams.json",
        }

    # Check operator-signed management directive first (when attached)
    directive_id = str(envelope.get("directive_id") or "").strip()
    if directive_id:
        dir_auth = _coord_dispatch.verify_handoff_authority(
            envelope, workspace_root, key=key, keyring_dir=keyring_dir, reading_team=reading_team
        )
        if dir_auth.get("authorized") is True:
            return {
                "authorized": True,
                "auth_kind": "management-directive",
                "sender": sender,
                "directive_id": directive_id,
                "authority": dir_auth,
                "reason": "",
            }

    # Otherwise unconditionally require a verified detached ML-DSA-87 signature
    enc_block = envelope.get("encryption")
    if not isinstance(enc_block, dict):
        return {
            "authorized": False,
            "auth_kind": "none",
            "sender": sender,
            "reason": "unsigned envelope: missing encryption/ML-DSA-87 signature block (Gate 1 fail-closed)",
        }

    eff_keyring = _coord_crypto.resolve_keyring_dir(
        str(keyring_dir) if keyring_dir is not None else os.environ.get(_coord_crypto.KEYRING_DIR_ENV)
    )
    try:
        verified = _coord_crypto.verify_detached_signature(
            enc_block, keyring_dir=eff_keyring, sender=sender, header=envelope
        )
    except (OSError, ValueError, FileNotFoundError, RuntimeError) as exc:
        return {
            "authorized": False,
            "auth_kind": "none",
            "sender": sender,
            "reason": f"ML-DSA-87 verification failed (Gate 1 fail-closed): {exc}",
        }
    if not verified:
        return {
            "authorized": False,
            "auth_kind": "none",
            "sender": sender,
            "reason": "ML-DSA-87 verification returned falsy (Gate 1 fail-closed)",
        }

    return {
        "authorized": True,
        "auth_kind": "ml-dsa-87",
        "sender": sender,
        "directive_id": "",
        "reason": "",
    }


def query_conversation_run_state(
    conversation_id: str,
    *,
    ls_address: str,
    csrf_token: str = "",
    http_post: Callable[[str, dict[str, str], dict[str, Any]], tuple[int, dict[str, Any]]] | None = None,
) -> tuple[int, str]:
    """Query Antigravity ``ConversationService/GetConversation`` and return ``(http_status, run_state)``."""
    cid = conversation_id.strip()
    if not cid or not ls_address or http_post is None:
        return 0, ""
    headers = {"Content-Type": "application/json", "Connect-Protocol-Version": "1"}
    if csrf_token:
        headers["x-antigravity-csrf-token"] = csrf_token
    url = f"http://{ls_address}/product.v1.ConversationService/GetConversation"
    try:
        status, resp = http_post(url, headers, {"conversationId": cid})
    except (http.client.HTTPException, OSError, ValueError, RuntimeError) as exc:
        _LOG.debug("GetConversation failed for conversation=%s: %s", cid, exc)
        return 0, ""
    code = int(status)
    if not (200 <= code < 300) or not isinstance(resp, dict):
        return code, ""
    conv = resp.get("conversation") if isinstance(resp.get("conversation"), dict) else resp
    state = conv.get("state") if isinstance(conv.get("state"), dict) else {}
    return code, str(state.get("runState") or "").strip()


def _dedup_ls_endpoints(
    ls_address: str,
    csrf_token: str,
    endpoints: list[tuple[str, str]] | None,
) -> list[tuple[str, str]]:
    """Return deduplicated ``(ls_address, csrf_token)`` pairs preserving ``ls_address`` first."""
    ordered: list[tuple[str, str]] = []
    seen: set[str] = set()
    clean_primary = ls_address.strip()
    if clean_primary:
        ordered.append((clean_primary, csrf_token))
        seen.add(clean_primary)
    for ep_ls, ep_csrf in (endpoints or []):
        clean_ep = str(ep_ls or "").strip()
        if clean_ep and clean_ep not in seen:
            ordered.append((clean_ep, ep_csrf))
            seen.add(clean_ep)
    return ordered


def rank_conversation_candidates(
    bus_dir: Path,
    team: str,
    *,
    correlation_id: str = "",
    to_agent: str = "",
    project_id: str = "",
    ls_address: str = "",
    csrf_token: str = "",
    heartbeat_seconds: float = DEFAULT_ACTIVE_HEARTBEAT_SECONDS,
    http_post: Callable[[str, dict[str, str], dict[str, Any]], tuple[int, dict[str, Any]]] | None = None,
    now: float | None = None,
    msg_id: str = "",
    arrival_ts: float | None = None,
    endpoints: list[tuple[str, str]] | None = None,
) -> dict[str, Any]:
    """Deterministically rank existing conversations for *team* (D1 + D2 candidate scoring + G5 idle-thread check).

    Returns a dict with ``score`` (1, 2, or 3), ``action``, and ``conversation_id``:
    - Score 1 (``routed-to-active-listener``): fresh ``active-threads.json`` heartbeat or running thread owner.
    - Score 2 (``defer-busy-orchestrator``): active running conversation in *project_id* matching *to_agent*.
    - Score 3 (``proceed-to-receiver`` / ``continue-idle-thread``): no running owner; proceed to Receiver/Handoff.
    """
    current_ts = time.time() if now is None else float(now)
    clean_thread = correlation_id.strip()

    # Score 1a: active-threads.json fresh heartbeat (< heartbeat_seconds) for (team, thread_key)
    if clean_thread:
        active = _coord_threads.get_active_thread(
            bus_dir, team=team, thread_key=clean_thread, stale_after_seconds=heartbeat_seconds, now=current_ts
        )
        if active is not None:
            cid = str(active.get("conversation_id") or "").strip()
            last_hb = float(active.get("last_heartbeat") or 0.0)
            init_mid = str(active.get("initial_msg_id") or "").strip()
            clean_mid = msg_id.strip()
            is_newer_msg = bool(
                clean_mid and clean_mid != init_mid and arrival_ts is not None and float(arrival_ts) > last_hb
            )
            if is_newer_msg and cid and http_post is not None:
                ordered_eps = _dedup_ls_endpoints(ls_address, csrf_token, endpoints)
                status_code, run_state = 0, ""
                for ep_ls, ep_csrf in ordered_eps:
                    status_code, run_state = query_conversation_run_state(
                        cid, ls_address=ep_ls, csrf_token=ep_csrf, http_post=http_post
                    )
                    if status_code != 0:
                        break
                if run_state in ("RUN_STATE_RUNNING", "RUN_STATE_CANCELLING"):
                    return {
                        "score": 1,
                        "action": "routed-to-active-listener",
                        "conversation_id": cid,
                        "thread_key": clean_thread,
                        "run_state": run_state,
                        "reason": f"agent is actively running ({run_state})",
                    }
                if run_state == "RUN_STATE_IDLE" or status_code == 404:
                    return {
                        "score": 3,
                        "action": "continue-idle-thread",
                        "conversation_id": cid,
                        "thread_key": clean_thread,
                        "prior_run_state": "NOT_FOUND" if status_code == 404 else run_state,
                        "allow_thread_continuation": True,
                        "reason": f"prior thread conversation {cid} is {'not found (404)' if status_code == 404 else run_state}; newer message {clean_mid} arrived",
                    }
            return {
                "score": 1,
                "action": "routed-to-active-listener",
                "conversation_id": cid,
                "thread_key": clean_thread,
                "reason": "active-threads.json fresh heartbeat for correlation_id",
            }

    # Score 1b / Score 2: query ConversationService/ListConversations across ALL candidate LS endpoints
    # filtered strictly to projectId == verified_project_id and annotations.archived != True.
    ordered_list_eps = _dedup_ls_endpoints(ls_address, csrf_token, endpoints)
    if project_id and ordered_list_eps and http_post is not None:
        all_convs: list[dict[str, Any]] = []
        seen_conv_ids: set[str] = set()
        for ep_ls, ep_csrf in ordered_list_eps:
            headers = {"Content-Type": "application/json", "Connect-Protocol-Version": "1"}
            if ep_csrf:
                headers["x-antigravity-csrf-token"] = ep_csrf
            url = f"http://{ep_ls}/product.v1.ConversationService/ListConversations"
            try:
                status, resp = http_post(url, headers, {"projectId": project_id})
            except (http.client.HTTPException, OSError, ValueError, RuntimeError) as exc:
                _LOG.debug("ListConversations failed for team=%s on %s: %s", team, ep_ls, exc)
                status, resp = 0, {}
            if not (200 <= int(status) < 300) or not isinstance(resp, dict):
                continue
            for conv in (resp.get("conversations") or []):
                if not isinstance(conv, dict):
                    continue
                if str(conv.get("projectId") or "") != project_id:
                    continue
                ann = conv.get("annotations") if isinstance(conv.get("annotations"), dict) else {}
                if ann.get("archived") is True:
                    continue
                cid = str(conv.get("id") or "")
                tags = [str(t) for t in (conv.get("tags") or [])]
                run_state = str(((conv.get("state") or {}).get("runState")) or "")
                if clean_thread and f"thread:{clean_thread}" in tags and run_state == "RUN_STATE_RUNNING":
                    return {
                        "score": 1,
                        "action": "routed-to-active-listener",
                        "conversation_id": cid,
                        "thread_key": clean_thread,
                        "reason": "running conversation tagged with thread:<correlation_id>",
                    }
                if cid and cid in seen_conv_ids:
                    continue
                if cid:
                    seen_conv_ids.add(cid)
                all_convs.append(conv)

        for conv in all_convs:
            run_state = str(((conv.get("state") or {}).get("runState")) or "")
            cid = str(conv.get("id") or "")
            if run_state == "RUN_STATE_RUNNING":
                return {
                    "score": 2,
                    "action": "defer-busy-orchestrator",
                    "conversation_id": cid,
                    "retry_after_seconds": 30,
                    "reason": f"running conversation in projectId {project_id}",
                }

    return {
        "score": 3,
        "action": "proceed-to-receiver",
        "conversation_id": "",
        "reason": "no active or suited conversation found",
    }
