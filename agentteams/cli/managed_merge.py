"""managed_merge.py — the actor-bound managed-repository merge authorization and its verifier (#602, phase 1).

A managed repository may carry ``.agentteams/managed-merge-authorization.json``: one file, signed once by the
operator's Ed25519 decision key, naming the management team and its two GitHub identities (the Tier 1 App and the
dispatch credential), the managed workspaces, the base branches each may receive a managed merge into, the
release-only repositories and their release files, the required checks and the post-merge CI workflows.

``agentteams --verify-managed-merge --pr N`` runs in the managed repository's own merge workflow (phase 2 ships it),
on a checkout of the default branch. It exits 0 only when every condition holds:

* the file verifies (signature, lineage, no HALT on :data:`HALT_FAMILIES` in any surface's log, workspace binding,
  rollback guard), and the team dir is governed with decision signing on;
* the run is a ``workflow_dispatch`` of the default branch in the signed repository, started (and, on a re-run,
  re-started) by the signed dispatch identity, and the checkout is the live default-branch tip;
* the pull request qualifies under :func:`agentteams.cli.dev_merge.pr_problem` against a signed base branch; a merge
  into the default branch is allowed only for a signed release-only repository, and then never for a tagged head, a
  ``release/*`` or ``chore/release-*`` head or a change to a signed release file;
* the managed team's ``@security`` recorded a signed PASS ``managed-merge:<owner/name>:pr-<N>-<head>-<base>`` that
  names the live base, carries ``team:<managed id>`` in its signed ``scope`` and a signed ``expires_at`` at most
  :data:`MAX_PASS_LIFETIME` after its signed date (:func:`pass_row_problem`).

Nothing is spent: "single use" is the pull request's closure plus the expiry, so a retry within the PASS's lifetime
on the same head and base is allowed (W47 ruling 2). The workflow merges with ``--match-head-commit``.

The file is a governance target (stem ``managed-merge-authorization``) with no sunset and no cap slot (operator
ruling 2026-11-21, Rule 11(d): the third named exemption). Revocation: remove the file or the key, or record a HALT.
No repository is named here or in any template (ship the machinery, never a specific exception).

Stdlib only (``cryptography`` is the lazily imported ``signing`` extra).
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Callable

from agentteams.cli import dev_merge as dm
from agentteams.cli import toolchain_group as tg
from agentteams.manifest_format import _REPO_ID_RE

#: Where the signed file lives, relative to the project root.
AUTH_FILE_REL = ".agentteams/managed-merge-authorization.json"
#: The signing-domain tag: the first signed value of every authorization payload.
PURPOSE = "agentteams-managed-merge-authorization-v1"
#: The only scope an authorization may carry.
SCOPE = "managed-pr-merge"
#: The HALT family that ends the authorization (C-2).
FAMILY = "managed-merge-authorization"
#: The per-merge clearance family: ``managed-merge:<owner>/<name>:pr-<N>-<head sha>-<base sha>``.
ACTION_FAMILY = "managed-merge"
#: Every id whose HALT ends the authorization: its own two families and the integration-merge family (W47 cond. 1).
HALT_FAMILIES: tuple[str, ...] = (FAMILY, ACTION_FAMILY, dm.FAMILY)
#: The exception-registry key holding the highest sequence seen (rollback guard; advisory in CI, W47 cond. 1).
HIGH_WATER_KEY = "managed_merge_sequence"
#: The file format version.
FORMAT_VERSION = 1
#: The longest a per-merge PASS may stand: its signed ``expires_at`` minus its signed date (W47 cond. 2).
MAX_PASS_LIFETIME = timedelta(hours=24)
#: How far a PASS's signed date may run ahead of this machine's clock.
CLOCK_SKEW = timedelta(minutes=5)
#: Head branches never merged into a release-only default branch (W47 cond. 6), compared casefolded.
RELEASE_HEAD_PREFIXES: tuple[str, ...] = ("release/", "chore/release-")

_FIELDS = ("version", "scope", "purpose", "actors", "workspaces", "branches", "release_only", "release_files",
           "required_checks", "post_merge_workflows", "sequence", "key_id", "derives_from", "signature")
_MAX_LIST = 50
_LOGIN_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})(?:\[bot\])?$")
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_SHA_RE = re.compile(r"^[0-9a-f]{40}$")
_LOG_REL = "references/security-decisions.log.csv"


class ManagedMergeError(dm.DevMergeError):
    """The managed-merge authorization file is malformed or does not verify (``env``: the environment's fault)."""


@dataclass
class ManagedAuth:
    """The outcome of :func:`load_authorization`.

    Attributes:
        present: Whether the file exists.
        repo: The signed ``owner/name`` this workspace's pair names (lowercased); "" on any problem.
        team: The managed team id (without ``team:``); "" on any problem.
        branches: The signed base branches for :attr:`repo`.
        release_only: Whether :attr:`repo` is signed as releasing only from its default branch.
        release_files: The signed release files (version, changelog) a release-only default-branch merge may not change.
        required_checks: The signed check names every merged head must report as passed.
        dispatch: The signed dispatch identity (the only actor that may start the merge workflow).
        problem: Why the authorization does not apply although the file exists, else None.
        env: True when the problem is the environment (no Ed25519 backend), not the file.
        sequence: The verified file's sequence (0 when none verified).
    """

    present: bool = False
    repo: str = ""
    team: str = ""
    branches: list[str] = field(default_factory=list)
    release_only: bool = False
    release_files: list[str] = field(default_factory=list)
    required_checks: list[str] = field(default_factory=list)
    dispatch: str = ""
    problem: str | None = None
    env: bool = False
    sequence: int = 0


def signed_values(doc: dict) -> list[str]:
    """Return the ordered values the signature covers: the purpose tag, then every other field as one canonical JSON.

    One JSON value (sorted keys, no whitespace) leaves no ``|`` boundary to shift between fields, and the purpose
    first keeps the payload domain-separated from every decision, grant and other signed file.

    Args:
        doc: A structurally valid document (:func:`validate`).

    Returns:
        ``[purpose, canonical JSON of every field except purpose and signature]``.
    """
    body = {k: doc[k] for k in _FIELDS if k not in ("purpose", "signature")}
    return [str(doc["purpose"]), json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=True)]


