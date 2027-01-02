"""_coord_backend.py — the storage seam under the coordination bus (Phase 2, PR-2).

Every caller that stores, moves or reads bus envelopes goes through this module:

- :class:`CoordBackend` is the protocol: enqueue, claim, get, ack, nack, renew, expire, reclaim,
  inbox, eligible messages and the correlation wait, all for one **bound team**.
- :class:`MaildirBackend` wraps the hardened Maildir operations in :mod:`agentteams._coord_bus`.
  It is the only code that lists a Maildir bucket (``new/``, ``cur/`` ...): its static helpers
  :meth:`MaildirBackend.list_envelope_paths` and :meth:`MaildirBackend.list_bucket_entries` serve
  the path-based readers (daemon, threads, stale watchdog, dashboard, fleet, dispatch).
- :class:`BusDbBackend` (:mod:`agentteams._coord_busdb_backend`, re-exported here) uses
  :mod:`agentteams._bus_db`. It refuses to construct under the ``exclusive`` privilege profile (C8)
  and off POSIX (C9).

Selection: ``AGENTTEAMS_COORD_BACKEND=maildir|dual|bus-db``, default ``maildir``. ``dual``
(PR-3) returns :class:`agentteams._coord_dual.DualBackend`: Maildir stays the source of truth and
every write is mirrored to ``bus.db``. ``bus-db`` (PR-5b/PR-5c) returns :class:`BusDbBackend` on
``bus.db`` beside the bus, with the bus's notify folder, and the daemon's drain of peers' Maildir
``new/`` in :mod:`agentteams._bus_db_transfer`. All six coordination readers route through this seam.

C1: the sender of every envelope a backend writes is its bound team, never caller input.
"""

from __future__ import annotations

import datetime as _dt
import logging
import os
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any, Callable, Mapping, Protocol, runtime_checkable

_LOG = logging.getLogger(__name__)

if TYPE_CHECKING:
    from agentteams._coord_busdb_backend import BusDbBackend

BACKEND_ENV = "AGENTTEAMS_COORD_BACKEND"
EXCLUSIVE_ENV = "AGENTTEAMS_COORD_EXCLUSIVE"
BACKEND_NAMES: tuple[str, ...] = ("maildir", "dual", "bus-db")
DEFAULT_BACKEND = "maildir"
_NOT_ENABLED: dict[str, str] = {}
_BUCKETS: tuple[str, ...] = ("new", "cur", "done", "dlq")


class BackendNotEnabledError(ValueError):
    """The selected coordination backend exists but may not be used yet."""


class ExclusiveProfileError(PermissionError):
    """C8: the ``exclusive`` privilege profile gets no ``bus.db``."""


def is_exclusive_profile(environ: Mapping[str, str] | None = None) -> bool:
    """Return True when the ``exclusive`` privilege profile is active (``AGENTTEAMS_COORD_EXCLUSIVE=1``).

    The single source of the check the ``agentteams-coord`` MCP server applies at launch.

    Args:
        environ: Environment to read; defaults to :data:`os.environ`.

    Returns:
        True when the profile is active.

    Raises:
        Nothing.
    """
    env = os.environ if environ is None else environ
    return env.get(EXCLUSIVE_ENV) == "1"


def selected_backend_name(environ: Mapping[str, str] | None = None) -> str:
    """Return the backend named by ``AGENTTEAMS_COORD_BACKEND`` (default ``maildir``), refusing the unready ones.

    Args:
        environ: Environment to read; defaults to :data:`os.environ`.

    Returns:
        ``"maildir"``, ``"dual"`` or ``"bus-db"``.

    Raises:
        BackendNotEnabledError: For a backend listed in ``_NOT_ENABLED``.
        ValueError: For any other value.
    """
    env = os.environ if environ is None else environ
    name = (env.get(BACKEND_ENV) or DEFAULT_BACKEND).strip().lower()
    if name in _NOT_ENABLED:
        raise BackendNotEnabledError(
            f"{BACKEND_ENV}={name!r} is not selectable yet, because the daemon's --runner dispatch, idle "
            f"wake-ups and turn-count dead-letter, the fleet status, the dashboard and the stale watchdog "
            f"still read only Maildir and would miss its messages until {_NOT_ENABLED[name]}; "
            f"unset it or use 'maildir' or 'dual'."
        )
    if name not in BACKEND_NAMES:
        raise ValueError(f"{BACKEND_ENV} must be one of {', '.join(BACKEND_NAMES)}; got {name!r}")
    return name


