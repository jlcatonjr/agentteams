"""config.py — load and validate collab-watch's config and watchlist.

The config is the operator's pinned policy: which repositories are read and through which backend, who counts as a
coauthor, the caps, whether a tracking issue may be filed (and where), and the notice-draft policy (the targets
and recipients a draft may address, the drafts directory, and the governance directory whose decisions log clears a
send). The watchlist is the team's live data: the
blockers it waits on. A watchlist entry naming a repository the config doesn't list is refused
(@security SEC-2026-11-30-collab-watch-design, 6).

Both are validated here by hand, strictly (unknown keys are refused), to the contracts in
``agentteams/schemas/collab-watch-config.schema.json`` and ``collab-watch-watchlist.schema.json``; the tests check
the two agree. Integrity-pinned. Stdlib only.
"""

from __future__ import annotations

import json
import os
import re
import stat
from pathlib import Path
from typing import Any

from agentteams.atomicio import read_regular_nofollow
from agentteams.gitdirs import worktree_refusal

#: A GitHub login or owner (no ``[bot]`` suffix, since a bot is never a coauthor), and a repository name, unanchored.
LOGIN_TEXT = r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})"
REPO_TEXT = r"[A-Za-z0-9._-]{1,100}"
LOGIN_RE = re.compile(rf"^{LOGIN_TEXT}\Z")
#: ``owner/name``; a name of ``.`` or ``..`` is refused.
SLUG_RE = re.compile(rf"^{LOGIN_TEXT}/(?!\.{{1,2}}\Z){REPO_TEXT}\Z")
#: A tag or commit ref (and a blocker target). No ``/``: a slash would let a ref add path segments.
REF_TEXT = r"[A-Za-z0-9_][A-Za-z0-9._-]{0,199}"
REF_RE = re.compile(rf"^{REF_TEXT}\Z")
#: One ``/``-separated segment of a branch name.
BRANCH_SEG_TEXT = r"[A-Za-z0-9_][A-Za-z0-9._-]*"
#: A branch in ``repos[].branches`` only (@security SEC-2026-12-01-collab-watch-config-relax), unanchored: segments
#: joined by ``/``, so never an empty segment or a leading or trailing ``/``. Its ``/`` is sent as ``%2F``
#: (``branches/SEG%2FSEG``), so it never adds a path segment.
BRANCH_TEXT = rf"{BRANCH_SEG_TEXT}(?:/{BRANCH_SEG_TEXT})*"
#: A whole branch name: :data:`BRANCH_TEXT`, at most 200 characters, never ``..``, ``@{`` or a segment ending
#: ``.lock``.
BRANCH_RE = re.compile(rf"^(?=[^\n]{{1,200}}\Z)(?![^\n]*\.\.)(?![^\n]*@\{{)(?![^\n]*\.lock(?:/|\Z)){BRANCH_TEXT}\Z")
SHA256_RE = re.compile(r"^[0-9a-f]{64}\Z")
WATCH_ID_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,80}\Z")
ENV_NAME_RE = re.compile(r"^[A-Z_][A-Z0-9_]{0,63}\Z")
#: gh's version as the installer recorded it (informational: the sha256 pin is the check).
GH_VERSION_TEXT = r"[0-9A-Za-z][0-9A-Za-z.+_-]{0,63}"
GH_VERSION_RE = re.compile(rf"^{GH_VERSION_TEXT}\Z")

BACKENDS = ("gh", "command", "anonymous")
BLOCKER_KINDS = ("pr_merged", "pr_closed", "issue_closed", "tag_exists", "checks_green")
URGENCIES = ("low", "normal", "high")
#: Environment names never passed to a backend: debug output (it can print tokens), host or repository redirection,
#: pagers, editors and browsers, and loader or interpreter hooks.
DENIED_ENV = frozenset({"GH_DEBUG", "DEBUG", "GH_HOST", "GH_REPO", "GH_PROMPT_DISABLED", "GH_PAGER", "PAGER",
                        "GH_BROWSER", "BROWSER", "GH_EDITOR", "EDITOR", "VISUAL", "BASH_ENV", "ENV", "SHELLOPTS",
                        "PATH", "IFS"})
