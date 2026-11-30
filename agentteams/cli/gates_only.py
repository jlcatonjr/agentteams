"""gates_only.py — the opt-in gates-only mode: only the operator's Ed25519-signed rows clear, and no waiver is read.

A team dir is in gates-only mode while ``references/clearance-gates-only.marker`` is there or git still tracks it.
In that mode the security gate refuses every authorizing row whose signed ``sig_scheme`` is not ed25519 (HMAC-signed
and unsigned PASS / CONDITIONAL PASS rows, and HMAC-signed or unsigned HALT-RETRACTED rows), and
``security_gate._latest_security_waiver`` returns nothing, so no waiver clears an action or stale security
intelligence. HALT rows stay honoured unsigned: a restriction needs no signature.

Turning the mode on narrows, so anyone may commit the marker; any entry at the path counts (a file, a symbolic
link, an untracked or git-ignored file). Turning it off relaxes, so it counts only once the deletion reaches the
upstream default branch: the marker is judged by the signing-governed marker's own ratchet
(:func:`agentteams.signing_switch._marker_tracked`) under its stricter
:data:`~agentteams.signing_switch.GATES_ONLY_POLICY`, asked of every repository enclosing the team dir. A marker in
the index, in HEAD, its upstream or ``origin/HEAD`` keeps the mode on; so does any commit touching the marker path
when ``origin/HEAD`` does not resolve. An entry that cannot be stat'd keeps it on, and so does any git error,
timeout or missing git wherever a ``.git`` encloses the team dir, even in a team dir that never added the marker.
Without an enclosing ``.git`` there is no ratchet: the mode follows the marker file.

HONEST LIMITS: an agent that can write ``.git`` can point ``origin/HEAD`` at a commit without the marker, or plant a
``.git/shallow`` file that cuts the marker's history; the same class of residual as the signing-governed marker.
The mode does not choose which keys verify: an Ed25519 row is verified against the team's verify-key store as
everywhere else. Outside the mode: management directives (they never clear a destructive action, lift a HALT or
change governance), a vulnscan known entry's ``decision_ref`` (the entry's own Ed25519 signature is the authority),
the sandbox ``pre-governance`` carry-over, and the gate hook's own log (audit only).

Stdlib only.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

#: The marker, relative to a team dir. Its stem is a governance target (``governance_targets``).
GATES_ONLY_MARKER = "references/clearance-gates-only.marker"


def gates_only_mode(team_dir: Path) -> bool:
    """Whether *team_dir* is in gates-only mode (fail-closed).

    Args:
        team_dir: The team dir a gate reads.

    Returns:
        True when the marker path holds any entry or cannot be stat'd, or any repository enclosing *team_dir*
        still tracks the marker (see the module docstring); False otherwise.
    """
    from agentteams.cli.clearance_binding import _git_roots, lstat_or_none
    from agentteams.signing_switch import GATES_ONLY_POLICY, _marker_tracked

    team_dir = Path(team_dir)
    try:  # an entry that cannot be stat'd, or a repository walk that cannot read a directory, keeps the mode on
        if lstat_or_none(team_dir / GATES_ONLY_MARKER, "gates-only marker") is not None:
            return True
        roots = _git_roots(team_dir)
    except RuntimeError:
        return True
    if not roots:
        return False  # no enclosing .git: no ratchet, the marker file alone decides
    if _marker_tracked(team_dir, GATES_ONLY_MARKER, policy=GATES_ONLY_POLICY):
        return True
    starts = (Path(os.path.abspath(team_dir)), team_dir.resolve())
    for root in roots:  # a repository planted inside the project must not hide the one that tracks the marker
        start = next((s for s in starts if s.is_relative_to(root)), None)
        if start is not None and _marker_tracked(root, (start.relative_to(root) / GATES_ONLY_MARKER).as_posix(),
                                                 policy=GATES_ONLY_POLICY):
            return True
    return False


def waivers_disabled(team_dir: Path) -> bool:
    """Whether the waiver lookup is off for *team_dir* (gates-only mode); says so on stderr when it is.

    Args:
        team_dir: The team dir whose ``security-waivers.log.csv`` would be read.

    Returns:
        True in gates-only mode.
    """
    if not gates_only_mode(team_dir):
        return False
    print(f"security gate: {team_dir} is a gates-only team dir ({GATES_ONLY_MARKER}): only operator Ed25519-signed "
          "rows clear; waivers are not read", file=sys.stderr)
    return True


def mark_waivers_not_consulted(team_dir: Path, report: list[dict[str, str]]) -> list[dict[str, str]]:
    """Mark each ``verify_waivers`` row ``consulted: no`` in a gates-only team dir (its validity is unchanged).

    Args:
        team_dir: The team dir the waiver log was read from.
        report: The rows ``security_gate.verify_waivers`` built.

    Returns:
        *report*, each row given a ``consulted`` key (``"no"`` in gates-only mode, else ``"yes"``).
    """
    consulted = "no" if report and gates_only_mode(team_dir) else "yes"
    return [{**row, "consulted": consulted} for row in report]


def assert_operator_signed(row: dict[str, str], *, output_dir: Path, action: str) -> None:
    """Refuse an authorizing *row* that is not Ed25519-signed when *output_dir* is in gates-only mode.

    Only the scheme is checked here; an ed25519 row is then verified by the gate's ordinary Ed25519 path.

    Args:
        row: The authorizing decision row (PASS, CONDITIONAL PASS or HALT-RETRACTED).
        output_dir: The team dir the row is read from.
        action: The action the row would authorize, for the message.

    Raises:
        RuntimeError: The dir is in gates-only mode and the row's ``sig_scheme`` is not ed25519.
    """
    from agentteams.cli.signed_ledger import SIG_SCHEME_ED25519

    scheme = (row.get("sig_scheme") or "").strip().lower()
    if scheme == SIG_SCHEME_ED25519 or not gates_only_mode(output_dir):
        return
    raise RuntimeError(
        f"decision authorizing '{action}' is {scheme + '-signed' if scheme else 'not Ed25519-signed'}, but this is "
        f"a gates-only team dir ({GATES_ONLY_MARKER}): only an operator Ed25519-signed row may authorize (fail-closed)"
    )


__all__ = ["GATES_ONLY_MARKER", "assert_operator_signed", "gates_only_mode", "mark_waivers_not_consulted",
           "waivers_disabled"]