def bus_db_primary_selected(environ: Mapping[str, str] | None = None) -> bool:
    """Return True only when ``bus-db`` is both named and selectable: the gate of every ``bus-db``-only path.

    Never raises, so a hot path (a watermark refresh, the daemon tick) can ask it. Returns False
    unless ``AGENTTEAMS_COORD_BACKEND=bus-db`` and ``bus-db`` is not gated in ``_NOT_ENABLED``.

    Args:
        environ: Environment to read; defaults to :data:`os.environ`.

    Returns:
        Whether ``bus.db`` is this process's primary store.

    Raises:
        Nothing.
    """
    env = os.environ if environ is None else environ
    return (env.get(BACKEND_ENV) or "").strip().lower() == "bus-db" and "bus-db" not in _NOT_ENABLED


def get_backend(bus_dir: Path, team: str, *, environ: Mapping[str, str] | None = None) -> "CoordBackend":
    """Return the selected backend bound to *team*.

    Args:
        bus_dir: Maildir bus root (``~/.agentteams/bus``).
        team: The bound team: the sender of every envelope this backend writes (C1).
        environ: Environment to read; defaults to :data:`os.environ`.

    Returns:
        A :class:`MaildirBackend`, a :class:`agentteams._coord_dual.DualBackend` for ``dual``, or a
        :class:`BusDbBackend` on ``bus.db`` beside *bus_dir* for ``bus-db``.

    Raises:
        BackendNotEnabledError: If a backend that is not enabled is selected.
        ExclusiveProfileError: If ``dual`` or ``bus-db`` is selected under the ``exclusive`` profile (C8).
        agentteams._local_db.UnsafeDatabasePathError: If ``bus-db`` is selected off POSIX (C9).
        ValueError: If the env value or *team* is invalid.
    """
    name = selected_backend_name(environ)
    if name == "dual":
        from agentteams._coord_dual import DualBackend

        return DualBackend(bus_dir, team, environ=environ)
    if name == "bus-db":
        from agentteams._coord_busdb_backend import BusDbBackend
        from agentteams._coord_dual import default_bus_db_path
        from agentteams._coord_notify import notify_dir_for

        return BusDbBackend(default_bus_db_path(bus_dir), team, notify_dir=notify_dir_for(bus_dir),
                            environ=environ, bus_dir=bus_dir)
    return MaildirBackend(bus_dir, team)


def write_ack_receipt(receipt_dir: Path, payload: dict[str, Any], *, msg_id: str, team: str, outcome: str) -> Path:
    """Write the Markdown receipt for an acked envelope to ``<receipt_dir>/archive/<iso-week>/``.

    An encrypted envelope's subject and body are redacted to its ``ciphertext_sha256`` (C6).

    Args:
        receipt_dir: The workspace's ``references/cross-orchestrator-requests`` folder.
        payload: The acked envelope.
        msg_id: Validated message id.
        team: Bound team slug.
        outcome: Validated ack outcome.

    Returns:
        The receipt path.

    Raises:
        ValueError: If the receipt text fails the OPSEC gate.
        OSError: If the receipt cannot be written.
    """
    from agentteams import _coord_bus, coord
    from agentteams.atomicio import replace_no_follow
    from agentteams.sandbox_handoff import iso_week

    out_dir = receipt_dir / "archive" / iso_week()
    out_dir.mkdir(parents=True, exist_ok=True)
    receipt_path = out_dir / f"{msg_id}-receipt.md"
    enc_info = payload.get("encryption")
    if int(payload.get("enc_version") or 0) >= 1 or isinstance(enc_info, dict):
        ct_sha = str((enc_info if isinstance(enc_info, dict) else {}).get("ciphertext_sha256") or "unknown")
        subject, body = "[encrypted]", f"[encrypted payload redacted — ciphertext_sha256: `{ct_sha}`]"
    else:
        subject, body = str(payload.get("subject") or msg_id), str(payload.get("body") or "")
    text = (
        f"# Coordination Receipt: {subject}\n\n"
        f"- **Message ID:** `{msg_id}`\n"
        f"- **From:** `{payload.get('from', '')}`\n"
        f"- **To:** `{payload.get('to', team)}`\n"
        f"- **Outcome:** `{outcome}`\n"
        f"- **Acked at:** `{coord._utc_now_iso()}`\n\n"
        "## Summary\n\n"
        f"{body}\n"
    )
    coord._assert_opsec(text)
    replace_no_follow(receipt_path, text)
    _coord_bus._fsync_dir(out_dir)
    return receipt_path


