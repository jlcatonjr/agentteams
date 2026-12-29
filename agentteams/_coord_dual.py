"""_coord_dual.py — the ``dual`` coordination backend and ``--backend-diff`` (Phase 2, PR-3).

``AGENTTEAMS_COORD_BACKEND=dual`` keeps Maildir the source of truth: every write goes to Maildir
first, then the state of each envelope it touched is mirrored to ``bus.db``. All reads come from
Maildir. A mirror failure is logged and counted, never raised: the Maildir operation has already
succeeded and nothing is lost. Because the mirror copies **state** rather than replaying the
operation, the next mirror of the same id repairs an earlier failure, and :func:`backend_diff`
shows what is still out of step.

Seam rules on the mirror path:

- **C1.** An envelope this team wrote (an enqueue, an ack reply, a dead-letter bounce) must carry
  the bound team as ``from``; an envelope it received must carry it as ``to``. Anything else is
  refused (logged and counted), never mirrored.
- **C3.** The folder holding ``bus.db`` and every ancestor up to ``$HOME`` is checked before each
  mirror, and :func:`agentteams._bus_db.open_bus_db` checks again.
- **C8.** The ``exclusive`` privilege profile refuses ``dual`` outright.
"""

from __future__ import annotations

import collections
import datetime as _dt
import logging
import os
import sqlite3
import threading
from pathlib import Path
from typing import Any, Iterable, Mapping

from agentteams._coord_backend import (
    ExclusiveProfileError,
    MaildirBackend,
    is_exclusive_profile,
    selected_backend_name,
)

_LOG = logging.getLogger(__name__)
_STATES: tuple[str, ...] = ("new", "cur", "done", "dlq")
#: Errors a mirror may raise. They are logged and counted; the Maildir result stands.
_MIRROR_ERRORS: tuple[type[BaseException], ...] = (OSError, ValueError, TypeError, AttributeError, sqlite3.Error)
_FAILURES: collections.Counter[str] = collections.Counter()
_FAILURES_LOCK = threading.Lock()

#: Envelope keys ``--backend-diff`` compares, besides the message id and its state.
DIFF_FIELDS: tuple[str, ...] = (
    "ts", "from", "to", "subject", "body", "handoff_id", "status", "directive_id", "idempotency_key",
    "attempt", "correlation_id", "in_reply_to", "message_type", "priority", "expires_at", "not_before",
    "is_ack_reply", "artifacts", "enc_version", "to_agent", "from_agent", "claimed_at", "lease_seconds",
    "lease_renewals", "last_nack_reason", "last_nack_at", "dlq_reason", "encryption",
    "to_instance", "from_instance", "claimed_by",
)


class MirrorRefused(ValueError):
    """A mirror was refused at the seam (C1: the envelope does not belong to the bound team)."""


def default_bus_db_path(bus_dir: Path) -> Path:
    """Return the ``bus.db`` that mirrors the Maildir bus at *bus_dir*: ``bus.db`` beside it.

    Args:
        bus_dir: Maildir bus root (``~/.agentteams/bus``, so ``~/.agentteams/bus.db``).

    Returns:
        The absolute ``bus.db`` path (made absolute without resolving symlinks).

    Raises:
        Nothing.
    """
    return Path(os.path.abspath(bus_dir)).parent / "bus.db"


def mirror_failures() -> dict[str, int]:
    """Return the mirror failures counted in this process, by operation.

    Returns:
        ``{operation: count}``.

    Raises:
        Nothing.
    """
    with _FAILURES_LOCK:
        return dict(_FAILURES)


def _count_failure(op: str, target: str, exc: BaseException) -> None:
    with _FAILURES_LOCK:
        _FAILURES[op] += 1
    _LOG.warning("dual-write: bus.db mirror of %s %s failed, Maildir unaffected: %s: %s",
                 op, target, type(exc).__name__, exc)


