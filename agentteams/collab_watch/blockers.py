"""blockers.py — deterministic checks of the watchlist's blockers.

``pr_merged``, ``pr_closed``, ``issue_closed``, ``tag_exists`` and ``checks_green`` are decided from GitHub's reply
alone; no model is involved. A blocker fires once, on the run that first sees it clear, and is not asked again. On a
baseline read (after the state was lost) a blocker's status is recorded without firing, so a blocker that cleared
before the loss never fires twice.
Every string an entry carries is built from validated parts (the slug, the number or ref, an enumerated state), never
from text GitHub returned. Stdlib only.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from agentteams.collab_watch.budget import FetchError, Response
from agentteams.collab_watch.fetch import Fetcher

#: Check-run conclusions that count as green.
GREEN = frozenset({"success", "neutral", "skipped"})


@dataclass(frozen=True)
class BlockerResult:
    """One blocker check: whether it cleared, a deterministic detail, and a link built from validated parts."""

    cleared: bool
    detail: str
    url: str


def _must(response: Response, what: str) -> dict[str, Any]:
    """A non-200 reply is an error, never an empty result."""
    if response.status != 200 or not isinstance(response.body, dict):
        raise FetchError(f"{what}: HTTP {response.status}")
    return response.body


def evaluate_blocker(entry: dict[str, Any], fetch: Fetcher) -> BlockerResult:
    """Check one watchlist entry.

    Args:
        entry: A validated watchlist entry.
        fetch: The repository's fetcher.

    Returns:
        The result.

    Raises:
        FetchError: A read failed or returned a non-200 (except a 404 for ``tag_exists``, which means absent).
    """
    slug, kind, target = entry["repo"], entry["kind"], entry["target"]
    web = f"https://github.com/{slug}"
    if kind in ("pr_merged", "pr_closed"):
        pr = _must(fetch.get(slug, f"pulls/{target}"), f"PR #{target}")
        if kind == "pr_merged":
            merged = pr.get("merged") is True
            return BlockerResult(merged, f"PR #{target} merged={str(merged).lower()}", f"{web}/pull/{target}")
        closed = pr.get("state") == "closed"
        return BlockerResult(closed, f"PR #{target} {'closed' if closed else 'open'}", f"{web}/pull/{target}")
    if kind == "issue_closed":
        issue = _must(fetch.get(slug, f"issues/{target}"), f"issue #{target}")
        closed = issue.get("state") == "closed"
        return BlockerResult(closed, f"issue #{target} {'closed' if closed else 'open'}", f"{web}/issues/{target}")
    if kind == "tag_exists":
        response = fetch.get(slug, f"git/ref/tags/{target}")
        if response.status not in (200, 404):
            raise FetchError(f"tag {target}: HTTP {response.status}")
        present = response.status == 200
        return BlockerResult(present, f"tag {target} {'exists' if present else 'absent'}",
                             f"{web}/releases/tag/{target}")
    if kind == "checks_green":
        body = _must(fetch.get(slug, f"commits/{target}/check-runs?per_page=100"), f"checks for {target}")
        runs = body.get("check_runs")
        runs = runs if isinstance(runs, list) else []
        total = body.get("total_count")
        # One page is read; a commit with more runs than that page holds (or no count) is never green.
        complete = isinstance(total, int) and not isinstance(total, bool) and total == len(runs)
        green = complete and bool(runs) and all(isinstance(r, dict) and r.get("status") == "completed"
                                   and r.get("conclusion") in GREEN for r in runs)
        return BlockerResult(green, f"{len(runs)} of {total if complete else '?'} check run(s) on {target}; "
                             f"green={str(green).lower()}",
                             f"{web}/commit/{target}")
    raise FetchError(f"unknown blocker kind {kind!r}")


def collect_blockers(entries: list[dict[str, Any]], state: dict[str, Any], fetch: Fetcher,
                     now: str, *, baseline: bool = False) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Check one repository's blockers, staging the results.

    Nothing is written to *state*: the caller applies the returned updates only when every read for the
    repository succeeded (all or nothing per source).

    Args:
        entries: The watchlist entries for this repository.
        state: The state's ``blockers`` section (read only).
        fetch: The repository's fetcher.
        now: The run's timestamp.
        baseline: Record each blocker's current status without firing (the state was reset); a blocker found
            cleared is marked ``"baseline": true`` and never fires. Nothing reads that mark: it tells an operator
            reading ``state.json`` why a cleared blocker has no inbox entry.

    Returns:
        ``(updates, cleared_entries)``: blocker id to its new record, and one inbox entry per blocker that cleared
        on this run (none on a baseline read).

    Raises:
        FetchError: Any read failed.
    """
    updates: dict[str, Any] = {}
    cleared: list[dict[str, Any]] = []
    for e in entries:
        if (state.get(e["id"]) or {}).get("cleared"):
            continue  # fired once already; never asked again
        result = evaluate_blocker(e, fetch)
        updates[e["id"]] = {"cleared": result.cleared, "detail": result.detail, "checked": now,
                            **({"cleared_at": now} if result.cleared else {}),
                            **({"baseline": True} if result.cleared and baseline else {})}
        if result.cleared and not baseline:
            cleared.append({"id": f"blocker:{e['id']}", "ts": now, "repo": e["repo"], "kind": f"blocker_{e['kind']}",
                            "source": "blocker", "watch_id": e["id"], "actor": "", "url": result.url,
                            "action": "unblocked", "urgency": e["urgency"], "detail": result.detail,
                            "on_clear": e["on_clear"], "plan": e["plan"]})
    return updates, cleared