def _coord_log() -> Any:
    from agentteams import _coord_bus

    return _coord_bus._LOG


def _priority_key(envelope: dict[str, Any]) -> tuple[int, str, str]:
    from agentteams import _coord_bus

    return _coord_bus.priority_sort_key(Path(f"{envelope.get('id') or ''}.json"), envelope)


def _is_eligible(envelope: dict[str, Any], now: _dt.datetime, correlation_id: str) -> bool:
    from agentteams import _coord_bus

    if _coord_bus.is_not_before_future(envelope, now) or _coord_bus.is_expired(envelope, now):
        return False
    if correlation_id:
        ids = (str(envelope.get("correlation_id") or "").strip(), str(envelope.get("handoff_id") or "").strip())
        return correlation_id in ids
    return True


@runtime_checkable
class CoordBackend(Protocol):
    """Operations every coordination store provides for one bound team."""

    name: str
    team: str

    def enqueue(self, *, recipient: str, subject: str, body: str, **fields: Any) -> dict[str, Any]:
        """Store an envelope from the bound team to *recipient*; return the stored envelope."""

    def claim(self, *, lease_seconds: int = 300, agent: str | None = None) -> dict[str, Any] | None:
        """Claim the highest-priority eligible message, or return None."""

    def get(self, msg_id: str, bucket: str) -> dict[str, Any] | None:
        """Return the bound team's message *msg_id* in *bucket*, or None."""

    def ack(self, *, msg_id: str, outcome: str = "closed", **options: Any) -> dict[str, Any]:
        """Acknowledge a claimed message, replying to its sender on completion outcomes."""

    def nack(self, *, msg_id: str, reason: str, retry_after_seconds: int = 0, permanent: bool = False,
             now: _dt.datetime | None = None) -> dict[str, Any]:
        """Requeue (optionally delayed) or dead-letter a claimed message."""

    def renew(self, *, msg_id: str, extend_seconds: int = 300, now: _dt.datetime | None = None) -> dict[str, Any]:
        """Extend the lease on a claimed message."""

    def expire(self, *, now: _dt.datetime | None = None) -> dict[str, Any]:
        """Dead-letter pending messages past ``expires_at`` and bounce them to their senders."""

    def reclaim(self, *, max_attempts: int = 3, now: _dt.datetime | None = None) -> dict[str, Any]:
        """Return expired leases to the queue (dead-letter past *max_attempts*) and expire TTLs."""

    def dead_letter(self, msg_path: Path, *, reason: str) -> dict[str, Any] | None:
        """Move a pending ``new`` message to ``dlq`` and bounce it to its sender when routable."""

    def inbox(self) -> list[dict[str, Any]]:
        """Return every readable pending (``new``) envelope."""

    def eligible(self, *, correlation_id: str = "", now: _dt.datetime | None = None) -> list[dict[str, Any]]:
        """Return claimable pending envelopes in claim order, optionally for one conversation."""

    def wait_for_correlation(self, correlation_id: str = "", *, timeout: float = 30.0,
                             poll_interval: float = 0.25) -> dict[str, Any] | None:
        """Poll until an eligible envelope (for *correlation_id*) is pending; None on timeout."""


class _WaitMixin:
    """The correlation wait, shared by both backends: it only needs :meth:`eligible`."""

    def wait_for_correlation(
        self, correlation_id: str = "", *, timeout: float = 30.0, poll_interval: float = 0.25
    ) -> dict[str, Any] | None:
        """Poll until an eligible pending envelope (matching *correlation_id*) exists.

        Args:
            correlation_id: Conversation id or handoff id to wait for; empty waits for any message.
            timeout: Seconds to wait before giving up.
            poll_interval: Seconds between polls.

        Returns:
            The first eligible envelope in claim order, or None on timeout.

        Raises:
            ValueError: If *timeout* or *poll_interval* is not positive.
        """
        if timeout <= 0 or poll_interval <= 0:
            raise ValueError("timeout and poll_interval must be positive")
        deadline = time.monotonic() + float(timeout)
        while True:
            found = self.eligible(correlation_id=correlation_id)  # type: ignore[attr-defined]
            if found:
                return found[0]
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return None
            time.sleep(min(float(poll_interval), max(0.01, remaining)))