DENIED_ENV_PREFIXES = ("LD_", "DYLD_", "PYTHON", "PERL", "RUBY", "NODE_")
#: Executables the command backend refuses as ``argv[0]``: a shell or interpreter would run code the sha256 pin
#: doesn't cover. Pin the wrapper itself (with its shebang) instead.
INTERPRETERS = frozenset({"sh", "bash", "zsh", "dash", "ksh", "fish", "csh", "tcsh", "env", "osascript", "perl",
                          "ruby", "node", "deno", "php", "lua", "tclsh", "awk", "xargs", "sudo", "doas"})
_INTERPRETER_RE = re.compile(r"^(python|pypy)[0-9.]*\Z")
MAX_CONFIG_BYTES = 1 << 20
MAX_ARGV = 16
MAX_ARG_CHARS = 512

DEFAULT_LIMITS = {"max_requests_per_run": 200, "anonymous_per_hour": 60, "min_poll_interval_s": 300,
                  "max_compares_per_run": 20}
#: Branches ``all_branches`` skips by default: dependency bots open and rebase them on their own schedule.
DEFAULT_IGNORE_BRANCH_PREFIXES = ("dependabot/", "renovate/")
#: A branch-name prefix: a branch name's characters, optionally ending ``/``.
BRANCH_PREFIX_RE = re.compile(rf"^(?=[^\n]{{1,100}}\Z){BRANCH_TEXT}/?\Z")
#: The agent programs ``respond`` can start (:mod:`agentteams.collab_watch.respond`). Goose is refused until it runs
#: under an OS sandbox profile (SEC-2026-12-12-collab-watch-respond-design, condition 5).
RESPOND_AGENTS = ("claude-code", "codex", "copilot-cli")
#: The inbox entry kinds that may start the agent: coauthor commits (further gated on the committer in
#: :mod:`agentteams.collab_watch.activity`) and cleared blockers.
RESPOND_KINDS = ("commit", "blocker")
#: Environment names ``respond.env`` may never pass to the agent: GitHub and agentteams credentials, and the names
#: the responder sets itself.
RESPOND_DENIED_ENV = frozenset({"GH_TOKEN", "GITHUB_TOKEN", "GH_ENTERPRISE_TOKEN", "GITHUB_ENTERPRISE_TOKEN",
                                "GH_CONFIG_DIR", "GIT_ASKPASS", "SSH_ASKPASS", "SSH_AUTH_SOCK", "HOME", "LANG"})
#: The only Copilot tools ``respond.allow_tools`` may grant: an allowlist, because a command's own options can run code
#: or write files (``git grep -O``, ``git diff --output``, ``make``) and Copilot's ``shell(CMD)`` matches any arguments
#: (SEC-2026-12-12-collab-watch-respond-impl re-review, R1).
COPILOT_ALLOWED_TOOLS = frozenset({"shell(ls)", "shell(wc)", "shell(git status)", "shell(git ls-files)",
                                   "shell(git rev-parse)"})
DEFAULT_HEALTH = {"stale_after_s": 7200}
DEFAULT_TRACKING = {"enabled": False, "max_per_day": 3}
#: The kinds of GitHub thread a notice draft may comment on.
TARGET_KINDS = ("issue", "pull")
MAX_SEND_LIST = 50


class ConfigError(ValueError):
    """A config or watchlist collab-watch refuses."""


def load_json(path: Path) -> dict[str, Any]:
    """Read a JSON object from a regular file (no symlink, at most 1 MiB).

    Args:
        path: The file.

    Returns:
        The parsed object.

    Raises:
        ConfigError: The file is missing, a symlink, too large, not JSON or not an object.
    """
    try:
        data = read_regular_nofollow(Path(path), MAX_CONFIG_BYTES)
        obj = json.loads(data.decode("utf-8"))
    except (OSError, ValueError) as exc:
        raise ConfigError(f"{path}: {exc}") from exc
    if not isinstance(obj, dict):
        raise ConfigError(f"{path}: not a JSON object")
    return obj


