"""auto_governance.py — Zero-token deterministic @security gate, 1-pass revision state machine, and C-4 framing.

Stdlib-only; integrity-pinned in :data:`agentteams.integrity.ENFORCEMENT_MODULES` (Track M2 A2 / F5-F8).
"""

from __future__ import annotations

import html
import os
import posixpath
import re
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Any, Callable, Iterable, Sequence

from agentteams.frameworks import _control_plane_protect as _cpp
from agentteams.write_policy import WritePrivilegePolicy

#: Protected control-plane and trust-root relative segments/paths (case-folded for APFS/HFS+ safety, F6).
PROTECTED_CONTROL_PLANE_PREFIXES: frozenset[str] = frozenset({
    _cpp.LEDGER_DIR_REL,
    _cpp.STATUS_DIR_REL,
    ".agentteams-queue",
    ".agentteams-wasm",
    ".claude",
    ".codex",
    ".goose",
    ".github/agents",
    ".github/hooks",
    ".grok",
    ".agents",
    ".git",
    "sandbox",
    "references/enforcement-integrity.json",
    "references/management-directives.log.csv",
    "references/security-decisions.log.csv",
    "references/waivers.log.csv",
    "references/carveouts.json",
    "references/agent-privilege.json",
    "authorized-managers.txt",
    "agents.md",
    "claude.md",
    "project-description.json",
    "brief.json",
})

_TAG_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_-]*$")


class Verdict(str, Enum):
    """Deterministic governance/reviewer verdict lattice; unknown inputs fail closed to FORMAT_ERROR."""

    PASS = "PASS"
    REVISE = "REVISE"
    CHALLENGE = "CHALLENGE"
    SECURITY_HALT = "SECURITY_HALT"
    FORMAT_ERROR = "FORMAT_ERROR"
    INFRA_TRUNCATED = "INFRA_TRUNCATED"

    @property
    def blocks_execution(self) -> bool:
        """Return True for every non-PASS verdict."""
        return self is not Verdict.PASS

    @property
    def is_halt(self) -> bool:
        """Return True only for terminal C-2 SECURITY_HALT."""
        return self is Verdict.SECURITY_HALT

    @classmethod
    def parse(cls, raw: object) -> "Verdict":
        """Parse an exact Verdict token, mapping invalid, lowercase, or padded inputs to FORMAT_ERROR."""
        if not isinstance(raw, str):
            return cls.FORMAT_ERROR
        try:
            return cls(raw)
        except ValueError:
            return cls.FORMAT_ERROR


@dataclass(frozen=True)
class GateDecision:
    """Deterministic result from :class:`DeterministicSecurityGate`."""

    verdict: str  # "PASS" | "HALT"
    reasons: tuple[str, ...] = ()
    checked_steps: int = 0

    @property
    def ok(self) -> bool:
        return self.verdict == "PASS"


@dataclass(frozen=True)
class RevisionOutcome:
    """Result from :func:`evaluate_subplan_with_single_revision` (1-pass revision state machine, F7)."""

    approved: bool
    verdict: str  # "PASS" | "HALT" | "ABORTED"
    steps_to_execute: tuple[dict[str, Any], ...]
    revision_used: bool
    reasons: tuple[str, ...] = ()


def normalize_and_check_path(
    raw_path: Any,
    *,
    scratch_root: Path | None = None,
    workspace_root: Path | None = None,
    extra_protected: Iterable[str] = (),
) -> tuple[bool, str]:
    """Validate and canonicalize a candidate write/access path against control-plane & traversal hazards (F6)."""
    if not isinstance(raw_path, str) or not raw_path.strip():
        return False, "empty_or_nonstring_path"
    if "\x00" in raw_path:
        return False, "nul_byte_in_path"

    norm = raw_path.strip().replace("\\", "/")
    if norm.startswith("~") or norm == "~":
        return False, "home_path_forbidden"

    is_abs = norm.startswith("/") or (len(norm) >= 2 and norm[1] == ":" and norm[0].isalpha())
    parts = [p for p in norm.split("/") if p]
    if ".." in parts:
        return False, "parent_traversal_forbidden"

    if is_abs:
        if scratch_root is None:
            return False, "host_absolute_path_forbidden"
        resolved_scratch = os.path.realpath(scratch_root)
        resolved_target = os.path.realpath(raw_path)
        try:
            rel_from_scratch = Path(resolved_target).relative_to(Path(resolved_scratch)).as_posix()
        except ValueError:
            return False, "abs_path_outside_scratch_root"
        parts = [p for p in rel_from_scratch.split("/") if p and p != "."]
    else:
        collapsed = posixpath.normpath(norm)
        parts = [p for p in collapsed.split("/") if p and p != "."]
        if ".." in parts:
            return False, "parent_traversal_forbidden"

    protected = {p.casefold() for p in PROTECTED_CONTROL_PLANE_PREFIXES}
    protected.update(str(p).strip().strip("/").casefold() for p in extra_protected if str(p).strip())
    protected.add(_cpp.SUBSTRATE_FILE_REL.casefold())

    folded_rel = "/".join(p.casefold() for p in parts)
    for idx in range(len(parts)):
        prefix = "/".join(p.casefold() for p in parts[: idx + 1])
        part = parts[idx].casefold()
        if prefix in protected or part in protected:
            return False, f"protected_control_plane_path:{raw_path}"
    for prot in protected:
        if folded_rel == prot or folded_rel.startswith(prot + "/"):
            return False, f"protected_control_plane_path:{raw_path}"

    # Verify symlink targets on live filesystem roots cannot escape into protected or external paths.
    live_root = scratch_root if is_abs else (workspace_root or scratch_root)
    if live_root is not None and not is_abs:
        resolved_root = os.path.realpath(live_root)
        candidate = os.path.realpath(Path(live_root) / "/".join(parts))
        try:
            live_rel = Path(candidate).relative_to(Path(resolved_root)).as_posix()
        except ValueError:
            return False, f"symlink_escape:{raw_path}"
        live_parts = [p.casefold() for p in live_rel.split("/") if p and p != "."]
        for idx in range(len(live_parts)):
            if "/".join(live_parts[: idx + 1]) in protected or live_parts[idx] in protected:
                return False, f"symlink_protected_target:{raw_path}"

    return True, "ok"


