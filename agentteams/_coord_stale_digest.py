"""_coord_stale_digest.py — Read and render the management stale-work digest."""

from __future__ import annotations

import json, logging, os, re, stat
from pathlib import Path
from typing import Any

__all__ = ["STALE_DIGEST_FILENAME", "read_stale_digest", "render_stale_digest_markdown"]

_LOG = logging.getLogger(__name__)
STALE_DIGEST_FILENAME = ".stale-digest.json"
MAX_DIGEST_BYTES = 256 * 1024
_HOME_PATH_RE = re.compile(r"/(?:Users|home)/[^/\s\"'`<>|]+")
_SEV_ORDER = {"critical": 0, "high": 1, "medium": 2, "low": 3, "info": 4}


def _empty_digest() -> dict[str, Any]:
    return {
        "generated_at": 0.0, "teams_scanned": 0, "retired_count": 0,
        "retired_threads": [], "archived_conversations": [],
        "stalled_count": 0, "stalled_items": [],
    }


def _normalize_home_paths(text: str) -> str:
    home = str(Path.home())
    if home and home != "/":
        text = text.replace(home + "/", "~/").replace(home, "~")
    return _HOME_PATH_RE.sub("~", text)


def _as_int(val: Any, default: int = 0) -> int:
    return val if isinstance(val, int) and not isinstance(val, bool) else default


def _fmt_age(item: dict[str, Any]) -> str:
    age_str = item.get("age")
    if isinstance(age_str, str) and age_str.strip():
        return age_str.strip()
    secs = item.get("age_seconds")
    if not isinstance(secs, (int, float)) or isinstance(secs, bool):
        hrs = item.get("age_hours")
        secs = float(hrs) * 3600.0 if isinstance(hrs, (int, float)) and not isinstance(hrs, bool) else None
    if secs is None:
        return "-"
    s = max(0, int(secs))
    if s < 60:
        return f"{s}s"
    return f"{s // 60}m{s % 60:02d}s" if s < 3600 else (
        f"{s // 3600}h{(s % 3600) // 60:02d}m" if s < 86400 else f"{s // 86400}d{(s % 86400) // 3600:02d}h"
    )


def _cell(value: Any) -> str:
    return str(value).replace("|", "\\|").replace("\r", " ").replace("\n", " ").strip()


def read_stale_digest(bus_dir: Path) -> dict[str, Any]:
    """Read ``<bus_dir>/.stale-digest.json`` safely (no symlinks, <= 256 KiB)."""
    path = bus_dir / STALE_DIGEST_FILENAME
    if path.is_symlink() or not path.exists():
        return _empty_digest()
    try:
        fd = os.open(str(path), os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
    except OSError as exc:
        _LOG.debug("cannot open stale digest %s: %s", path, exc)
        return _empty_digest()
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            _LOG.debug("stale digest is not a regular file: %s", path)
            return _empty_digest()
        raw = os.read(fd, MAX_DIGEST_BYTES + 1)
    except OSError as exc:
        _LOG.debug("cannot read stale digest %s: %s", path, exc)
        return _empty_digest()
    finally:
        os.close(fd)
    if len(raw) > MAX_DIGEST_BYTES:
        _LOG.debug("stale digest exceeds %d bytes: %s", MAX_DIGEST_BYTES, path)
        return _empty_digest()
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        _LOG.debug("invalid stale digest JSON %s: %s", path, exc)
        return _empty_digest()
    if not isinstance(data, dict):
        return _empty_digest()
    retired = data.get("retired_threads") if isinstance(data.get("retired_threads"), list) else []
    archived = data.get("archived_conversations") if isinstance(data.get("archived_conversations"), list) else []
    stalled = data.get("stalled_items") if isinstance(data.get("stalled_items"), list) else []
    gen = data.get("generated_at", 0.0)
    return {
        "generated_at": float(gen) if isinstance(gen, (int, float)) and not isinstance(gen, bool) else 0.0,
        "teams_scanned": _as_int(data.get("teams_scanned"), 0),
        "retired_count": _as_int(data.get("retired_count"), len(retired)),
        "retired_threads": retired, "archived_conversations": archived,
        "stalled_count": _as_int(data.get("stalled_count"), len(stalled)), "stalled_items": stalled,
    }


def render_stale_digest_markdown(digest: dict[str, Any]) -> str:
    """Render an OPSEC-safe Markdown stale-work digest for management."""
    stalled = [i for i in (digest.get("stalled_items") or []) if isinstance(i, dict)]
    retired = digest.get("retired_threads") or []
    retired_count = _as_int(digest.get("retired_count"), len(retired))
    lines = [
        "# Stale-Work Digest", "",
        f"- **Teams scanned:** {_as_int(digest.get('teams_scanned'), 0)}",
        f"- **Stalled items:** {_as_int(digest.get('stalled_count'), len(stalled))}",
        f"- **Auto-retired threads:** {retired_count}", "",
    ]
    if not stalled:
        lines.append("No genuinely stalled work items detected.")
    else:
        ranked = sorted(stalled, key=lambda it: (
            _SEV_ORDER.get(str(it.get("severity") or "medium").lower(), 5),
            -(float(it["age_seconds"]) if isinstance(it.get("age_seconds"), (int, float)) else 0.0),
        ))
        lines.extend(["| Severity | Team | Kind | Anchor | Age |", "| --- | --- | --- | --- | --- |"])
        for it in ranked:
            anchor = it.get("anchor") or it.get("branch") or it.get("thread_key") or it.get("path") or "-"
            lines.append(
                f"| {_cell(str(it.get('severity') or 'medium').upper())} | {_cell(it.get('team') or 'unknown')} "
                f"| {_cell(it.get('kind') or 'work')} | {_cell(anchor)} | {_cell(_fmt_age(it))} |"
            )
    if retired_count > 0:
        lines.extend(["", f"## Auto-Retired Threads ({retired_count})"])
        for e in retired[:20]:
            if isinstance(e, dict):
                k = e.get("thread_key") or e.get("thread_id") or e.get("id") or "-"
                lines.append(f"- `{_cell(e.get('team') or 'unknown')}` — `{_cell(k)}`")
            else:
                lines.append(f"- `{_cell(e)}`")
    return _normalize_home_paths("\n".join(lines) + "\n")
