"""activity.py — coauthor activity on one repository since the last run.

* **Branches.** Each watched branch's head is compared with ``compare/<old>...<new>``, not ``commits?since=``, which
  misses backdated and rebased commits. A force-push or a diverged branch is its own ``branch_rewritten`` event,
  and a compare GitHub truncated is a ``many_commits`` event.
* **Issues and comments.** ``since=`` listings are paginated to at most :data:`MAX_PAGES` pages; past that a
  ``truncated`` event records the gap rather than dropping it silently.
* **Authors.** The operator, bots and ``ignore_authors`` are ignored; a coauthor is matched by exact login.
* **Untrusted text.** Titles and bodies are stored only through :func:`agentteams.collab_watch.sanitize.untrusted_fields`.
  Every other field (ids, links, kinds) is built from validated parts.

A first run (no cursor, no recorded head) records the present and emits nothing. Nothing is written to the state
here: :func:`collect_activity` returns staged heads and a cursor that the caller applies only when every read for the
repository succeeded. Stdlib only.
"""

from __future__ import annotations

import re
from typing import Any

from agentteams.collab_watch.budget import FetchError, Response
from agentteams.collab_watch.config import LOGIN_RE
from agentteams.collab_watch.fetch import Fetcher
from agentteams.collab_watch.sanitize import clean_line, untrusted_fields

MAX_PAGES = 10
PER_PAGE = 100
_SHA40_RE = re.compile(r"^[0-9a-f]{40}\Z")
_NUM_TAIL_RE = re.compile(r"/(?:issues|pulls)/(\d{1,7})\Z")


def is_coauthor(user: Any, cfg: dict[str, Any]) -> str | None:
    """The coauthor's login when *user* (a GitHub user object) is one, else None.

    Args:
        user: The ``user``/``author`` object from a reply.
        cfg: The validated config.

    Returns:
        The login, when it exactly equals a configured coauthor and isn't the operator, a bot or ignored.

    Raises:
        Nothing.
    """
    if not isinstance(user, dict):
        return None
    login = user.get("login")
    if not isinstance(login, str) or not LOGIN_RE.match(login) or user.get("type") == "Bot":
        return None
    if login == cfg["operator"] or login in cfg.get("ignore_authors", []):
        return None
    return login if login in cfg.get("coauthors", []) else None


def _ok(response: Response, what: str) -> Any:
    if response.status != 200:
        raise FetchError(f"{what}: HTTP {response.status}")
    return response.body


def _int_field(obj: dict[str, Any], key: str) -> int | None:
    value = obj.get(key)
    return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else None


def list_since(fetch: Fetcher, slug: str, path: str) -> tuple[list[dict[str, Any]], bool]:
    """Read a ``since=`` listing, at most :data:`MAX_PAGES` pages.

    Args:
        fetch: The repository's fetcher.
        slug: ``owner/name``.
        path: The first page's path.

    Returns:
        ``(items, truncated)``: *truncated* is True when the last page allowed was still full.

    Raises:
        FetchError: A page failed, was non-200, or wasn't a list of objects (a missed page fails the source).
    """
    out: list[dict[str, Any]] = []
    for page in range(1, MAX_PAGES + 1):
        items = _ok(fetch.get(slug, path + (f"&page={page}" if page > 1 else "")), path.split("?")[0])
        if not isinstance(items, list) or not all(isinstance(i, dict) for i in items):
            raise FetchError(f"{path.split('?')[0]}: the reply is not a list of objects")
        out.extend(items)
        if len(items) < PER_PAGE:
            return out, False
    return out, True


def _event(slug: str, kind: str, key: str, now: str, actor: str = "", url: str = "",
           number: int | None = None, detail: str = "", **text: object) -> dict[str, Any]:
    """One inbox entry; *detail* is built from validated parts, and *text* is untrusted."""
    entry: dict[str, Any] = {"id": f"{slug}:{kind}:{key}", "ts": now, "repo": slug, "kind": kind,
                             "source": "activity", "actor": actor, "url": url or f"https://github.com/{slug}",
                             "action": "needs_human", "urgency": "normal"}
    if number is not None:
        entry["number"] = number
    if detail:
        entry["detail"] = detail
    entry.update(untrusted_fields(text))
    return entry


