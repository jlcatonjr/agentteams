"""Offline fakes shared by the ``test_collab_watch_*`` modules (nothing here reaches GitHub)."""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import sys
from pathlib import Path
from typing import Any

from agentteams.collab_watch import config as cwc
from agentteams.collab_watch.budget import Response

TEAM = "octo-org/example-team"
UP = "octo-org/example"
PUB = "octo-org/example-public"
OPERATOR = "octo-operator"
COAUTHOR = "octo-coauthor"
#: A placeholder sha256 pin for the fake gh in configs (filing requires one).
GH_PIN = "1" * 64
T0 = dt.datetime(2026, 11, 30, 12, 0, 0, tzinfo=dt.UTC)


def sha(c: str) -> str:
    """A 40-character fake commit sha."""
    return c * 40


def raw_config(**over: Any) -> dict[str, Any]:
    """An unvalidated config with three repositories (two through gh, one anonymous); no activity is watched."""
    c: dict[str, Any] = {
        "version": 1, "team_repo": TEAM, "operator": OPERATOR, "coauthors": [COAUTHOR],
        "backends": {"gh": {"path": "/usr/local/bin/gh", "sha256": GH_PIN}},
        "repos": [
            {"slug": TEAM, "backend": "gh"},
            {"slug": UP, "backend": "gh"},
            {"slug": PUB, "backend": "anonymous", "public": True},
        ],
    }
    c.update(over)
    return c


def config(**over: Any) -> dict[str, Any]:
    """A validated :func:`raw_config`."""
    return cwc.validate_config(raw_config(**over))


def watchlist(cfg: dict[str, Any], *entries: dict[str, Any]) -> list[dict[str, Any]]:
    """A validated watchlist."""
    return cwc.validate_watchlist({"version": 1, "entries": list(entries)}, cfg)


class FakeBackend:
    """Answers from ``{path: Response}`` (a key ending in ``*`` matches a prefix); unknown paths 404.

    ``fail`` lists paths (or prefixes ending in ``*``) whose read raises; ``calls`` records every read.
    """

    def __init__(self, name: str = "gh", table: dict[str, Response] | None = None,
                 fail: tuple[str, ...] = ()) -> None:
        self.name, self.table, self.fail, self.calls = name, dict(table or {}), fail, []

    def _match(self, key: str, path: str) -> bool:
        return key == path or (key.endswith("*") and path.startswith(key[:-1]))

    def get(self, slug: str, path: str) -> Response:
        from agentteams.collab_watch.budget import FetchError

        self.calls.append((slug, path))
        if any(self._match(k, path) for k in self.fail):
            raise FetchError("boom")
        for key, value in self.table.items():
            if self._match(key, path):
                return value
        return Response(404)


def prime_state(state_dir: Path) -> Path:
    """Give *state_dir* a valid, empty state file, as an earlier run leaves it.

    A missing state is a reset (F7): its first run records blockers as a baseline and holds filing for the day. A
    test of what happens when a blocker clears on a later run starts from this instead.
    """
    path = Path(state_dir) / "state.json"
    if not path.exists():
        path.write_text("{}", encoding="utf-8")
    return Path(state_dir)


def ok(body: Any, **headers: str) -> Response:
    """A 200 reply."""
    return Response(200, body, headers)


def write_exe(path: Path, body: str) -> str:
    """Write an executable Python script (shebang: this interpreter); return its sha256."""
    path.write_text(f"#!{sys.executable}\n{body}\n", encoding="utf-8")
    os.chmod(path, 0o755)
    return hashlib.sha256(path.read_bytes()).hexdigest()


def gh_script(record: Path, status_line: str = "HTTP/2.0 200 OK", headers: str = "X-RateLimit-Remaining: 4999",
              body: Any = None, rc: int = 0) -> str:
    """A fake ``gh``: records its argv, env and cwd to *record*, prints an ``--include`` reply."""
    reply = json.dumps(body if body is not None else {"ok": True})
    return (
        "import json, os, sys\n"
        f"open({str(record)!r}, 'w').write(json.dumps({{'argv': sys.argv, 'env': dict(os.environ), "
        "'cwd': os.getcwd()}))\n"
        f"sys.stdout.write({status_line!r} + '\\n' + {headers!r} + '\\n\\n' + {reply!r})\n"
        f"sys.exit({rc})"
    )


def _shipped_goose() -> tuple[dict[str, str], dict[str, str]]:
    from agentteams.collab_watch import providers

    return dict(providers.GOOSE_RELEASES), dict(providers.GOOSE_WITHDRAWN)


#: The shipped Goose tables (vetted, withdrawn), read at import, before any test stands a vetted release in.
SHIPPED_GOOSE = _shipped_goose()
#: The Goose release these tests pin, stood in as vetted with :func:`vet_test_goose` so the machinery tests keep a
#: fixed publication time. The shipped table vets 1.61.1 and withdraws this one (S-10 HALT); tests of the table itself
#: use :data:`SHIPPED_GOOSE`.
TEST_GOOSE = "1.37.0"


def vet_test_goose(monkeypatch: Any) -> None:
    """Treat :data:`TEST_GOOSE` as vetted and not withdrawn, for tests of the machinery rather than of the table."""
    from agentteams.collab_watch import providers

    monkeypatch.setattr(providers, "GOOSE_RELEASES", {TEST_GOOSE: "2026-06-03T19:37:45Z"})
    monkeypatch.setattr(providers, "GOOSE_WITHDRAWN", {})
