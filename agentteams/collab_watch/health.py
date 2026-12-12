"""health.py — is collab-watch still watching?

Two problems are checked against the config's stale window: no successful run within it, and a source that has been
failing for longer than it. A third needs no window: a tracking issue whose filing began but was never confirmed.
A notice is raised once per episode (when the first problem appears) and once on recovery, never on every run.
Problem text is built from timestamps and validated slugs only. Stdlib only.
"""

from __future__ import annotations

import datetime as _dt
from typing import Any

from agentteams.collab_watch.clock import try_parse_iso


def _age(stamp: Any, now: _dt.datetime) -> float | None:
    parsed = try_parse_iso(stamp)
    return None if parsed is None else (now - parsed).total_seconds()


def find_problems(cfg: dict[str, Any], data: dict[str, Any], now: _dt.datetime) -> list[str]:
    """The current health problems.

    Args:
        cfg: The validated config.
        data: The loaded state.
        now: The current time.

    Returns:
        One line per problem; empty when healthy.

    Raises:
        Nothing.
    """
    stale = cfg["health"]["stale_after_s"]
    problems = []
    last_ok = data.get("last_ok_run")
    age = _age(last_ok, now)
    if age is None or age > stale:
        problems.append(f"no successful run since {last_ok if age is not None else 'ever'}")
    known = {r["slug"] for r in cfg["repos"]}
    for slug in sorted(data["sources"]):
        record = data["sources"][slug]
        since = record.get("error_since") if isinstance(record, dict) else None
        failing = _age(since, now)
        if slug in known and failing is not None and failing > stale:
            problems.append(f"{slug} failing since {since}")
    unconfirmed = data.get("issue_check")
    if isinstance(unconfirmed, list) and unconfirmed:
        problems.append(f"{len(unconfirmed)} tracking issue(s) need an operator check (a filing that was never "
                        "confirmed, or a pending issue whose inbox entry is missing); check the team repository, "
                        "then clear issue_check in the state")
    return problems


#: How old the coordination daemon's heartbeat may be before ``antigravity`` counts as not running (the daemon
#: writes one every poll, every few seconds by default).
DAEMON_STALE_S = 300.0


def responder_problems(cfg: dict[str, Any], heartbeat: dict[str, Any] | None) -> list[str]:
    """Problems with the wake's responder: the chosen hand-over that would silently do nothing.

    Args:
        cfg: The validated config.
        heartbeat: :func:`agentteams.coord_daemon.read_heartbeat`'s result for the wake's bus, or None when the wake
            is off or the responder needs no daemon.

    Returns:
        One line per problem; empty when the responder can act (or none is chosen).

    Raises:
        Nothing.
    """
    wk = cfg["wake"]
    if not wk["enabled"] or wk["responder"] != "antigravity":
        return []
    hb = heartbeat or {}
    if hb.get("status") != "alive":
        return ["wake.responder is antigravity, but the coordination daemon is not running (no fresh heartbeat in "
                f"{wk['bus_dir']}); wakes will only wait in the bus"]
    problems = []
    if not (hb.get("idle_wakeup") and hb.get("execute")):
        problems.append("wake.responder is antigravity, but the coordination daemon runs without --idle-wakeup "
                        "--execute, so it wakes no session")
    if wk["team"] not in (hb.get("teams") or []):
        problems.append(f"wake.responder is antigravity, but the coordination daemon does not serve team "
                        f"{wk['team']} (register it in teams.json)")
    return problems


def health_transition(data: dict[str, Any], problems: list[str], now: str) -> tuple[str, str] | None:
    """Record the health check and say whether a notice is due.

    Args:
        data: The loaded state (its ``health`` section is updated in place).
        problems: :func:`find_problems`'s result.
        now: The current timestamp.

    Returns:
        ``(title, message)`` for the notice when an episode starts or ends, else None. The message holds counts
        only.

    Raises:
        Nothing.
    """
    health = data["health"]
    was = bool(health.get("alerting"))
    health.update(last_check=now, problems=list(problems))
    if problems and not was:
        health["alerting"] = True
        return "collab-watch: unhealthy", f"{len(problems)} problem(s); run the health command for details"
    if not problems and was:
        health["alerting"] = False
        return "collab-watch: recovered", "all sources healthy"
    return None