def _keys(obj: Any, where: str, required: set[str], optional: set[str]) -> dict[str, Any]:
    if not isinstance(obj, dict):
        raise ConfigError(f"{where}: must be an object")
    missing = required - obj.keys()
    unknown = obj.keys() - required - optional
    if missing:
        raise ConfigError(f"{where}: missing {sorted(missing)}")
    if unknown:
        raise ConfigError(f"{where}: unknown keys {sorted(unknown)}")
    return obj


def _int(value: Any, where: str, lo: int, hi: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not lo <= value <= hi:
        raise ConfigError(f"{where}: must be an integer from {lo} to {hi}")
    return value


def _bool(value: Any, where: str) -> bool:
    if not isinstance(value, bool):
        raise ConfigError(f"{where}: must be true or false")
    return value


def _match(regex: re.Pattern[str], value: Any, where: str) -> str:
    if not isinstance(value, str) or not regex.match(value):
        raise ConfigError(f"{where}: {value!r} is not valid")
    return value


def _abs_path(value: Any, where: str) -> str:
    if not isinstance(value, str) or not os.path.isabs(value) or "\x00" in value or os.path.normpath(value) != value:
        raise ConfigError(f"{where}: must be an absolute, normalized path")
    return value


def _at_most(value: Any, cap: int, where: str) -> Any:
    if isinstance(value, list) and len(value) > cap:
        raise ConfigError(f"{where}: at most {cap} entries")
    return value


def _env_names(value: Any, where: str) -> list[str]:
    if not isinstance(value, list):
        raise ConfigError(f"{where}: must be a list of environment variable names")
    for name in value:
        _match(ENV_NAME_RE, name, where)
        if name in DENIED_ENV or name.startswith(DENIED_ENV_PREFIXES):
            raise ConfigError(f"{where}: {name} may not be passed to a backend")
    return list(value)


def _argv_refusal(argv: list[str]) -> str | None:
    """Why a command-backend argv is refused, or None.

    @security SEC-2026-11-30-collab-watch-design 4 and SEC-2026-12-01-collab-watch-config-relax. Refused: a shell or
    interpreter as ``argv[0]`` (or its realpath); an empty, overlong or control-character argument; ``argv[0]``'s
    realpath inside a git worktree (the sha256 pin covers the wrapper's bytes, not files it sources from a checkout);
    a scanner finding rated high in any category but ``PII`` (a home-directory path is PII-shaped, not dangerous);
    and a credential finding at any severity. The reason never quotes the argv, which stays out of every log.
    """
    from agentteams.scan import scan_content

    real = os.path.realpath(argv[0])
    for exe in (os.path.basename(argv[0]), os.path.basename(real)):
        if exe in INTERPRETERS or _INTERPRETER_RE.match(exe):
            return "argv[0] is a shell or interpreter (or a link to one); pin the wrapper itself"
    for arg in argv:
        if not arg or len(arg) > MAX_ARG_CHARS or any(ord(c) < 0x20 or ord(c) == 0x7f for c in arg):
            return "an argument is empty, too long or holds a control character"
    why = worktree_refusal(Path(real).parent, "argv[0]", detail=False)   # the detail could quote argv's path
    if why:
        return f"{why}; install the wrapper outside every checkout"
    refused = [f for f in scan_content("\n".join(argv), "<collab-watch-argv>")
               if f.category == "credential" or (f.severity == "high" and f.category != "PII")]
    if refused:
        return f"the content scanner flags the argv ({refused[0].category})"
    return None


def _validate_backends(raw: Any) -> dict[str, Any]:
    raw = _keys(raw, "backends", set(), {"gh", "command"})
    out: dict[str, Any] = {}
    if "gh" in raw:
        gh = _keys(raw["gh"], "backends.gh", {"path"}, {"sha256", "version", "env"})
        out["gh"] = {"path": _abs_path(gh["path"], "backends.gh.path"),
                     "sha256": _match(SHA256_RE, gh["sha256"], "backends.gh.sha256") if "sha256" in gh else None,
                     "version": _match(GH_VERSION_RE, gh["version"], "backends.gh.version") if "version" in gh
                     else None,
                     "env": _env_names(gh.get("env", []), "backends.gh.env")}
    if "command" in raw:
        cmd = _keys(raw["command"], "backends.command", {"argv", "sha256"}, {"env"})
        argv = cmd["argv"]
        if not isinstance(argv, list) or not 1 <= len(argv) <= MAX_ARGV or not all(isinstance(a, str) for a in argv):
            raise ConfigError(f"backends.command.argv: must be 1 to {MAX_ARGV} strings")
        _abs_path(argv[0], "backends.command.argv[0]")
        why = _argv_refusal(argv)
        if why:
            raise ConfigError(f"backends.command.argv: refused: {why}")
        out["command"] = {"argv": list(argv), "sha256": _match(SHA256_RE, cmd["sha256"], "backends.command.sha256"),
                          "env": _env_names(cmd.get("env", []), "backends.command.env")}
    return out


def _validate_repo(raw: Any, i: int, backends: dict[str, Any]) -> dict[str, Any]:
    where = f"repos[{i}]"
    r = _keys(raw, where, {"slug", "backend"},
              {"public", "enabled", "activity", "branches", "all_branches", "base_branch", "ignore_branch_prefixes"})
    slug = _match(SLUG_RE, r["slug"], f"{where}.slug")
    backend = r["backend"]
    if backend not in BACKENDS:
        raise ConfigError(f"{where}.backend: must be one of {BACKENDS}")
    public = _bool(r.get("public", False), f"{where}.public")
    if backend == "anonymous" and not public:
        raise ConfigError(f"{where}: the anonymous backend is opt-in for a repository marked \"public\": true")
    if backend != "anonymous" and backend not in backends:
        raise ConfigError(f"{where}: backend {backend!r} is not configured under \"backends\"")
    branches = r.get("branches", [])
    if not isinstance(branches, list) or len(branches) > 20:
        raise ConfigError(f"{where}.branches: must be a list of at most 20 branch names")
    for b in branches:
        _match(BRANCH_RE, b, f"{where}.branches")
    all_branches = _bool(r.get("all_branches", False), f"{where}.all_branches")
    if all_branches and branches:
        raise ConfigError(f"{where}: all_branches and branches are exclusive (all_branches watches every branch)")
    base = _match(BRANCH_RE, r["base_branch"], f"{where}.base_branch") if "base_branch" in r else "main"
    prefixes = r.get("ignore_branch_prefixes", list(DEFAULT_IGNORE_BRANCH_PREFIXES))
    if not isinstance(prefixes, list) or len(prefixes) > 20:
        raise ConfigError(f"{where}.ignore_branch_prefixes: must be a list of at most 20 prefixes")
    for p in prefixes:
        _match(BRANCH_PREFIX_RE, p, f"{where}.ignore_branch_prefixes")
    return {"slug": slug, "backend": backend, "public": public,
            "enabled": _bool(r.get("enabled", True), f"{where}.enabled"),
            "activity": _bool(r.get("activity", False), f"{where}.activity"), "branches": list(branches),
            "all_branches": all_branches, "base_branch": base, "ignore_branch_prefixes": list(prefixes)}


def _validate_send_policy(c: dict[str, Any]) -> dict[str, Any]:
    """The notice-draft policy: who and where a draft may address, the drafts dir and the governance dir."""
    targets = c.get("allowed_targets", [])
    if not isinstance(targets, list) or len(targets) > MAX_SEND_LIST:
        raise ConfigError(f"allowed_targets: must be a list of at most {MAX_SEND_LIST} targets")
    out_targets = []
    for i, raw in enumerate(targets):
        t = _keys(raw, f"allowed_targets[{i}]", {"repo", "kind", "number"}, set())
        if t["kind"] not in TARGET_KINDS:
            raise ConfigError(f"allowed_targets[{i}].kind: must be one of {TARGET_KINDS}")
        out_targets.append({"repo": _match(SLUG_RE, t["repo"], f"allowed_targets[{i}].repo"), "kind": t["kind"],
                            "number": _int(t["number"], f"allowed_targets[{i}].number", 1, 9_999_999)})
    recipients = c.get("allowed_recipients", [])
    if not isinstance(recipients, list) or len(recipients) > MAX_SEND_LIST:
        raise ConfigError(f"allowed_recipients: must be a list of at most {MAX_SEND_LIST} logins")
    return {"allowed_targets": out_targets,
            "allowed_recipients": [_match(LOGIN_RE, n, "allowed_recipients") for n in recipients],
            **{k: _abs_path(c[k], k) if k in c else None for k in ("drafts_dir", "governance_dir")}}


def _validate_respond(raw: Any) -> dict[str, Any]:
    """The ``respond`` block: which agent the responder starts when watched work arrives (off by default)."""
    keys = {"enabled", "agent", "workspace", "timeout_s", "max_per_day", "env", "allow_tools",
            "agent_path", "agent_sha256", "on"}
    r = _keys(raw, "respond", set(), keys)
    out: dict[str, Any] = {
        "enabled": _bool(r.get("enabled", False), "respond.enabled"),
        "agent": None, "workspace": None, "agent_path": None, "agent_sha256": None,
        "timeout_s": _int(r.get("timeout_s", 1800), "respond.timeout_s", 60, 7200),
        "max_per_day": _int(r.get("max_per_day", 6), "respond.max_per_day", 1, 24),
        "env": _env_names(_at_most(r.get("env", []), 20, "respond.env"), "respond.env"),
        "allow_tools": [], "on": list(RESPOND_KINDS)}
    for name in out["env"]:
        if name in RESPOND_DENIED_ENV or name.startswith(("AGENTTEAMS_", "GIT_")):
            raise ConfigError(f"respond.env: {name} may not be passed to the agent")
    if "agent" in r:
        if r["agent"] == "goose":
            raise ConfigError("respond.agent: goose is refused until it runs under an OS sandbox profile "
                              f"(SEC-2026-12-12-collab-watch-respond-design, 5); choose one of {RESPOND_AGENTS}")
        if r["agent"] not in RESPOND_AGENTS:
            raise ConfigError(f"respond.agent: must be one of {RESPOND_AGENTS}")
        out["agent"] = r["agent"]
    if "workspace" in r:
        out["workspace"] = _abs_path(r["workspace"], "respond.workspace")
    if "agent_path" in r:
        out["agent_path"] = _abs_path(r["agent_path"], "respond.agent_path")
    if "agent_sha256" in r:
        out["agent_sha256"] = _match(SHA256_RE, r["agent_sha256"], "respond.agent_sha256")
    on = r.get("on", list(RESPOND_KINDS))
    if not isinstance(on, list) or not on or any(k not in RESPOND_KINDS for k in on) or len(set(on)) != len(on):
        raise ConfigError(f"respond.on: a non-empty list drawn from {RESPOND_KINDS}")
    out["on"] = list(on)
    tools = r.get("allow_tools", [])
    if not isinstance(tools, list) or len(tools) > len(COPILOT_ALLOWED_TOOLS) or len(set(map(str, tools))) != len(tools):
        raise ConfigError(f"respond.allow_tools: a list of at most {len(COPILOT_ALLOWED_TOOLS)} distinct Copilot tool names")
    for t in tools:
        if t not in COPILOT_ALLOWED_TOOLS:
            raise ConfigError(f"respond.allow_tools: {t!r} is refused; only {sorted(COPILOT_ALLOWED_TOOLS)} may be "
                              "allowed (none runs code, writes a file or reaches the network)")
    out["allow_tools"] = list(tools)
    if tools and out["agent"] != "copilot-cli":
        raise ConfigError("respond.allow_tools: applies to agent copilot-cli only")
    if out["enabled"]:
        missing = [k for k in ("agent", "workspace") if out[k] is None]
        if missing:
            raise ConfigError(f"respond: an enabled responder needs {', '.join(missing)}")
    return out


#: A git author name or e-mail for the commits ``autosend`` pushes: printable, no angle brackets or newlines.
_IDENT_RE = re.compile(r"^[^<>\x00-\x1f\x7f]{1,100}\Z")
_EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+-]{1,64}@[A-Za-z0-9.-]{1,190}\Z")


