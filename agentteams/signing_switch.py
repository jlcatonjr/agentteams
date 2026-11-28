"""signing_switch.py — keep every rendered ``agent-privilege.json`` switch tracking the description.

The strict agent-privilege switch (``<agents dir>/references/agent-privilege.json``, key
``enforce_decision_signing``) is a governance control (Rule 15 / C-3 adjacent): the security gate
reads it to decide whether an unsigned authorizing decision row is refused. Two writers render it:

* native generation (``cli/artifacts._write_agent_privilege_config``), from the manifest value
  (``analyze.build_manifest``: an absent description key means ``true``); and
* interop / multi-sync projection (``projection_marker``), mirroring the source team's switch.

Until 2026-10-11 the projection wrote the switch only when it was absent, so an operator's
``"enforce_decision_signing": false`` reached ``.github/agents`` but never the projected
``.codex/agents`` (fleet-sync round-3 security review). This module is the one place both writers
now go through:

* :func:`apply_switch` rewrites a switch the pipeline OWNS (the team carries a build-log / interop
  marker AND the existing switch carries one of the pipeline's own notes) so it tracks the
  rendered value. A switch whose ownership is unclear (no team marker, a foreign note, an
  unparseable or non-regular file) is KEPT, and a notice says so whenever the values differ.
* A ``true -> false`` change is never silent: it prints a :data:`RELAXED_PREFIX` line, which the
  fleet classifies as a REVIEW reason (:func:`review_lines`). A kept, divergent switch prints a
  :data:`KEPT_PREFIX` line, also a REVIEW reason.
* :func:`sync_projected_switches` is called after a native render: every sibling team in the same
  project that is an interop projection OF this team gets its switch brought into line with the
  value now ON DISK in this team (never the bare description value: a kept, hand-pinned source
  switch is what a re-projection would mirror too), so the next fleet update carries it to the
  projected surfaces.
* A signing-governed team (``signing-governed.marker``) never gets ``false``: the switch stays
  (or is created) ``true`` and a :data:`KEPT_PREFIX` notice reports the conflict.

Writes never follow a symlink: the ``references/`` dir is opened ``O_DIRECTORY|O_NOFOLLOW`` and
the switch is replaced by a temp file + ``os.replace`` relative to that descriptor. Governance reads
that name the team dir (``read_switch(path, root)``, the decision gate) refuse a symlinked directory
below it as well as a symlinked file (:func:`refuse_symlinked_component`).
"""

from __future__ import annotations

import json
import os
import re
import stat
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

from agentteams.atomicio import replace_no_follow
from agentteams.drift import is_interop_marker
from agentteams.frameworks._sandbox_emit import GOVERNED_MARKER_REL, TEAM_MARKER_REL
from agentteams.git_exec import HARDENED_ENV, git_argv, scrubbed_env

#: The switch, relative to a team's agents dir.
SWITCH_REL = "references/agent-privilege.json"

#: A signing-governed team's assertion marker (``cli/decision_log``): its switch is always ``true``.
GOVERNED_MARKER = GOVERNED_MARKER_REL  # one definition (_sandbox_emit), so the deny lists and the check agree

#: Notice prefix for a ``true -> false`` change; a fleet REVIEW reason.
RELAXED_PREFIX = "SIGNING SWITCH RELAXED"

#: Notice prefix for a switch left as it is although it differs from the rendered value (ownership
#: unclear, unusable file, governed team, failed write); a fleet REVIEW reason.
KEPT_PREFIX = "SIGNING SWITCH KEPT"

#: The note native generation writes (``cli/artifacts._write_agent_privilege_config``).
NATIVE_NOTE = (
    "Strict agent-privilege switch. When true, an unsigned AUTHORIZING "
    "security-decision row is refused (fail-closed) rather than trusted on its "
    "author name. Read by the security gate. Turn off by setting "
    "enforce_decision_signing:false in the project brief and re-running --update."
)

#: The note an interop / multi-sync projection writes (``projection_marker``).
PROJECTION_NOTE = (
    "Projected by agentteams interop from the source team's switch (absent there = "
    "false, the same as no switch; a signing-governed team is always true). Read by "
    "the security gate."
)