def _names(value: object, what: str, *, empty: bool = False, item: Callable[[object], bool]) -> list:
    if not (isinstance(value, list) and (empty or value) and len(value) <= _MAX_LIST and all(item(v) for v in value)
            and len({json.dumps(v, sort_keys=True) for v in value}) == len(value)):
        raise ManagedMergeError(f"{what} must list {'0' if empty else '1'}-{_MAX_LIST} distinct, well-formed entries")
    return value


def _rel_path(value: object) -> bool:
    return (isinstance(value, str) and 0 < len(value) <= 200 and value.isprintable() and value == value.strip()
            and not value.startswith(("/", "./")) and "\\" not in value and ".." not in value.split("/"))


def _valid_check_name(value: object) -> bool:
    return isinstance(value, str) and 0 < len(value) <= 200 and value.isprintable() and value == value.strip()


def _base_branch_ok(value: object) -> bool:
    return dm.branch_refusal(value) is None or (isinstance(value, str) and value.lower() in ("main", "master"))


def _workflow_ok(value: object) -> bool:
    return (isinstance(value, dict) and set(value) == {"path", "sha256"} and _rel_path(value["path"])
            and value["path"].startswith(".github/workflows/") and value["path"].endswith((".yml", ".yaml"))
            and isinstance(value["sha256"], str) and bool(_SHA256_RE.fullmatch(value["sha256"])))