def _validate_autosend(raw: Any, c: dict[str, Any]) -> dict[str, Any]:
    """The ``autosend`` block: the responder's unattended comments and new-branch pushes (off by default)."""
    a = _keys(raw, "autosend", set(), {"enabled", "push", "max_per_day", "max_per_target_per_day",
                                       "max_push_per_day", "max_push_per_target_per_day", "author_name",
                                       "author_email"})
    out: dict[str, Any] = {
        "enabled": _bool(a.get("enabled", False), "autosend.enabled"),
        "push": _bool(a.get("push", False), "autosend.push"),
        "max_per_day": _int(a.get("max_per_day", 5), "autosend.max_per_day", 1, 20),
        "max_per_target_per_day": _int(a.get("max_per_target_per_day", 2), "autosend.max_per_target_per_day", 1, 5),
        "max_push_per_day": _int(a.get("max_push_per_day", 3), "autosend.max_push_per_day", 1, 10),
        "max_push_per_target_per_day": _int(a.get("max_push_per_target_per_day", 1),
                                            "autosend.max_push_per_target_per_day", 1, 1),
        "author_name": _match(_IDENT_RE, a["author_name"], "autosend.author_name") if "author_name" in a else None,
        "author_email": _match(_EMAIL_RE, a["author_email"], "autosend.author_email") if "author_email" in a else None,
    }
    if out["push"] and not out["enabled"]:
        raise ConfigError("autosend.push: needs autosend.enabled")
    if out["enabled"]:
        missing = [k for k, ok in (("respond.enabled", c["respond"]["enabled"]), ("governance_dir", c["governance_dir"]),
                                   ("backends.gh.sha256", (c["backends"].get("gh") or {}).get("sha256")))
                   if not ok]
        if out["push"]:
            missing += [f"autosend.{k}" for k in ("author_name", "author_email") if out[k] is None]
        if missing:
            raise ConfigError(f"autosend: an enabled autosend needs {', '.join(missing)}")
    return out


