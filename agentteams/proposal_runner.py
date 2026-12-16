"""proposal_runner.py — the out-of-session runner for the orchestrator-only-writes pilot (P4a).

Under ``write_policy: "orchestrator-only"`` the orchestrator's session never holds the ledger key, and it
can't confine commands itself: a sandboxed process can't apply a nested Seatbelt profile. So an operator
starts ``agentteams --serve-requests`` *outside* every agent session. It is the only holder of the key,
which it reads from a 0600 key file (:func:`proposals.use_key_file`). It applies queued artifacts, and the
orchestrator's CLI talks to it through a queue:

* ``.agentteams-queue/requests/<id>.json`` then ``<id>.ready``: written by the orchestrator's CLI with one
  exclusive create each (no temp file and rename: a Claude session's ``Read(/.agentteams-queue/**)`` deny makes
  a rename into the tree fail, measured 2026-10-11). The runner serves a request only once its marker exists.
* ``.agentteams-status/``: written only by the runner; the session may **read** it but not write it
  (``Edit``/``denyWrite``). It holds the heartbeat and the orchestrator channel's results, each **sealed**
  (:mod:`agentteams.sealed_result`) with the ``reply_key`` its request carried, so another agent reading the
  tree learns nothing. Claude Code applies the session's ``Read(/.agentteams/**)`` deny to sandboxed
  subprocesses too, so the orchestrator's CLI can't read ``.agentteams/`` (biographies pilot, 2026-10-11).
* ``.agentteams/queue-results/<id>.json``: the MCP channel's results (its server runs unsandboxed), and the
  refusal for an orchestrator request with no ``reply_key`` (an old client).
* ``.agentteams-queue/acks/<id>``: written by a client once it has read a result. The runner then deletes the
  result, so a raw dispatch nonce doesn't linger.

Queue content is data (C-4). Every request is re-validated by :mod:`agentteams.proposals`, exactly as a
direct CLI call is. The runner pins the project root, the brief and the policy at start, and stops serving
if the brief changes. Every command and gate it starts runs in the OS sandbox (:mod:`agentteams.confinement`,
P4b). With no usable sandbox it refuses, unless the brief's logged ``allow_unconfined_runs`` opt-out is set.

Stdlib only; integrity-pinned. POSIX only (``fcntl``, ``O_NOFOLLOW``).
"""

from __future__ import annotations

import fcntl
import hashlib
import json
import os
import re
import secrets
import threading
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Callable

from agentteams import confinement as _confinement
from agentteams import proposals as P
from agentteams import sealed_result as _seal
from agentteams.runner_mcp import STATUS_GITIGNORE
from agentteams.atomicio import FileTooLargeError, read_regular_nofollow, replace_no_follow, write_new_atomic

QUEUE_DIR_REL = ".agentteams-queue"
REQUESTS_REL = ".agentteams-queue/requests"
#: R2: the ``agentteams_runner`` MCP server's own queue. The runner derives a request's channel from the directory
#: it arrived in, never from a field the sender writes.
MCP_REQUESTS_REL = ".agentteams-queue/mcp-requests"
ACKS_REL = ".agentteams-queue/acks"
RESULTS_REL = ".agentteams/queue-results"
CLAIMED_REL = ".agentteams/queue-claimed"
LOCK_REL = ".agentteams/runner.lock"
HEARTBEAT_REL = P.RUNNER_HEARTBEAT_REL  # still written: the pinned MCP server reads it
#: Session-readable, runner-written status tree (2026-10-11): the heartbeat and sealed orchestrator results.
STATUS_REL = ".agentteams-status"
STATUS_HEARTBEAT_REL = ".agentteams-status/heartbeat"
SEALED_RESULTS_REL = ".agentteams-status/results"
READY_SUFFIX = ".ready"
#: An orchestrator request with no ``.ready`` marker after this long is a crashed or old client's: refused.
STALE_REQUEST_SECONDS = 60
#: At most this many sealed results are kept; the oldest go first.
SEALED_RESULT_CAP = 500
#: Orchestrator-channel reply keys, held in this process's memory only (@security condition 1).
_REPLY_KEYS: dict[str, bytes] = {}
_KEY_RE = re.compile(r"^[0-9a-f]{64}$")

#: Request kinds the runner serves. Commands and gates run confined (P4b).
KINDS = ("issue-dispatch", "apply-proposal", "run-request", "verify-ledger",
         "stage-proposal", "apply-staged", "reject-staged", "list-staged", "show-staged")