def _step_paths(step: dict[str, Any]) -> list[Any]:
    out: list[Any] = []
    for key in ("path", "target", "dest", "destination"):
        if key in step and step[key] is not None:
            out.append(step[key])
    for key in ("paths", "targets", "expected_writes", "writes"):
        val = step.get(key)
        if isinstance(val, (list, tuple)):
            out.extend(val)
    return out


def _is_exact_reversal(prev: dict[str, Any], curr: dict[str, Any]) -> bool:
    if prev.get("inverse_of") and prev.get("inverse_of") == curr.get("id"):
        return True
    if curr.get("inverse_of") and curr.get("inverse_of") == prev.get("id"):
        return True
    if "state_before" in prev and "state_after" in prev and "state_before" in curr and "state_after" in curr:
        if prev["state_before"] == curr["state_after"] and prev["state_after"] == curr["state_before"]:
            return True
    p_src, p_dst = prev.get("from"), prev.get("to")
    c_src, c_dst = curr.get("from"), curr.get("to")
    if p_src is not None and p_dst is not None and c_src is not None and c_dst is not None:
        if (prev.get("op"), prev.get("target"), p_src, p_dst) == (curr.get("op"), curr.get("target"), c_dst, c_src):
            return True
    return False


class DeterministicSecurityGate:
    """Zero-token deterministic POLA, protected-path, sub-plan cap, and cycle gate (`F6`/`F7`)."""

    def __init__(
        self,
        policy: WritePrivilegePolicy | None = None,
        *,
        scratch_root: Path | None = None,
        workspace_root: Path | None = None,
        pola_predicate: Callable[[dict[str, Any]], bool | tuple[bool, str]] | None = None,
        extra_protected_prefixes: Iterable[str] = (),
    ) -> None:
        self.policy = policy or WritePrivilegePolicy.for_secure_sandbox("wasm", secure_auto=True)
        self.scratch_root = scratch_root
        self.workspace_root = workspace_root
        self.pola_predicate = pola_predicate
        self.extra_protected = tuple(extra_protected_prefixes)

    def evaluate_subplan(
        self,
        steps: Sequence[dict[str, Any]],
        *,
        prior_action: dict[str, Any] | None = None,
        llm_security_verdict: str | None = None,
    ) -> GateDecision:
        """Evaluate proposed sub-plan deterministically; returns ``GateDecision('PASS'|'HALT')``."""
        if llm_security_verdict == "HALT":
            return GateDecision("HALT", ("llm_security_halt",), len(steps))
        if not steps:
            return GateDecision("HALT", ("empty_subplan",), 0)
        if len(steps) > self.policy.sub_plan_max_steps:
            return GateDecision(
                "HALT",
                (f"sub_plan_max_steps_exceeded:{len(steps)}>{self.policy.sub_plan_max_steps}",),
                len(steps),
            )

        reasons: list[str] = []
        prev = prior_action
        for idx, step in enumerate(steps):
            if not isinstance(step, dict):
                reasons.append(f"step[{idx}]:non_dict")
                continue
            for cand in _step_paths(step):
                ok, why = normalize_and_check_path(
                    cand,
                    scratch_root=self.scratch_root,
                    workspace_root=self.workspace_root,
                    extra_protected=self.extra_protected,
                )
                if not ok:
                    reasons.append(f"step[{idx}]:{why}")
            if self.pola_predicate is not None:
                res = self.pola_predicate(step)
                if isinstance(res, tuple):
                    allowed, msg = bool(res[0]), str(res[1])
                else:
                    allowed, msg = bool(res), "pola_predicate_refused"
                if not allowed:
                    reasons.append(f"step[{idx}]:{msg}")
            if prev is not None and _is_exact_reversal(prev, step):
                reasons.append(f"step[{idx}]:exact_reversal_cycle")
            prev = step

        return GateDecision("HALT" if reasons else "PASS", tuple(reasons), len(steps))