class MaildirBackend(_WaitMixin):
    """The hardened POSIX Maildir store (:mod:`agentteams._coord_bus`), bound to one team."""

    name = "maildir"

    def __init__(self, bus_dir: Path, team: str) -> None:
        """Bind the Maildir bus at *bus_dir* to *team*.

        Args:
            bus_dir: Maildir bus root.
            team: Bound team slug (the sender of everything this backend writes).

        Raises:
            ValueError: If *team* is not a valid slug.
        """
        from agentteams import coord

        self.bus_dir = Path(bus_dir)
        self.team = coord._validate_slug(team, "team")

    # -- path-based listing: the only place a Maildir bucket is listed ------------------------

    @staticmethod
    def bucket_dir(bus_dir: Path, team: str, bucket: str) -> Path:
        """Return ``<bus_dir>/<team>/<bucket>`` without creating it.

        Args:
            bus_dir: Maildir bus root.
            team: Team slug.
            bucket: One of ``tmp``, ``new``, ``cur``, ``done``, ``dlq``, ``quarantine``.

        Returns:
            The bucket folder path.

        Raises:
            ValueError: If *bucket* is not a Maildir bucket.
        """
        from agentteams import _coord_bus

        if bucket not in _coord_bus._MAILDIR_SUBDIRS:
            raise ValueError(f"unknown Maildir bucket {bucket!r}")
        return Path(bus_dir) / team / bucket

    @staticmethod
    def list_envelope_paths(directory: Path, *, include_symlinks: bool = False) -> list[Path]:
        """List ``*.json`` envelope files in a Maildir bucket folder, sorted by name.

        Args:
            directory: A bucket folder (for example :meth:`bucket_dir` ``(..., "new")``).
            include_symlinks: Keep symlinked entries (for callers that count them as skipped).

        Returns:
            Sorted paths; empty when the folder is missing or is itself a symlink.

        Raises:
            OSError: If the folder exists but cannot be listed.
        """
        if directory.is_symlink() or not directory.is_dir():
            return []
        return sorted(p for p in directory.glob("*.json") if include_symlinks or not p.is_symlink())

    @staticmethod
    def list_bucket_entries(directory: Path) -> list[Path]:
        """List every visible regular file in a bucket folder (the dashboard's counting rule).

        Args:
            directory: A bucket folder.

        Returns:
            Files whose name does not start with ``.``; empty when the folder is missing or a symlink.

        Raises:
            OSError: If the folder exists but cannot be listed.
        """
        if directory.is_symlink() or not directory.is_dir():
            return []
        return sorted(p for p in directory.iterdir() if p.is_file() and not p.name.startswith("."))

    def read_bucket(
        self,
        bucket: str,
        read_envelope: Callable[[Path], dict[str, Any]] | None = None,
        error_types: tuple[type[BaseException], ...] = (OSError, ValueError),
    ) -> list[tuple[Path, dict[str, Any]]]:
        """Read every readable envelope in one of the bound team's buckets.

        Args:
            bucket: Maildir bucket name.
            read_envelope: Reader; defaults to the ``O_NOFOLLOW`` bus reader.
            error_types: Read errors that skip an envelope.

        Returns:
            ``(path, envelope)`` pairs in file-name order; unreadable files are skipped.

        Raises:
            ValueError: If *bucket* is unknown.
        """
        from agentteams import _coord_bus

        reader = read_envelope or _coord_bus._read_bus_json
        out: list[tuple[Path, dict[str, Any]]] = []
        for path in self.list_envelope_paths(self.bucket_dir(self.bus_dir, self.team, bucket)):
            try:
                out.append((path, reader(path)))
            except error_types as exc:
                _coord_bus._LOG.debug("skipping unreadable envelope %s: %s", path, exc)
        return out

    def eligible_paths(
        self,
        *,
        correlation_id: str = "",
        now: _dt.datetime | None = None,
        read_envelope: Callable[[Path], dict[str, Any]] | None = None,
        error_types: tuple[type[BaseException], ...] = (OSError, ValueError),
        agent: str | None = None,
    ) -> list[tuple[Path, dict[str, Any]]]:
        """Return claimable ``new/`` envelopes with their paths, in claim (priority) order.

        Args:
            correlation_id: Keep only this conversation (``correlation_id`` or ``handoff_id``).
            now: Clock override (aware UTC).
            read_envelope: Reader; defaults to the ``O_NOFOLLOW`` bus reader.
            error_types: Read errors that skip an envelope.
            agent: Skip envelopes addressed to a different ``to_agent``.

        Returns:
            ``(path, envelope)`` pairs.

        Raises:
            Nothing beyond the reader's unlisted errors.
        """
        from agentteams import _coord_bus

        ref_now = now if now is not None else _dt.datetime.now(_dt.timezone.utc)
        pairs = []
        for path, env in self.read_bucket("new", read_envelope, error_types):
            if not _is_eligible(env, ref_now, correlation_id):
                continue
            target = str(env.get("to_agent") or "").strip()
            if agent is not None and target and target != agent:
                continue
            pairs.append((path, env))
        pairs.sort(key=lambda item: _coord_bus.priority_sort_key(item[0], item[1]))
        return pairs

    # -- the notify watermark (PR-4) ------------------------------------------------------------

    def _notify(self, *teams: str) -> None:
        """Rewrite the watermark of each team whose ``new/`` bucket the operation changed.

        Runs after the Maildir rename. Counts only (C2); a failure is logged, never raised.
        """
        from agentteams._coord_notify import refresh_quietly

        refresh_quietly(self.bus_dir, teams)

    def _dead_letter_senders(self, ids: list[str]) -> list[str]:
        """Return the senders of dead-lettered *ids*: the teams their bounces went to."""
        senders = []
        for msg_id in ids:
            try:
                env = self.get(msg_id, "dlq")
            except (OSError, ValueError) as exc:
                _coord_log().debug("no bounce sender for %s: %s", msg_id, exc)
                continue
            senders.append(str((env or {}).get("from") or ""))
        return senders

    # -- the protocol ---------------------------------------------------------------------------

    def enqueue(self, *, recipient: str, subject: str, body: str, **fields: Any) -> dict[str, Any]:
        """Deliver an envelope from the bound team (C1: any ``sender`` field is refused).

        Args:
            recipient: Recipient team slug.
            subject: Subject.
            body: Body.
            **fields: Other :func:`agentteams._coord_bus.enqueue_message` keyword arguments.

        Returns:
            The stored envelope plus ``path``.

        Raises:
            ValueError: If ``sender`` is passed or a field is invalid.
        """
        from agentteams import _coord_bus

        if "sender" in fields:
            raise ValueError("sender comes from the bound team, never from caller input (C1)")
        path = _coord_bus.enqueue_message(
            self.bus_dir, recipient=recipient, sender=self.team, subject=subject, body=body, **fields
        )
        env = {**_coord_bus._read_bus_json(path), "path": str(path)}
        self._notify(str(env.get("to") or recipient))
        return env

    def claim(self, *, lease_seconds: int = 300, agent: str | None = None,
              claimed_by_agent: str = "", instance_id: str = "",
              now: _dt.datetime | None = None) -> dict[str, Any] | None:
        """Claim the highest-priority eligible ``new/`` envelope (see ``_coord_bus.claim_message``)."""
        from agentteams import _coord_bus

        res = _coord_bus.claim_message(
            self.bus_dir, team=self.team, lease_seconds=lease_seconds, agent=agent,
            claimed_by_agent=claimed_by_agent, instance_id=instance_id, now=now,
        )
        if res is not None:
            self._notify(self.team)
        return res

    def claim_specific(self, msg_path: Path, *, lease_seconds: int = 300,
                       claimed_by_agent: str = "", instance_id: str = "") -> dict[str, Any] | None:
        """Claim one ``new/`` envelope by path (see ``_coord_bus.claim_specific_message``)."""
        from agentteams import _coord_bus

        res = _coord_bus.claim_specific_message(
            self.bus_dir, team=self.team, msg_path=msg_path,
            lease_seconds=lease_seconds, claimed_by_agent=claimed_by_agent,
            claimed_by_instance=instance_id,
        )
        if res is not None:
            self._notify(self.team)
        return res

    def quarantine(self, msg_path: Path) -> Path:
        """Move an unverified ``new/`` envelope to ``quarantine/`` (see ``_coord_bus.quarantine_message``)."""
        from agentteams import _coord_bus

        dest = _coord_bus.quarantine_message(self.bus_dir, team=self.team, msg_path=msg_path)
        self._notify(self.team)
        return dest

    def dead_letter(self, msg_path: Path, *, reason: str,
                    encryption: dict[str, Any] | None = None) -> dict[str, Any] | None:
        """Move a pending ``new/`` envelope to ``dlq/`` and enqueue a loop-proof bounce to its sender.

        Args:
            msg_path: Non-symlink envelope file in ``new/``.
            reason: Non-empty dead-letter reason.
            encryption: Optional encryption configuration for the ``dlq-bounce`` notification.

        Returns:
            ``{"bounced_to", "bounce_msg_id"}`` when bounced, else ``None``.

        Raises:
            ValueError: If *msg_path* is outside ``new/`` or symlinked.
        """
        from agentteams import _coord_bus

        new_dir = self.bucket_dir(self.bus_dir, self.team, "new")
        if msg_path.is_symlink() or msg_path.parent.resolve() != new_dir.resolve() or not msg_path.is_file():
            raise ValueError(f"msg_path must be a non-symlink file inside {new_dir}")
        envelope = _coord_bus._read_bus_json(msg_path)
        dlq_dir = self.bucket_dir(self.bus_dir, self.team, "dlq")
        dlq_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
        os.replace(str(msg_path), str(dlq_dir / msg_path.name))
        bounce = _maybe_enqueue_dlq_bounce(
            self.bus_dir, team=self.team, payload=envelope, reason=reason, encryption=encryption,
        )
        self._notify(self.team, str(bounce["bounced_to"]) if bounce else "")
        return bounce

    def get(self, msg_id: str, bucket: str) -> dict[str, Any] | None:
        """Return ``<bucket>/<msg_id>.json`` for the bound team, or None when absent.

        Raises:
            ValueError: If *msg_id* or *bucket* is invalid, or the file is a symlink.
        """
        from agentteams import _coord_bus

        if bucket not in _BUCKETS:
            raise ValueError(f"bucket must be one of: {', '.join(_BUCKETS)}")
        path = self.bucket_dir(self.bus_dir, self.team, bucket) / f"{_coord_bus._validate_msg_id(msg_id)}.json"
        if path.is_symlink():
            raise ValueError(f"refusing symlinked message {msg_id!r} in {bucket}/")
        if not path.is_file():
            return None
        return _coord_bus._read_bus_json(path)

    def ack(self, *, msg_id: str, outcome: str = "closed", **options: Any) -> dict[str, Any]:
        """Ack ``cur/`` -> ``done/`` (see ``_coord_bus.ack_message`` for *options*)."""
        from agentteams import _coord_bus

        res = _coord_bus.ack_message(self.bus_dir, team=self.team, msg_id=msg_id, outcome=outcome, **options)
        reply = res.get("reply") or {}
        self._notify(self.team, str(reply.get("to") or "") if reply.get("notified") else "")
        return res

    def nack(self, *, msg_id: str, reason: str, retry_after_seconds: int = 0, permanent: bool = False,
             agent: str = "", instance_id: str = "", force: bool = False,
             now: _dt.datetime | None = None, encryption: dict[str, Any] | None = None) -> dict[str, Any]:
        """NACK a claimed envelope (see ``_coord_bus.nack_message``).

        Args:
            msg_id: Claimed message id.
            reason: Non-empty NACK reason.
            retry_after_seconds: Delay before requeued message becomes claimable.
            permanent: Move to ``dlq/`` and bounce when True.
            agent: Caller agent role.
            instance_id: Caller instance id.
            force: Skip lease ownership check when True.
            now: Optional aware UTC clock override.
            encryption: Optional encryption configuration for any ``dlq-bounce``.

        Returns:
            NACK action summary dict.

        Raises:
            FileNotFoundError, ValueError: Propagated from :func:`agentteams._coord_bus.nack_message`.
        """
        from agentteams import _coord_bus

        res = _coord_bus.nack_message(
            self.bus_dir, team=self.team, msg_id=msg_id, reason=reason,
            retry_after_seconds=retry_after_seconds, permanent=permanent,
            agent=agent, instance_id=instance_id, force=force, now=now, encryption=encryption,
        )
        self._notify(self.team, str(res.get("bounced_to") or ""))
        return res

    def renew(self, *, msg_id: str, extend_seconds: int = 300, agent: str = "", instance_id: str = "",
              force: bool = False, now: _dt.datetime | None = None) -> dict[str, Any]:
        """Extend a lease (see ``_coord_bus.renew_lease``)."""
        from agentteams import _coord_bus

        return _coord_bus.renew_lease(
            self.bus_dir, team=self.team, msg_id=msg_id, extend_seconds=extend_seconds,
            agent=agent, instance_id=instance_id, force=force, now=now,
        )

    def expire(self, *, now: _dt.datetime | None = None,
               encryption: dict[str, Any] | None = None) -> dict[str, Any]:
        """Dead-letter past-TTL ``new/`` envelopes (see ``_coord_bus.expire_new_messages``).

        Args:
            now: Optional aware UTC clock override.
            encryption: Optional encryption configuration for any ``dlq-bounce``.

        Returns:
            Expiry summary dict.

        Raises:
            ValueError: If arguments are invalid.
        """
        from agentteams import _coord_bus

        res = _coord_bus.expire_new_messages(self.bus_dir, team=self.team, now=now, encryption=encryption)
        if res.get("expired") or res.get("bounced"):
            self._notify(self.team, *(str(b.get("bounced_to") or "") for b in res.get("bounced") or []))
        return res

    def reclaim(self, *, max_attempts: int = 3, now: _dt.datetime | None = None,
                encryption: dict[str, Any] | None = None) -> dict[str, Any]:
        """Reclaim expired leases (see ``_coord_bus.reclaim_expired``).

        Args:
            max_attempts: Dead-letter threshold on claim attempts.
            now: Optional aware UTC clock override.
            encryption: Optional encryption configuration for any ``dlq-bounce``.

        Returns:
            Reclaim summary dict.

        Raises:
            ValueError: If arguments are invalid.
        """
        from agentteams import _coord_bus

        res = _coord_bus.reclaim_expired(
            self.bus_dir, team=self.team, max_attempts=max_attempts, now=now, encryption=encryption,
        )
        dead = [str(i) for i in res.get("dead_lettered") or []]
        if res.get("reclaimed") or dead:
            self._notify(self.team, *self._dead_letter_senders(dead))
        return res

    def inbox(self) -> list[dict[str, Any]]:
        """Return every readable ``new/`` envelope in file-name order."""
        return [env for _, env in self.read_bucket("new")]

    def eligible(self, *, correlation_id: str = "", now: _dt.datetime | None = None) -> list[dict[str, Any]]:
        """Return claimable ``new/`` envelopes in claim order."""
        return [env for _, env in self.eligible_paths(correlation_id=correlation_id, now=now)]