#: ``apply-direct`` is not a request kind: it exists only as the runner's own upgrade of a staged write from an agent
#: with a verified grant (the single decision point, @security C1).
#: The kinds the MCP channel may queue: a write is staged (or direct, with a verified signed grant), a command runs.
#: Everything else (dispatch, ledger checks, approvals) is the orchestrator's.
MCP_KINDS = ("stage-proposal", "run-request")
#: Kinds only the MCP channel may queue (the orchestrator applies its own writes with apply-proposal).
MCP_ONLY_KINDS = ("stage-proposal",)
#: Request directory -> channel.
CHANNELS = {REQUESTS_REL: "orchestrator", MCP_REQUESTS_REL: "mcp"}
REQUEST_MAX_BYTES = 2 * 1024 * 1024
HEARTBEAT_STALE_SECONDS = 15
#: How often the heartbeat thread refreshes the heartbeat, independent of serving (R1): a long command no longer
#: makes the runner look dead to every other agent queueing behind it.
HEARTBEAT_INTERVAL_SECONDS = 3.0
#: Command cap for requests that arrive through the MCP channel (``"channel": "mcp"``). The queue is served one
#: request at a time, because each command's write check diffs the whole worktree before and after it runs; a
#: shorter cap bounds how long one agent's command holds everyone else's tool calls. A request that omits the field
#: gets the entry's own cap, which is never wider than the brief allows.
MCP_COMMAND_TIMEOUT = 120
#: The heartbeat thread stops beating when the serve loop has made no progress for this long, so a stuck main
#: thread can't hide behind a live heartbeat (@security R1 condition 2). Longer than any one request can take.
STALL_SECONDS = 7200 + 600
#: The largest result file the runner writes; bigger results are cut down to fit (R1 condition 4).
RESULT_MAX_BYTES = REQUEST_MAX_BYTES
RESULT_TTL_SECONDS = 300
_ID_RE = re.compile(r"^[0-9a-f]{32}$")


class RunnerError(P.ProposalError):
    """The runner can't serve, or the CLI found no runner answering."""


def _fit_result(result: dict[str, Any]) -> bytes:
    """Serialize *result* within :data:`RESULT_MAX_BYTES`, cutting command output and long lists if needed.

    JSON escaping can grow a byte of output to six, so capped streams alone may not fit (R1 condition 4). The cut
    is marked ``result_cut``; the ledger row holds the authoritative record either way.
    """
    data = json.dumps(result).encode()
    if len(data) <= RESULT_MAX_BYTES:
        return data
    cut = json.loads(data)
    inner = cut.get("result") if isinstance(cut.get("result"), dict) else {}
    for key in ("stdout", "stderr"):
        if isinstance(inner.get(key), str):
            inner[key] = inner[key][:16 * 1024]
    for key in ("undeclared_writes",):
        if isinstance(inner.get(key), list) and len(inner[key]) > 200:
            inner[key] = inner[key][:200] + [f"... and {len(inner[key]) - 200} more"]
    if isinstance(cut.get("error"), str):
        cut["error"] = cut["error"][:4000]
    inner["truncated"] = True
    cut["result_cut"] = True
    data = json.dumps(cut).encode()
    if len(data) <= RESULT_MAX_BYTES:
        return data
    return json.dumps({"id": result.get("id"), "kind": result.get("kind"), "ok": result.get("ok", False),
                       "result_cut": True, "error": "result too large to return; see the ledger"}).encode()


# --- small file helpers -------------------------------------------------------------------------


def _read_regular(path: Path, max_bytes: int) -> bytes:
    """Read a regular file without following a symlink, refusing anything larger than *max_bytes*."""
    try:
        return read_regular_nofollow(path, max_bytes)
    except ValueError as exc:
        raise RunnerError("request too large" if isinstance(exc, FileTooLargeError) else str(exc)) from exc


def _write_new(directory: Path, name: str, data: bytes) -> None:
    """Write *data* to ``directory/name`` atomically: an exclusive temp file, then a rename."""
    directory.mkdir(parents=True, exist_ok=True)
    write_new_atomic(directory, name, data)


def _brief_hash(brief_path: Path) -> str:
    return hashlib.sha256(brief_path.read_bytes()).hexdigest()


def _confined_hash(root: Path) -> str | None:
    """The operator confined file's hash now (None when absent); a custody failure counts as a change."""
    try:
        found = _confinement.read_confined_file(root)
    except (_confinement.ConfinementError, OSError):
        return "unreadable"
    return found[1] if found else None


def _grants_hash(root: Path) -> str | None:
    """The operator direct-grants file's hash now (None when absent); a custody failure counts as a change."""
    from agentteams import mcp_direct_grants as G

    try:
        return G.read_grants(root)[1]
    except P.ProposalError:
        return "unreadable"