def _branch_events(fetch: Fetcher, rc: dict[str, Any], cfg: dict[str, Any], heads: dict[str, str],
                   now: str) -> tuple[dict[str, str], list[dict[str, Any]]]:
    slug, web = rc["slug"], f"https://github.com/{rc['slug']}"
    staged: dict[str, str] = {}
    events: list[dict[str, Any]] = []
    for br in rc["branches"]:
        # A '/' in a branch is sent as %2F, so it never adds a path segment; {br} itself only names a state key, an
        # entry id and a link, never a filesystem path.
        body = _ok(fetch.get(slug, f"branches/{br.replace('/', '%2F')}"), f"branches/{br}")
        new = ((body or {}).get("commit") or {}).get("sha") if isinstance(body, dict) else None
        if not isinstance(new, str) or not _SHA40_RE.match(new):
            raise FetchError(f"branches/{br}: no commit sha in the reply")
        key = f"{slug}@{br}"
        old = heads.get(key)
        staged[key] = new
        if not old or old == new:
            continue
        cmp_ = fetch.get(slug, f"compare/{old}...{new}")
        status = cmp_.body.get("status") if cmp_.status == 200 and isinstance(cmp_.body, dict) else None
        if cmp_.status == 404 or status in ("diverged", "behind"):
            events.append(_event(slug, "branch_rewritten", f"{br}:{new}", now, url=f"{web}/commits/{br}",
                                 detail=f"{br} moved from {old[:8]} to {new[:8]}, not a fast-forward"))
            continue
        cmp_body = _ok(cmp_, "compare")
        commits = cmp_body.get("commits") if isinstance(cmp_body, dict) else None
        if not isinstance(commits, list):
            raise FetchError("compare: no commit list in the reply")
        total = _int_field(cmp_body, "total_commits") or len(commits)
        if total > len(commits):
            events.append(_event(slug, "many_commits", f"{br}:{new}", now, url=f"{web}/compare/{old}...{new}",
                                 detail=f"{total} commits on {br}; {len(commits)} inspected"))
        for c in commits:
            sha = c.get("sha") if isinstance(c, dict) else None
            if not isinstance(sha, str) or not _SHA40_RE.match(sha):
                continue
            login = is_coauthor(c.get("author"), cfg) or is_coauthor(c.get("committer"), cfg)
            if login:
                msg = (c.get("commit") or {}).get("message") if isinstance(c.get("commit"), dict) else ""
                msg = msg if isinstance(msg, str) else ""
                events.append(_event(slug, "commit", sha, now, actor=login, url=f"{web}/commit/{sha}",
                                     title=clean_line(msg.split("\n", 1)[0], 200), body=msg))
    return staged, events


def _comment_url(slug: str, item: dict[str, Any], kind: str) -> tuple[str, int | None]:
    web = f"https://github.com/{slug}"
    pointer = item.get("issue_url" if kind == "comment" else "pull_request_url")
    m = _NUM_TAIL_RE.search(pointer) if isinstance(pointer, str) else None
    if not m:
        return web, None
    n = int(m.group(1))
    return (f"{web}/issues/{n}" if kind == "comment" else f"{web}/pull/{n}"), n


def collect_activity(rc: dict[str, Any], cfg: dict[str, Any], state: dict[str, Any], fetch: Fetcher,
                     now: str) -> tuple[dict[str, str], str, list[dict[str, Any]]]:
    """Coauthor events on one repository since the last run.

    Args:
        rc: The repository's validated config entry.
        cfg: The validated config.
        state: The state (read only: ``heads`` and ``cursors``).
        fetch: The repository's fetcher.
        now: The run's timestamp, which becomes the new cursor.

    Returns:
        ``(heads, cursor, events)``: staged branch heads and cursor, for the caller to apply on success.

    Raises:
        FetchError: Any read failed.
    """
    slug = rc["slug"]
    heads, events = _branch_events(fetch, rc, cfg, state["heads"], now)
    cursor = state["cursors"].get(slug)
    if not isinstance(cursor, str):
        return heads, now, events
    web = f"https://github.com/{slug}"
    listings = (("issues", f"issues?state=all&since={cursor}&per_page=100"),
                ("comment", f"issues/comments?since={cursor}&per_page=100"),
                ("review_comment", f"pulls/comments?since={cursor}&per_page=100"))
    for kind, path in listings:
        items, truncated = list_since(fetch, slug, path)
        if truncated:
            events.append(_event(slug, "truncated", f"{kind}:{cursor}", now,
                                 detail=f"more than {MAX_PAGES * PER_PAGE} {kind} items since {cursor}; "
                                        "the rest were not read"))
        for it in items:
            login = is_coauthor(it.get("user"), cfg)
            created = it.get("created_at")
            if not login or not isinstance(created, str) or created < cursor:
                continue
            if kind == "issues":
                number = _int_field(it, "number")
                if number is None:
                    continue
                is_pr = "pull_request" in it
                url = f"{web}/pull/{number}" if is_pr else f"{web}/issues/{number}"
                events.append(_event(slug, "pr_opened" if is_pr else "issue_opened", str(number), now, actor=login,
                                     url=url, number=number, title=it.get("title"), body=it.get("body")))
                continue
            cid = _int_field(it, "id")
            if cid is None:
                continue
            url, number = _comment_url(slug, it, kind)
            events.append(_event(slug, kind, str(cid), now, actor=login, url=url, number=number, body=it.get("body")))
    return heads, now, events