def validate(doc: object, *, signed: bool = True) -> dict:
    """Check the document's shape; return it.

    Args:
        doc: The parsed JSON.
        signed: Require a ``signature`` (False while signing).

    Returns:
        The document.

    Raises:
        ManagedMergeError: An unknown or missing field, or a value of the wrong form.
    """
    if not isinstance(doc, dict):
        raise ManagedMergeError("the file is not a JSON object")
    unknown = sorted(set(doc) - set(_FIELDS))
    missing = sorted(set(_FIELDS) - set(doc) - {"signature"})
    if unknown or missing:
        raise ManagedMergeError(f"unknown field(s): {', '.join(unknown) or 'none'}; "
                                f"missing: {', '.join(missing) or 'none'}")
    if doc["version"] != FORMAT_VERSION or doc["scope"] != SCOPE or doc["purpose"] != PURPOSE:
        raise ManagedMergeError(f"version must be {FORMAT_VERSION}, scope {SCOPE!r} and purpose {PURPOSE!r}")
    actors = doc["actors"]
    if not (isinstance(actors, dict) and set(actors) == {"team", "tier1", "dispatch"}
            and isinstance(actors["team"], str) and actors["team"].startswith("team:")
            and tg._TEAM_ID_RE.fullmatch(actors["team"][5:])
            and all(isinstance(actors[k], str) and _LOGIN_RE.fullmatch(actors[k]) for k in ("tier1", "dispatch"))):
        raise ManagedMergeError('actors must be {"team": "team:<management id>", "tier1": "<login>", '
                                '"dispatch": "<login>"}')
    if actors["tier1"].lower() == actors["dispatch"].lower():
        raise ManagedMergeError("the dispatch identity must be distinct from the Tier 1 identity (W47 rev 11)")
    ws = _names(doc["workspaces"], "workspaces", item=lambda w: (
        isinstance(w, dict) and set(w) == {"repo", "team"} and isinstance(w["repo"], str)
        and isinstance(w["team"], str) and w["repo"].startswith("repo:") and w["team"].startswith("team:")
        and bool(_REPO_ID_RE.fullmatch(w["repo"][5:])) and bool(tg._TEAM_ID_RE.fullmatch(w["team"][5:]))))
    repos = [w["repo"].lower() for w in ws]
    teams = [w["team"] for w in ws]
    if len(set(repos)) != len(repos) or len(set(teams)) != len(teams):
        raise ManagedMergeError("each repository and each team may be listed once")
    if actors["team"] in teams:
        raise ManagedMergeError("the management team cannot be a managed workspace (the PASS owner is the managed "
                                "team only, W47 ruling 2)")
    branches = doc["branches"]
    if not (isinstance(branches, dict) and sorted(k.lower() for k in branches) == sorted(repos)
            and len(branches) == len(repos)):
        raise ManagedMergeError("branches must map each workspace's repo:<owner/name> to its base branches")
    for key, names in branches.items():
        _names(names, f"branches[{key}]", item=_base_branch_ok)
    _names(doc["release_only"], "release_only", empty=True,
           item=lambda r: isinstance(r, str) and r.lower() in repos)
    _names(doc["release_files"], "release_files", empty=not doc["release_only"], item=_rel_path)
    _names(doc["required_checks"], "required_checks", item=_valid_check_name)
    _names(doc["post_merge_workflows"], "post_merge_workflows", empty=True, item=_workflow_ok)
    if len({w["path"] for w in doc["post_merge_workflows"]}) != len(doc["post_merge_workflows"]):
        raise ManagedMergeError("post_merge_workflows lists a path twice")
    parents = tg._lineage(doc) if isinstance(doc["derives_from"], str) else []
    if not parents or not all(tg._ACTION_ID_RE.fullmatch(p) for p in parents):
        raise ManagedMergeError("derives_from must name one or more recorded decision action ids (';'-separated)")
    from agentteams.cli.governance_targets import target_is_governance_root

    if any(target_is_governance_root(p) for p in parents):
        raise ManagedMergeError("derives_from names a trust-root id; the authorization cannot derive from a decision "
                                "about a trust root")
    seq = doc["sequence"]
    if not isinstance(seq, int) or isinstance(seq, bool) or seq < 1:
        raise ManagedMergeError("sequence must be a positive integer")
    if not isinstance(doc["key_id"], str) or not tg._KEY_ID_RE.fullmatch(doc["key_id"]):
        raise ManagedMergeError("key_id must be a bare key-file stem")
    if signed and not (isinstance(doc.get("signature"), str) and re.fullmatch(r"[0-9a-f]{128}", doc["signature"])):
        raise ManagedMergeError("the file is not signed (no 128-hex Ed25519 signature)")
    return doc


def read_document(project_root: Path, *, signed: bool = True) -> dict | None:
    """Read and validate ``<project_root>/.agentteams/managed-merge-authorization.json``; None when absent.

    Args:
        project_root: The project root.
        signed: Passed to :func:`validate`.

    Returns:
        The document, or None when the file does not exist.

    Raises:
        ManagedMergeError: Unreadable, a symlink, not JSON, or malformed.
    """
    path = project_root / AUTH_FILE_REL
    if not path.exists() and not path.is_symlink():
        return None
    if path.is_symlink() or not path.is_file():
        raise ManagedMergeError(f"{AUTH_FILE_REL} is not a regular file")
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ManagedMergeError(f"{AUTH_FILE_REL} cannot be read: {exc}") from exc
    return validate(doc, signed=signed)


