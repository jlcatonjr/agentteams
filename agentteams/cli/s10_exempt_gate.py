"""s10_exempt_gate.py — the Rule 15 gate for Rule S-10's local interdependent-repository carve-out.

The brief key ``s10_cooldown_exempt_repos`` lifts the 14-day package-release cooldown for the project's own
repositories (Jim's ruling, 2026-11-03). Listing a repository there relaxes a security rule, so a brief edit alone must
not do it (@security, 2026-11-03): the render shows only the repositories this gate authorizes, and never reads the
raw brief value (``render`` falls back to "none" when the gate did not run, e.g. on a convert or interop path).

Each listed repository is the action ``s10-cooldown-exempt:<owner/name>``, a constraint-relaxing effect. Modelled on
:mod:`agentteams.cli.sandbox_relaxation_gate`, whose decision-binding and re-verification helpers it reuses:

* **Governed workspace** (``enforce_decision_signing``, read from disk): a repository is authorized when an active
  exception in the registry covers it and is still bound to a decision row that re-verifies (approved author, the
  operator's Ed25519 signature, lineage, hash chain), or when a new decision row (not a waiver) has ``scope`` and
  ``effect_relaxes`` equal to the action exactly, classifies as an operator-signed exception, and clears the
  destructive-action gate with no unretracted HALT on the action or the whole family. A new one is consumed and
  registered under the aggregate cap with a :data:`S10_EXEMPT_TTL_DAYS` sunset. Anything else is left out of the
  rendered rule, with a notice naming the row to record; the render itself goes ahead (fail-closed for the
  relaxation, never for the team).
* **Ungoverned workspace:** every valid listed repository renders, with a notice, as sandbox relaxations do there.
* **Native surfaces** (``.claude/agents``, ``.goose/recipes``, ``.codex/agents``, ...): the carve-out is a project-wide
  policy, so a surface authorizes against the project's canonical ``.github/agents`` (:func:`governance_team_dir`)
  when that is governed. All surfaces then share one decision row, one consumption and one registered exception.
  A HALT in the surface's own log still removes the repository there (C-2: HALTs are a union). The surfaces share
  the canonical registry; their renders are serialized by the per-checkout update lock (:mod:`agentteams.update_lock`,
  which ``generate`` holds around this gate), outside that lock's documented fail-open cases. That lock is keyed on
  the run's project root, this gate's root on the output path: a custom ``--output`` into another checkout takes a
  different lock (a concurrent-write window, not a bypass: every write still passes every check).

**First-party toolchain group (v1.1.2):** in a governed workspace the operator-signed
``.agentteams/toolchain-group.json`` (:mod:`agentteams.cli.toolchain_group`) authorizes its repositories with no
per-repository row, no sunset and no cap slot. The rendered set is that group joined with any repository a legacy
per-repository row still covers (the migration window); once the group verifies, no NEW per-repository row is
consumed. The brief list is then only a hint, with a notice when it names a repository the signed group lacks.
Ungoverned workspaces keep the brief-alone path (operator ruling T3).

Rule 12, named: the ungoverned case trusts the brief, as every ungoverned relaxation does; and a refusal drops the
repository silently from the rule's text except for the notice, so the cooldown then applies to it (over-tightening).
The canonical redirect is derived from the output path alone (never a brief field such as ``existing_project_path``),
is taken only when the canonical dir is a real directory inside the project and is governed, and never drops a HALT
recorded in the surface's own log.

Stdlib only.
"""

from __future__ import annotations

import os
import stat
import sys
from datetime import UTC, datetime
from pathlib import Path