#: Notes that identify a switch the pipeline wrote (any other note is hand-authored).
PIPELINE_NOTES: frozenset[str] = frozenset({NATIVE_NOTE, PROJECTION_NOTE})

#: Project-relative team dirs a native render may have projected siblings in.
TEAM_DIRS: tuple[str, ...] = (".github/agents", ".claude/agents", ".goose/recipes", ".codex/agents", ".grok/agents")

#: Unanchored: a caller may prefix the line (``[codex] ``, ``Notice:``); a false match only adds a
#: REVIEW, a missed one would hide a relax.
_REVIEW_RE = re.compile(rf"({RELAXED_PREFIX}|{KEPT_PREFIX})\b")


@dataclass
class SwitchOutcome:
    """What :func:`apply_switch` did.

    Attributes:
        path: The switch path.
        written: True when the file was created or rewritten.
        kept: True when a divergent switch was left in place.
        relaxed: True when an owned switch went ``true -> false``.
        notices: Lines to print (already prefixed; empty when nothing noteworthy happened).
    """

    path: Path
    written: bool = False
    kept: bool = False
    relaxed: bool = False
    notices: list[str] = field(default_factory=list)


def refuse_symlinked_component(path: Path, root: Path) -> None:
    """Refuse a governance path that is reached through a symlink anywhere below ``root``.

    Each component of ``path`` below ``root`` (the final one included) is checked with ``os.lstat``; the walk stops
    at the first component that does not exist (nothing below it can be read). ``root`` itself and its ancestors are
    trusted and not checked.

    Args:
        path: The governance file (a switch, the decisions log).
        root: The team dir the file belongs to.

    Returns:
        None.

    Raises:
        ValueError: ``path`` is not under ``root``, a component is a symlink, or a component cannot be stat'd.
    """
    try:
        rel = path.relative_to(root)
    except ValueError as exc:
        raise ValueError(f"{path} is not under {root}") from exc
    cur = root
    for part in rel.parts:
        cur = cur / part
        try:
            mode = os.lstat(cur).st_mode
        except (FileNotFoundError, NotADirectoryError):
            return
        except OSError as exc:
            raise ValueError(f"{path}: cannot stat {cur} ({exc.strerror or exc}); refusing (fail-closed)") from exc
        if stat.S_ISLNK(mode):
            raise ValueError(f"{path}: {cur} is a symlink; governance files are never read through a link")


def _read_regular_text(path: Path, root: Path | None = None) -> str:
    """Read ``path`` opened ``O_NOFOLLOW`` after an lstat regular-file check.

    With ``root``, every component of ``path`` below it is checked first (:func:`refuse_symlinked_component`).

    Raises:
        ValueError: A symlink (a symlinked directory below ``root`` too), a non-regular file, or unreadable.
    """
    try:
        if root is not None:
            refuse_symlinked_component(path, root)
        if not stat.S_ISREG(os.lstat(path).st_mode):
            raise ValueError(f"{path} is a symlink or not a regular file")
        fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
        with os.fdopen(fd, encoding="utf-8") as fh:
            return fh.read()
    except OSError as exc:
        raise ValueError(f"{path} is unreadable: {exc}") from exc


def _parse_switch(text: str, path: Path) -> dict:
    """Parse switch text; raise ValueError unless it is an object with a boolean value."""
    try:
        data = json.loads(text)
    except ValueError as exc:
        raise ValueError(f"switch {path} is malformed: {exc}") from exc
    if not isinstance(data, dict) or not isinstance(data.get("enforce_decision_signing"), bool):
        raise ValueError(f"switch {path} has no boolean enforce_decision_signing")
    return data


def read_switch(path: Path, root: Path | None = None) -> bool | None:
    """Return a switch's ``enforce_decision_signing``; ``None`` when absent.

    Args:
        path: The switch file.
        root: The team dir; when given, a symlinked directory between it and ``path`` is refused too.

    Returns:
        The boolean value, or ``None`` when nothing (not even a dangling link) is there.

    Raises:
        ValueError: The switch is present but a symlink (or below ``root`` through one), not a regular
            file, unreadable, malformed, or its value is not a JSON boolean (never defaulted to false).
    """
    if not os.path.lexists(path):
        return None
    return _parse_switch(_read_regular_text(path, root), path)["enforce_decision_signing"]