class DualBackend(MaildirBackend):
    """Maildir as the source of truth, with every write mirrored to ``bus.db``."""

    name = "dual"

    def __init__(self, bus_dir: Path, team: str, *, db_path: Path | None = None,
                 environ: Mapping[str, str] | None = None) -> None:
        """Bind the Maildir bus at *bus_dir* and its ``bus.db`` mirror to *team*.

        Args:
            bus_dir: Maildir bus root.
            team: Bound team slug.
            db_path: ``bus.db`` path; defaults to :func:`default_bus_db_path`.
            environ: Environment for the C8 check; defaults to :data:`os.environ`.

        Raises:
            ExclusiveProfileError: Under the ``exclusive`` privilege profile (C8).
            ValueError: If *team* is not a valid slug.
        """
        if is_exclusive_profile(environ):
            raise ExclusiveProfileError("dual-write needs bus.db, which privilege_profile 'exclusive' "
                                        "disables (C8, fail-closed); use AGENTTEAMS_COORD_BACKEND=maildir")
        super().__init__(bus_dir, team)
        self.db_path = Path(db_path) if db_path is not None else default_bus_db_path(self.bus_dir)
        self.mirror_failures = 0
        self._notify_queue: list[str] = []

    # -- the mirror -----------------------------------------------------------------------------

    def _locate(self, team: str, msg_id: str) -> tuple[dict[str, Any], str] | None:
        reader = MaildirBackend(self.bus_dir, team)
        for state in _STATES:
            env = reader.get(msg_id, state)
            if env is not None:
                return env, state
        return None

    def _mirror_one(self, op: str, team: str, msg_id: str, role: str) -> None:
        from agentteams import _bus_db_ops
        from agentteams._local_db import verify_ancestors

        found = self._locate(team, msg_id)
        if found is None:
            raise FileNotFoundError(f"{team}/{msg_id} is in no Maildir bucket")
        env, state = found
        party = "from" if role == "sender" else "to"
        if str(env.get(party) or "") != self.team or str(env.get("to") or "") != team:
            raise MirrorRefused(f"C1: {op} of {msg_id} by {self.team!r} would mirror an envelope with "
                                f"from={env.get('from')!r} to={env.get('to')!r}")
        verify_ancestors(self.db_path.parent)  # C3, at the seam
        _bus_db_ops.mirror_envelope(self.db_path, env, state=state)

    def _notify(self, *teams: str) -> None:
        """Hold the watermark refresh until the mirror has committed (see :meth:`_flush_notify`)."""
        self._notify_queue.extend(teams)

    def _flush_notify(self) -> None:
        """Refresh the held watermarks: after the Maildir rename *and* the ``bus.db`` commit."""
        teams, self._notify_queue = self._notify_queue, []
        if teams:
            MaildirBackend._notify(self, *teams)

    def _mirror(self, op: str, items: Iterable[tuple[str, str, str]]) -> None:
        """Mirror each ``(team, msg_id, role)``; *role* says whether the bound team sent or received it.

        The held watermark refresh runs afterwards, whatever the mirror did.
        """
        try:
            for team, msg_id, role in items:
                if not msg_id:
                    continue
                try:
                    self._mirror_one(op, team, msg_id, role)
                except _MIRROR_ERRORS as exc:
                    self.mirror_failures += 1
                    _count_failure(op, f"{team}/{msg_id}", exc)
        finally:
            self._flush_notify()

    def _bounce_item(self, msg_id: str) -> tuple[str, str, str] | None:
        """Find the dlq-bounce a dead-lettered id produced; reads only, never creates a folder.

        The sender comes from the dead-lettered envelope, so it is validated as a team slug before
        it is joined into any path (CWE-22).
        """
        from agentteams._coord_team_discovery import validate_team_slug

        env = self.get(msg_id, "dlq")
        raw = (env or {}).get("from")
        if not raw:
            return None
        sender = validate_team_slug(str(raw), "sender")
        if sender == self.team or (self.bus_dir / sender).is_symlink() or not (self.bus_dir / sender).is_dir():
            return None
        key = f"dlq-bounce:{self.team}:{msg_id}"
        reader = MaildirBackend(self.bus_dir, sender)
        for state in _STATES:
            for _path, bounce in reader.read_bucket(state):
                if bounce.get("idempotency_key") == key and bounce.get("id"):
                    return (sender, str(bounce["id"]), "sender")
        return None

    def _mirror_bounces(self, op: str, dead: Iterable[str]) -> None:
        """Mirror the bounce of each dead-lettered id; a lookup failure is logged and counted, never raised."""
        items: list[tuple[str, str, str]] = []
        for msg_id in dead:
            try:
                found = self._bounce_item(msg_id)
            except _MIRROR_ERRORS as exc:
                self.mirror_failures += 1
                _count_failure(op, f"{self.team}/{msg_id} bounce lookup", exc)
                continue
            if found is not None:
                items.append(found)
        self._mirror(op, items)

    # -- writes: Maildir first, then the mirror ---------------------------------------------------

    def enqueue(self, *, recipient: str, subject: str, body: str, **fields: Any) -> dict[str, Any]:
        """Enqueue to Maildir, then mirror (see :meth:`MaildirBackend.enqueue`)."""
        res = super().enqueue(recipient=recipient, subject=subject, body=body, **fields)
        self._mirror("enqueue", [(str(res.get("to") or recipient), str(res.get("id") or ""), "sender")])
        return res

    def claim(self, *, lease_seconds: int = 300, agent: str | None = None,
              claimed_by_agent: str = "", instance_id: str = "",
              now: _dt.datetime | None = None) -> dict[str, Any] | None:
        """Claim from Maildir, then mirror the claimed envelope."""
        res = super().claim(
            lease_seconds=lease_seconds, agent=agent,
            claimed_by_agent=claimed_by_agent, instance_id=instance_id, now=now,
        )
        if res is not None:
            self._mirror("claim", [(self.team, str(res.get("id") or ""), "recipient")])
        return res

    def claim_specific(self, msg_path: Path, *, lease_seconds: int = 300,
                       claimed_by_agent: str = "", instance_id: str = "") -> dict[str, Any] | None:
        """Claim one ``new/`` envelope by path, then mirror it."""
        res = super().claim_specific(
            msg_path, lease_seconds=lease_seconds,
            claimed_by_agent=claimed_by_agent, instance_id=instance_id,
        )
        if res is not None:
            self._mirror("claim", [(self.team, str(res.get("id") or ""), "recipient")])
        return res

    def quarantine(self, msg_path: Path) -> Path:
        """Quarantine in Maildir, then drop the row from ``bus.db`` (it is no longer delivered)."""
        from agentteams import _bus_db_ops

        dest = super().quarantine(msg_path)
        try:
            _bus_db_ops.delete_mirrored(self.db_path, team=self.team, msg_id=dest.stem)
        except _MIRROR_ERRORS as exc:
            self.mirror_failures += 1
            _count_failure("quarantine", f"{self.team}/{dest.stem}", exc)
        self._flush_notify()
        return dest

    def ack(self, *, msg_id: str, outcome: str = "closed", **options: Any) -> dict[str, Any]:
        """Ack in Maildir, then mirror the acked envelope and any reply."""
        res = super().ack(msg_id=msg_id, outcome=outcome, **options)
        items = [(self.team, str(res["id"]), "recipient")]
        reply = res.get("reply") or {}
        if reply.get("notified"):
            items.append((str(reply.get("to") or ""), str(reply.get("id") or ""), "sender"))
        self._mirror("ack", items)
        return res

    def nack(self, *, msg_id: str, reason: str, retry_after_seconds: int = 0, permanent: bool = False,
             agent: str = "", instance_id: str = "", force: bool = False,
             now: _dt.datetime | None = None, encryption: dict[str, Any] | None = None) -> dict[str, Any]:
        """NACK in Maildir, then mirror the envelope and any dlq-bounce.

        Args:
            msg_id: Claimed message id.
            reason: Non-empty NACK reason.
            retry_after_seconds: Delay before requeued message becomes claimable.
            permanent: Move to ``dlq`` and bounce when True.
            agent: Caller agent role.
            instance_id: Caller instance id.
            force: Skip ownership check when True.
            now: Optional aware UTC clock override.
            encryption: Optional encryption configuration for any ``dlq-bounce``.

        Returns:
            NACK action summary dict.

        Raises:
            FileNotFoundError, ValueError: Propagated from :meth:`MaildirBackend.nack`.
        """
        res = super().nack(
            msg_id=msg_id, reason=reason, retry_after_seconds=retry_after_seconds,
            permanent=permanent, agent=agent, instance_id=instance_id, force=force, now=now,
            encryption=encryption,
        )
        items = [(self.team, str(res.get("id") or msg_id), "recipient")]
        if res.get("bounced_to"):
            items.append((str(res["bounced_to"]), str(res.get("bounce_msg_id") or ""), "sender"))
        self._mirror("nack", items)
        return res

    def renew(self, *, msg_id: str, extend_seconds: int = 300, agent: str = "", instance_id: str = "",
              force: bool = False, now: _dt.datetime | None = None) -> dict[str, Any]:
        """Renew the lease in Maildir, then mirror it."""
        res = super().renew(
            msg_id=msg_id, extend_seconds=extend_seconds,
            agent=agent, instance_id=instance_id, force=force, now=now,
        )
        self._mirror("renew", [(self.team, str(res.get("id") or msg_id), "recipient")])
        return res

    def expire(self, *, now: _dt.datetime | None = None,
               encryption: dict[str, Any] | None = None) -> dict[str, Any]:
        """Expire TTLs in Maildir, then mirror each dead-lettered envelope and its bounce.

        Args:
            now: Optional aware UTC clock override.
            encryption: Optional encryption configuration for any ``dlq-bounce``.

        Returns:
            Expiry summary dict.

        Raises:
            ValueError: If arguments are invalid.
        """
        res = super().expire(now=now, encryption=encryption)
        items = [(self.team, str(i), "recipient") for i in res.get("expired") or []]
        items += [(str(b["bounced_to"]), str(b["bounce_msg_id"]), "sender") for b in res.get("bounced") or []]
        self._mirror("expire", items)
        return res

    def reclaim(self, *, max_attempts: int = 3, now: _dt.datetime | None = None,
                encryption: dict[str, Any] | None = None) -> dict[str, Any]:
        """Reclaim leases in Maildir, then mirror every moved envelope and every bounce.

        Args:
            max_attempts: Dead-letter threshold on claim attempts.
            now: Optional aware UTC clock override.
            encryption: Optional encryption configuration for any ``dlq-bounce``.

        Returns:
            Reclaim summary dict.

        Raises:
            ValueError: If arguments are invalid.
        """
        res = super().reclaim(max_attempts=max_attempts, now=now, encryption=encryption)
        dead = [str(i) for i in res.get("dead_lettered") or []]
        items = [(self.team, str(i), "recipient") for i in [*(res.get("reclaimed") or []), *dead]]
        self._mirror("reclaim", items)
        self._mirror_bounces("reclaim", dead)
        return res

    def dead_letter(self, msg_path: Path, *, reason: str,
                    encryption: dict[str, Any] | None = None) -> dict[str, Any] | None:
        """Dead-letter a pending envelope in Maildir, then mirror it and any bounce to ``bus.db``.

        Args:
            msg_path: Non-symlink envelope file in ``new/``.
            reason: Non-empty dead-letter reason.
            encryption: Optional encryption configuration for any ``dlq-bounce``.

        Returns:
            ``{"bounced_to", "bounce_msg_id"}`` when bounced, else ``None``.

        Raises:
            ValueError: Propagated from :meth:`MaildirBackend.dead_letter`.
        """
        bounce = super().dead_letter(msg_path, reason=reason, encryption=encryption)
        items = [(self.team, msg_path.stem, "recipient")]
        if bounce and bounce.get("bounced_to") and bounce.get("bounce_msg_id"):
            items.append((str(bounce["bounced_to"]), str(bounce["bounce_msg_id"]), "sender"))
        self._mirror("dead-letter", items)
        return bounce


