"""_bus_db_transfer.py — moving messages between ``bus.db`` and the Maildir bus (Phase 2, PR-5b).

With ``AGENTTEAMS_COORD_BACKEND=bus-db`` the primary store is ``bus.db``, but peers that still run
``maildir`` deliver to Maildir ``new/``. This module carries messages across. ``bus-db`` is not
selectable until PR-5c, so for now :func:`drain_tick` is a no-op and nothing calls the export:

- :func:`drain_tick` is the daemon's tick in ``bus-db`` mode: each served team's Maildir ``new/``
  is drained into ``bus.db`` (:func:`agentteams._bus_db_ops.drain_maildir_to_bus_db`: every field,
  crash-safe, no duplicates). The daemon's first tick is the drain at startup.
- :func:`export_maildir` is the rollback: every pending and claimed ``bus.db`` message is written
  back as a Maildir envelope, ciphertext unchanged. It only reads ``bus.db``, and running it twice
  changes nothing the second time. Its command (:func:`run_export_maildir_cli`) is wired up with
  PR-5c: until a ``bus.db`` can be the primary store there is nothing to roll back, and on a
  ``dual`` mirror, where Maildir is authoritative, it would overwrite a Maildir file that differs
  from the mirror with the mirror's copy.
- :func:`quarantine_row` takes a pending row out of delivery into Maildir ``quarantine/``.
- :func:`maildir_envelope` is the Maildir form of a row (the keys ``_coord_bus`` writes).

C8: everything here refuses under the ``exclusive`` profile (``open_bus_db`` refuses too). Error
messages name ids and counts only, never a subject or body.
"""

from __future__ import annotations

import datetime as _dt
import json
import logging
import os
import sqlite3
import sys
from pathlib import Path
from typing import Any, Mapping

from agentteams._coord_backend import ExclusiveProfileError, bus_db_primary_selected, is_exclusive_profile

_LOG = logging.getLogger(__name__)
#: Errors one team's drain may raise; logged and reported, so the daemon keeps running.
_TICK_ERRORS: tuple[type[BaseException], ...] = (OSError, ValueError, sqlite3.Error)
_WARNED: list[bool] = []  # the once-per-process notice that some daemon paths do not see bus.db messages


def maildir_envelope(row: sqlite3.Row) -> dict[str, Any]:
    """Return the Maildir envelope for a ``bus_messages`` row: the keys ``_coord_bus`` would have written.

    The encryption block is copied unchanged (an encrypted envelope has no ``body``, as in Maildir);
    ``directive_id`` and the optional fields appear only when set; a renewed claim carries its
    ``lease_expires_at``.

    Args:
        row: A ``bus_messages`` row.

    Returns:
        The envelope.

    Raises:
        ValueError: If a JSON column does not decode.
    """
    from agentteams._bus_db_rows import _row_to_envelope
    from agentteams._coord_bus import _format_utc_iso

    env = _row_to_envelope(row)
    env.pop("content_authority", None)
    if not env.get("directive_id"):
        env.pop("directive_id", None)
    if "encryption" in env:
        env.pop("body", None)
    if row["idempotency_key"]:
        env["idempotency_key"] = str(row["idempotency_key"])
    if row["state"] == "cur" and env.get("lease_renewals") and row["lease_expires_at"] is not None:
        env["lease_expires_at"] = _format_utc_iso(
            _dt.datetime.fromtimestamp(float(row["lease_expires_at"]), tz=_dt.timezone.utc))
    return env


def _refuse_exclusive(environ: Mapping[str, str] | None) -> None:
    if is_exclusive_profile(environ):
        raise ExclusiveProfileError("bus.db is disabled under privilege_profile 'exclusive' (C8, fail-closed)")