def _switch_state(agents_dir: Path) -> tuple[bool | None, str]:
    """Read ``agents_dir``'s switch for :func:`self_governance_refusal`.

    Raises:
        ValueError: The switch is present but unusable (see :func:`read_switch`).
    """
    value = read_switch(agents_dir / SWITCH_REL)
    return value, {True: "ON", False: "OFF", None: "missing"}[value]


def self_governance_refusal(agents_dir: Path, canonical_dir: Path) -> str | None:
    """Return why a ``--self`` run into ``agents_dir`` must refuse, or ``None`` when it may proceed.

    ``--self`` reads its governance (this switch, the decision log, the Rule 15(d) cap) from the
    target surface's ``references/``; before ``--self`` followed ``--framework`` it always read the
    canonical self surface (``.github/agents``). The run refuses only when the target is WEAKER than
    that canonical surface: canonical ON while the target is OFF or missing (a missing switch means
    legacy unsigned). Both missing (a fresh clone, the switch is gitignored) is the pre-existing
    behaviour and proceeds, as does the target being the canonical directory itself. A present but
    unusable switch on either side refuses.

    Args:
        agents_dir: The resolved ``--self`` agents directory.
        canonical_dir: The canonical self surface (``<module root>/.github/agents``).

    Returns:
        The refusal message, or ``None`` when the run may proceed.

    Raises:
        Nothing; an unreadable or malformed switch is reported as a refusal.
    """
    try:
        target, target_state = _switch_state(agents_dir)
        canonical, canonical_state = _switch_state(canonical_dir)
    except ValueError as exc:
        return f"--self cannot read a signing switch: {exc}. Fix or remove it."
    if target is True or canonical is not True:
        return None
    return (
        f"--self targets {agents_dir} (signing switch {target_state}), weaker than the canonical self "
        f"surface {canonical_dir} (signing switch {canonical_state}). --self reads its governance from "
        "the target, so it refuses rather than run with signing relaxed. Render or seed that surface's "
        'governance first (references/agent-privilege.json with "enforce_decision_signing": true), or '
        "use a framework whose surface is governed (e.g. the default copilot-vscode, .github/agents)."
    )


def switch_payload(value: bool, note: str) -> str:
    """Render the switch file text.

    Args:
        value: The ``enforce_decision_signing`` value.
        note: The pipeline note (:data:`NATIVE_NOTE` or :data:`PROJECTION_NOTE`).

    Returns:
        The JSON text, newline-terminated.
    """
    return json.dumps({"enforce_decision_signing": bool(value), "note": note}, indent=2) + "\n"


def _has_team_marker(agents_dir: Path) -> bool:
    marker = agents_dir / TEAM_MARKER_REL
    return not marker.is_symlink() and marker.is_file()


def owns_switch(agents_dir: Path) -> bool:
    """Return True when the pipeline owns ``agents_dir``'s existing switch.

    Owned means BOTH a team marker (a regular ``references/build-log.json``, native or interop)
    AND an existing switch that is a regular JSON file carrying one of :data:`PIPELINE_NOTES`.
    Anything else — no marker, a hand-written note, an unparseable file, a link — is unclear.

    Args:
        agents_dir: A team's agents dir.

    Returns:
        True when the switch may be rewritten to track the rendered value.
    """
    path = agents_dir / SWITCH_REL
    try:
        data = _parse_switch(_read_regular_text(path), path)
    except ValueError:
        return False
    return _has_team_marker(agents_dir) and data.get("note") in PIPELINE_NOTES


#: Inherited variables that would point git at another repository or index (@security/@adversarial, item 17).
_GIT_REDIRECT_ENV = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_CEILING_DIRECTORIES", "GIT_COMMON_DIR",
                     "GIT_OBJECT_DIRECTORY", "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_NAMESPACE",
                     "GIT_DISCOVERY_ACROSS_FILESYSTEM", "GIT_CONFIG_PARAMETERS", "GIT_CONFIG_COUNT")