def _maybe_enqueue_dlq_bounce(
    bus_dir: Path,
    *,
    team: str,
    payload: dict[str, Any],
    reason: str,
    encryption: dict[str, Any] | None = None,
    bucket: str = "dlq",
) -> dict[str, str] | None:
    """Enqueue a loop-proof ``dlq-bounce`` notification (P3) to *payload*'s sender; *bucket* is where it went."""
    from agentteams import _coord_bus, _coord_identity, coord

    if str(payload.get("message_type") or "").strip() == "dlq-bounce":
        return None
    if bool(payload.get("is_ack_reply")):
        return None
    orig_sender = str(payload.get("from") or "").strip()
    if not orig_sender or orig_sender == team or not _coord_identity.is_routable_sender(orig_sender):
        return None
    try:
        clean_sender = coord._validate_slug(orig_sender, "from")
    except ValueError:
        return None

    msg_id = str(payload.get("id") or "").strip()
    if not msg_id:
        return None
    orig_subject = str(payload.get("subject") or msg_id).strip()
    orig_handoff = str(payload.get("handoff_id") or "").strip()
    orig_corr = str(payload.get("correlation_id") or "").strip()
    orig_from_agent = str(payload.get("from_agent") or "").strip()
    orig_to_agent = str(payload.get("to_agent") or "").strip()
    clean_reason = reason.strip()[:_coord_bus.MAX_NACK_REASON_CHARS] or "dead-lettered"

    try:
        bounce_path = _coord_bus.enqueue_message(
            bus_dir,
            recipient=clean_sender,
            sender=team,
            subject=f"[dlq-bounce] {orig_subject}"[:300],
            body=f"Message `{msg_id}` addressed to `{team}` moved to `{bucket}/` ({clean_reason}).",
            handoff_id=orig_handoff,
            status="blocked",
            idempotency_key=f"dlq-bounce:{team}:{msg_id}",
            encryption=encryption,
            in_reply_to=msg_id,
            correlation_id=orig_corr,
            message_type="dlq-bounce",
            from_agent=orig_to_agent,
            to_agent=orig_from_agent,
        )
    except (OSError, RuntimeError, ValueError) as exc:
        _LOG.warning("dlq-bounce could not be enqueued for %s (%s)", clean_sender, type(exc).__name__)
        return None
    return {"bounced_to": clean_sender, "bounce_msg_id": bounce_path.stem}