def validate_config(raw: Any) -> dict[str, Any]:
    """Validate a config and fill its defaults.

    Args:
        raw: The parsed config.

    Returns:
        A normalized copy: every optional section present with its defaults.

    Raises:
        ConfigError: Anything the schema refuses, a duplicate repository, a backend in use but not configured, an
            anonymous backend on a repository not marked public, a refused environment name or command argv, or a
            tracking issue whose repository isn't the config's own ``team_repo`` or whose ``gh`` isn't sha256-pinned,
            or a malformed notice-draft policy (``allowed_targets``, ``allowed_recipients``, ``drafts_dir``,
            ``governance_dir``), or a malformed ``reviewer`` block
            (:func:`agentteams.collab_watch.providers.validate_reviewer`), or a malformed ``respond`` block or
            repository ``all_branches`` settings.
    """
    c = _keys(raw, "config", {"version", "team_repo", "operator", "repos"},
              {"coauthors", "ignore_authors", "backends", "limits", "notify", "tracking_issue", "health",
               "allowed_targets", "allowed_recipients", "drafts_dir", "governance_dir", "reviewer", "respond",
               "autosend"})
    if c["version"] != 1:
        raise ConfigError("config.version: must be 1")
    team_repo = _match(SLUG_RE, c["team_repo"], "team_repo")
    operator = _match(LOGIN_RE, c["operator"], "operator")
    people = {}
    for key in ("coauthors", "ignore_authors"):
        names = c.get(key, [])
        if not isinstance(names, list):
            raise ConfigError(f"{key}: must be a list of logins")
        people[key] = [_match(LOGIN_RE, n, key) for n in names]
    backends = _validate_backends(c.get("backends", {}))
    if not isinstance(c["repos"], list) or not 1 <= len(c["repos"]) <= 50:
        raise ConfigError("repos: must list 1 to 50 repositories")
    repos = [_validate_repo(r, i, backends) for i, r in enumerate(c["repos"])]
    seen = [r["slug"].casefold() for r in repos]
    if len(set(seen)) != len(seen):
        raise ConfigError("repos: a repository is listed twice")

    lim = _keys(c.get("limits", {}), "limits", set(), set(DEFAULT_LIMITS))
    limits = {"max_requests_per_run": _int(lim.get("max_requests_per_run", 200), "limits.max_requests_per_run", 1, 1000),
              "anonymous_per_hour": _int(lim.get("anonymous_per_hour", 60), "limits.anonymous_per_hour", 1, 60),
              "min_poll_interval_s": _int(lim.get("min_poll_interval_s", 300), "limits.min_poll_interval_s",
                                          300, 86400),
              "max_compares_per_run": _int(lim.get("max_compares_per_run", 20), "limits.max_compares_per_run",
                                           1, 100)}
    hl = _keys(c.get("health", {}), "health", set(), set(DEFAULT_HEALTH))
    health = {"stale_after_s": _int(hl.get("stale_after_s", 7200), "health.stale_after_s", 600, 7 * 86400)}
    nt = _keys(c.get("notify", {}), "notify", set(), {"desktop", "notify_send"})
    notify = {"desktop": _bool(nt.get("desktop", True), "notify.desktop"),
              "notify_send": _abs_path(nt["notify_send"], "notify.notify_send") if "notify_send" in nt else None}

    ti = _keys(c.get("tracking_issue", {}), "tracking_issue", set(), {"enabled", "repo", "max_per_day"})
    tracking = {"enabled": _bool(ti.get("enabled", False), "tracking_issue.enabled"),
                "repo": _match(SLUG_RE, ti["repo"], "tracking_issue.repo") if "repo" in ti else None,
                "max_per_day": _int(ti.get("max_per_day", 3), "tracking_issue.max_per_day", 1, 20)}
    if tracking["enabled"]:
        if tracking["repo"] is None or tracking["repo"].casefold() != team_repo.casefold():
            raise ConfigError("tracking_issue.repo: must be set and equal team_repo (the team's own repository)")
        if "gh" not in backends:
            raise ConfigError("tracking_issue: filing needs the gh backend configured")
        if backends["gh"]["sha256"] is None:
            raise ConfigError("tracking_issue: filing needs backends.gh.sha256 set; an unpinned gh follows its "
                              "package manager's symlink, so an unvetted upgrade would hold the write path")
    from agentteams.collab_watch.providers import ReviewerConfigError, validate_reviewer

    try:
        reviewer = validate_reviewer(c.get("reviewer"))
    except ReviewerConfigError as exc:
        raise ConfigError(str(exc)) from exc
    out = {"version": 1, "team_repo": team_repo, "operator": operator, **people, "backends": backends,
           "repos": repos, "limits": limits, "health": health, "notify": notify, "tracking_issue": tracking,
           **_validate_send_policy(c), "reviewer": reviewer, "respond": _validate_respond(c.get("respond", {}))}
    out["autosend"] = _validate_autosend(c.get("autosend", {}), out)
    return out


