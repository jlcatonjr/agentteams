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

4. **Wake.** With the config's ``wake`` block on, the ids of delivered blocker entries are saved as pending and one
   fixed-text message is enqueued on the coordination bus (:mod:`agentteams.collab_watch.wake`). A failed enqueue is a
   reported error and the ids wait for the next run.

A run within ``limits.min_poll_interval_s`` (at least five minutes) of the last one does nothing.

After a reset (a missing or corrupt state, :mod:`agentteams.collab_watch.state`), each source's first successful read
records its blockers as a baseline without firing, and no tracking issue is filed for the rest of that UTC day: the
lost record of what already fired and how many issues were filed can then never replay or reset.

Integrity-pinned (it decides when an issue is filed). Stdlib only.
"""

from __future__ import annotations

import datetime as _dt
import re
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

from agentteams.collab_watch import outputs, wake
from agentteams.collab_watch.activity import collect_activity
from agentteams.collab_watch.blockers import collect_blockers
from agentteams.collab_watch.budget import FetchError, NotSent, RequestBudget
from agentteams.collab_watch.clock import iso, try_parse_iso, utc_now
from agentteams.collab_watch.fetch import Backend, Fetcher
from agentteams.collab_watch.sanitize import clean_line
from agentteams.collab_watch.state import HOLD_PENDING, State

_DAY_RE = re.compile(r"^\d{4}-\d{2}-\d{2}\Z")
Notifier = Callable[[str, str], "str | None"]
IssueFiler = Callable[[dict[str, Any], dict[str, Any], dict[str, int], int], int]
Reviewer = Callable[[State, dict[str, Any]], None]
Waker = Callable[[dict[str, Any], list[str]], Any]


def _too_soon(data: dict[str, Any], now: _dt.datetime, interval: int) -> bool:
    last = try_parse_iso(data.get("last_run"))
    return last is not None and 0 <= (now - last).total_seconds() < interval


def _read_sources(cfg: dict[str, Any], watchlist: list[dict[str, Any]], st: State, backends: Mapping[str, Backend],
                  budget: RequestBudget, now: str, summary: dict[str, Any]) -> list[dict[str, Any]]:
    """Step 1: read each source and apply only the ones that fully succeeded."""
    data = st.data
    rebase = data["rebaseline"]
    if rebase and not isinstance(rebase.get("done"), dict):
        rebase["done"] = {}
    new: list[dict[str, Any]] = []
    enabled = [r for r in cfg["repos"] if r["enabled"]]
    for rc in enabled:
        slug = rc["slug"]
        baseline = bool(rebase) and slug not in rebase["done"]
        try:
            backend = backends.get(rc["backend"])
            if backend is None:
                raise FetchError(f"backend {rc['backend']!r} is not available")
            fetch = Fetcher(backend, budget)
            mine = [e for e in watchlist if e["repo"] == slug]
            blocker_updates, cleared = collect_blockers(mine, data["blockers"], fetch, now, baseline=baseline)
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
        if baseline:
            rebase["done"][slug] = now
            summary["baselined"] += len(blocker_updates)
        summary["blockers_cleared"] += len(cleared)
        for entry in [*cleared, *events]:
            if entry["id"] in data["seen"]:
                continue
            data["seen"][entry["id"]] = now
            new.append(entry)
    if rebase and all(r["slug"] in rebase["done"] for r in enabled):
        data["rebaseline"] = {}
    return new


def run_poll(cfg: dict[str, Any], watchlist: list[dict[str, Any]], state_dir: Path, *,
             backends: Mapping[str, Backend], now: _dt.datetime | None = None, notifier: Notifier | None = None,
             issue_filer: IssueFiler | None = None, reviewer: Reviewer | None = None,
             waker: Waker | None = None) -> dict[str, Any]:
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
        waker: Enqueues one wake for blocker entry ids (default :func:`agentteams.collab_watch.wake.send_wake`); used
            only when ``wake.enabled``.

    Returns:
        A summary: ``skipped`` (a reason) when the run was too soon, else counts, delivered entry ids, issues filed,
        errors and notices (a reset's baseline, a filing hold).

    Raises:
        OSError: The state can't be written.
        agentteams.collab_watch.state.StateTooLargeError: The state file is over its size cap.
    """
    now = now or utc_now()
    stamp = iso(now)
    st = State(state_dir).load(stamp.replace(":", ""))
    if _too_soon(st.data, now, cfg["limits"]["min_poll_interval_s"]):
        return {"skipped": f"the last run was less than {cfg['limits']['min_poll_interval_s']} s ago"}
    summary: dict[str, Any] = {"blockers_cleared": 0, "events": 0, "delivered": [], "issues_filed": [], "errors": [],
                               "notices": [], "baselined": 0}
    # A reset's reason stays in the state until a poll's notification about it goes out, so neither a health run
    # that loaded first nor a crash before the notification can hide it.
    reset_reason = st.data.get("reset_reason")
    if reset_reason:
        summary["errors"].append(clean_line(reset_reason, 300))
    hold = st.data.get("filing_hold")
    if hold == HOLD_PENDING or (hold and not (isinstance(hold, str) and _DAY_RE.match(hold))):
        st.data["filing_hold"] = now.strftime("%Y-%m-%d")
    was_rebaselining = bool(st.data["rebaseline"])
    budget = RequestBudget(st.data["rate"], now, max_per_run=cfg["limits"]["max_requests_per_run"],
                           anonymous_per_hour=cfg["limits"]["anonymous_per_hour"])
    new = _read_sources(cfg, watchlist, st, backends, budget, stamp, summary)
    summary["events"] = sum(1 for e in new if e["source"] == "activity")
    summary["requests"] = budget.used
    if was_rebaselining and summary["baselined"]:
        summary["notices"].append(f"the state was reset (missing or corrupt): {summary['baselined']} blocker(s) "
                                  "recorded as a baseline without firing; only later changes fire")

    # 2. Persist the outbox before any side effect.
    filing = cfg["tracking_issue"]["enabled"]
    st.data["outbox"].extend(new)
    if filing:
        pending = st.data["issue_pending"]
        pending.extend(e["id"] for e in new if e["id"] not in st.data["issues"] and e["id"] not in pending)
    st.data["last_run"] = stamp
    st.save()
    if reviewer is not None and st.data["outbox"]:
        reviewer(st, summary)   # relabels only; the outbox is already saved, so a crash here loses nothing
        closed = {e["id"] for e in st.data["outbox"] if e.get("action") == "auto_closed"}
        st.data["issue_pending"] = [i for i in st.data["issue_pending"] if i not in closed]
        st.save()

    # 3. Deliver.
    keep = {*st.data["issue_pending"], *(e["id"] for e in st.data["outbox"])}
    rotated, delivered = None, []
    try:
        rotated = outputs.rotate_inbox_if_full(state_dir, st.data["outbox"], stamp.replace(":", ""), keep)
        delivered = outputs.append_inbox(state_dir, st.data["outbox"])
    except (OSError, ValueError) as exc:   # unwritable, or not a regular file: the outbox waits for the next run
        summary["errors"].append(f"inbox: delivery failed, entries kept for the next run: {clean_line(exc, 200)}")
    else:
        st.data["outbox"] = []
        if cfg["wake"]["enabled"]:   # saved below, before the bus is written: a crash re-sends, never loses
            pending = st.data["wake_pending"]
            pending.extend(i for i in wake.wake_ids(delivered) if i not in pending)
    if rotated:
        summary["errors"].append(f"inbox: inbox.jsonl reached its {outputs.MAX_INBOX_BYTES >> 20} MiB cap; moved it "
                                 f"to {rotated} and started a new one (pending entries carried over)")
    prev_ok = st.data.get("last_ok_run")
    if not summary["errors"]:
        st.data["last_ok_run"] = stamp   # a run with no errors so far, delivery included
    st.save()
    summary["delivered"] = [e["id"] for e in delivered]
    if reset_reason:
        err = None
        if notifier is not None:
            err = notifier("collab-watch: state reset", "the state was lost; blockers were re-baselined without firing")
        if err:
            summary["errors"].append(err)
        else:   # reported and notified: only now may the reason leave the state
            st.data.pop("reset_reason", None)
            st.save()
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
    if cfg["wake"]["enabled"] and st.data["wake_pending"]:
        _wake(cfg, st, summary, waker or wake.send_wake, prev_ok)
    return summary