def check_installed_readfs(root: Path) -> None:
    """Refuse to serve when the installed Goose read-only file server isn't the shipped one.

    Under the switch the server is installed at ``goose_tool_scoping.READFS_PROTECTED_PATH`` (session
    write-denied) and every recipe launches it. The runner is the trust anchor outside every session, so it
    checks that copy's sha256 against the integrity-pinned ``READFS_SHA256``. A team with no installed copy
    (no Goose readers) passes.

    Args:
        root: The project root.

    Returns:
        None.

    Raises:
        RunnerError: The installed copy is a symlink, not a regular file, or doesn't match the pinned hash.
    """
    # Local import: keeps the frameworks package off the runner's start-up path for teams without Goose.
    from agentteams.frameworks.goose_tool_scoping import READFS_PROTECTED_PATH, READFS_SHA256

    path = root / READFS_PROTECTED_PATH
    for parent in (path.parent.parent, path.parent):  # .agentteams and .agentteams/bin: a linked-in folder could
        if parent.is_symlink():                       # point at agent-writable space, so refuse it outright
            raise RunnerError(f"{parent.relative_to(root)} is a symlink; refusing to serve")
    if not path.exists() and not path.is_symlink():
        return
    try:
        data = _read_regular(path, 4 * 1024 * 1024)
    except (OSError, RunnerError) as exc:
        raise RunnerError(f"{READFS_PROTECTED_PATH} is not a regular file ({exc}); refusing to serve") from exc
    if hashlib.sha256(data).hexdigest() != READFS_SHA256:
        raise RunnerError(f"{READFS_PROTECTED_PATH} doesn't match the shipped read-only file server; refusing to "
                          "serve. Re-render the team with this agentteams install to reinstall it")


def check_installed_runner_mcp(root: Path) -> None:
    """Refuse to serve when the installed ``agentteams_runner`` MCP server isn't the shipped one (R4).

    Same model as :func:`check_installed_readfs`: the copy every granted agent launches lives in the control plane,
    and the runner, the trust anchor outside every session, checks it against the integrity-pinned
    ``runner_mcp.SHA256``. A team with no installed copy (no grants) passes.

    Args:
        root: The project root.

    Returns:
        None.

    Raises:
        RunnerError: The installed copy is a symlink, not a regular file, or doesn't match the pinned hash.
    """
    from agentteams.runner_mcp import PROTECTED_PATH, SHA256

    path = root / PROTECTED_PATH
    for parent in (path.parent.parent, path.parent):
        if parent.is_symlink():
            raise RunnerError(f"{parent.relative_to(root)} is a symlink; refusing to serve")
    if not path.exists() and not path.is_symlink():
        return
    try:
        data = _read_regular(path, 4 * 1024 * 1024)
    except (OSError, RunnerError) as exc:
        raise RunnerError(f"{PROTECTED_PATH} is not a regular file ({exc}); refusing to serve") from exc
    if hashlib.sha256(data).hexdigest() != SHA256:
        raise RunnerError(f"{PROTECTED_PATH} doesn't match the shipped agentteams_runner server; refusing to serve. "
                          "Re-render the team with this agentteams install to reinstall it")


def check_installed_servers(root: Path) -> None:
    """Both control-plane MCP servers: Goose's read-only file server and ``agentteams_runner``.

    Args:
        root: The project root.

    Returns:
        None.

    Raises:
        RunnerError: Either installed copy is not the shipped one.
    """
    check_installed_readfs(root)
    check_installed_runner_mcp(root)


def check_wasm_runtimes(root: Path, policy: P.Policy) -> None:
    """Runner start (WASM plan P12): every runtime a ``sandbox: wasm`` jail needs is installed and matches its pins.

    Fails closed at start rather than at the first queued command; each run re-hashes again before it executes.

    Args:
        root: The project root.
        policy: The loaded policy.

    Returns:
        None.

    Raises:
        RunnerError: A wasm jail's wasmtime or interpreter is absent or does not match its pin.
    """
    from agentteams import runner_wasm

    try:
        runner_wasm.check_runtimes(root, policy.confined)
    except runner_wasm.RunnerWasmError as exc:
        raise RunnerError(f"{exc}; run `agentteams --wasm-install --project {root}` outside every agent session") \
            from exc


# --- the runner ---------------------------------------------------------------------------------