def inbox_pairs(bus_dir: Path, team: str, *, environ: Mapping[str, str] | None = None) -> list[tuple[Path, dict[str, Any]]]:
    """Return *team*'s pending ``(path, envelope)`` pairs for the inbox and the hook check.

    Maildir ``new/`` is read fail-closed (a symlinked or unreadable envelope raises). In ``bus-db``
    mode the ``bus.db`` rows come first (with their Maildir-form paths), followed by any envelope a
    peer delivered to Maildir ``new/`` that the daemon has not drained yet.

    Args:
        bus_dir: Maildir bus root.
        team: Team slug.
        environ: Environment to read; defaults to :data:`os.environ`.

    Returns:
        The pairs.

    Raises:
        OSError, ValueError: If a Maildir envelope cannot be read, or the backend is refused (C8, C9).
    """
    from agentteams import _coord_bus

    new_dir = MaildirBackend.bucket_dir(bus_dir, team, "new")
    maildir = [(p, _coord_bus._read_bus_json(p)) for p in MaildirBackend.list_envelope_paths(new_dir, include_symlinks=True)]
    if not bus_db_primary_selected(environ):
        return maildir
    rows = get_backend(bus_dir, team, environ=environ).read_bucket("new")
    stored = {p.stem for p, _ in rows}
    return rows + [(p, env) for p, env in maildir if p.stem not in stored]