def quarantine_row(bus_dir: Path, db_path: Path, *, team: str, msg_id: str, notify_dir: Path | None = None) -> Path:
    """Move *team*'s pending row *msg_id* out of ``bus.db`` into ``<bus_dir>/<team>/quarantine/``.

    The file is written first and the row deleted after, so a crash in between leaves the message
    pending (and quarantinable again), never lost.

    Args:
        bus_dir: Maildir bus root.
        db_path: Path to ``bus.db``.
        team: Validated team slug.
        msg_id: Message id.
        notify_dir: Optional watermark directory.

    Returns:
        The quarantined file.

    Raises:
        FileNotFoundError: If *msg_id* is not a pending message of *team*.
        ValueError: If *msg_id* is invalid.
        agentteams._local_db.UnsafeDatabasePathError: If a fail-closed database check fails.
    """
    from agentteams import _bus_db
    from agentteams._coord_bus import _ensure_maildir, _validate_msg_id, _write_private_json_atomic

    clean_id = _validate_msg_id(msg_id)
    with _bus_db.open_bus_db(db_path) as conn:
        row = conn.execute("SELECT * FROM bus_messages WHERE id = ? AND recipient = ? AND state = 'new'",
                           (clean_id, team)).fetchone()
        if row is None:
            raise FileNotFoundError(f"pending message not found in bus.db: {clean_id}")
        dirs = _ensure_maildir(bus_dir / team)
        dest = dirs["quarantine"] / f"{clean_id}.json"
        _write_private_json_atomic(dirs["tmp"], dest, maildir_envelope(row))
        conn.execute("DELETE FROM bus_messages WHERE id = ? AND recipient = ? AND state = 'new'", (clean_id, team))
        _bus_db._refresh_watermark(conn, notify_dir, team)
    return dest


def drain_tick(bus_dir: Path, teams: list[str], *, environ: Mapping[str, str] | None = None) -> list[dict[str, Any]]:
    """The daemon's ``bus-db`` tick: drain each team's Maildir ``new/`` into ``bus.db``.

    Does nothing (returns ``[]``) unless the selected backend is ``bus-db``. Only *teams* (the teams
    this daemon serves) are drained: a team still on ``maildir`` must keep its own ``new/``.

    Args:
        bus_dir: Maildir bus root.
        teams: Team slugs to drain.
        environ: Environment to read; defaults to :data:`os.environ`.

    Returns:
        One ``{"team", "action": "drain-maildir", "drained", "skipped"}`` entry per team that moved or
        skipped something, or ``{"team", "action": "drain-maildir-error", "reason"}`` when one failed.

    Raises:
        Nothing: errors are reported per team, so the daemon keeps running.
    """
    from agentteams._bus_db_ops import drain_maildir_to_bus_db
    from agentteams._coord_bus import _ensure_maildir
    from agentteams._coord_dual import default_bus_db_path
    from agentteams._coord_notify import notify_dir_for

    out: list[dict[str, Any]] = []
    try:
        if not bus_db_primary_selected(environ):  # always so while bus-db is refused (until PR-5c)
            return out
        _refuse_exclusive(environ)
    except (ValueError, PermissionError) as exc:
        return [{"team": "", "action": "drain-maildir-error", "reason": f"{type(exc).__name__}: {exc}"}]
    if teams and not _WARNED:
        _WARNED.append(True)
        _LOG.warning("AGENTTEAMS_COORD_BACKEND=bus-db: the daemon drains, reclaims, expires and purges bus.db and "
                     "its --fallback-runner worker serves it, but --runner dispatch, idle wakeups and the "
                     "turn-count dead-letter do not yet see bus.db messages")
    for team in teams:
        try:
            if not (bus_dir / team).is_symlink():
                _ensure_maildir(bus_dir / team)  # peers can deliver, and the daemon's reclaim guard sees the team
            res = drain_maildir_to_bus_db(bus_dir, default_bus_db_path(bus_dir), team=team,
                                          notify_dir=notify_dir_for(bus_dir))
        except _TICK_ERRORS as exc:
            _LOG.warning("bus-db drain for %s failed: %s", team, type(exc).__name__)
            out.append({"team": team, "action": "drain-maildir-error", "reason": type(exc).__name__})
            continue
        if res["drained"] or res["skipped"]:
            out.append({"action": "drain-maildir", **res})
    return out


def _same_file(path: Path, env: dict[str, Any]) -> bool:
    from agentteams._coord_bus import _read_bus_json

    try:
        return _read_bus_json(path) == env
    except (OSError, ValueError):
        return False