from agentteams.cli import governance_redirect, security_gate, toolchain_group
from agentteams.cli.clearance_binding import EXTRA_TEAM_DIRS, canonical_team_dirs, lstat_or_none
from agentteams.cli.decision_log import _enforce_decision_signing
from agentteams.cli.effect_classifier import EffectClassifierError, requires_operator_signature
from agentteams.cli.exception_registry import (
    ExceptionRegistryError,
    active_relaxing_exceptions,
    assert_within_aggregate_cap,
    entries_for,
    register_exception,
    retire_exception,
)
from agentteams.cli.sandbox_relaxation_gate import (
    _decision_binding,
    _signed_lapse_reason,
    _signed_sunset,
    _split,
    _unbound_reason,
)
from agentteams.frameworks._sandbox_emit import team_agents_dir
from agentteams.manifest_format import _REPO_ID_RE
from agentteams.prompt_roots import TEAM_AGENT_GLOBS, team_project_root

#: The action family; an action id is ``s10-cooldown-exempt:<owner/name>`` (lowercased).
S10_EXEMPT_KIND = "s10-cooldown-exempt"

#: The sunset of a registered exemption (Rule 15(d)); a later render re-checks it and drops it once it lapses.
S10_EXEMPT_TTL_DAYS = 90

#: The project's canonical team dir, whose decisions log holds the operator's signed policy rows.
CANONICAL_TEAM_DIR = team_agents_dir("copilot")

#: Team dirs outside :data:`~agentteams.prompt_roots.TEAM_AGENT_GLOBS` (not prompt roots): Antigravity, agents-md, wasm.
_OTHER_TEAM_DIRS: tuple[str, ...] = EXTRA_TEAM_DIRS


def _project_root_of(team_dir: Path) -> Path | None:
    """The project root *team_dir* sits in, from its own path alone (None for a non-default layout)."""
    split = team_project_root(team_dir)
    if split is not None:
        return split[0].resolve()
    resolved = team_dir.resolve()
    for sub in _OTHER_TEAM_DIRS:
        if resolved.as_posix().endswith("/" + sub):
            return resolved.parents[sub.count("/")]
    return None


def governance_team_dir(team_dir: Path) -> Path:
    """The team dir whose decisions log and registry authorize the carve-out for *team_dir*.

    A native surface's own log carries none of the signed policy rows (their lineage lives in the canonical log), so
    it authorizes against ``<project>/.github/agents`` when that dir is a real directory inside the project and is
    governed (with or without a log yet: a governed canonical dir with no row authorizes nothing, fail-closed). The
    project root comes from *team_dir*'s own path, never from the brief.

    Args:
        team_dir: This run's agents dir.

    Returns:
        The canonical team dir, or *team_dir* itself (non-default layout, the canonical dir, or no governed one).

    Raises:
        RuntimeError: The canonical dir, or its signing switch, can't be read (fail-closed).
    """
    root = _project_root_of(team_dir)
    if root is None:
        return team_dir
    canonical = root / CANONICAL_TEAM_DIR
    if not _is_dir_strict(canonical, "canonical team dir"):
        return team_dir
    links = [lstat_or_none(p, "team dir") for p in (root / ".github", canonical)]
    if None in links:  # removed between the two stats
        raise RuntimeError(f"canonical team dir '{canonical}' vanished while it was checked; refusing (fail-closed)")
    if any(stat.S_ISLNK(st.st_mode) for st in links) or not canonical.resolve().is_relative_to(root):
        return team_dir
    redirected = governance_redirect.resolve_governance_redirect(root, canonical)
    if redirected is not None:
        return redirected
    if canonical.resolve() == team_dir.resolve():
        return team_dir
    return canonical if _enforce_decision_signing(canonical) else team_dir


def action_for(repo: str) -> str:
    """The gate action id for *repo* (``owner/name``)."""
    return f"{S10_EXEMPT_KIND}:{repo.lower()}"


def _shape(action: str) -> str:
    return (f"record a PASS row signed with the operator's Ed25519 key (--sign-decision): action_reviewed={action}, "
            f"scope={action}, effect_relaxes={action}, derives_from=<a recorded decision id>")


