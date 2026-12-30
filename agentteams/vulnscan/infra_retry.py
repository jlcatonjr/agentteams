"""Same-day re-runs of a daily run Docker left partial (``daily --catch-up``), and the summaries they replace.

:func:`infra_retry_due` decides whether today's partial run is worth re-running now; the retries are counted in
the run directory (:data:`INFRA_RETRY_FILE`), and :func:`_archive_summary` keeps the summary a re-run replaces.
Split from :mod:`.daily`, which re-exports these names and runs the catch-up itself (``daily.catch_up``).
"""

from __future__ import annotations

import contextlib
import contextvars
import datetime as _dt
import json
import shutil
import socket
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from agentteams.vulnscan import docker_readiness, paths, subproc_confine_ssh
from agentteams.vulnscan.report import EXIT_UNSCANNED

#: Retries of a same-day run left partial by Docker (catch_up), counted in the run directory.
INFRA_RETRY_FILE = "infra-retry.count"
#: Per-host SSH-255 retry state in the run directory (#585 A4).
HOST_RETRY_FILE = "host-retry.json"
_RETRYABLE_HOSTS: contextvars.ContextVar[set[str] | None] = contextvars.ContextVar("vulnscan_retryable_hosts", default=None)


@contextlib.contextmanager
def retryable_hosts_scope() -> Iterator[set[str]]:
    """Track hosts that exited with SSH 255 during a daily collection run."""
    hosts: set[str] = set()
    token = _RETRYABLE_HOSTS.set(hosts)
    try:
        yield hosts
    finally:
        _RETRYABLE_HOSTS.reset(token)


def note_retryable_host(host: str) -> None:
    """Record *host* as SSH-255 retryable if a daily collection scope is active."""
    if (hosts := _RETRYABLE_HOSTS.get()) is not None:
        hosts.add(host)


def current_retryable_hosts() -> list[str]:
    """Return sorted SSH-255 hosts recorded in the active scope."""
    return sorted(_RETRYABLE_HOSTS.get() or ())


def _stale(cfg: dict) -> tuple[bool, int | None]:
    """Return (no completed run within ``stale_after_hours``, hours since the last one or None)."""
    from agentteams.vulnscan import daily   # lazy: daily imports this module

    if not daily.heartbeat_path().exists():
        return True, None
    beat = daily._read_heartbeat()
    if isinstance(beat, str):
        return True, None
    age = (_dt.datetime.now(_dt.UTC) - beat[0]).total_seconds() / 3600
    return age > float(cfg.get("stale_after_hours", daily.DEFAULT_CONFIG["stale_after_hours"])), max(int(age), 0)


def _max_retries(cfg: dict) -> int:
    """Return ``catch_up.max_retries_per_day`` (the default when unset)."""
    from agentteams.vulnscan import daily   # lazy: daily imports this module

    catch = cfg.get("catch_up") if isinstance(cfg.get("catch_up"), dict) else {}
    return int(catch.get("max_retries_per_day", daily.DEFAULT_CONFIG["catch_up"]["max_retries_per_day"]))


def _retries(run_dir: Path) -> int:
    """Return how many infrastructure retries ran for ``run_dir`` (0 when none, or the count is unreadable)."""
    try:
        text = (run_dir / INFRA_RETRY_FILE).read_text(encoding="utf-8").strip()
    except OSError:
        return 0
    return int(text) if text.isdigit() else 0