#: Refs whose tree keeps a team governed: the checkout, its upstream, and the remote default branch. A deletion
#: committed on the agent's own branch alone does not end governance (@security item 17 condition 4).
_DEFAULT_BRANCH_REF = "refs/remotes/origin/HEAD"  # the remote default branch
_GOVERNING_REFS = ("HEAD", _DEFAULT_BRANCH_REF)  # + the upstream, resolved first (absent: skipped)
#: Variables that rewrite history for a read (grafts, replace refs, a shallow file); a strict query drops them and
#: points ``GIT_GRAFT_FILE`` at an empty file, because dropping it alone falls back to ``.git/info/grafts``.
_HISTORY_REWRITE_ENV = ("GIT_GRAFT_FILE", "GIT_REPLACE_REF_BASE", "GIT_NO_REPLACE_OBJECTS", "GIT_SHALLOW_FILE")


@dataclass(frozen=True)
class MarkerPolicy:
    """How :func:`_marker_tracked` judges a marker whose deletion relaxes something.

    Attributes:
        label: What a tracked marker makes the team, for messages.
        nested_governs: A repository nested inside the project between its root and the team dir reads as tracked.
        unresolved_default_governs: Where ``origin/HEAD`` does not resolve, any commit touching the marker path
            keeps it tracked (the deletion is not shown to have reached the default branch).
        git_failure_governs: Any git error, timeout or missing git reads as tracked. The caller asks only where an
            enclosing ``.git`` exists.
        strict_git: Run git with :func:`agentteams.git_exec.scrubbed_env`, no grafts and no replace objects.
    """

    label: str
    nested_governs: bool
    unresolved_default_governs: bool
    git_failure_governs: bool
    strict_git: bool


#: The signing-governed marker's ratchet (unchanged since IM item 17).
SIGNING_GOVERNED_POLICY = MarkerPolicy("signing-governed", nested_governs=True, unresolved_default_governs=False,
                                       git_failure_governs=False, strict_git=False)
#: The gates-only marker's stricter rule (:mod:`agentteams.cli.gates_only`): every doubt keeps the mode on.
GATES_ONLY_POLICY = MarkerPolicy("gates-only", nested_governs=False, unresolved_default_governs=True,
                                 git_failure_governs=True, strict_git=True)


def _git(base: Path, *args: str, stdin: str | None = None, strict: bool = False) -> subprocess.CompletedProcess:
    """Hardened git in ``base``, with no inherited repository redirection (raises like ``subprocess.run``).

    *strict* (:attr:`MarkerPolicy.strict_git`) also scrubs the environment and reads no grafts or replace objects.
    """
    argv = git_argv(base, *args, hardened=True)
    if strict:
        env = {k: v for k, v in scrubbed_env().items() if k not in _HISTORY_REWRITE_ENV} | {"GIT_GRAFT_FILE": os.devnull}
        argv.insert(1, "--no-replace-objects")
    else:
        env = {k: v for k, v in os.environ.items() if k not in _GIT_REDIRECT_ENV
               and not k.startswith("GIT_CONFIG_KEY_") and not k.startswith("GIT_CONFIG_VALUE_")} | HARDENED_ENV
    return subprocess.run(argv, input=stdin, capture_output=True, text=True, env=env, timeout=10, check=False,
                          stdin=None if stdin else subprocess.DEVNULL)


def _git_failed(policy: MarkerPolicy, agents_dir: Path, why: str) -> bool:
    """Report a git failure under a policy that reads it as tracked, and return True (fail closed)."""
    first = (why.strip().splitlines() or ["no message"])[0]
    print(f"{policy.label} marker: git failed for {agents_dir} ({first}); treating it as {policy.label} "
          "(fail-closed)", file=sys.stderr)
    return True


def _project_root(agents_dir: Path) -> Path:
    """The project root a team dir belongs to (two levels up for a default team dir, else its parent)."""
    posix = agents_dir.as_posix()
    return agents_dir.parents[1] if any(posix.endswith("/" + t) for t in TEAM_DIRS) else agents_dir.parent


def _has_governance_evidence(agents_dir: Path) -> bool:
    """Whether ``agents_dir`` holds a security-approvers roster or a signed decision row.

    An unreadable or malformed decisions log counts as evidence (fail closed). ``_read_decision_rows`` reports
    those as RuntimeError; an OSError from its shared lock is caught too, because an escape would reach
    :func:`_marker_tracked`'s ``except OSError`` and read as "not governed".
    """
    from agentteams.cli.decision_log import _read_decision_rows

    if os.path.lexists(agents_dir / "references" / "security-approvers.txt"):
        return True
    try:
        read = _read_decision_rows(agents_dir)
    except (RuntimeError, OSError):
        return True
    return read is not None and any((row.get("signature") or "").strip() for row in read[0])