def _check_new(team_dir: Path, action: str) -> dict[str, str]:
    """Every check for a new decision row, consuming nothing; return the row (raises RuntimeError on refusal)."""
    if security_gate._latest_security_waiver(team_dir, action=action) is not None:
        raise RuntimeError(f"a waiver cannot authorize '{action}'")
    row = security_gate._latest_security_decision(team_dir, action=action)
    if row is None:
        raise RuntimeError("the decisions log has no unconsumed decision for it")
    if (row.get("scope") or "").strip().lower() != action:
        raise RuntimeError(f"the decision must carry scope={action} exactly")
    relaxed, granted = _split(row.get("effect_relaxes") or ""), _split(row.get("effect_grants") or "")
    if relaxed != {action} or granted:
        raise RuntimeError(f"the decision must carry effect_relaxes={action} exactly and no effect_grants")
    try:
        exception = requires_operator_signature(row, kind="decision")
    except EffectClassifierError as exc:
        raise RuntimeError(f"the decision is inconsistent: {exc}") from exc
    if not exception:  # unreachable while effect_relaxes classifies as relaxing; fail closed if that ever drifts
        raise RuntimeError("the decision does not classify as an operator-signed exception")
    exempt_action, exempt_family = action, S10_EXEMPT_KIND
    security_gate._assert_no_unretracted_halt(team_dir, action=exempt_family)   # the family (C-2)
    security_gate._assert_destructive_action_allowed(team_dir, action=exempt_action, consume=False)
    # #616 over the family too: a retracted HALT on a sibling repository voids this older row as well.
    security_gate._assert_newest_clearance_not_void(team_dir, action=exempt_action, also=(exempt_family,))
    root = _project_root_of(team_dir)
    if root is not None:
        row_digest = (row.get("row_hash") or row.get("text_digest") or "").strip()
        governance_redirect.assert_not_consumed_elsewhere(root, exempt_action, row_digest)
    return row


class CarryOverError(RuntimeError):
    """A registered exemption did not carry over; ``env`` is True when the cause is a missing Ed25519 backend."""

    def __init__(self, message: str, *, env: bool = False) -> None:
        super().__init__(message)
        self.env = env


def _authorize_one(team_dir: Path, repo: str, *, consume: bool, now: datetime,
                   halt_dirs: tuple[Path, ...] = (), allow_new: bool = True) -> None:
    """Authorize *repo* or raise (RuntimeError, ExceptionRegistryError, OSError or ValueError).

    *halt_dirs* are further team dirs whose HALTs also bind (the surface's own dir when *team_dir* is canonical).
    With *allow_new* False (the signed toolchain group verified) only a registered exemption carries over; no new
    row is consumed. When a registered exemption fails to carry over, the refusal names why (agentteams#476), as a
    :class:`CarryOverError` whose ``env`` flag marks a missing Ed25519 backend.
    """
    action = action_for(repo)
    exempt_action, exempt_family = action, S10_EXEMPT_KIND
    # C-2 first, before any carry-over: a HALT recorded after registration removes the repository at once.
    for halt_dir in (team_dir, *halt_dirs):
        security_gate._assert_no_unretracted_halt(halt_dir, action=exempt_family)
        security_gate._assert_no_unretracted_halt(halt_dir, action=exempt_action)
    entries = entries_for(team_dir, action)
    active = active_relaxing_exceptions({"exceptions": entries}, now=now)
    reasons: list[str] = []
    for entry in active:
        reason = _unbound_reason(team_dir, entry, now=now, ttl_days=S10_EXEMPT_TTL_DAYS)
        if reason is None:
            return
        reasons.append(f"registered exemption {entry.get('id')} did not carry over: it {reason}")
    lapsed = [str(e.get("id")) for e in entries if (e.get("status") or "active").strip().lower() == "active"]
    try:
        if not allow_new:
            raise RuntimeError("the signed toolchain group replaces new per-repository rows")
        row = _check_new(team_dir, action)
    except RuntimeError as exc:
        if not reasons:
            raise
        env = any("'signing' extra" in r for r in reasons)
        raise CarryOverError("; ".join(reasons) + f" (and no new row: {exc})", env=env) from exc
    stale = _signed_lapse_reason(row, now, S10_EXEMPT_TTL_DAYS)   # no fresh sunset for a stale row (#595)
    if stale is not None:
        raise RuntimeError(f"the newest decision {stale}; the operator re-signs it")
    assert_within_aggregate_cap(team_dir, adding=1, now=now, retiring=lapsed)
    root = _project_root_of(team_dir)
    if root is not None:
        governance_redirect.assert_cross_surface_cap(root, team_dir, now=now, retiring=lapsed)
    if not consume:
        return
    security_gate._assert_destructive_action_allowed(team_dir, action=exempt_action, consume=True)
    entry_id = f"{action}@{(row.get('signature') or '').strip()[:16]}"
    for old_id in lapsed:
        retire_exception(team_dir, old_id, reason=f"replaced by {entry_id}")
    register_exception(team_dir, {
        "id": entry_id, "action": action, "kind": S10_EXEMPT_KIND, "scope": action, "relaxing": True,
        "effect": {"relaxes": [action]},
        "lineage": sorted(_split(row.get("derives_from") or "")),
        "issued": now.isoformat(),
        "expires": _signed_sunset(row, S10_EXEMPT_TTL_DAYS).isoformat(),
        "decision_key_id": (row.get("key_id") or "").strip(),
        "decision_sha256": _decision_binding(row),
    }, now=now)