def infra_retry_due(cfg: dict, *, today: str | None = None) -> Path | None:
    """Return today's run directory when its run is worth re-running now because Docker made it partial, else None.

    All of: the last run (heartbeat) exited 3; it is today's run; its ``summary.json`` names Docker as a cause (an
    ``infra.*`` code in ``infra_codes`` or ``remediation.docker``; feed error text is never matched); fewer than
    ``catch_up.max_retries_per_day`` retries have run for that date (:data:`INFRA_RETRY_FILE` in the run
    directory); and Docker is ready now (:func:`docker_readiness.ensure`, read-only: nothing is started here,
    the retry's own run does that when ``docker.autostart`` allows it).

    Args:
        cfg: Daily config.
        today: Override the date (tests).

    Returns:
        The run directory, or None.
    """
    from agentteams.vulnscan import daily   # lazy: daily imports this module

    beat = daily._read_heartbeat()
    if isinstance(beat, str) or beat[1] != EXIT_UNSCANNED:
        return None
    run_dir = paths.state_dir() / (today or _dt.date.today().isoformat())
    try:
        data = json.loads((run_dir / "summary.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    rem = data.get("remediation") if isinstance(data.get("remediation"), dict) else {}
    layers = rem.get("docker") if isinstance(rem.get("docker"), dict) else {}
    codes = [v.get("code", "") for v in layers.values() if isinstance(v, dict)]
    codes += data.get("infra_codes") if isinstance(data.get("infra_codes"), list) else []
    infra = any(isinstance(c, str) and c.startswith("infra.") for c in codes)
    if not infra or _retries(run_dir) >= _max_retries(cfg):
        return None
    return run_dir if docker_readiness.ensure(cfg, start=False).ok else None


def _archive_summary(run_dir: Path) -> list[Path]:
    """Copy an existing ``summary.json`` / ``.md`` to ``summary.<HHMMSS>.{json,md}`` before a re-run rewrites them.

    ``HHMMSS`` is the local time the earlier summary was written (``-1``, ``-2`` ... on a clash). Readers keep
    reading ``summary.json`` only (:func:`daily._previous_summary`, :func:`paths.run_dirs`).

    Returns:
        The copies written.

    Raises:
        OSError: A copy failed (the caller then writes nothing: the earlier summary stays in place).
    """
    old = [p for p in (run_dir / "summary.json", run_dir / "summary.md") if p.is_file()]
    if not old:
        return []
    stamp = _dt.datetime.fromtimestamp(old[0].stat().st_mtime).strftime("%H%M%S")
    base, n = stamp, 0
    while any((run_dir / f"summary.{base}{p.suffix}").exists() for p in old):
        n += 1
        base = f"{stamp}-{n}"
    out = []
    for p in old:
        dest = run_dir / f"summary.{base}{p.suffix}"
        shutil.copy2(p, dest)
        out.append(dest)
    return out


def _read_host_retries(run_dir: Path) -> dict[str, dict]:
    try:
        data = json.loads((run_dir / HOST_RETRY_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {str(k): dict(v) for k, v in data.items() if isinstance(v, dict)} if isinstance(data, dict) else {}


def _write_host_retries(run_dir: Path, state: dict[str, dict]) -> None:
    from agentteams.vulnscan import daily

    daily.write_atomic(run_dir / HOST_RETRY_FILE, json.dumps(state, indent=2, sort_keys=True))


def host_reachable(host: str, kit: Path, *, timeout: float = 3.0) -> tuple[bool, str]:
    """Check TCP reachability of *host* via ``hosts.conf`` + ``ssh -G`` without burning retry budget (#585 A4)."""
    target = subproc_confine_ssh.kit_target(kit, host)
    if not target:
        return False, f"{host}: no ssh target in hosts.conf"
    args = target.split()
    try:
        cfg = subproc_confine_ssh.resolve(args)
    except subproc_confine_ssh.Unavailable as exc:
        return False, str(exc)
    jump = (cfg.get("proxyjump") or [""])[0].strip()
    if jump and jump.lower() != "none":
        first_hop = jump.split(",", 1)[0].strip().removeprefix("ssh://")
        _, _, hostport = first_hop.rpartition("@")
        hostname, _, port_s = hostport.partition(":")
        port = int(port_s) if port_s.isdigit() else 22
    else:
        hostname = (cfg.get("hostname") or [""])[0].strip()
        port_s = (cfg.get("port") or ["22"])[0].strip()
        port = int(port_s) if port_s.isdigit() else 22
    if not hostname:
        return False, f"{host}: ssh -G resolved no hostname"
    try:
        with socket.create_connection((hostname, port), timeout=timeout):
            return True, ""
    except OSError as exc:
        return False, f"{host} ({hostname}:{port}): unreachable ({exc})"


def retryable_hosts(run_dir: Path, cfg: dict) -> list[str]:
    """Return today's SSH-255 hosts still within ``catch_up.max_retries_per_day``."""
    try:
        data = json.loads((run_dir / "summary.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    if not isinstance(data, dict):
        return []
    raw = data.get("retryable_hosts")
    if not isinstance(raw, list):
        return []
    budget = _max_retries(cfg)
    state = _read_host_retries(run_dir)
    out: list[str] = []
    for h in raw:
        if not isinstance(h, str) or not h:
            continue
        attempts = int((state.get(h) or {}).get("attempts") or 0)
        if attempts < budget:
            out.append(h)
    return out


def record_host_attempt(run_dir: Path, host: str, *, succeeded: bool, error: str = "") -> int:
    """Increment *host*'s same-day attempt count in ``host-retry.json`` and return the new count."""
    state = _read_host_retries(run_dir)
    entry = dict(state.get(host) or {})
    attempts = int(entry.get("attempts") or 0) + 1
    entry["attempts"] = attempts
    entry["status"] = "audited" if succeeded else "unreachable"
    if error:
        entry["last_error"] = error[:300]
    state[host] = entry
    _write_host_retries(run_dir, state)
    return attempts


def host_retry_summary_lines(run_dir: Path, retryable: list[str] | None = None) -> str:
    """Return Markdown lines for hosts still unaudited after SSH-255 retries, with attempt counts."""
    state = _read_host_retries(run_dir)
    pending = set(retryable or ())
    if not state and not pending:
        return ""
    lines: list[str] = []
    for host in sorted(set(state) | pending):
        entry = state.get(host) or {}
        attempts = int(entry.get("attempts") or 0)
        if host in pending or entry.get("status") != "audited":
            lines.append(f"- `{host}`: not audited ({attempts} retry attempt(s))")
    if not lines:
        return ""
    return "\n## Host audit retries (SSH exit 255)\n\n" + "\n".join(lines) + "\n"


def run_host_retries(cfg: dict, *, today: str | None = None) -> tuple[Any, int, Path] | None:
    """Re-audit today's reachable SSH-255 hosts and merge results into today's summary (#585 A4)."""
    from agentteams.vulnscan import daily, docker_readiness as dr, subproc_confine
    from agentteams.vulnscan.report import Report

    if daily.run_in_progress():
        return None
    day = today or _dt.date.today().isoformat()
    run_dir = paths.state_dir() / day
    summary_file = run_dir / "summary.json"
    if not summary_file.is_file():
        return None
    try:
        data = json.loads(summary_file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    candidates = retryable_hosts(run_dir, cfg)
    if not candidates:
        return None
    kit = paths.server_kit_dir()
    reachable = [h for h in candidates if host_reachable(h, kit)[0]]
    if not reachable:
        return None

    rep = Report.from_dict(data)
    remaining = set(str(h) for h in (data.get("retryable_hosts") or []) if isinstance(h, str))
    started = _dt.datetime.now(_dt.UTC).timestamp() - 1
    with dr.using(dr.ensure(cfg, start=True)):
        for host in reachable:
            try:
                with subproc_confine.scope(cfg):
                    host_rep = daily.scan_server(host, kit, run_dir)
            except subproc_confine.Unavailable as exc:
                record_host_attempt(run_dir, host, succeeded=False, error=str(exc))
                continue
            ssh_255 = any("ssh exit 255" in e for e in host_rep.feed_errors)
            succeeded = not ssh_255 and not any("audit did not complete" in e for e in host_rep.feed_errors)
            record_host_attempt(run_dir, host, succeeded=succeeded,
                                error="; ".join(host_rep.feed_errors) if not succeeded else "")
            if succeeded:
                remaining.discard(host)
                rep.feed_errors = [e for e in rep.feed_errors if not e.startswith(f"{host}: audit did not complete")]
                rep.findings = [f for f in rep.findings if f.target != host]
                rep.merge(host_rep)
            else:
                rep.feed_errors = [e for e in rep.feed_errors if not e.startswith(f"{host}: audit did not complete")]
                rep.feed_errors.extend(host_rep.feed_errors)

    report, code, _written = daily._finish(
        cfg, paths.state_dir(), day, run_dir, rep, [], started=started, retryable_hosts=sorted(remaining),
    )
    return report, code, run_dir