def pending_pairs(bus_dir: Path, team: str, *, environ: Mapping[str, str] | None = None) -> list[tuple[Path, dict[str, Any]]]:
    """Fault-tolerant pending ``(path, envelope)`` pairs for readers (fleet, dashboard, stale watchdog).

    Skips unreadable envelopes (via ``read_bucket("new")``). In ``bus-db`` mode, merges ``bus.db``
    ``new`` rows with any undrained peer Maildir ``new/`` envelopes, deduplicated by message id.

    Args:
        bus_dir: Maildir bus root.
        team: Team slug.
        environ: Environment to read; defaults to :data:`os.environ`.

    Returns:
        ``(path, envelope)`` pairs.
    """
    rows = get_backend(bus_dir, team, environ=environ).read_bucket("new")
    if not bus_db_primary_selected(environ):
        return rows
    stored = {p.stem for p, _ in rows}
    maildir = MaildirBackend(bus_dir, team).read_bucket("new")
    return rows + [(p, env) for p, env in maildir if p.stem not in stored]


def __getattr__(name: str) -> Any:
    """Lazily re-export :class:`agentteams._coord_busdb_backend.BusDbBackend` (it imports this module).

    Args:
        name: Attribute name.

    Returns:
        The ``BusDbBackend`` class.

    Raises:
        AttributeError: For any other name.
    """
    if name == "BusDbBackend":
        from agentteams._coord_busdb_backend import BusDbBackend

        return BusDbBackend
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


__all__ = [
    "BACKEND_ENV",
    "BACKEND_NAMES",
    "DEFAULT_BACKEND",
    "EXCLUSIVE_ENV",
    "BackendNotEnabledError",
    "BusDbBackend",
    "CoordBackend",
    "ExclusiveProfileError",
    "MaildirBackend",
    "bus_db_primary_selected",
    "get_backend",
    "inbox_pairs",
    "is_exclusive_profile",
    "pending_pairs",
    "selected_backend_name",
    "write_ack_receipt",
]