def purge_tick(bus_dir: Path, *, environ: Mapping[str, str] | None = None, now: float | None = None) -> int | None:
    """The daemon's reclaim-tick purge: delete old ``done`` rows from ``bus.db`` in ``dual`` or ``bus-db`` mode.

    Args:
        bus_dir: Maildir bus root.
        environ: Environment to read; defaults to :data:`os.environ`.
        now: Optional clock override (epoch seconds).

    Returns:
        Rows deleted, or None when the mode is ``maildir``, the profile is ``exclusive``, no
        ``bus.db`` exists, or the purge failed (logged and counted as a ``purge`` failure).

    Raises:
        Nothing: a bad backend name is logged, not raised, so the daemon keeps running.
    """
    from agentteams import _bus_db

    try:
        if selected_backend_name(environ) not in ("dual", "bus-db") or is_exclusive_profile(environ):
            return None
        db_path = default_bus_db_path(bus_dir)
        if not os.path.lexists(db_path):
            return None
        return _bus_db.purge_done_bus_db(db_path, now=now)
    except _MIRROR_ERRORS as exc:
        _count_failure("purge", str(bus_dir), exc)
        return None


# -- --backend-diff -------------------------------------------------------------------------------


def _norm(value: Any) -> Any:
    if value in (None, "", 0, False, [], {}):
        return None
    return value


