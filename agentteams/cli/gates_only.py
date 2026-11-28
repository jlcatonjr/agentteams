"""gates_only.py — the opt-in gates-only mode: only the operator's Ed25519-signed rows clear, and no waiver is read.

A team dir is in gates-only mode while ``references/clearance-gates-only.marker`` is there or git still tracks it.
In that mode the security gate refuses every authorizing row whose signed ``sig_scheme`` is not ed25519 (HMAC-signed
and unsigned PASS / CONDITIONAL PASS rows, and HMAC-signed or unsigned HALT-RETRACTED rows), and
``security_gate._latest_security_waiver`` returns nothing, so no waiver clears an action or stale security
intelligence. HALT rows stay honoured unsigned: a restriction needs no signature.

Turning the mode on narrows, so anyone may commit the marker; any entry at the path counts (a file, a symbolic
link, an untracked or git-ignored file). Turning it off relaxes, so it counts only once the deletion reaches the
upstream default branch: the marker is judged by the signing-governed marker's own ratchet
(:func:`agentteams.signing_switch._marker_tracked`), asked of every repository enclosing the team dir. A marker in
the index, in HEAD, its upstream or ``origin/HEAD`` keeps the mode on; so does any commit touching the marker path
when ``origin/HEAD`` does not resolve. An entry that cannot be stat'd, or a git that hangs, keeps it on.

HONEST LIMITS: an agent that can write ``.git`` can point ``origin/HEAD`` at a commit without the marker, the same
residual as the signing-governed marker. The mode does not choose which keys verify: an Ed25519 row is verified
against the team's verify-key store as everywhere else.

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
    from agentteams.signing_switch import _marker_tracked

    team_dir = Path(team_dir)
    keywords = {"nested_governs": False, "unresolved_default_governs": True}
    try:  # an entry that cannot be stat'd, or a repository walk that cannot read a directory, keeps the mode on
        if lstat_or_none(team_dir / GATES_ONLY_MARKER, "gates-only marker") is not None:
            return True
        if _marker_tracked(team_dir, GATES_ONLY_MARKER, **keywords):
            return True
        roots = _git_roots(team_dir)
    except RuntimeError:
        return True
    starts = (Path(os.path.abspath(team_dir)), team_dir.resolve())
    for root in roots:  # a repository planted inside the project must not hide the one that tracks the marker
        start = next((s for s in starts if s.is_relative_to(root)), None)
        if start is not None and _marker_tracked(root, (start.relative_to(root) / GATES_ONLY_MARKER).as_posix(),
                                                 **keywords):
            return True
    return False


def waivers_disabled(team_dir: Path) -> bool:
    """Whether the waiver lookup is off for *team_dir* (gates-only mode); says so on stderr when a waiver log exists.

    Args:
        team_dir: The team dir whose ``security-waivers.log.csv`` would be read.

    Returns:
        True in gates-only mode.
    """
    if not gates_only_mode(team_dir):
        return False
    if os.path.lexists(Path(team_dir) / "references" / "security-waivers.log.csv"):
        print(f"security gate: waivers are not consulted in a gates-only team dir ({GATES_ONLY_MARKER})",
              file=sys.stderr)
    return True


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


__all__ = ["GATES_ONLY_MARKER", "assert_operator_signed", "gates_only_mode", "waivers_disabled"]
