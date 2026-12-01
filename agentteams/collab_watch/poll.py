"""poll.py — one collab-watch run: read every source, stage, commit, then deliver.

The order is the guarantee:

1. **Read.** Each enabled repository is one source. Its blockers and activity are read into a staging area, and
   applied to the state only when every read for that source succeeded (all or nothing per source). A failed source
   keeps its old heads and cursor, so the next run retries the whole window.
2. **Persist.** New entries go into the state's outbox, and the state is saved, **before any side effect**.
   With the phase 2 reviewer on, it then relabels the persisted outbox's activity entries in place
   (:func:`agentteams.collab_watch.reviewer.review_outbox`); an ``auto_closed`` entry is still delivered and counted,
   but never opens a tracking issue.
3. **Deliver.** The inbox is appended (idempotent by entry id), the outbox cleared and saved, the Markdown inbox
   re-rendered, one counts-only notification shown, and pending tracking issues filed one at a time, each saved as it
   lands. A crash anywhere in step 3 repeats nothing and loses nothing on the next run.

A run within ``limits.min_poll_interval_s`` (at least five minutes) of the last one does nothing.
Integrity-pinned (it decides when an issue is filed). Stdlib only.
"""

from __future__ import annotations

import datetime as _dt
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

from agentteams.collab_watch import outputs
from agentteams.collab_watch.activity import collect_activity
from agentteams.collab_watch.blockers import collect_blockers
from agentteams.collab_watch.budget import FetchError, NotSent, RequestBudget
from agentteams.collab_watch.clock import iso, try_parse_iso, utc_now
from agentteams.collab_watch.fetch import Backend, Fetcher
from agentteams.collab_watch.sanitize import clean_line
from agentteams.collab_watch.state import State

Notifier = Callable[[str, str], "str | None"]
IssueFiler = Callable[[dict[str, Any], dict[str, Any], dict[str, int], int], int]
Reviewer = Callable[[State, dict[str, Any]], None]


def _too_soon(data: dict[str, Any], now: _dt.datetime, interval: int) -> bool:
    last = try_parse_iso(data.get("last_run"))
    return last is not None and 0 <= (now - last).total_seconds() < interval


def _read_sources(cfg: dict[str, Any], watchlist: list[dict[str, Any]], st: State, backends: Mapping[str, Backend],
                  budget: RequestBudget, now: str, summary: dict[str, Any]) -> list[dict[str, Any]]:
    """Step 1: read each source and apply only the ones that fully succeeded."""
    data = st.data
    new: list[dict[str, Any]] = []
    for rc in (r for r in cfg["repos"] if r["enabled"]):
        slug = rc["slug"]
        try:
            backend = backends.get(rc["backend"])
            if backend is None:
                raise FetchError(f"backend {rc['backend']!r} is not available")
            fetch = Fetcher(backend, budget)
            mine = [e for e in watchlist if e["repo"] == slug]
            blocker_updates, cleared = collect_blockers(mine, data["blockers"], fetch, now)
            heads, cursor, events = ({}, None, [])
            if rc["activity"]:
                heads, cursor, events = collect_activity(rc, cfg, data, fetch, now)
        except FetchError as exc:
            record = data["sources"].get(slug) if isinstance(data["sources"].get(slug), dict) else {}
            record.update(last_error=clean_line(exc, 300), error_since=record.get("error_since") or now)
            data["sources"][slug] = record
            summary["errors"].append(f"{slug}: {clean_line(exc, 300)}")
            continue
        data["blockers"].update(blocker_updates)
        data["heads"].update(heads)
        if cursor is not None:
            data["cursors"][slug] = cursor
        data["sources"][slug] = {"last_ok": now, "error_since": None, "last_error": None}
        summary["blockers_cleared"] += len(cleared)
        for entry in [*cleared, *events]:
            if entry["id"] in data["seen"]:
                continue
            data["seen"][entry["id"]] = now
            new.append(entry)
    return new