def check_config_file(path: Path) -> None:
    """Refuse a config file someone other than the operator could have changed (required while filing is on).

    @security SEC-2026-11-30-collab-watch-engine-impl, M6.

    Args:
        path: The config file.

    Raises:
        ConfigError: It is a symlink or not a regular file, is inside a git worktree (or a ``.git`` pointer on its way
            can't be vetted), isn't owned by the current user, or is group- or world-writable.
    """

    path = Path(path).absolute()
    try:
        st = os.lstat(path)
    except OSError as exc:
        raise ConfigError(f"{path}: {exc}") from exc
    if not stat.S_ISREG(st.st_mode):
        raise ConfigError(f"{path} is a symlink or not a regular file")
    if st.st_uid != os.geteuid():
        raise ConfigError(f"{path} is not owned by the current user")
    if st.st_mode & (stat.S_IWGRP | stat.S_IWOTH):
        raise ConfigError(f"{path} is group- or world-writable")
    why = worktree_refusal(path.parent, str(path))
    if why:
        raise ConfigError(f"{why}; keep the config outside every checkout")


def repo_config(cfg: dict[str, Any], slug: str) -> dict[str, Any] | None:
    """The config's entry for *slug* (compared case-insensitively, as GitHub does), or None.

    Args:
        cfg: A validated config.
        slug: ``owner/name``.

    Returns:
        The repository entry, or None when the config doesn't list it.

    Raises:
        Nothing.
    """
    want = slug.casefold()
    return next((r for r in cfg["repos"] if r["slug"].casefold() == want), None)