def verify_signature(doc: dict, governance_dir: Path) -> None:
    """Verify the document's signature against the verify-key store of the checked-out team dir.

    Args:
        doc: A validated, signed document.
        governance_dir: The team dir holding ``references/authorized-verify-keys`` (the default branch's, in CI).

    Raises:
        ManagedMergeError: No Ed25519 backend (``env=True``; W47 cond. 3), no such key, or a bad signature.
    """
    from agentteams.cli import decision_log as dl
    from agentteams.cli import signed_ledger as sl

    if not tg.backend_available():
        raise ManagedMergeError("the Ed25519 backend (the 'signing' extra, cryptography) is not installed here, so "
                                "the signed authorization cannot be verified", env=True)
    try:
        public_pem = dl._load_verify_key(governance_dir, doc["key_id"], signature=doc["signature"])
        ok = sl.ed25519_verify(public_pem, signed_values(doc), doc["signature"])
    except RuntimeError as exc:
        raise ManagedMergeError(str(exc)) from exc
    if not ok:
        raise ManagedMergeError(f"the signature does not verify against key {doc['key_id']!r}")


def _signing_off(governance_dir: Path) -> str | None:
    from agentteams.cli.decision_log import _enforce_decision_signing
    from agentteams.cli.security_gate import decision_signing_active

    try:
        if not (_enforce_decision_signing(governance_dir) and decision_signing_active(governance_dir)):
            return ("decision signing is off in this team dir, so a managed team's PASS cannot be authenticated "
                    "(the authorization does not load; W47 cond. 2)")
    except RuntimeError as exc:
        return f"the signing switch or decisions log cannot be read ({exc})"
    return None


def load_authorization(project_root: Path, governance_dir: Path, *, team_id: str, halt_dirs: tuple[Path, ...] = (),
                       origin: str | None = None) -> ManagedAuth:
    """Verify the authorization for this managed workspace (read-only: the rollback guard is checked, not recorded).

    Args:
        project_root: The project root (where ``.agentteams/`` lives).
        governance_dir: The governed team dir (verify keys, exception registry, decisions log).
        team_id: The managed team's id (the brief's, or ``--team-id``).
        halt_dirs: Every team dir whose HALTs bind (*governance_dir* is always included).
        origin: This checkout's ``owner/name`` (default: read from the git origin).

    Returns:
        A :class:`ManagedAuth`; ``repo`` is empty whenever ``problem`` is set.
    """
    try:
        doc = read_document(project_root)
    except ManagedMergeError as exc:
        return ManagedAuth(present=True, problem=str(exc))
    if doc is None:
        return ManagedAuth()
    off = _signing_off(governance_dir)
    if off:
        return ManagedAuth(present=True, problem=off)
    try:
        verify_signature(doc, governance_dir)
    except ManagedMergeError as exc:
        return ManagedAuth(present=True, problem=str(exc), env=exc.env)
    dirs = (governance_dir, *halt_dirs)
    stopped = dm._halted(dirs, HALT_FAMILIES) or tg.lineage_problem(doc, governance_dir, dirs)
    if stopped:
        return ManagedAuth(present=True, problem=stopped)
    mine = [w["repo"] for w in doc["workspaces"] if w["team"] == f"team:{team_id}"]
    if not mine:
        return ManagedAuth(present=True, problem=(f"team:{team_id} is not listed in the signed file's workspaces; "
                                                  "adding it needs a new operator signature"))
    here = (origin if origin is not None else tg.workspace_repo(project_root)) or ""
    if here.lower() != mine[0][5:].lower():
        return ManagedAuth(present=True, problem=(f"this checkout's origin ({here or 'no GitHub origin'}) is not the "
                                                  f"signed repository for team:{team_id} ({mine[0][5:].lower()})"))
    try:
        from agentteams.cli.exception_registry import load_registry

        seen = load_registry(governance_dir).get(HIGH_WATER_KEY, 0)
        seen = seen if isinstance(seen, int) and not isinstance(seen, bool) else 0
    except (OSError, ValueError, RuntimeError) as exc:
        return ManagedAuth(present=True, problem=f"the exception registry cannot be read ({exc})")
    if doc["sequence"] < seen:
        return ManagedAuth(present=True, problem=(f"sequence {doc['sequence']} is older than sequence {seen} already "
                                                  "recorded (rollback refused)"))
    key = next(k for k in doc["branches"] if k.lower() == mine[0].lower())
    return ManagedAuth(present=True, repo=mine[0][5:].lower(), team=team_id, branches=list(doc["branches"][key]),
                       release_only=mine[0].lower() in {r.lower() for r in doc["release_only"]},
                       release_files=list(doc["release_files"]), required_checks=list(doc["required_checks"]),
                       dispatch=doc["actors"]["dispatch"], sequence=doc["sequence"])