def _wake(cfg: dict[str, Any], st: State, summary: dict[str, Any], waker: Waker, prev_ok: Any) -> None:
    """Enqueue one wake for the pending blocker ids; they stay pending until the bus has taken them.

    The bus dedups by a key over the id set, so a crash between the enqueue and the save sends the same set once.
    (If more blockers clear before a failed wake is retried, the earlier ids go out again in the larger set.) Ids that
    don't fully match a blocker entry id (a hand-edited state) are dropped with a reported error. A failed wake
    takes back this run's ``last_ok_run`` (*prev_ok* is the value before it), so ``health`` goes stale rather than
    staying green while wakes fail. Any other exception from the waker gets the same restore, then propagates.
    """
    ids = [i for i in st.data["wake_pending"] if wake.is_blocker_id(i)]
    if len(ids) != len(st.data["wake_pending"]):
        summary["errors"].append("wake: dropped pending ids that are not blocker entries")
    if ids:
        try:
            waker(cfg, ids)
        except Exception as exc:   # any failure: the ids stay, and this run is not a healthy one
            st.data["wake_pending"] = ids
            if prev_ok is None:
                st.data.pop("last_ok_run", None)
            else:
                st.data["last_ok_run"] = prev_ok
            st.save()
            if not isinstance(exc, wake.WakeError):
                raise   # a bug, not a refusal: never hidden as a retry
            summary["errors"].append(f"wake: {clean_line(exc, 300)} (kept for the next run)")
            return
        summary["woken"] = ids
    st.data["wake_pending"] = []
    st.save()