def _git_refused(agents_dir: Path, stderr: str) -> bool:
    """The answer when ``git rev-parse`` failed: True (fail closed) only where git refused a repository that is there
    (a ``.git`` entry at the project root or above) and the team holds governance evidence.

    A refusal without evidence keeps the existence test alone, with a warning; no ``.git`` at all is silent.
    """
    root = _project_root(agents_dir).absolute()
    repo = next((p for p in (root, *root.parents) if os.path.lexists(p / ".git")), None)
    if repo is None:
        return False   # genuinely outside a work tree
    why = (stderr.strip().splitlines() or ["no message"])[0]
    fix = ("If the repository is yours, fix what git reports (for example: git config --global --add "
           f"safe.directory {repo}).")
    if _has_governance_evidence(agents_dir):
        print(f"signing governance: git refused the repository at {repo} ({why}); treating {agents_dir} as "
              f"signing-governed (fail-closed): it holds a security-approvers roster or signed decision rows. {fix}",
              file=sys.stderr)
        return True
    print(f"signing governance: git refused the repository at {repo} ({why}); {agents_dir} holds no roster or "
          f"signed decision rows, so only the marker file on disk is read. {fix}", file=sys.stderr)
    return False


def _marker_tracked(agents_dir: Path, marker: str = GOVERNED_MARKER, *,
                    policy: MarkerPolicy = SIGNING_GOVERNED_POLICY) -> bool:
    """True when git still governs ``agents_dir`` through a tracked marker (IM item 17, G-22-7).

    Governed when the marker is in the index, or in the tree of HEAD, its upstream, or ``origin/HEAD``. So a
    deleted or deletion-staged marker still governs, and so does one whose deletion was committed only on the
    current branch. Fail-closed cases (True): a git repository nested inside the project between its root and the
    team dir (a planted ``.git``), a git timeout, and git refusing a repository that is there (``safe.directory``,
    a broken ``.git`` file) when the team holds a roster or signed decision rows (:func:`_git_refused`; without
    them, the existence test alone with a warning). Not a work tree or no git: False, the existence test alone, as
    before. git runs hardened in a repository the agent can write: no fsmonitor or hooks from its config, and no
    inherited ``GIT_DIR``/``GIT_INDEX_FILE``/… .

    That is :data:`SIGNING_GOVERNED_POLICY`. The gates-only marker is judged by this same ratchet under
    :data:`GATES_ONLY_POLICY` (see :class:`MarkerPolicy` for what each field changes).
    """
    base, rel = agents_dir, Path(marker)
    while not base.is_dir():  # a removed team dir (git rm of its last file) still counts: ask from an ancestor
        if base.parent == base:
            return False
        base, rel = base.parent, Path(base.name) / rel
    def git(*args: str, stdin: str | None = None) -> subprocess.CompletedProcess:
        return _git(base, *args, stdin=stdin, strict=policy.strict_git)

    failing = policy.git_failure_governs
    try:
        top = git("rev-parse", "--show-toplevel")
        if top.returncode != 0:
            return _git_failed(policy, agents_dir, top.stderr) if failing else _git_refused(agents_dir, top.stderr or "")
        root, top_dir = _project_root(agents_dir).resolve(), Path(top.stdout.strip()).resolve()
        if policy.nested_governs and top_dir != root and top_dir.is_relative_to(root):
            return True  # a repository nested inside the project answers for itself: fail closed
        listed = git("ls-files", "--error-unmatch", "--", str(rel))
        if listed.returncode == 0:
            return True
        up = git("rev-parse", "--verify", "-q", "@{upstream}")  # 1 = no upstream; anything else is a failure
        if failing and up.returncode not in (0, 1):
            return _git_failed(policy, agents_dir, up.stderr)
        upstream = up.stdout.strip()
        refs = (*_GOVERNING_REFS, *((upstream,) if upstream else ()))
        found = git("cat-file", "--batch-check", stdin="".join(f"{r}:./{rel.as_posix()}\n" for r in refs))
        if found.returncode == 0 and any(" blob " in ln for ln in found.stdout.splitlines()):
            return True
        if failing and (found.returncode != 0 or listed.returncode != 1):  # ls-files: 1 = not tracked, else an error
            return _git_failed(policy, agents_dir, found.stderr or listed.stderr)
        if not policy.unresolved_default_governs or git("rev-parse", "-q", "--verify", _DEFAULT_BRANCH_REF).returncode == 0:
            return False  # origin/HEAD resolves and lacks the marker: the deletion reached the default branch
        history = git("log", "--all", "-1", "--format=%H", "--", str(rel))
        if failing and history.returncode != 0:
            return _git_failed(policy, agents_dir, history.stderr)
        return bool(history.stdout.strip())
    except subprocess.TimeoutExpired:
        return True  # fail closed: a hung git must not read as "not governed"
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        return _git_failed(policy, agents_dir, str(exc)) if failing else False