def merge_action_id(repo: str, number: int, head_sha: str, base_sha: str) -> str:
    """Return the per-merge clearance id ``managed-merge:<owner>/<name>:pr-<N>-<head sha>-<base sha>``.

    Args:
        repo: ``owner/name``.
        number: The pull-request number.
        head_sha: The 40-hex head commit.
        base_sha: The 40-hex base-branch commit the PASS was recorded against.

    Returns:
        The lowercased action id the managed team's ``@security`` PASS must carry.

    Raises:
        ValueError: A malformed repository, number or commit.
    """
    if not (isinstance(base_sha, str) and _SHA_RE.fullmatch(base_sha.lower())):
        raise ValueError("merge_action_id needs a 40-hex base commit")
    return f"{ACTION_FAMILY}:{dm.merge_action_id(repo, number, head_sha).split(':', 1)[1]}-{base_sha.lower()}"


def pass_row_problem(row: dict[str, str], *, action: str, team: str, now: datetime | None = None) -> str | None:
    """Why the selected decision row is not the managed team's PASS for *action*, or None.

    The gate has already authenticated the row (author roster, signature, lineage) and judged its expiry; this adds
    the managed-merge conditions (W47 cond. 2): status exactly ``PASS``; author ``security``; a signed ``scope`` of
    exactly the action and ``team:<managed id>``; a signed ``expires_at`` no more than :data:`MAX_PASS_LIFETIME`
    after the row's signed date, which must carry a UTC offset and not lie in the future.

    Args:
        row: The decision row the gate selected.
        action: The exact per-merge id.
        team: The managed team's id.
        now: The reference time (default: the decision-expiry clock).

    Returns:
        A one-line reason, or None.
    """
    from agentteams.cli import decision_expiry
    from agentteams.cli.decision_authors import _decision_author

    reviewed = (row.get("action_reviewed") or row.get("decision") or "").strip().lower()
    verdict = (row.get("verdict") or row.get("status") or "").strip().upper()
    if reviewed != action or verdict != "PASS":
        return f"the newest row for {action} is {verdict or 'empty'} on {reviewed!r}, not a PASS on exactly that id"
    if _decision_author(row) != "security":
        return f"it was recorded by {_decision_author(row) or 'nobody'!r}, not the managed team's @security"
    scope = {p.strip().lower() for p in (row.get("scope") or "").split(";") if p.strip()}
    if scope != {action, f"team:{team.lower()}"}:
        return f"its signed scope must be exactly {action};team:{team} (the managed team), not {row.get('scope')!r}"
    try:
        recorded = decision_expiry.parse_deadline(row.get("date") or row.get("timestamp") or "")
        expires = decision_expiry.parse_deadline(row.get(decision_expiry.EXPIRES_AT_FIELD) or "")
    except ValueError as exc:
        return f"its signed date and expires_at must both be timestamps with a UTC offset ({exc})"
    if recorded > (now or decision_expiry._now()) + CLOCK_SKEW:
        return "its signed date lies in the future"
    if not timedelta(0) < expires - recorded <= MAX_PASS_LIFETIME:
        return f"its expires_at must fall within {MAX_PASS_LIFETIME} after its signed date"
    return None


# ---------------------------------------------------------------------------
# The run's own facts (workflow environment, checkout) and the default-branch refusals.
# ---------------------------------------------------------------------------