def _fields(env: Mapping[str, Any]) -> dict[str, Any]:
    return {k: _norm(env.get(k)) for k in DIFF_FIELDS}


def _bus_teams(bus_dir: Path) -> list[str]:
    from agentteams._coord_team_discovery import validate_team_slug

    if not bus_dir.is_dir() or bus_dir.is_symlink():
        return []
    teams = []
    for entry in sorted(bus_dir.iterdir()):
        try:
            if entry.is_dir() and not entry.is_symlink():
                teams.append(validate_team_slug(entry.name, "team"))
        except ValueError:
            _LOG.debug("backend-diff: skipping non-team folder %s", entry.name)
    return teams


def backend_diff(bus_dir: Path, *, team: str | None = None, db_path: Path | None = None,
                 environ: Mapping[str, str] | None = None) -> dict[str, Any]:
    """Compare Maildir with ``bus.db`` by message id, state and every v2 field.

    Read-only on both sides: ``bus.db`` is opened ``mode=ro`` and never created. A ``done``
    envelope missing from ``bus.db`` is counted as ``purged_done`` rather than a difference
    (:func:`purge_done_bus_db` removes old ``done`` rows; Maildir keeps them).

    Args:
        bus_dir: Maildir bus root.
        team: Compare only this team (default: every team folder and every ``bus.db`` recipient).
        db_path: ``bus.db`` path; defaults to :func:`default_bus_db_path`.
        environ: Environment for the C8 check; defaults to :data:`os.environ`.

    Returns:
        ``{"match", "db_path", "teams", "compared", "purged_done", "differences"}``; each
        difference is ``{"team", "id", "kind", "fields"}`` with kind ``missing-in-bus-db``,
        ``missing-in-maildir`` or ``mismatch``.

    Raises:
        ExclusiveProfileError: Under the ``exclusive`` privilege profile (C8).
        ValueError: If *team* is invalid.
        agentteams._local_db.UnsafeDatabasePathError: If a fail-closed database check fails.
    """
    from agentteams import _bus_db
    from agentteams._coord_team_discovery import validate_team_slug

    if is_exclusive_profile(environ):
        raise ExclusiveProfileError("bus.db is disabled under privilege_profile 'exclusive' (C8, fail-closed)")
    db = Path(db_path) if db_path is not None else default_bus_db_path(bus_dir)
    db_rows: dict[str, dict[str, tuple[str, dict[str, Any]]]] = collections.defaultdict(dict)
    with _bus_db.open_bus_db_readonly(db) as conn:
        if conn is not None and _bus_db.table_exists(conn, "bus_messages"):
            sql = "SELECT * FROM bus_messages" + (" WHERE recipient = ?" if team else "")
            for row in conn.execute(sql, (validate_team_slug(team, "team"),) if team else ()).fetchall():
                env = {**_bus_db._row_to_envelope(row), "idempotency_key": row["idempotency_key"]}
                db_rows[str(row["recipient"])][str(row["id"])] = (str(row["state"]), _fields(env))
    teams = [validate_team_slug(team, "team")] if team else sorted(set(_bus_teams(bus_dir)) | set(db_rows))
    diffs: list[dict[str, Any]] = []
    compared = purged = 0
    for name in teams:
        maildir = {}
        for state in _STATES:
            for _path, env in MaildirBackend(bus_dir, name).read_bucket(state):
                maildir[str(env.get("id") or _path.stem)] = (state, _fields(env))
        stored = db_rows.get(name, {})
        for msg_id in sorted(set(maildir) | set(stored)):
            compared += 1
            left, right = maildir.get(msg_id), stored.get(msg_id)
            if right is None and left is not None and left[0] == "done":
                purged += 1
            elif right is None:
                diffs.append({"team": name, "id": msg_id, "kind": "missing-in-bus-db", "fields": []})
            elif left is None:
                diffs.append({"team": name, "id": msg_id, "kind": "missing-in-maildir", "fields": []})
            else:
                bad = (["state"] if left[0] != right[0] else []) + [
                    k for k in DIFF_FIELDS if left[1][k] != right[1][k]]
                if bad:
                    diffs.append({"team": name, "id": msg_id, "kind": "mismatch", "fields": bad})
    return {"match": not diffs, "db_path": str(db), "teams": teams, "compared": compared,
            "purged_done": purged, "differences": diffs}