def is_governed(*dirs: Path) -> bool:
    """Return True when any of ``dirs`` holds :data:`GOVERNED_MARKER`, or git tracks it there.

    The single governance predicate (``cli/decision_log`` and ``projection_marker`` call it too).

    Args:
        dirs: Team agents dirs.

    Returns:
        True for a signing-governed team, including one whose tracked marker was deleted.

    Raises:
        Nothing.
    """
    return any(os.path.lexists(d / GOVERNED_MARKER) for d in dirs) or any(_marker_tracked(d) for d in dirs)


def marker_deletion_commits(root: Path) -> dict[str, str]:
    """The commit that deleted each team dir's :data:`GOVERNED_MARKER`, for markers gone from disk and HEAD.

    Governance ends only when a deletion has reached the governing refs: HEAD, its upstream and ``origin/HEAD``
    (:func:`is_governed`). ``--doctor`` names the deleting commit so that this never happens silently (IM item 17
    addition).

    A team dir counts only when its marker is absent on disk **and** in HEAD. A marker that HEAD still carries, for
    example one re-added after an old deletion and now removed only in the working tree, is not a committed deletion.

    One hardened ``git log --diff-filter=D --name-only`` over every candidate path finds the newest deletion of
    each, so the history is walked once, not once per team dir. ``log.showSignature`` is forced off, so a planted
    ``gpg.program`` cannot run. Commit subjects are repository text (C-4) and are reduced to printable characters.

    Args:
        root: The project root.

    Returns:
        ``{team_dir: "<short sha> <subject>"}`` for each :data:`TEAM_DIRS` entry whose marker was deleted in a
        commit. Empty when nothing qualifies, when ``root`` is not in a git work tree, or when git is missing or
        times out.

    Raises:
        Nothing.
    """
    absent = [t for t in TEAM_DIRS if not os.path.lexists(root / t / GOVERNED_MARKER)]
    if not absent or not root.is_dir():
        return {}
    try:
        probe = _git(root, "cat-file", "--batch-check", stdin="".join(f"HEAD:./{t}/{GOVERNED_MARKER}\n" for t in absent))
        if probe.returncode != 0:
            return {}
        candidates = [t for t, ln in zip(absent, probe.stdout.splitlines()) if ln.endswith(" missing")]
        if not candidates:
            return {}
        # log.showSignature from the repository's config would run its gpg.program on a signed commit (@security).
        out = _git(root, "-c", "log.showSignature=false", "log", "--no-show-signature", "--diff-filter=D",
                   "--format=%x00%h %s", "--name-only", "--", *(f"{t}/{GOVERNED_MARKER}" for t in candidates))
    except (OSError, subprocess.SubprocessError, ValueError):
        return {}
    if out.returncode != 0:
        return {}
    wanted = {f"{t}/{GOVERNED_MARKER}": t for t in candidates}
    found: dict[str, str] = {}
    commit = ""
    for ln in out.stdout.splitlines():
        if ln.startswith("\x00"):
            commit = "".join(ch for ch in ln[1:] if ch.isprintable())  # repository text (C-4): no escape bytes
        elif commit and ln in wanted and wanted[ln] not in found:
            found[wanted[ln]] = commit  # git log lists newest first: the first sighting is the newest deletion
    return {t: found[t] for t in TEAM_DIRS if t in found}