def export_maildir(bus_dir: Path, *, db_path: Path | None = None, team: str | None = None,
                   environ: Mapping[str, str] | None = None) -> dict[str, Any]:
    """Write every pending (``new``) and claimed (``cur``) ``bus.db`` message back to the Maildir bus.

    The rollback from ``bus-db``: stop every process using ``bus-db``, run this, then set
    ``AGENTTEAMS_COORD_BACKEND=maildir``. ``bus.db`` is only read. Each message goes to
    ``<bus_dir>/<team>/new|cur/<id>.json`` with its encryption block unchanged. A file already
    holding the same envelope is left alone (so a second run writes nothing); one holding an older
    state of it is replaced; and an id that is already in another live bucket (``new``, ``cur``,
    ``dlq``, ``quarantine``) is not written twice but reported as a conflict. ``done`` and ``dlq``
    rows stay in ``bus.db`` only.

    Args:
        bus_dir: Maildir bus root.
        db_path: ``bus.db`` path; defaults to the one beside *bus_dir*.
        team: Export only this team.
        environ: Environment for the C8 check; defaults to :data:`os.environ`.

    Returns:
        ``{"db_path", "written", "unchanged", "updated", "conflicts", "teams"}``; ``conflicts`` lists
        ``"<team>/<id>"``.

    Raises:
        ExclusiveProfileError: Under the ``exclusive`` profile (C8).
        ValueError: If *team* is invalid.
        agentteams._local_db.UnsafeDatabasePathError: If a fail-closed database check fails.
    """
    from agentteams import _bus_db
    from agentteams._coord_bus import _ensure_maildir, _write_private_json_atomic
    from agentteams._coord_dual import default_bus_db_path
    from agentteams._coord_notify import refresh_quietly
    from agentteams._coord_team_discovery import validate_team_slug

    _refuse_exclusive(environ)
    db = Path(db_path) if db_path is not None else default_bus_db_path(bus_dir)
    sql = "SELECT * FROM bus_messages WHERE state IN ('new', 'cur')"
    args: tuple[str, ...] = ()
    if team:
        sql, args = sql + " AND recipient = ?", (validate_team_slug(team, "team"),)
    with _bus_db.open_bus_db_readonly(db) as conn:
        rows = conn.execute(sql + " ORDER BY recipient, id", args).fetchall() \
            if conn is not None and _bus_db.table_exists(conn, "bus_messages") else []
    report: dict[str, Any] = {"db_path": str(db), "written": 0, "unchanged": 0, "updated": 0, "conflicts": [],
                              "teams": []}
    for row in rows:
        name, msg_id, state = validate_team_slug(str(row["recipient"]), "team"), str(row["id"]), str(row["state"])
        env = maildir_envelope(row)
        dirs = _ensure_maildir(bus_dir / name)
        dest = dirs[state] / f"{msg_id}.json"
        others = [b for b in ("new", "cur", "dlq", "quarantine") if b != state and os.path.lexists(dirs[b] / dest.name)]
        if others or dest.is_symlink():
            report["conflicts"].append(f"{name}/{msg_id}")
            continue
        if dest.is_file() and _same_file(dest, env):
            report["unchanged"] += 1
            continue
        key = "updated" if dest.exists() else "written"
        _write_private_json_atomic(dirs["tmp"], dest, env)
        report[key] += 1
        if name not in report["teams"]:
            report["teams"].append(name)
    refresh_quietly(bus_dir, report["teams"])
    return report


def run_export_maildir_cli(bus_dir: Path, *, team: str | None, as_json: bool) -> int:
    """Print :func:`export_maildir`'s report; exit 0 when every message is in Maildir, 1 on a conflict.

    Args:
        bus_dir: Maildir bus root.
        team: Optional team filter.
        as_json: Print JSON instead of text.

    Returns:
        0 when nothing conflicted, 1 when some ids were not written, 2 when the export could not run.

    Raises:
        Nothing: errors are printed to stderr.
    """
    try:
        report = export_maildir(bus_dir, team=team)
    except (OSError, ValueError, PermissionError, sqlite3.Error) as exc:
        print(json.dumps({"error": f"{type(exc).__name__}: {exc}"}), file=sys.stderr)
        return 2
    if as_json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        print(f"export-maildir: {report['written']} written, {report['updated']} updated, "
              f"{report['unchanged']} unchanged, {len(report['conflicts'])} conflict(s); bus.db: {report['db_path']}")
        for item in report["conflicts"]:
            print(f"  {item}: already in another Maildir bucket, not written")
    return 1 if report["conflicts"] else 0


__all__ = ["drain_tick", "export_maildir", "maildir_envelope", "quarantine_row", "run_export_maildir_cli"]
