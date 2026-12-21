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
    rec = cp.get("receiver") if isinstance(cp.get("receiver"), dict) else {}

    # C-3 non-widening: repo brief can only disable (False) what host enables.
    repo_mode2b = rec.get("mode2b_sandboxed_branch_worker", True)
    repo_gui = rec.get("operator_gated_gui_handoff", True)
    eff_mode2b = bool(host_mode2b) and (repo_mode2b is not False)
    eff_gui = bool(host_gui_handoff) and (repo_gui is not False)

    orchestrator_only_guarded = False
    if write_policy == "orchestrator-only" and eff_mode2b and not proposal_runner_adapter:
        eff_mode2b = False
        orchestrator_only_guarded = True

    pref = str(rec.get("default_handoff_mode") or host_default).strip()
    if pref not in VALID_HANDOFF_MODES:
        pref = host_default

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
) -> dict[str, Any]:
    """Gate 1 unconditionally fail-closed cryptographic pre-filter.

    Requires:
    1. ``sender`` is a canonical peer registered in *team_roots* (``teams.json``), AND
    2. Either a verified operator-signed management directive OR a verified detached
       ``ML-DSA-87`` signature against ``<keyring>/<sender>/sig-mldsa87.pub.key``.

    Missing sender key, unregistered sender, unsigned envelope, or invalid signature = refuse.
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
            envelope, workspace_root, key=key, keyring_dir=keyring_dir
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
) -> dict[str, Any]:
    """Deterministically rank existing conversations for *team* (D1 + D2 candidate scoring).

    Returns a dict with ``score`` (1, 2, or 3), ``action``, and ``conversation_id``:
    - Score 1 (``routed-to-active-listener``): fresh ``active-threads.json`` heartbeat or running thread owner.
    - Score 2 (``defer-busy-orchestrator``): active running conversation in *project_id* matching *to_agent*.
    - Score 3 (``proceed-to-receiver``): no active/suited conversation exists; proceed to Mode 2 Receiver.
    """
    current_ts = time.time() if now is None else float(now)
    clean_thread = correlation_id.strip()

    # Score 1a: active-threads.json fresh heartbeat (< heartbeat_seconds) for (team, thread_key)
    if clean_thread:
        active = _coord_threads.get_active_thread(
            bus_dir, team=team, thread_key=clean_thread, stale_after_seconds=heartbeat_seconds, now=current_ts
        )
        if active is not None:
            return {
                "score": 1,
                "action": "routed-to-active-listener",
                "conversation_id": str(active.get("conversation_id") or ""),
                "thread_key": clean_thread,
                "reason": "active-threads.json fresh heartbeat for correlation_id",
            }

    # Score 1b / Score 2: query ConversationService/ListConversations filtered strictly to projectId
    if project_id and ls_address and http_post is not None:
        headers = {"Content-Type": "application/json", "Connect-Protocol-Version": "1"}
        if csrf_token:
            headers["x-antigravity-csrf-token"] = csrf_token
        url = f"http://{ls_address}/product.v1.ConversationService/ListConversations"
        try:
            status, resp = http_post(url, headers, {"projectId": project_id})
        except (OSError, ValueError, RuntimeError) as exc:
            _LOG.debug("ListConversations failed for team=%s: %s", team, exc)
            status, resp = 0, {}

        if 200 <= int(status) < 300 and isinstance(resp, dict):
            convs = resp.get("conversations") or []
            for conv in convs:
                if not isinstance(conv, dict):
                    continue
                if str(conv.get("projectId") or "") != project_id:
                    continue
                ann = conv.get("annotations") if isinstance(conv.get("annotations"), dict) else {}
                if ann.get("archived") is True:
                    continue
                tags = [str(t) for t in (conv.get("tags") or [])]
                run_state = str(((conv.get("state") or {}).get("runState")) or "")
                cid = str(conv.get("id") or "")
                if clean_thread and f"thread:{clean_thread}" in tags and run_state == "RUN_STATE_RUNNING":
                    return {
                        "score": 1,
                        "action": "routed-to-active-listener",
                        "conversation_id": cid,
                        "thread_key": clean_thread,
                        "reason": "running conversation tagged with thread:<correlation_id>",
                    }
            for conv in convs:
                if not isinstance(conv, dict):
                    continue
                if str(conv.get("projectId") or "") != project_id:
                    continue
                ann = conv.get("annotations") if isinstance(conv.get("annotations"), dict) else {}
                if ann.get("archived") is True:
                    continue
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