def authorized_exempt_repos(team_dir: Path, repos: object, *, consume: bool,
                            now: datetime | None = None, allow_new: bool = True) -> list[str]:
    """Return the listed repositories the carve-out may name, printing a notice for each one left out.

    Args:
        team_dir: This run's team directory. A native surface authorizes against :func:`governance_team_dir`
            (decisions log, exception registry, signing switch); its own HALTs still bind.
        repos: The brief's ``s10_cooldown_exempt_repos`` value.
        consume: True to consume a new decision row and register its exception; False (dry run, ``--check``)
            checks only and writes nothing.
        now: Reference time (defaults to now, UTC).
        allow_new: False once the signed toolchain group verified: only registered exemptions carry over.

    Returns:
        The authorized ``owner/name`` identifiers, in the brief's order, de-duplicated ignoring case. Invalid
        entries are dropped.

    Raises:
        RuntimeError: This run's own signing switch can't be read (fail-closed). An unreadable canonical switch, a
            per-repository refusal or an unreadable log raises nothing: it leaves the repositories out (the
            cooldown applies to them).
    """
    by_key: dict[str, str] = {}  # case-folded: GitHub treats Foo/Bar and foo/bar as one repository
    for r in repos if isinstance(repos, list) else []:
        if isinstance(r, str) and _REPO_ID_RE.fullmatch(r):
            by_key.setdefault(r.lower(), r)
    valid = list(by_key.values())
    if not valid:
        return []
    try:
        own, team_dir = team_dir, governance_team_dir(team_dir)
    except RuntimeError as exc:  # the canonical switch: not exempted, and the render goes on (never a brief-alone pass)
        print(f"  ✗  S-10 carve-out: {', '.join(valid)} NOT exempted from the cooldown (the canonical "
              f"{CANONICAL_TEAM_DIR} signing switch can't be read: {exc}).", file=sys.stderr)
        return []
    if not _enforce_decision_signing(team_dir):
        print(f"  !  S-10 COOLDOWN CARVE-OUT: {', '.join(valid)} exempted from the release cooldown by the brief alone "
              "(this workspace is not governed, so no signed decision is required).", file=sys.stderr)
        return valid
    try:
        halt_dirs = _per_repo_halt_dirs(own, team_dir)
    except RuntimeError as exc:  # a team dir that can't be stat'd could hide a HALT (C-2): not exempted
        print(f"  ✗  S-10 carve-out: {', '.join(valid)} NOT exempted from the cooldown ({exc}).", file=sys.stderr)
        return []
    when = now or datetime.now(UTC)
    kept: list[str] = []
    for repo in valid:
        try:
            _authorize_one(team_dir, repo, consume=consume, now=when, halt_dirs=halt_dirs, allow_new=allow_new)
            kept.append(repo)
        except (RuntimeError, ExceptionRegistryError, OSError, ValueError) as exc:
            if not allow_new and not isinstance(exc, CarryOverError):
                continue  # covered (or not) by the signed group; nothing registered to report
            print(f"  ✗  S-10 carve-out: {repo} is NOT exempted from the cooldown ({exc}); {_shape(action_for(repo))}",
                  file=sys.stderr)
            if isinstance(exc, CarryOverError):  # agentteams#476: a dropped registered relaxation is loud in CI
                kind = "environment" if exc.env else "carry-over"
                print(f"::error title=S-10 carve-out {kind}::{repo}: {exc}", file=sys.stderr)
    return kept