class Runner:
    """Serve one project's queue. Construct it, then call :meth:`serve_once` or :meth:`serve_forever`."""

    def __init__(self, root: Path, brief_path: Path, policy: P.Policy, *, key_file: str | None = None) -> None:
        """Pin the project, the brief and the policy, take custody of the key and the runner lock.

        Args:
            root: The project root.
            brief_path: The project brief the policy came from (its hash is pinned).
            policy: The policy loaded from that brief.
            key_file: The ledger key file; defaults as in :func:`proposals.use_key_file`.

        Raises:
            RunnerError: When the brief is unreadable or doesn't set the switch, a queue directory is a
                symlink, or another runner holds the lock.
            ProposalError: When the key file is unusable.
        """
        self.root = root.resolve()
        self.brief_path = brief_path.resolve()
        self.policy = policy
        try:
            raw = self.brief_path.read_bytes()  # one read: the pinned hash and the switch check see the same bytes
            switch = json.loads(raw).get("write_policy")
        except (OSError, ValueError, AttributeError) as exc:
            raise RunnerError(f"cannot read the brief: {exc}") from exc
        self.brief_sha = hashlib.sha256(raw).hexdigest()
        self._brief = json.loads(raw)
        if switch != "orchestrator-only":
            # Without the switch, session sandboxes don't write-deny .agentteams/, so results could be forged.
            raise RunnerError('the brief does not set write_policy "orchestrator-only"; the runner serves only '
                              "teams under the switch")
        for rel in (".agentteams", QUEUE_DIR_REL, REQUESTS_REL, MCP_REQUESTS_REL, ACKS_REL, RESULTS_REL, CLAIMED_REL,
                    STATUS_REL, SEALED_RESULTS_REL):
            if (self.root / rel).is_symlink():
                raise RunnerError(f"{rel} is a symlink; refusing to serve")
        leaked = [name for name in P.KEY_ENV if os.environ.get(name)]
        if leaked:
            # A confined child can read this process's exec-time environment (KERN_PROCARGS2): never hold a key
            # there, even an unused one.
            raise RunnerError(f"unset {', '.join(leaked)} before starting the runner; it reads the key from its "
                              "key file only, and a confined child could read this process's environment")
        P.use_key_file(key_file)
        # R5: verified operator-signed direct-write grants. Only these agents may write directly; the file is pinned.
        from agentteams import mcp_direct_grants as G

        try:
            self.direct_grants, self.grant_problems, self.grants_sha = G.active_grants(self.root, policy, self._brief)
        except P.ProposalError as exc:
            raise RunnerError(f"direct-write grants: {exc}") from exc
        self.direct_counts: dict[str, int] = {}
        if self.direct_grants:
            try:  # counted once, from a verified ledger, then kept in memory (R5 condition 3)
                self.direct_counts = G.count_direct_writes(self.root)
            except P.ProposalError as exc:
                self.grant_problems.append(f"no direct grant is used: {exc}")
                self.direct_grants = {}
        policy.direct_agents = frozenset(self.direct_grants)
        (self.root / ".agentteams").mkdir(mode=0o700, exist_ok=True)
        self._lock_fd = os.open(self.root / LOCK_REL, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
        try:
            fcntl.flock(self._lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            os.close(self._lock_fd)
            raise RunnerError("another runner is already serving this project") from exc
        for rel in (REQUESTS_REL, MCP_REQUESTS_REL, ACKS_REL):
            (self.root / rel).mkdir(parents=True, exist_ok=True)  # session-writable by design
        for rel in (RESULTS_REL, CLAIMED_REL):
            (self.root / rel).mkdir(mode=0o700, parents=True, exist_ok=True)
        for rel in (STATUS_REL, SEALED_RESULTS_REL):  # session-readable, never session-writable
            (self.root / rel).mkdir(mode=0o755, parents=True, exist_ok=True)
        if not os.path.lexists(self.root / STATUS_REL / ".gitignore"):  # a team rendered before the file shipped
            replace_no_follow(self.root / STATUS_REL / ".gitignore", STATUS_GITIGNORE)  # via a no-follow dir handle
        self._stop_heartbeat = threading.Event()
        self._progress = time.monotonic()
        #: The last heartbeat write failure (None when the last beat succeeded), for the serve loop to report.
        self.heartbeat_error: str | None = None
        self._heartbeat_thread: threading.Thread | None = None
        try:
            check_installed_servers(self.root)
            check_wasm_runtimes(self.root, policy)
        except RunnerError:
            self.close()
            raise
        self._heartbeat()
        if self.direct_grants or self.grant_problems:
            P.record(self.root, {"action": "direct-grants-loaded",
                                 "active": sorted(g["grant_id"] for g in self.direct_grants.values()),
                                 "key_fingerprints": sorted({G.key_fingerprint(str(g["key_id"]), str(g["signature"]),
                                                                               self.root)
                                                             for g in self.direct_grants.values()}),
                                 "problems": [p[:200] for p in self.grant_problems][:10]})
        self._heartbeat_thread = threading.Thread(target=self._heartbeat_loop, name="agentteams-runner-heartbeat",
                                                  daemon=True)
        self._heartbeat_thread.start()

    def _heartbeat_loop(self) -> None:
        while not self._stop_heartbeat.wait(HEARTBEAT_INTERVAL_SECONDS):
            if time.monotonic() - self._progress > STALL_SECONDS:
                self.heartbeat_error = "the serve loop made no progress; heartbeat stopped"
                continue  # stale heartbeat: clients see no runner, and the operator restarts it
            try:
                self._heartbeat()
                self.heartbeat_error = None
            except OSError as exc:  # a missed beat only makes clients wait; the next beat retries
                self.heartbeat_error = str(exc)

    def close(self) -> None:
        """Release the runner lock and remove the heartbeat (the lock file itself stays, on purpose).

        Raises:
            Nothing.
        """
        self._stop_heartbeat.set()
        if self._heartbeat_thread is not None:
            self._heartbeat_thread.join()  # wakes at once on the event; only then is no beat in flight
        (self.root / HEARTBEAT_REL).unlink(missing_ok=True)
        (self.root / STATUS_HEARTBEAT_REL).unlink(missing_ok=True)
        os.close(self._lock_fd)

    def _heartbeat(self) -> None:
        beat = str(time.time()).encode()  # a timestamp only: no hostname or path (S-8)
        # The status heartbeat first: it is the orchestrator's liveness signal; the legacy one serves the MCP server.
        _write_new(self.root / STATUS_REL, Path(STATUS_HEARTBEAT_REL).name, beat)
        # Never mid-beat under a command's before/after snapshot (M6-F6). A snapshot can take seconds, so skip this
        # legacy beat rather than wait: the status beat above stays live, and the next tick retries.
        if P.RUNNER_STATE_LOCK.acquire(blocking=False):
            try:
                _write_new(self.root / ".agentteams", Path(HEARTBEAT_REL).name, beat)
            finally:
                P.RUNNER_STATE_LOCK.release()

    def _identity_args(self, request: dict[str, Any], channel: str) -> dict[str, Any]:
        """Channel rules for the proposal engine's identity check (R2).

        MCP channel: only :data:`MCP_KINDS`, from a ``via_agent`` that still holds an ``mcp_grants`` entry (so a
        revoked grant binds live dispatches once the runner restarts with the new brief), and the nonce must resolve
        to that ``via_agent`` (the server instance's slug, fixed in the agent's canonical front matter). The check runs inside the engine's own
        attempt-counted lookup, and every nonce problem gives one uniform refusal, so the channel can't be used to
        test whether a nonce is live or whose it is. Orchestrator channel: agents in ``policy.mcp_agents`` are
        refused, and so is any nonce issued to an agent while it held a grant (signed ``mcp`` flag), so revoking a
        grant never moves its live nonces onto this queue. ``via_agent`` is written by the sender: it stops an honest server replaying another agent's nonce,
        not a tampered server or a hand-written request file. Against those the defence is that no agent can read
        the queue (R1 Read denies, Goose readfs) and the server's launch integrity (R4).
        """
        if channel == "mcp":
            if request.get("kind") not in MCP_KINDS:
                raise RunnerError(f"the MCP channel can't queue {request.get('kind')!r}")
            via = request.get("via_agent")
            if not (isinstance(via, str) and via):
                raise RunnerError("an MCP-channel request must name its server instance's agent (via_agent)")
            if via not in self.policy.mcp_agents:
                raise P.ProposalError(P._CHANNEL_REFUSAL)  # same answer as any bad nonce: no liveness oracle
            return {"expect_agent": via}
        if request.get("kind") in MCP_ONLY_KINDS:
            raise RunnerError(f"{request.get('kind')!r} comes only from an agent's agentteams_runner server")
        artifact = request.get("artifact")
        row = P.dispatch_record(self.root, artifact.get("dispatch")) if isinstance(artifact, dict) else None
        if row and row.get("mcp"):  # binds after revocation too: the flag is signed in at issue time
            raise RunnerError("this dispatch was issued for the agent's agentteams_runner server; refused on the "
                              "orchestrator's queue")
        return {"refuse_agents": self.policy.mcp_agents}

    def _handle(self, request: dict[str, Any], channel: str = "orchestrator") -> dict[str, Any]:
        ident = self._identity_args(request, channel)
        kind = request.get("kind")
        if kind == "issue-dispatch":
            agent = str(request.get("agent") or "")
            if agent in self.policy.direct_agents:  # @security C6: a direct agent's nonce is shorter-lived and narrower
                from agentteams import mcp_direct_grants as G

                return {"nonce": P.issue_dispatch(self.root, agent, ttl_hours=G.DIRECT_TTL_HOURS,
                                                  max_uses=G.DIRECT_MAX_USES, mcp=True)}
            return {"nonce": P.issue_dispatch(self.root, agent, mcp=agent in self.policy.mcp_agents)}
        if kind == "apply-proposal":
            return P.apply_proposal(request.get("artifact"), root=self.root, policy=self.policy,
                                    dry_run=bool(request.get("dry_run")), confine=True, **ident)
        if kind == "run-request":
            cap = MCP_COMMAND_TIMEOUT if channel == "mcp" else None
            return P.run_request(request.get("artifact"), root=self.root, policy=self.policy,
                                 dry_run=bool(request.get("dry_run")), confine=True, timeout_cap=cap, **ident)
        if kind == "verify-ledger":
            return {"problems": P.verify_ledger(self.root)}
        if kind in ("stage-proposal", "apply-direct", "apply-staged", "reject-staged", "list-staged", "show-staged"):
            return self._handle_staging(request, kind, ident)
        raise RunnerError("unknown request kind")

    def _handle_staging(self, request: dict[str, Any], kind: str, ident: dict[str, Any]) -> Any:
        from agentteams import proposal_staging as S

        artifact = request.get("artifact")
        if (kind == "stage-proposal" and isinstance(artifact, dict) and artifact.get("kind") == "change-proposal"
                and str(ident.get("expect_agent")) in self.direct_grants):
            # The single decision point for direct writes (@security C1): generated agents always submit staged
            # writes; the runner applies one directly only when that agent's operator-signed grant verified at start.
            # Deletions never upgrade (C-5).
            kind = "apply-direct"
        if kind == "stage-proposal":
            return S.stage_proposal(artifact, root=self.root, policy=self.policy, confine=True,
                                    expect_agent=ident.get("expect_agent"))
        if kind == "apply-direct":
            agent = ident.get("expect_agent")
            grant = self.direct_grants.get(str(agent))
            if grant is None:  # never on policy membership alone: the grant carries the caps
                raise P.ProposalError(f"{agent} holds no verified direct-write grant; stage the proposal instead")
            artifact = request.get("artifact")
            self._require_direct_nonce(artifact)
            result = S.apply_direct(artifact, root=self.root, policy=self.policy, grant=grant,
                                    used=self.direct_counts.get(grant["grant_id"], 0), confine=True,
                                    expect_agent=agent)
            self.direct_counts[grant["grant_id"]] = self.direct_counts.get(grant["grant_id"], 0) + 1
            return result
        if kind == "apply-staged":
            return S.apply_staged(request.get("sid"), root=self.root, policy=self.policy, confine=True)
        if kind == "reject-staged":
            return S.reject_staged(request.get("sid"), root=self.root, reason=str(request.get("reason") or ""))
        if kind == "list-staged":
            return {"staged": S.list_staged(self.root)}
        return S.show_staged(request.get("sid"), root=self.root)

    def _require_direct_nonce(self, artifact: Any) -> None:
        """A direct write's nonce must carry the narrow direct limits (R5 condition 4): one issued with the default
        limits (before the grant loaded, or outside the runner) is refused."""
        from agentteams import mcp_direct_grants as G

        nonce = artifact.get("dispatch") if isinstance(artifact, dict) else None
        row = P.dispatch_record(self.root, nonce)
        if row is None:
            raise P.ProposalError(P._CHANNEL_REFUSAL)
        expires = datetime.fromisoformat(str(row.get("expires")))
        if int(row.get("max_uses", P.DISPATCH_MAX_USES)) > G.DIRECT_MAX_USES or \
                expires > datetime.now(UTC) + timedelta(hours=G.DIRECT_TTL_HOURS, minutes=1):
            raise P.ProposalError(P._CHANNEL_REFUSAL)  # uniform: no liveness oracle (R7 review, C3 note)

    def _open_session_dir(self, rel: str) -> int:
        """Open a session-writable queue dir without following a symlink anywhere in its last component."""
        try:
            return os.open(self.root / rel, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        except OSError as exc:
            raise RunnerError(f"{rel} is not a plain directory (a symlink?); refusing to serve") from exc

    def _serve_request(self, requests_fd: int, name: str, channel: str = "orchestrator") -> None:
        request_id = name[: -len(".json")]
        claimed = self.root / CLAIMED_REL / name
        claimed_fd = os.open(self.root / CLAIMED_REL, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:  # claim it relative to the opened dir: a swapped-in symlinked dir can't redirect the rename
            os.rename(name, name, src_dir_fd=requests_fd, dst_dir_fd=claimed_fd)
        finally:
            os.close(claimed_fd)
        result: dict[str, Any] = {"id": request_id, "ok": False}
        reply_key: bytes | None = None
        try:  # P5 measurement: how long the request waited in the queue, and how long serving it took
            result["queue_wait_ms"] = int((time.time() - os.stat(claimed, follow_symlinks=False).st_mtime) * 1000)
        except OSError:
            result["queue_wait_ms"] = None
        served_from = time.monotonic()
        try:
            try:
                request = json.loads(_read_regular(claimed, REQUEST_MAX_BYTES))
            except (OSError, ValueError) as exc:
                # Never echo request content: a request symlinked to a secret would leak it.
                raise RunnerError("unreadable request (not a regular JSON file)") from exc
            if channel == "orchestrator":  # first, so every later refusal is sealed too
                key_hex = request.pop("reply_key", None) if isinstance(request, dict) else None
                if not (isinstance(key_hex, str) and _KEY_RE.fullmatch(key_hex)):
                    # Never answer in the clear where the session can read it: a client without a reply key is
                    # older than the sealed channel (downgrade refused, 2026-10-11).
                    raise RunnerError("this client is older than the runner's sealed orchestrator channel; use an "
                                      "agentteams CLI of the runner's version")
                reply_key = bytes.fromhex(key_hex)
            if not isinstance(request, dict) or request.get("kind") not in KINDS:
                raise RunnerError("unknown request kind")
            result["kind"] = request["kind"]
            result["result"] = self._handle(request, channel)
            result["ok"] = True
        except P.UndeclaredWritesError as exc:
            result.update(error=str(exc), exit=3, result=exc.result)
        except P.ProposalError as exc:
            result.update(error=str(exc), exit=1)
        finally:
            claimed.unlink(missing_ok=True)
        result["serve_ms"] = int((time.monotonic() - served_from) * 1000)
        if reply_key is not None:  # sealed once per reply key, then the key is dropped
            _write_new(self.root / SEALED_RESULTS_REL, f"{request_id}.sealed",
                       _seal.seal(reply_key, request_id, _fit_result(result)))
        else:
            _write_new(self.root / RESULTS_REL, name, _fit_result(result))

    def _expire_results(self) -> None:
        now = time.time()
        acks_fd = self._open_session_dir(ACKS_REL)
        try:
            acks = {e.name for e in os.scandir(acks_fd) if _ID_RE.fullmatch(e.name)}
            for path in (self.root / RESULTS_REL).glob("*.json"):
                if path.stem in acks or now - path.stat().st_mtime > RESULT_TTL_SECONDS:
                    path.unlink(missing_ok=True)
            sealed = sorted((self.root / SEALED_RESULTS_REL).glob("*.sealed"), key=lambda p: p.stat().st_mtime)
            for index, path in enumerate(sealed):
                if (path.stem in acks or now - path.stat().st_mtime > RESULT_TTL_SECONDS
                        or index < len(sealed) - SEALED_RESULT_CAP):
                    path.unlink(missing_ok=True)
            for name in acks:
                if not ((self.root / RESULTS_REL / f"{name}.json").exists()
                        or (self.root / SEALED_RESULTS_REL / f"{name}.sealed").exists()):
                    os.unlink(name, dir_fd=acks_fd)  # relative to the opened dir: never outside it
        finally:
            os.close(acks_fd)

    def serve_once(self) -> int:
        """Serve every request queued now.

        Returns:
            How many requests were served.

        Raises:
            RunnerError: When the brief changed since start (the runner must be restarted).
        """
        if _brief_hash(self.brief_path) != self.brief_sha:
            raise RunnerError("the brief changed since the runner started; restart it to load the new policy")
        if _confined_hash(self.root) != self.policy.confined_file_sha:
            raise RunnerError("the operator confined_programs file changed since the runner started; restart it")
        if _grants_hash(self.root) != self.grants_sha:
            raise RunnerError("the operator direct-grants file changed since the runner started; restart it")
        # Re-checked every poll. This DETECTS a swapped server and stops serving; it doesn't stop Goose launching
        # it. Prevention is the session sandbox's write-deny on .agentteams/ (--check-wiring requires it live).
        check_installed_servers(self.root)
        self._progress = time.monotonic()
        self._heartbeat()
        self._expire_results()
        served = 0
        for rel, channel in CHANNELS.items():
            requests_fd = self._open_session_dir(rel)
            try:
                entries = sorted(os.scandir(requests_fd), key=lambda e: e.name)
                names = {e.name for e in entries}
                for entry in entries:
                    if channel == "orchestrator" and entry.name.endswith(READY_SUFFIX):
                        if entry.name[: -len(READY_SUFFIX)] + ".json" not in names:  # a marker without its request
                            os.unlink(entry.name, dir_fd=requests_fd)
                        continue
                    if not (entry.name.endswith(".json") and _ID_RE.fullmatch(entry.name[: -len(".json")])):
                        continue  # temp files, stray names: ignored, never opened
                    if not entry.is_file(follow_symlinks=False):
                        os.unlink(entry.name, dir_fd=requests_fd)
                        continue
                    if channel == "orchestrator":
                        ready = entry.name[: -len(".json")] + READY_SUFFIX
                        if ready in names:
                            os.unlink(ready, dir_fd=requests_fd)
                        elif time.time() - entry.stat(follow_symlinks=False).st_mtime < STALE_REQUEST_SECONDS:
                            continue  # still being written: served once its marker exists
                        # else: no marker after STALE_REQUEST_SECONDS (an old client's atomic rename, or a crash):
                        # served, and an old client is refused by the reply-key check.
                    self._serve_request(requests_fd, entry.name, channel)
                    self._progress = time.monotonic()
                    served += 1
            finally:
                os.close(requests_fd)
        return served

    def serve_forever(self, *, poll_seconds: float = 0.3, should_stop: Callable[[], bool] = lambda: False) -> None:
        """Serve until *should_stop* returns True or the brief changes.

        Args:
            poll_seconds: Delay between queue scans.
            should_stop: Checked after each scan.

        Returns:
            None, once *should_stop* returns True.

        Raises:
            RunnerError: When the brief changed since start.
        """
        while not should_stop():
            self.serve_once()
            time.sleep(poll_seconds)


# --- the client (the orchestrator's CLI) --------------------------------------------------------


def runner_alive(root: Path) -> bool:
    """Whether a runner has written a heartbeat for *root* recently.

    Args:
        root: The project root.

    Returns:
        True when the heartbeat is fresher than :data:`HEARTBEAT_STALE_SECONDS`.

    Raises:
        Nothing.
    """
    try:  # the status tree: readable inside a Claude session, where .agentteams/ is not (2026-10-11)
        beat = read_regular_nofollow(root / STATUS_HEARTBEAT_REL, 64)
        return time.time() - float(beat) < HEARTBEAT_STALE_SECONDS
    except (OSError, ValueError):
        return False


def _create_exclusive(directory: Path, name: str, data: bytes) -> None:
    """Create ``directory/name`` with one exclusive open and write *data*: no stat, no temp file, no rename.

    Inside a Claude session the queue tree is read-denied, which still allows creating a new file in it but not
    renaming one into it (measured 2026-10-11).
    """
    fd = os.open(directory / name, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o600)
    try:
        view = memoryview(data)
        while view:
            view = view[os.write(fd, view):]
        os.fsync(fd)
    finally:
        os.close(fd)


def enqueue(root: Path, request: dict[str, Any], *, channel: str = "orchestrator") -> str:
    """Queue *request* for the runner and return its id.

    Args:
        root: The project root.
        request: ``{"kind": ..., ...}``. It never carries a root, brief or policy: the runner pins those.
        channel: ``"orchestrator"`` (the CLI) or ``"mcp"`` (the ``agentteams_runner`` server), which picks the
            queue directory; the runner reads the channel from the directory.

    Returns:
        The request id.

    Raises:
        RunnerError: When no runner is serving *root*.
    """
    if not runner_alive(root):
        raise RunnerError(f"no runner is serving this project (no fresh {HEARTBEAT_REL}); the operator starts one "
                          "outside any agent session: agentteams --serve-requests --project <root> "
                          "--description <brief>")
    rel = {v: k for k, v in CHANNELS.items()}.get(channel)
    if rel is None:
        raise RunnerError(f"unknown channel {channel!r}")
    request_id = secrets.token_hex(16)
    if channel != "orchestrator":
        _write_new(root / rel, f"{request_id}.json", json.dumps(request).encode())
        return request_id
    reply_key = _seal.new_reply_key()
    try:
        _create_exclusive(root / rel, f"{request_id}.json", json.dumps({**request, "reply_key": reply_key.hex()}).encode())
        _create_exclusive(root / rel, f"{request_id}{READY_SUFFIX}", b"")
    except OSError as exc:
        raise RunnerError(f"can't queue the request in {rel}: {exc.strerror or exc}") from exc
    _REPLY_KEYS[request_id] = reply_key  # memory only: never written to disk or printed
    return request_id


def poll_result(root: Path, request_id: str) -> dict[str, Any] | None:
    """Return the runner's result for *request_id* if it is ready (and acknowledge it), else None. Never blocks.

    Args:
        root: The project root.
        request_id: From :func:`enqueue`.

    Returns:
        The result, as :func:`wait_result` returns it, or None while the request is queued or running.

    Raises:
        RunnerError: On a bad id, or a runner that stopped answering while the request is still pending.
    """
    if not _ID_RE.fullmatch(request_id):
        raise RunnerError("bad request id")
    sealed_path = root / SEALED_RESULTS_REL / f"{request_id}.sealed"
    key = _REPLY_KEYS.get(request_id)
    try:
        blob = read_regular_nofollow(sealed_path, _seal.BUCKETS[-1] + 4096)
    except FileNotFoundError:
        blob = None
    except (OSError, ValueError) as exc:
        raise RunnerError(f"can't read the result: {exc}") from exc
    if blob is not None:
        if key is None:
            # Another process's request (--wait-result): its reply key never left that process, so only the fact
            # that the runner finished is knowable here.
            return {"id": request_id, "ok": None, "sealed": True,
                    "note": "the runner finished this request; its result is sealed to the process that queued it. "
                            "Re-query (--list-staged / --show-staged) to see the outcome."}
        try:
            result = json.loads(_seal.open_sealed(key, request_id, blob))
        except (_seal.SealError, ValueError) as exc:
            raise RunnerError(f"refusing a result that failed verification: {exc}") from exc
        del _REPLY_KEYS[request_id]
        try:
            _create_exclusive(root / ACKS_REL, request_id, b"")
        except OSError as exc:  # optional: an unacked sealed result is unreadable to others and expires
            result["ack_error"] = exc.strerror or str(exc)
        return result
    legacy = root / RESULTS_REL / f"{request_id}.json"
    try:  # MCP channel, or an old client outside the sandbox
        has_legacy = key is None and legacy.exists()
    except PermissionError:
        has_legacy = False  # inside a Claude session the control plane is read-denied
    if has_legacy:
        result = json.loads(_read_regular(legacy, REQUEST_MAX_BYTES * 2))
        _write_new(root / ACKS_REL, request_id, b"")
        return result
    if not runner_alive(root):
        raise RunnerError("the runner stopped answering; restart it and re-queue the request")
    return None


def wait_result(root: Path, request_id: str, *, timeout: float = 120.0) -> dict[str, Any]:
    """Wait for the runner's result for *request_id*, then acknowledge it so the runner deletes it.

    Args:
        root: The project root.
        request_id: From :func:`enqueue`.
        timeout: Seconds to wait.

    Returns:
        The result: ``{"id", "kind", "ok", "result"?, "error"?, "exit"?}``.

    Raises:
        RunnerError: On a bad id, a timeout, or a runner that stopped answering.
    """
    if not _ID_RE.fullmatch(request_id):
        raise RunnerError("bad request id")
    deadline = time.time() + timeout
    while time.time() < deadline:
        result = poll_result(root, request_id)
        if result is not None:
            return result
        time.sleep(0.2)
    raise RunnerError(f"no result for {request_id} within {timeout:.0f}s; wait longer with --wait-result")