def _validate_entry(raw: Any, i: int, cfg: dict[str, Any]) -> dict[str, Any]:
    where = f"entries[{i}]"
    e = _keys(raw, where, {"id", "repo", "kind", "target"}, {"urgency", "on_clear", "plan"})
    wid = _match(WATCH_ID_RE, e["id"], f"{where}.id")
    _match(SLUG_RE, e["repo"], f"{where}.repo")
    rc = repo_config(cfg, e["repo"])
    if rc is None:
        raise ConfigError(f"{where}: repository {e['repo']!r} is not in the config; the watchlist may only name "
                          "repositories the config lists")
    kind = e["kind"]
    if kind not in BLOCKER_KINDS:
        raise ConfigError(f"{where}.kind: must be one of {BLOCKER_KINDS}")
    target = e["target"]
    if kind in ("pr_merged", "pr_closed", "issue_closed"):
        target = str(_int(target, f"{where}.target", 1, 9_999_999))
    else:
        target = _match(REF_RE, target, f"{where}.target")
    urgency = e.get("urgency", "normal")
    if urgency not in URGENCIES:
        raise ConfigError(f"{where}.urgency: must be one of {URGENCIES}")
    for key, bound in (("on_clear", 600), ("plan", 200)):
        if key in e and (not isinstance(e[key], str) or len(e[key]) > bound):
            raise ConfigError(f"{where}.{key}: must be a string of at most {bound} characters")
    return {"id": wid, "repo": rc["slug"], "kind": kind, "target": target, "urgency": urgency,
            "on_clear": e.get("on_clear", ""), "plan": e.get("plan", "")}