def _file_pending(cfg: dict[str, Any], st: State, state_dir: Path, summary: dict[str, Any],
                  filer: IssueFiler, now: _dt.datetime) -> None:
    """File pending tracking issues one at a time (@security SEC-2026-11-30-collab-watch-engine-impl, M4).

    Before each POST the day's count is raised and the entry recorded as begun, and the state is saved, so a crash
    after the POST can neither exceed ``max_per_day`` nor file the issue twice. On the next run a begun entry that was
    never confirmed moves to ``issue_check`` (needs an operator check) instead of being filed again. A failure the
    filer proves happened before anything was sent (:class:`NotSent`, :class:`outputs.IssueRefused`) is rolled back
    and retried next run; any other failure leaves the entry for the operator to check. While ``filing_hold`` names
    today (the state was reset today), nothing is filed.
    """
    data = st.data
    day = now.strftime("%Y-%m-%d")
    hold = data.get("filing_hold")
    if isinstance(hold, str) and _DAY_RE.match(hold) and hold < day:
        del data["filing_hold"]
    elif hold:
        summary["notices"].append(f"tracking issue: filing is held until the end of {hold} (UTC) because the state "
                                  "was reset and the day's count was lost; pending issues wait")
        return
    data["issue_days"] = {day: int(data["issue_days"].get(day, 0))}
    for eid in list(data["issue_begun"]):
        _needs_check(data, eid, summary, "a filing began on an earlier run and was never confirmed")
    st.save()
    try:
        entries, _ = outputs.read_inbox(state_dir)
    except (OSError, ValueError) as exc:   # unreadable: no entry may be judged missing, so nothing is filed
        summary["errors"].append("tracking issue: the inbox can't be read, so nothing was filed: "
                                 f"{clean_line(exc, 200)}")
        return
    by_id = {e["id"]: e for e in entries}
    cap = cfg["tracking_issue"]["max_per_day"]
    counts = {"blockers_cleared": summary["blockers_cleared"], "events": summary["events"],
              "pending": len(data["issue_pending"])}
    for eid in list(data["issue_pending"]):
        entry = by_id.get(eid)
        if eid in data["issues"]:
            data["issue_pending"].remove(eid)
            st.save()
            continue
        if entry is None:   # never dropped silently: the operator decides whether it still needs an issue
            data["issue_pending"].remove(eid)
            if eid not in data["issue_check"]:
                data["issue_check"].append(eid)
            summary["errors"].append(f"tracking issue for {eid}: its inbox entry is missing, so it was not filed; "
                                     "moved to issue_check for an operator check")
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