def authorize_into(manifest: dict, team_dir: Path, *, consume: bool) -> None:
    """Set ``manifest["s10_cooldown_exempt_authorized"]`` through the gate; the render reads only that key.

    Args:
        manifest: The team manifest (``s10_cooldown_exempt_repos`` from the brief).
        team_dir: The team directory.
        consume: Passed to :func:`authorized_exempt_repos`.

    Returns:
        None.

    Raises:
        RuntimeError: As :func:`authorized_exempt_repos`.
    """
    hint = manifest.get("s10_cooldown_exempt_repos")
    group = _signed_group(manifest, team_dir, consume=consume)
    legacy = authorized_exempt_repos(team_dir, hint, consume=consume, allow_new=group is None)
    merged: dict[str, str] = {}
    for repo in [*(group or []), *legacy]:
        merged.setdefault(repo.lower(), repo)
    if group is not None and isinstance(hint, list):
        extra = [r for r in hint if isinstance(r, str) and r.lower() not in merged]
        if extra:
            print(f"  !  S-10 toolchain group: the brief also lists {', '.join(extra)}, which the signed "
                  f"{toolchain_group.GROUP_FILE_REL} does not; the brief alone exempts nothing here.", file=sys.stderr)
    manifest["s10_cooldown_exempt_authorized"] = list(merged.values())


def _is_dir_strict(path: Path, what: str) -> bool:
    """Whether *path* is a dir, a symlink to one counting; False only when nothing is there.

    Not ``Path.is_dir()``: from Python 3.14 it returns False on *any* OSError, so a team dir that cannot be stat'd
    would read as absent and its HALTs would vanish (IM-da review of #593, the #588 class).

    Raises:
        RuntimeError: *path* exists but cannot be stat'd, or is a symlink whose target is missing or cannot be
            stat'd (its HALTs could not be read, C-2).
    """
    st = lstat_or_none(path, what)
    if st is None:
        return False
    if stat.S_ISLNK(st.st_mode):
        try:
            st = os.stat(path)
        except OSError as exc:
            raise RuntimeError(f"{what} '{path}' is a symbolic link whose target cannot be read "
                               f"({exc.strerror or exc}); refusing (fail-closed)") from exc
    return stat.S_ISDIR(st.st_mode)


def _per_repo_halt_dirs(own: Path, canonical: Path) -> tuple[Path, ...]:
    """The team dirs besides *canonical* whose HALTs bind a per-repository exemption (#597, OD8).

    *own* (the rendered dir) plus every team dir of the project: the union of :func:`_surface_dirs` and
    :func:`~agentteams.cli.clearance_binding.canonical_team_dirs`, deduplicated and without *canonical*, as the
    toolchain-group path and file clearances already bind them (scanning more dirs only adds HALTs).

    Raises:
        RuntimeError: A team dir, or a symlinked one's target, cannot be stat'd (see :func:`_is_dir_strict`).
    """
    root = _project_root_of(own)
    found = [own] if root is None else [own, *_surface_dirs(root),
                                        *(root / rel for rel in canonical_team_dirs()
                                          if _is_dir_strict(root / rel, "team dir"))]
    seen = {canonical.resolve()}
    dirs: list[Path] = []
    for path in found:
        if path.resolve() not in seen:
            seen.add(path.resolve())
            dirs.append(path)
    return tuple(dirs)