def _replace_no_follow(path: Path, text: str) -> None:
    """Atomically write ``path`` (inside a real ``references/`` dir), never through a link.

    Delegates to :func:`agentteams.atomicio.replace_no_follow` (shared with ``sandbox_projection``).

    Raises:
        OSError: ``references/`` is not a real directory, or the switch is a link / non-regular.
    """
    replace_no_follow(path, text)


def _js(value: bool) -> str:
    return "true" if value else "false"


def apply_switch(
    agents_dir: Path, value: bool, note: str, *, label: str = "", create_only: bool = False,
) -> SwitchOutcome:
    """Make ``agents_dir``'s switch track ``value`` when the pipeline owns it.

    An absent switch is created. An owned switch (:func:`owns_switch`) is rewritten when its text
    differs; a ``true -> false`` change adds a :data:`RELAXED_PREFIX` notice. A switch of unclear
    ownership is never touched; when its value differs from ``value`` (or it cannot be read) a
    :data:`KEPT_PREFIX` notice is added. A signing-governed team never gets ``false``: ``true`` is
    written (or kept) instead, with a :data:`KEPT_PREFIX` notice.

    Args:
        agents_dir: The team's agents dir.
        value: The rendered ``enforce_decision_signing`` value.
        note: The note to write (:data:`NATIVE_NOTE` or :data:`PROJECTION_NOTE`).
        label: A prefix for notices (e.g. ``"[codex] "``).
        create_only: Only create an absent switch; never rewrite an existing one (a projection
            whose source has no switch carries no value to track).

    Returns:
        A :class:`SwitchOutcome`.

    Raises:
        OSError: The write failed, or the switch / ``references/`` is a symlink.
    """
    path = agents_dir / SWITCH_REL
    outcome = SwitchOutcome(path=path)
    if not value and is_governed(agents_dir):
        value = True
        outcome.notices.append(
            f"  ⚠  {KEPT_PREFIX}: {label}{path} stays true: the team is signing-governed "
            f"({GOVERNED_MARKER}), so enforce_decision_signing: false is not applied.")
    text = switch_payload(value, note)
    try:
        current_text = _read_regular_text(path) if os.path.lexists(path) else None
        current = (None if current_text is None
                   else _parse_switch(current_text, path)["enforce_decision_signing"])
    except ValueError as exc:
        outcome.kept = True
        outcome.notices.append(
            f"  ⚠  {KEPT_PREFIX}: {label}{path} is unusable ({exc}); left as it is, not set to "
            f"{_js(value)}. Fix or remove it by hand, then re-run --update.")
        return outcome
    if current is None:
        _replace_no_follow(path, text)
        outcome.written = True
        return outcome
    if create_only or current_text == text:
        return outcome
    if not owns_switch(agents_dir):
        if current != value:
            outcome.kept = True
            outcome.notices.append(
                f"  ⚠  {KEPT_PREFIX}: {label}{path} is {_js(current)} but the description "
                f"renders {_js(value)}; ownership is unclear (no agentteams team marker, or a "
                "hand-written switch), so it was NOT changed. Review it by hand.")
        return outcome
    _replace_no_follow(path, text)
    outcome.written = True
    if current and not value:
        outcome.relaxed = True
        outcome.notices.append(
            f"  ⚠  {RELAXED_PREFIX}: {label}{path} true -> false (enforce_decision_signing). "
            "Unsigned authorizing decision rows will be trusted on their author name again. "
            "Confirm this was intended.")
    elif value and not current:
        outcome.notices.append(f"  ℹ  {label}{path}: signing switch tightened false -> true.")
    return outcome


def _team_rel(agents_dir: Path) -> str | None:
    """``agents_dir`` as a known project-relative team dir (``.github/agents``, ...), else None."""
    parts = Path(agents_dir).resolve().parts
    rel = "/".join(parts[-2:]) if len(parts) >= 2 else ""
    return rel if rel in TEAM_DIRS else None


