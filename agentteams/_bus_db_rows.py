"""_bus_db_rows.py — ``bus.db`` rows as envelopes, and who holds a claim (Phase 2, PR-5a).

Split from :mod:`agentteams._bus_db` (CH-07 line ceiling). ``claimed_by`` is stored as the JSON object
Maildir writes into a ``cur/`` envelope: ``{"agent": ..., "instance_id": ...}``, either key omitted
when unknown. The ownership rules live in :mod:`agentteams._coord_identity` (``stamp_claimed_by`` and
``check_claim_owner``), so both stores always apply the same ones.
"""

from __future__ import annotations

import json
import sqlite3
from typing import Any

from agentteams import _coord_identity


def owner_json(*, agent: str = "", instance_id: str = "") -> str | None:
    """Return the ``claimed_by`` column value for a claimer, or None when it gave no identity.

    Args:
        agent: The claimer's agent role, or ``""``.
        instance_id: The claimer's instance id, or ``""``.

    Returns:
        The JSON text, or None.

    Raises:
        ValueError: If *agent* or *instance_id* is malformed.
    """
    payload: dict[str, Any] = {}
    _coord_identity.stamp_claimed_by(payload, agent=agent, instance_id=instance_id)
    return json.dumps(payload["claimed_by"]) if payload else None


def envelope_owner_json(claimed_by: Any) -> str | None:
    """Return the ``claimed_by`` column value for an existing envelope's ``claimed_by``.

    Args:
        claimed_by: The envelope value: None, or ``{"agent": ..., "instance_id": ...}``.

    Returns:
        The JSON text, or None when the envelope names no owner.

    Raises:
        ValueError: If *claimed_by* is not an object or names a malformed owner. The owner is never
            dropped silently: that would leave the claim open to everyone.
    """
    if claimed_by is None:
        return None
    if not isinstance(claimed_by, dict):
        raise ValueError("claimed_by must be a JSON object")
    return owner_json(agent=str(claimed_by.get("agent") or ""), instance_id=str(claimed_by.get("instance_id") or ""))


def lock_owned_claim(
    conn: sqlite3.Connection,
    *,
    team: str,
    msg_id: str,
    agent: str = "",
    instance_id: str = "",
    force: bool = False,
) -> bool:
    """Take the write lock, then check that the caller may act on *team*'s claimed *msg_id*.

    Starts ``BEGIN IMMEDIATE``, so no other writer can change the claim between this check and the
    caller's ``UPDATE`` on the same connection. The caller commits; closing the connection instead
    rolls back.

    Args:
        conn: A read-write ``bus.db`` connection with no open transaction.
        team: Recipient team slug (validated).
        msg_id: Claimed message id.
        agent: The caller's agent role, or ``""`` when unknown.
        instance_id: The caller's instance id, or ``""`` when unknown.
        force: Skip the ownership check.

    Returns:
        True when *msg_id* is a ``cur`` message of *team* that the caller may act on; False when
        there is no such claimed message.

    Raises:
        ValueError: If another owner holds the claim (see ``_coord_identity.check_claim_owner``).
        sqlite3.Error: If the write lock cannot be taken.
    """
    conn.execute("BEGIN IMMEDIATE")
    row = conn.execute(
        "SELECT claimed_by FROM bus_messages WHERE id = ? AND recipient = ? AND state = 'cur'", (msg_id, team)
    ).fetchone()
    if row is None:
        return False
    owner = {"claimed_by": json.loads(row["claimed_by"])} if row["claimed_by"] else {}
    _coord_identity.check_claim_owner(owner, agent=agent, instance_id=instance_id, force=force)
    return True


#: Optional v2 envelope keys emitted only when set, exactly as ``_coord_bus`` writes them.
_OPTIONAL_TEXT_KEYS = (
    "correlation_id", "in_reply_to", "message_type", "priority", "expires_at", "not_before",
    "to_agent", "from_agent", "to_instance", "from_instance", "claimed_at", "last_nack_reason", "last_nack_at",
    "dlq_reason",
)


def _row_to_envelope(row: sqlite3.Row) -> dict[str, Any]:
    keys = set(row.keys())  # a read-only open may see a not-yet-migrated 1.5.x row

    def col(name: str) -> Any:
        return row[name] if name in keys else None

    env: dict[str, Any] = {
        "id": row["id"],
        "ts": row["ts"],
        "from": row["sender"],
        "to": row["recipient"],
        "subject": row["subject"],
        "body": row["body"],
        "handoff_id": row["handoff_id"],
        "status": row["status"],
        "directive_id": row["directive_id"],
        "attempt": int(row["attempt"]),
        "content_authority": "tier-6-inert",
    }
    for name in _OPTIONAL_TEXT_KEYS:
        if col(name):
            env[name] = str(col(name))
    if col("is_ack_reply"):
        env["is_ack_reply"] = True
    if col("artifacts"):
        env["artifacts"] = json.loads(col("artifacts"))
    if col("claimed_by"):
        env["claimed_by"] = json.loads(col("claimed_by"))
    if col("lease_seconds"):
        env["lease_seconds"] = int(col("lease_seconds"))
    if col("lease_renewals"):
        env["lease_renewals"] = int(col("lease_renewals"))
    if col("enc_version"):
        env["enc_version"] = int(col("enc_version"))
    if row["encryption_json"]:
        env["encryption"] = json.loads(row["encryption_json"])
    return env


__all__ = ["envelope_owner_json", "lock_owned_claim", "owner_json"]