def validate_watchlist(raw: Any, cfg: dict[str, Any]) -> list[dict[str, Any]]:
    """Validate a watchlist against a validated config.

    Args:
        raw: The parsed watchlist.
        cfg: The validated config it must stay inside.

    Returns:
        The normalized entries (``target`` as a string, ``repo`` spelt as the config spells it).

    Raises:
        ConfigError: Anything the schema refuses, a duplicate id, or an entry whose repository the config doesn't
            list.
    """
    w = _keys(raw, "watchlist", {"version", "entries"}, set())
    if w["version"] != 1:
        raise ConfigError("watchlist.version: must be 1")
    if not isinstance(w["entries"], list) or len(w["entries"]) > 500:
        raise ConfigError("watchlist.entries: must be a list of at most 500 entries")
    entries = [_validate_entry(e, i, cfg) for i, e in enumerate(w["entries"])]
    ids = [e["id"] for e in entries]
    if len(set(ids)) != len(ids):
        raise ConfigError("watchlist: duplicate entry id")
    return entries


def load_config(path: Path) -> dict[str, Any]:
    """Read and validate a config file.

    Args:
        path: The config file.

    Returns:
        The validated config.

    Raises:
        ConfigError: See :func:`load_json` and :func:`validate_config`.
    """
    return validate_config(load_json(path))


def load_watchlist(path: Path | None, cfg: dict[str, Any]) -> list[dict[str, Any]]:
    """Read and validate a watchlist file; no file means no blockers.

    Args:
        path: The watchlist file, or None.
        cfg: The validated config.

    Returns:
        The validated entries.

    Raises:
        ConfigError: See :func:`load_json` and :func:`validate_watchlist`.
    """
    return [] if path is None else validate_watchlist(load_json(path), cfg)