def _surface_dirs(root: Path) -> tuple[Path, ...]:
    """Every team dir of the project at *root* that exists, symlinked ones included (each one's HALTs bind the
    group, C-2: following a symlink can only add HALTs, never remove one).

    Raises:
        RuntimeError: A team dir, or a symlinked one's target, cannot be stat'd (see :func:`_is_dir_strict`).
    """
    rels = (*TEAM_AGENT_GLOBS, *_OTHER_TEAM_DIRS)
    return tuple(root / rel for rel in rels if _is_dir_strict(root / rel, "team dir"))


def _signed_group(manifest: dict, team_dir: Path, *, consume: bool) -> list[str] | None:
    """The verified toolchain group for this workspace, or None (no file, ungoverned, or refused with a report).

    Governed workspaces only (ungoverned ones keep the brief-alone path, operator ruling T3). A refusal prints a
    notice and an ``::error::`` line and returns None, so the render goes on with no group.
    """
    root = _project_root_of(team_dir)
    if root is None:
        return None
    try:
        governance = governance_team_dir(team_dir)
        if not _enforce_decision_signing(governance):
            return None
    except RuntimeError:
        return None  # authorized_exempt_repos reports an unreadable switch
    surfaces: tuple[Path, ...] = ()
    try:
        surfaces = _surface_dirs(root)
        result = toolchain_group.load_group(root, governance, team_id=str(manifest.get("team_id") or ""),
                                            halt_dirs=(team_dir, *surfaces), consume=consume)
    except (RuntimeError, OSError, UnicodeDecodeError, ValueError) as exc:   # never fatal for the render
        result = toolchain_group.GroupResult(present=True, problem=f"it could not be checked ({exc})")
    if result.problem is not None:
        toolchain_group.report(result)
        return None
    if not result.present:
        return None
    return drop_halted_members(result.repos, (governance, team_dir, *surfaces))


def drop_halted_members(repos: list[str], halt_dirs: tuple[Path, ...]) -> list[str]:
    """Return the group members no unretracted ``s10-cooldown-exempt`` HALT covers, reporting each one dropped.

    C-2: a HALT on a member's per-repository exemption, or on its family, binds the group too. The HALT matcher
    over-matches on purpose (``action_ids``), so in practice either HALT drops every member, not only the one named. The render gate and
    ``--verify-toolchain-group`` share this filter. (``--verify-toolchain-pin`` never drops a pin: it only warns, #555.)

    Args:
        repos: The verified group.
        halt_dirs: Every team dir whose HALTs bind.

    Returns:
        The members kept, in order.
    """
    kept: list[str] = []
    for repo in repos:
        exc = exemption_halt(repo, halt_dirs)
        if exc is None:
            kept.append(repo)
        else:
            print(f"  ✗  S-10 toolchain group: {repo} is NOT exempted from the cooldown ({exc}).", file=sys.stderr)
            print(f"::error title=S-10 toolchain group HALT::{repo}: {exc}", file=sys.stderr)
    return kept


def exemption_halt(repo: str, halt_dirs: tuple[Path, ...]) -> Exception | None:
    """The error an unretracted HALT on *repo*'s cooldown exemption (or its family) raises in *halt_dirs*, else None.

    Args:
        repo: ``owner/name``.
        halt_dirs: Every team dir whose HALTs bind.

    Returns:
        The first refusal (a HALT, or a log that cannot be read), or None.
    """
    exempt_action, exempt_family = action_for(repo), S10_EXEMPT_KIND
    try:
        for halt_dir in dict.fromkeys(halt_dirs):
            security_gate._assert_no_unretracted_halt(halt_dir, action=exempt_family)
            security_gate._assert_no_unretracted_halt(halt_dir, action=exempt_action)
    except (RuntimeError, OSError, UnicodeDecodeError, ValueError) as exc:
        return exc
    return None


project_root_of = _project_root_of
surface_dirs = _surface_dirs


__all__ = ["CANONICAL_TEAM_DIR", "S10_EXEMPT_KIND", "S10_EXEMPT_TTL_DAYS", "action_for", "authorize_into",
           "exemption_halt", "project_root_of", "surface_dirs",
           "authorized_exempt_repos", "governance_team_dir"]