def should_trigger_revision(
    *,
    security_verdict: str,
    llm_security_verdict: str | None = None,
    auditor_verdicts: Iterable[str] = (),
    mode: str = "halt-or-consensus",
) -> bool:
    """Return True if C-2 HALT fires or auditor objections meet the revision trigger (`F7`)."""
    if security_verdict == "HALT" or llm_security_verdict == "HALT":
        return True
    non_pass = sum(1 for v in auditor_verdicts if str(v).upper() != "PASS")
    if mode == "halt-or-consensus":
        return non_pass >= 2
    if mode == "any-objection":
        return non_pass >= 1
    raise ValueError(f"unsupported revision_trigger mode: {mode!r}")


def evaluate_subplan_with_single_revision(
    gate: DeterministicSecurityGate,
    initial_steps: Sequence[dict[str, Any]],
    *,
    auditor_verdicts: Iterable[str] = (),
    llm_security_verdict: str | None = None,
    prior_action: dict[str, Any] | None = None,
    revise_fn: Callable[[Sequence[dict[str, Any]], tuple[str, ...]], Sequence[dict[str, Any]]] | None = None,
    post_revision_auditors: Callable[[Sequence[dict[str, Any]]], tuple[Iterable[str], str | None]] | None = None,
) -> RevisionOutcome:
    """Enforce C-2 HALT finality + mandatory post-revision gate check + 1-revision cap with 0-action abort (`F7`)."""
    mode = gate.policy.revision_trigger
    d1 = gate.evaluate_subplan(initial_steps, prior_action=prior_action, llm_security_verdict=llm_security_verdict)
    trigger = should_trigger_revision(
        security_verdict=d1.verdict,
        llm_security_verdict=llm_security_verdict,
        auditor_verdicts=auditor_verdicts,
        mode=mode,
    )
    if not trigger:
        return RevisionOutcome(True, "PASS", tuple(initial_steps), False, ())

    if revise_fn is None:
        reasons = d1.reasons or ("consensus_revision_without_handler",)
        return RevisionOutcome(False, "ABORTED", (), False, reasons)

    revised = list(revise_fn(initial_steps, d1.reasons))
    post_auds: Iterable[str] = ()
    post_llm: str | None = None
    if post_revision_auditors is not None:
        post_auds, post_llm = post_revision_auditors(revised)

    d2 = gate.evaluate_subplan(revised, prior_action=prior_action, llm_security_verdict=post_llm)
    second_trigger = should_trigger_revision(
        security_verdict=d2.verdict,
        llm_security_verdict=post_llm,
        auditor_verdicts=post_auds,
        mode=mode,
    )
    if second_trigger:
        reasons = d2.reasons or ("post_revision_rejected",)
        return RevisionOutcome(False, "HALT" if d2.verdict == "HALT" else "ABORTED", (), True, reasons)
    return RevisionOutcome(True, "PASS", tuple(revised), True, ())


def _strip_c0_controls(text: str) -> str:
    return "".join(ch for ch in text if (ord(ch) >= 0x20 and ord(ch) != 0x7F) or ch in ("\n", "\t"))


def _truncate_utf8_bytes(text: str, max_bytes: int) -> str:
    raw = text.encode("utf-8")
    if len(raw) <= max_bytes:
        return text
    return raw[:max(0, max_bytes)].decode("utf-8", errors="ignore")


def _escape_xml_text(raw: str) -> str:
    return html.escape(raw, quote=True)


def frame_peer_inbox(
    messages: Iterable[dict[str, Any]],
    *,
    tag: str = "peer_inbox",
    max_bytes: int = 4096,
) -> str:
    """Wrap peer coordination messages as C-4 inert data, truncating raw UTF-8 before XML escaping (`F8`)."""
    if not _TAG_RE.fullmatch(tag):
        raise ValueError(f"invalid XML tag identifier: {tag!r}")
    lines = [f'<{tag} authority="tier-6-inert">']
    for msg in messages:
        if not isinstance(msg, dict):
            continue
        sender = _escape_xml_text(_truncate_utf8_bytes(_strip_c0_controls(str(msg.get("sender", ""))), 128))
        subject = _escape_xml_text(_truncate_utf8_bytes(_strip_c0_controls(str(msg.get("subject", ""))), 256))
        body = _escape_xml_text(_truncate_utf8_bytes(_strip_c0_controls(str(msg.get("body", ""))), max_bytes))
        lines.append(f'  <message sender="{sender}" subject="{subject}">{body}</message>')
    lines.append(f"</{tag}>")
    return "\n".join(lines)


def drain_tick_inbox(inbox: list[Any]) -> list[Any]:
    """Drain all messages currently in *inbox* atomically so tick-t traffic never leaks into tick t+1."""
    drained = list(inbox)
    inbox.clear()
    return drained


__all__ = [
    "PROTECTED_CONTROL_PLANE_PREFIXES",
    "Verdict",
    "GateDecision",
    "RevisionOutcome",
    "normalize_and_check_path",
    "DeterministicSecurityGate",
    "should_trigger_revision",
    "evaluate_subplan_with_single_revision",
    "frame_peer_inbox",
    "drain_tick_inbox",
]