def _projected_from(agents_dir: Path) -> str | None:
    """The ``source_dir`` of ``agents_dir``'s interop marker, or None when it is not one."""
    marker = agents_dir / TEAM_MARKER_REL
    try:
        data = json.loads(_read_regular_text(marker)) if os.path.lexists(marker) else None
    except ValueError:
        return None
    src = data.get("source_dir") if is_interop_marker(data) else None
    return src if isinstance(src, str) else None


def _contained_real_dir(path: Path, root: Path) -> bool:
    """True when ``path`` is a real directory under ``root`` with no symlinked component below it."""
    rel = path.relative_to(root)
    cur = root
    for part in rel.parts:
        cur = cur / part
        if cur.is_symlink() or not cur.is_dir():
            return False
    return path.resolve().is_relative_to(root.resolve())


def sync_projected_switches(agents_dir: Path) -> list[str]:
    """Bring every sibling interop projection of this team into line with this team's switch.

    Called after a native render wrote (or kept) its own switch. The value propagated is the one
    now ON DISK in ``agents_dir`` — the value a re-projection would mirror — never the bare
    description value, so a kept, hand-pinned source switch is not contradicted. A sibling team
    (another :data:`TEAM_DIRS` entry under the same project, reached through real directories
    only) whose interop marker names THIS team as its ``source_dir`` is re-pointed through
    :func:`apply_switch` (a hand-written switch there is kept and reported, never flipped; a
    governed one stays ``true``). Native siblings and projections of another source are left alone.

    Args:
        agents_dir: The natively rendered team's agents dir.

    Returns:
        Notice lines to print (relaxed / kept / failed / tightened).

    Raises:
        Nothing; a failed sibling write is reported as a :data:`KEPT_PREFIX` notice.
    """
    own = _team_rel(agents_dir)
    if own is None:
        return []
    try:
        value = read_switch(agents_dir / SWITCH_REL)
    except ValueError:
        return []  # this team's own switch is unusable; apply_switch already reported it
    if value is None:
        return []
    root = Path(agents_dir).resolve().parent.parent
    notices: list[str] = []
    for rel in TEAM_DIRS:
        sibling = root / rel
        if rel == own or not sibling.is_dir() or not _contained_real_dir(sibling, root):
            continue
        if _projected_from(sibling) != own or not os.path.lexists(sibling / SWITCH_REL):
            continue
        try:
            outcome = apply_switch(sibling, value or is_governed(agents_dir), PROJECTION_NOTE,
                                   label=f"[{rel}] ")
        except OSError as exc:
            notices.append(f"  ⚠  {KEPT_PREFIX}: [{rel}] projected switch not updated: {exc}")
            continue
        notices += outcome.notices
    return notices


def review_lines(update_output: str) -> list[str]:
    """Return the signing-switch REVIEW lines (relaxed / kept) in a target's update output.

    Args:
        update_output: The captured output of one fleet target's update.

    Returns:
        The matching lines, stripped.
    """
    return [line.strip() for line in update_output.splitlines() if _REVIEW_RE.search(line)]


def review_reason(lines: list[str]) -> str:
    """Summarise :func:`review_lines` output as one fleet REVIEW reason ("" when none).

    Args:
        lines: Lines from :func:`review_lines`.

    Returns:
        ``"signing switch relaxed (...)"`` and/or ``"signing switch kept (...)"``.
    """
    relaxed = [l for l in lines if RELAXED_PREFIX in l]
    kept = [l for l in lines if KEPT_PREFIX in l]
    return "; ".join(filter(None, (
        f"signing switch relaxed ({len(relaxed)}) — confirm true -> false was intended"
        if relaxed else "",
        f"signing switch kept, not tracking the description ({len(kept)}) — review by hand"
        if kept else "")))


__all__ = [
    "GOVERNED_MARKER",
    "KEPT_PREFIX",
    "NATIVE_NOTE",
    "PIPELINE_NOTES",
    "PROJECTION_NOTE",
    "RELAXED_PREFIX",
    "SWITCH_REL",
    "SwitchOutcome",
    "TEAM_DIRS",
    "TEAM_MARKER_REL",
    "apply_switch",
    "is_governed",
    "marker_deletion_commits",
    "owns_switch",
    "read_switch",
    "refuse_symlinked_component",
    "review_lines",
    "review_reason",
    "switch_payload",
    "sync_projected_switches",
]