def run_poll(cfg: dict[str, Any], watchlist: list[dict[str, Any]], state_dir: Path, *,
             backends: Mapping[str, Backend], now: _dt.datetime | None = None, notifier: Notifier | None = None,
             issue_filer: IssueFiler | None = None, reviewer: Reviewer | None = None) -> dict[str, Any]:
    """Run one poll. The caller holds the state directory's lock.

    Args:
        cfg: The validated config.
        watchlist: The validated watchlist.
        state_dir: The vetted state directory.
        backends: Backend name to backend (:func:`agentteams.collab_watch.fetch.make_backends`).
        now: The run's time (default now).
        notifier: Shows one notification ``(title, message)`` and returns an error or None; None shows none.
        issue_filer: Files one tracking issue (default :func:`agentteams.collab_watch.outputs.file_tracking_issue`);
            used only when ``tracking_issue.enabled``.
        reviewer: Relabels the persisted outbox in place (the phase 2 reviewer); None reviews nothing.

    Returns:
        A summary: ``skipped`` (a reason) when the run was too soon, else counts, delivered entry ids, issues filed
        and errors.

    Raises:
        OSError: The state or inbox can't be written.
    """
    now = now or utc_now()
    stamp = iso(now)
    st = State(state_dir).load(stamp.replace(":", ""))
    if _too_soon(st.data, now, cfg["limits"]["min_poll_interval_s"]):
        return {"skipped": f"the last run was less than {cfg['limits']['min_poll_interval_s']} s ago"}
    summary: dict[str, Any] = {"blockers_cleared": 0, "events": 0, "delivered": [], "issues_filed": [], "errors": []}
    if st.reset_reason:
        summary["errors"].append(st.reset_reason)
    budget = RequestBudget(st.data["rate"], now, max_per_run=cfg["limits"]["max_requests_per_run"],
                           anonymous_per_hour=cfg["limits"]["anonymous_per_hour"])
    new = _read_sources(cfg, watchlist, st, backends, budget, stamp, summary)
    summary["events"] = sum(1 for e in new if e["source"] == "activity")
    summary["requests"] = budget.used

    # 2. Persist the outbox before any side effect.
    filing = cfg["tracking_issue"]["enabled"]
    st.data["outbox"].extend(new)
    if filing:
        pending = st.data["issue_pending"]
        pending.extend(e["id"] for e in new if e["id"] not in st.data["issues"] and e["id"] not in pending)
    st.data["last_run"] = stamp
    if not summary["errors"]:
        st.data["last_ok_run"] = stamp
    st.save()
    if reviewer is not None and st.data["outbox"]:
        reviewer(st, summary)   # relabels only; the outbox is already saved, so a crash here loses nothing
        closed = {e["id"] for e in st.data["outbox"] if e.get("action") == "auto_closed"}
        st.data["issue_pending"] = [i for i in st.data["issue_pending"] if i not in closed]
        st.save()

    # 3. Deliver.
    delivered = outputs.append_inbox(state_dir, st.data["outbox"])
    st.data["outbox"] = []
    st.save()
    summary["delivered"] = [e["id"] for e in delivered]
    if delivered:
        malformed = outputs.write_inbox_md(state_dir, stamp)
        if malformed:
            summary["errors"].append(f"inbox: {malformed} malformed line(s) in inbox.jsonl were skipped")
        if notifier is not None:
            err = notifier("collab-watch", outputs.counts_message(delivered))
            if err:
                summary["errors"].append(err)
    if filing and st.data["issue_pending"]:
        _file_pending(cfg, st, state_dir, summary, issue_filer or outputs.file_tracking_issue, now)
    return summary


def _file_pending(cfg: dict[str, Any], st: State, state_dir: Path, summary: dict[str, Any],
                  filer: IssueFiler, now: _dt.datetime) -> None:
    """File pending tracking issues one at a time (@security SEC-2026-11-30-collab-watch-engine-impl, M4).

    Before each POST the day's count is raised and the entry recorded as begun, and the state is saved, so a crash
    after the POST can neither exceed ``max_per_day`` nor file the issue twice. On the next run a begun entry that was
    never confirmed moves to ``issue_check`` (needs an operator check) instead of being filed again. A failure the
    filer proves happened before anything was sent (:class:`NotSent`, :class:`outputs.IssueRefused`) is rolled back
    and retried next run; any other failure leaves the entry for the operator to check.
    """
    data = st.data
    day = now.strftime("%Y-%m-%d")
    data["issue_days"] = {day: int(data["issue_days"].get(day, 0))}
    for eid in list(data["issue_begun"]):
        _needs_check(data, eid, summary, "a filing began on an earlier run and was never confirmed")
    st.save()
    entries, _ = outputs.read_inbox(state_dir)
    by_id = {e["id"]: e for e in entries}
    cap = cfg["tracking_issue"]["max_per_day"]
    counts = {"blockers_cleared": summary["blockers_cleared"], "events": summary["events"],
              "pending": len(data["issue_pending"])}
    for eid in list(data["issue_pending"]):
        entry = by_id.get(eid)
        if eid in data["issues"] or entry is None:
            data["issue_pending"].remove(eid)
            st.save()
            continue
        if data["issue_days"][day] >= cap:
            summary["errors"].append(f"tracking issue: today's cap of {cap} is spent; the rest wait for tomorrow")
            break
        before = data["issue_days"][day]
        data["issue_days"][day] = before + 1
        data["issue_begun"][eid] = iso(now)
        st.save()
        try:
            number = filer(entry, cfg, counts, before)
        except (outputs.IssueRefused, NotSent) as exc:
            data["issue_days"][day] = before
            del data["issue_begun"][eid]
            st.save()
            summary["errors"].append(f"tracking issue: {clean_line(exc, 200)} (nothing was sent)")
            break
        except (FetchError, OSError) as exc:
            _needs_check(data, eid, summary, clean_line(exc, 200))
            st.save()
            break
        data["issues"][eid] = number
        del data["issue_begun"][eid]
        data["issue_pending"].remove(eid)
        summary["issues_filed"].append(number)
        st.save()


def _needs_check(data: dict[str, Any], eid: str, summary: dict[str, Any], why: str) -> None:
    """Move a begun, unconfirmed filing to ``issue_check``: it is never filed again without the operator."""
    data["issue_begun"].pop(eid, None)
    if eid in data["issue_pending"]:
        data["issue_pending"].remove(eid)
    if eid not in data["issue_check"]:
        data["issue_check"].append(eid)
    summary["errors"].append(f"tracking issue for {eid} may or may not have been filed ({why}); it needs an "
                             "operator check and will not be filed again")