def actions_problem(env: Mapping[str, str], *, repo: str, default_branch: str, dispatch: str) -> str | None:
    """Why this process is not the managed repository's dispatched merge workflow, or None (W47 cond. 7).

    Args:
        env: The process environment (GitHub Actions sets these; no workflow input feeds them).
        repo: The signed ``owner/name``.
        default_branch: The live default branch, as the API reports it.
        dispatch: The signed dispatch identity.

    Returns:
        A one-line reason, or None.
    """
    if env.get("GITHUB_ACTIONS") != "true" or env.get("GITHUB_EVENT_NAME") != "workflow_dispatch":
        return "it is not a GitHub Actions workflow_dispatch run"
    if (env.get("GITHUB_REPOSITORY") or "").lower() != repo:
        return f"the run belongs to {env.get('GITHUB_REPOSITORY') or 'no repository'}, not {repo}"
    if env.get("GITHUB_REF") != f"refs/heads/{default_branch}":
        return f"the run's ref is {env.get('GITHUB_REF') or 'unset'}, not the default branch {default_branch!r}"
    for var in ("GITHUB_ACTOR", "GITHUB_TRIGGERING_ACTOR"):
        if (env.get(var) or "").lower() != dispatch.lower():
            return f"{var} is {env.get(var) or 'unset'!r}, not the signed dispatch identity {dispatch!r}"
    return None


def checkout_head(project_root: Path) -> str | None:
    """The checkout's ``HEAD`` commit (40 hex), or None when git cannot say.

    Args:
        project_root: The checkout.

    Returns:
        The commit, or None.
    """
    try:
        proc = subprocess.run(["git", "-C", str(project_root), "rev-parse", "HEAD"], capture_output=True, text=True,
                              timeout=30, check=False)
    except (OSError, subprocess.SubprocessError):
        return None
    sha = proc.stdout.strip().lower() if proc.returncode == 0 else ""
    return sha if _SHA_RE.fullmatch(sha) else None


def _tip(gh: dm.GhRunner, repo: str, branch: str) -> str:
    sha = str((dm._gh_object(gh, ["api", f"repos/{repo}/branches/{branch}"]).get("commit") or {}).get("sha") or "")
    if not _SHA_RE.fullmatch(sha.lower()):
        raise dm._GhError(f"the tip of {branch!r} could not be read")
    return sha.lower()


def _release_problem(gh: dm.GhRunner, repo: str, pull: dict, files: list[str], release_files: list[str]) -> str | None:
    """The release-only default-branch refusals (W47 cond. 6): release head branch, release file, tagged head."""
    head_ref = str((pull.get("head") or {}).get("ref") or "")
    if head_ref.casefold().startswith(RELEASE_HEAD_PREFIXES):
        return f"its head branch {head_ref!r} is a release branch"
    signed = {p.casefold() for p in release_files}
    touched = sorted({p for p in files if p.strip().removeprefix("./").casefold() in signed})
    if touched:
        return f"it changes signed release file(s): {', '.join(touched[:5])}"
    proc = gh(["api", "--paginate", f"repos/{repo}/tags?per_page=100", "--jq", ".[].commit.sha"])
    if proc.returncode != 0:
        raise dm._GhError(f"the repository's tags could not be read: {(proc.stderr or '').strip()[:300]}")
    head = str((pull.get("head") or {}).get("sha") or "").lower()
    if head in {line.strip().lower() for line in (proc.stdout or "").splitlines()}:
        return "its head commit is tagged"
    return None


def _base_problem(gh: dm.GhRunner, repo: str, pass_base: str, tip: str, *, default: bool, log_rel: str) -> str | None:
    """Whether the PASS's base still stands: the live tip, or (default branch only) a tip ahead of it by log rows.

    A PASS committed to the default branch moves that branch, so for a merge into it the PASS's base may be an
    ancestor of the tip whose only later changes are the managed team's decisions log (the PASS itself).
    """
    if pass_base == tip:
        return None
    if not default:
        return f"the base branch moved since the PASS (PASS base {pass_base[:12]}, tip {tip[:12]})"
    cmp = dm._gh_object(gh, ["api", f"repos/{repo}/compare/{pass_base}...{tip}"])
    files = cmp.get("files") if isinstance(cmp.get("files"), list) else None
    if cmp.get("status") != "ahead" or cmp.get("behind_by") != 0 or files is None or len(files) >= 300:
        return "the base branch moved since the PASS other than by the decisions log"
    names = {str(f.get(k) or "") for f in files if isinstance(f, dict) for k in ("filename", "previous_filename")}
    if not files or names - {"", log_rel}:
        return "the base branch moved since the PASS other than by the decisions log"
    return None