def format_backend_diff(report: Mapping[str, Any]) -> str:
    """Render a :func:`backend_diff` report as text, one line per differing id.

    Args:
        report: The report.

    Returns:
        The text.

    Raises:
        Nothing.
    """
    head = (f"backend-diff: {'MATCH' if report['match'] else 'DIFFER'} — {report['compared']} id(s) compared "
            f"across {len(report['teams'])} team(s), {len(report['differences'])} difference(s), "
            f"{report['purged_done']} purged done row(s); bus.db: {report['db_path']}")
    lines = [head]
    for d in report["differences"]:
        lines.append(f"  {d['team']}/{d['id']}: {d['kind']}" + (f" ({', '.join(d['fields'])})" if d["fields"] else ""))
    return "\n".join(lines)


def run_backend_diff_cli(bus_dir: Path, *, team: str | None, as_json: bool) -> int:
    """Print :func:`backend_diff` and return the exit code: 0 when they match, 1 when they differ.

    Args:
        bus_dir: Maildir bus root.
        team: Optional team filter.
        as_json: Print JSON instead of text.

    Returns:
        0 on a match, 1 on a difference, 2 when the comparison could not run.

    Raises:
        Nothing: errors are printed to stderr.
    """
    import json
    import sys

    try:
        report = backend_diff(bus_dir, team=team)
    except (OSError, ValueError, sqlite3.Error) as exc:
        print(json.dumps({"error": f"{type(exc).__name__}: {exc}"}), file=sys.stderr)
        return 2
    print(json.dumps(report, indent=2, ensure_ascii=False) if as_json else format_backend_diff(report))
    return 0 if report["match"] else 1


__all__ = [
    "DIFF_FIELDS",
    "DualBackend",
    "MirrorRefused",
    "backend_diff",
    "default_bus_db_path",
    "format_backend_diff",
    "mirror_failures",
    "purge_tick",
    "run_backend_diff_cli",
]