def verify_merge(project_root: Path, governance_dir: Path, *, team_id: str, number: int,
                 halt_dirs: tuple[Path, ...] = (), origin: str | None = None, gh: dm.GhRunner | None = None,
                 env: Mapping[str, str] | None = None, head_of: Callable[[Path], str | None] | None = None) -> int:
    """``agentteams --verify-managed-merge --pr N``: whether the managed merge of pull request *N* may run now.

    Read-only: nothing is spent or written. The merge workflow runs this immediately before ``gh pr merge --merge
    --match-head-commit <head>`` and merges only on exit 0. The last stdout line is ``head_sha=<40 hex>``.

    Args:
        project_root: The checkout of the default branch.
        governance_dir: The governed team dir in that checkout.
        team_id: The managed team's id.
        number: The pull-request number.
        halt_dirs: Every team dir whose HALTs bind.
        origin: This checkout's ``owner/name`` (default: the git origin).
        gh: The ``gh`` runner (default :func:`agentteams.cli.dev_merge.run_gh`).
        env: The environment (default ``os.environ``).
        head_of: Reads the checkout's ``HEAD`` (default :func:`checkout_head`).

    Returns:
        0 every condition holds; 2 a condition does not hold; 1 an error.
    """
    from agentteams.cli import security_gate

    gh, env, head_of = gh or dm.run_gh, os.environ if env is None else env, head_of or checkout_head

    def refuse(why: str) -> int:
        print(f"::error title=Managed merge refused::{why}", file=sys.stderr)
        return 2

    if isinstance(number, bool) or not isinstance(number, int) or number < 1:
        print("Error: --verify-managed-merge needs --pr with a positive pull-request number.", file=sys.stderr)
        return 1
    auth = load_authorization(project_root, governance_dir, team_id=team_id, halt_dirs=halt_dirs, origin=origin)
    if not auth.present:
        return refuse(f"there is no {AUTH_FILE_REL} here")
    if auth.problem:
        return refuse(f"the managed-merge authorization does not apply ({auth.problem})")
    repo = auth.repo
    try:
        default_branch, pull, view, required, files, runs = dm._gather(gh, repo, number)
        default_tip = _tip(gh, repo, default_branch)
    except (dm._GhError, OSError, subprocess.SubprocessError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    why = actions_problem(env, repo=repo, default_branch=default_branch, dispatch=auth.dispatch)
    if why:
        return refuse(why)
    if head_of(project_root) != default_tip:
        return refuse("the checkout is not the live tip of the default branch (the signed file, keys and PASS are "
                      "read from there only)")
    base = str((pull.get("base") or {}).get("ref") or "")
    if base not in auth.branches:
        return refuse(f"pull request #{number}'s base {base!r} is not a signed branch for {repo}")
    to_default = base == default_branch
    if to_default and not auth.release_only:
        return refuse(f"{base!r} is the default branch and {repo} is not signed as release-only")
    problem = dm.pr_problem(repo=repo, branch=base, default_branch=default_branch, pull=pull, view=view,
                            required=required, files=files, signed_checks=auth.required_checks, runs=runs,
                            allow_default=to_default)
    head_sha = str((pull.get("head") or {}).get("sha") or "").lower()
    try:
        log_rel = f"{governance_dir.resolve().relative_to(project_root.resolve()).as_posix()}/{_LOG_REL}"
        if not problem and to_default:
            problem = _release_problem(gh, repo, pull, files, auth.release_files)
        if problem:
            return refuse(f"pull request #{number} does not qualify: {problem}")
        prefix = f"{ACTION_FAMILY}:{repo}:pr-{number}-{head_sha}"
        row = security_gate.latest_security_decision(governance_dir, action=prefix)
        reviewed = ((row or {}).get("action_reviewed") or (row or {}).get("decision") or "").strip().lower()
        found = re.fullmatch(re.escape(prefix) + r"-([0-9a-f]{40})", reviewed)
        if not found:
            return refuse(f"no @security PASS names {prefix}-<base sha>")
        base_tip = default_tip if to_default else _tip(gh, repo, base)
        moved = _base_problem(gh, repo, found.group(1), base_tip, default=to_default, log_rel=log_rel)
    except (dm._GhError, OSError, subprocess.SubprocessError, RuntimeError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    if moved:
        return refuse(moved)
    merge_action = merge_action_id(repo, number, head_sha, found.group(1))

    def row_check(selected: dict[str, str]) -> None:
        reason = pass_row_problem(selected, action=merge_action, team=auth.team)
        if reason:
            raise RuntimeError(reason)

    allowed, why = security_gate.check_clearance(governance_dir, action=merge_action, row_check=row_check)
    if allowed:   # #616: a retracted HALT on any id the HALT scan covers voids an older PASS too
        try:
            security_gate._assert_newest_clearance_not_void(governance_dir, action=merge_action, also=HALT_FAMILIES)
        except RuntimeError as exc:
            allowed, why = False, str(exc)
    if not allowed:
        return refuse(f"no usable managed-team @security PASS for {merge_action} ({why})")
    print(f"Managed merge verified (sequence {auth.sequence}): #{number} into {base} of {repo}, PASS {merge_action}.")
    print(f"head_sha={head_sha}")
    return 0


# ---------------------------------------------------------------------------
# Operator signing (--sign-managed-merge-authorization) and the read-only file verb.
# ---------------------------------------------------------------------------

def _describe(doc: dict) -> list[str]:
    a = doc["actors"]
    return ["About to sign the managed-repository merge authorization (the dispatch identity below may start each "
            "listed repository's merge workflow, which merges a pull request its own @security cleared, until a HALT "
            "or key revocation):",
            f"  management  : {a['team']}  tier1 {a['tier1']}  dispatch {a['dispatch']}",
            *(f"  workspace   : {w['repo']}  {w['team']}  branches "
              f"{', '.join(next(v for k, v in doc['branches'].items() if k.lower() == w['repo'].lower()))}"
              for w in doc["workspaces"]),
            f"  release_only: {', '.join(doc['release_only']) or 'none'}",
            f"  release file: {', '.join(doc['release_files']) or 'none'}",
            f"  checks      : {', '.join(doc['required_checks'])}",
            *(f"  post-merge  : {w['path']}  sha256 {w['sha256']}" for w in doc["post_merge_workflows"]),
            f"  sequence    : {doc['sequence']}", f"  derives_from: {doc['derives_from']}",
            f"  key_id      : {doc['key_id']}"]


def sign_file(path: Path, team_dir: Path, *, confirm_sha256: str | None = None, allow_checkout: bool = False) -> int:
    """Operator-only: sign an unsigned managed-merge authorization in place (:func:`dev_merge.sign_document`).

    Args:
        path: The authorization file (``signature`` absent or replaced).
        team_dir: A governed team dir whose ``references/authorized-verify-keys`` holds the key.
        confirm_sha256: ``--confirm-review-sha256`` (no terminal); None prompts on a terminal.
        allow_checkout: ``--allow-checkout-signing``.

    Returns:
        0 when signed and written, 1 otherwise (fail-closed).
    """
    return dm.sign_document(path, team_dir, kind="managed-merge-authorization",
                            check=lambda d: validate(d, signed=False), values=signed_values, verify=verify_signature,
                            describe=_describe, fields=_FIELDS, rel=AUTH_FILE_REL, confirm_sha256=confirm_sha256,
                            allow_checkout=allow_checkout)


def verify_command(project_root: Path, governance_dir: Path, team_id: str, halt_dirs: tuple[Path, ...] = ()) -> int:
    """``--verify-managed-merge-authorization``: report whether the file verifies for this workspace (read-only).

    Args:
        project_root: The project root.
        governance_dir: The governed team dir.
        team_id: The managed team's id.
        halt_dirs: Every team dir whose HALTs bind.

    Returns:
        0 verified for this workspace; 1 otherwise.
    """
    result = load_authorization(project_root, governance_dir, team_id=team_id, halt_dirs=halt_dirs)
    if not result.present:
        print(f"No {AUTH_FILE_REL} in {project_root}: no managed merge is authorized here.")
        return 1
    if result.problem:
        print(f"::error title=Managed-merge authorization refused::{result.problem}", file=sys.stderr)
        return 1
    print(f"Managed-merge authorization verified (sequence {result.sequence}): {result.repo}, branches "
          f"{', '.join(result.branches)}{' (release-only default branch)' if result.release_only else ''}, dispatch "
          f"{result.dispatch}.")
    return 0


__all__ = [
    "ACTION_FAMILY", "AUTH_FILE_REL", "CLOCK_SKEW", "FAMILY", "FORMAT_VERSION", "HALT_FAMILIES", "HIGH_WATER_KEY",
    "MAX_PASS_LIFETIME", "ManagedAuth", "ManagedMergeError", "PURPOSE", "RELEASE_HEAD_PREFIXES", "SCOPE",
    "actions_problem", "checkout_head", "load_authorization", "merge_action_id", "pass_row_problem", "read_document",
    "sign_file", "signed_values", "validate", "verify_command", "verify_merge", "verify_signature",
]
