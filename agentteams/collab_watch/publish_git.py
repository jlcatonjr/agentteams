"""publish_git.py — the git half of collab-watch's unattended poster (:mod:`agentteams.collab_watch.publish`).

Carved out of :mod:`agentteams.collab_watch.publish` (CH-07). It holds the conditions that touch files and git:

* **P3 reading** (:func:`read_ws_file`): one read per file, no symlink followed in any component, size-capped; the
  bytes checked are the bytes written.
* **P4 git isolation** (:class:`PosterGit`, :func:`fetch_parent`, :func:`build_commit`, :func:`push_branch`): a
  poster-owned bare repository, no system or global config, no fsmonitor or hooks, the literal GitHub URL, blobs
  written with ``hash-object -w --stdin --no-filters`` in a temporary index, a new ``collab-watch/<run-id>`` branch
  only, never forced, the token only through ``credential.helper=!<pinned gh> auth git-credential``.
* **P5 paths and content** (:func:`check_change_path`, :func:`collect_changes`).
* **P6 CI gate** (:func:`check_workflow`, :func:`check_ci`): a small, conservative reader of workflow ``on:`` blocks;
  anything it does not recognise refuses.

Integrity-pinned. Stdlib only.
"""

from __future__ import annotations

import contextlib
import hashlib
import os
import re
import shlex
import stat
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from agentteams.collab_watch.budget import FetchError
from agentteams.collab_watch.config import SLUG_RE
from agentteams.collab_watch.sanitize import clean_line
from agentteams.collab_watch.workspace import GitRunner, private_dir

#: The fixed line the poster appends to every comment and commit: it is inside the posted bytes.
DISCLOSURE = ("Posted automatically by the account holder's agent team (agentteams collab-watch autosend); "
              "the account holder did not type it.")
DISCLOSURE_SUFFIX = "\n\n---\n" + DISCLOSURE + "\n"
#: The branch namespace every push goes to.
BRANCH_PREFIX = "collab-watch/"
#: Limits (design revisions 2, 7, 8).
MAX_REPLY_BODY = 4096
MAX_REPLY_FILE = 8192
MAX_REPLIES = 10
MAX_PUSH_FILES = 50
MAX_PUSH_LINES = 2000
MAX_FILE_BYTES = 1 << 20
#: The anchor ``autosend-activate`` writes (revision 3 B).
ANCHOR_NAME = "collab-autosend.json"
RUN_ID_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{6}Z-[0-9a-f]{8}\Z")
REPLY_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,79}\.json\Z")
SHA_RE = re.compile(r"^(?:[0-9a-f]{40}|[0-9a-f]{64})\Z")
SECTION_URL_RE = re.compile(r"^https://github\.com/([^/]+/[^/]+)/(pull|issues)/(\d{1,7})(?:#[A-Za-z0-9_-]*)?\Z")
#: Agent-instruction and CI file names refused at any depth (P5), compared case-insensitively.
REFUSED_NAMES = frozenset({"claude.md", "agents.md", "gemini.md", ".cursorrules", "jenkinsfile",
                           "azure-pipelines.yml", "codeowners", "appveyor.yml", "bitbucket-pipelines.yml",
                           "cloudbuild.yaml", "cloudbuild.yml", "buildkite.yml"})
REFUSED_PATHS = frozenset({"references/enforcement-integrity.json"})
#: Other CI systems that may run any branch with secrets; their presence in the parent refuses a push (fail closed).
OTHER_CI = frozenset({".circleci", ".travis.yml", ".gitlab-ci.yml", "azure-pipelines.yml", "jenkinsfile", ".buildkite",
                      "bitbucket-pipelines.yml", ".drone.yml", "appveyor.yml", ".appveyor.yml", ".cirrus.yml",
                      "buildkite.yml", ".woodpecker.yml", ".woodpecker", "cloudbuild.yaml", "cloudbuild.yml"})
#: GitHub Actions events a workflow may name; anything else refuses.
KNOWN_EVENTS = frozenset({
    "branch_protection_rule", "check_run", "check_suite", "create", "delete", "deployment", "deployment_status",
    "discussion", "discussion_comment", "fork", "gollum", "issue_comment", "issues", "label", "merge_group",
    "milestone", "page_build", "project", "project_card", "project_column", "public", "pull_request",
    "pull_request_review", "pull_request_review_comment", "pull_request_target", "push", "registry_package",
    "release", "repository_dispatch", "schedule", "status", "watch", "workflow_call", "workflow_dispatch",
    "workflow_run"})
_FILTER_KEYS = {"push": {"branches", "branches-ignore", "tags", "tags-ignore", "paths", "paths-ignore"},
                "workflow_run": {"workflows", "types", "branches", "branches-ignore"}}



class PublishError(RuntimeError):
    """The poster refuses; the message says why. Nothing was sent."""


def git_ok(git: GitRunner, args: list[str], cwd: Path, what: str) -> str:
    """Run one workspace git command (the runner adds :data:`~agentteams.collab_watch.workspace.WS_HARDEN`).

    Args:
        git: The workspace runner.
        args: The arguments.
        cwd: The workspace.
        what: The command's name for the message.

    Returns:
        stdout.

    Raises:
        PublishError: git exits non-zero.
    """
    rc, out = git(list(args), cwd)
    if rc != 0:
        raise PublishError(f"git {what} failed in the workspace (exit {rc})")
    return out


# ---------------------------------------------------------------------------------------------------- P3 reading
@dataclass(frozen=True)
class WsFile:
    """One workspace path as read once: ``kind`` is ``missing``, ``file`` or ``symlink``."""

    kind: str
    data: bytes = b""
    executable: bool = False
    size: int = 0
    blob_sha1: str = ""
    blob_sha256: str = ""


def _blob_ids(size: int, chunks: list[bytes]) -> tuple[str, str]:
    h1, h2 = hashlib.sha1(usedforsecurity=False), hashlib.sha256()
    header = f"blob {size}\0".encode()
    for h in (h1, h2):
        h.update(header)
        for c in chunks:
            h.update(c)
    return h1.hexdigest(), h2.hexdigest()


def read_ws_file(root: Path, rel: str, cap: int = MAX_FILE_BYTES) -> WsFile:
    """Read ``root/rel`` once without following a symlink in any component (P3).

    Args:
        root: The directory the path is relative to.
        rel: A ``/``-separated relative path.
        cap: The most bytes kept; a larger file is still hashed whole, but its data is empty.

    Returns:
        The file's kind, kept bytes, executable bit, size and git blob ids.

    Raises:
        PublishError: The path is malformed, a directory component is a symlink or not a directory, or the entry is
            neither a regular file nor a symlink.
    """
    parts = rel.split("/")
    if not rel or any(p in ("", ".", "..") for p in parts) or "\0" in rel:
        raise PublishError(f"malformed path {clean_line(rel, 120)!r}")
    try:
        return _read_ws_file(root, parts, rel, cap)
    except OSError as exc:
        raise PublishError(f"{clean_line(rel, 120)} can't be read ({type(exc).__name__})") from exc


def _read_ws_file(root: Path, parts: list[str], rel: str, cap: int) -> WsFile:
    dfd = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
    try:
        for part in parts[:-1]:
            try:
                nfd = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=dfd)
            except FileNotFoundError:
                return WsFile("missing")
            except OSError as exc:
                raise PublishError(f"{clean_line(rel, 120)}: a directory in its path is a symlink or not a "
                                   f"directory ({type(exc).__name__})") from exc
            os.close(dfd)
            dfd = nfd
        try:
            st = os.stat(parts[-1], dir_fd=dfd, follow_symlinks=False)
        except FileNotFoundError:
            return WsFile("missing")
        if stat.S_ISLNK(st.st_mode):
            target = os.fsencode(os.readlink(parts[-1], dir_fd=dfd))
            return WsFile("symlink", target, False, len(target), *_blob_ids(len(target), [target]))
        if not stat.S_ISREG(st.st_mode):
            raise PublishError(f"{clean_line(rel, 120)} is not a regular file")
        fd = os.open(parts[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=dfd)
        with os.fdopen(fd, "rb") as fh:
            fst = os.fstat(fh.fileno())
            if not stat.S_ISREG(fst.st_mode):
                raise PublishError(f"{clean_line(rel, 120)} is not a regular file")
            chunks, size = [], 0
            for chunk in iter(lambda: fh.read(1 << 20), b""):
                chunks.append(chunk)
                size += len(chunk)
            sha1, sha256 = _blob_ids(size, chunks)
            data = b"".join(chunks) if size <= cap else b""
            return WsFile("file", data, bool(fst.st_mode & 0o111), size, sha1, sha256)
    finally:
        os.close(dfd)


# ---------------------------------------------------------------------------------------- P5 paths and content
def check_change_path(path: str) -> None:
    """Refuse a changed path the poster never pushes (P5).

    Args:
        path: The repository-relative path.

    Raises:
        PublishError: A component starts with ``.``, the name is an agent-instruction or CI file or ``CODEOWNERS``,
            it is the integrity manifest, or it holds a control character or backslash.
    """
    parts = path.split("/")
    if (not path or len(path) > 400 or any(not p for p in parts) or re.search(r"[\x00-\x1f\x7f\\]", path)):
        raise PublishError(f"refused path {clean_line(path, 120)!r}")
    if any(p.startswith(".") for p in parts):
        raise PublishError(f"refused path {clean_line(path, 120)!r}: a dot-file or dot-directory (governance, agent, "
                           "CI, hook and editor config live there)")
    if parts[-1].casefold() in REFUSED_NAMES or path.casefold() in REFUSED_PATHS:
        raise PublishError(f"refused path {clean_line(path, 120)!r}: an agent-instruction, CI or ownership file")


@dataclass
class Change:
    """One file the push sets (``data``) or deletes (``data`` is None)."""

    path: str
    data: bytes | None


def _tree_entries(text: str) -> dict[str, tuple[str, str]]:
    out: dict[str, tuple[str, str]] = {}
    for rec in text.split("\0"):
        if not rec:
            continue
        meta, tab, path = rec.partition("\t")
        fields = meta.split()
        if not tab or len(fields) != 3:
            raise PublishError("git ls-tree output is malformed")
        out[path] = (fields[0], fields[2])
    return out


def _status_paths(status: str) -> list[str]:
    paths = []
    for rec in status.split("\0"):
        if not rec:
            continue
        if len(rec) < 4 or rec[2] != " ":
            raise PublishError("git status output is malformed")
        paths.append(rec[3:])
    return paths


def collect_changes(workspace: Path, head: str, git: GitRunner) -> list[Change]:
    """The files the agent touched relative to the recorded HEAD, each read once and checked (P3, P5).

    Args:
        workspace: The workspace.
        head: The recorded HEAD.
        git: The workspace git runner.

    Returns:
        The changes (possibly none).

    Raises:
        PublishError: Any P5 refusal: a refused path, a symlink, a gitlink or nested repository, an executable or a
            mode change, a file over 1 MiB, more than 50 files, non-UTF-8 text, or a content-scan hit.
    """
    from agentteams.scan import scan_content

    status = git_ok(git, ["status", "--porcelain=v1", "-z", "--untracked-files=all", "--no-renames", "--ignore-submodules=all"], workspace,
                     "status")
    candidates = _status_paths(status)
    if not candidates:
        return []
    if len(candidates) > MAX_PUSH_FILES:
        raise PublishError(f"the agent changed more than {MAX_PUSH_FILES} files")
    tree = _tree_entries(git_ok(git, ["ls-tree", "-r", "-z", "--full-tree", head], workspace, "ls-tree"))
    changes: list[Change] = []
    for path in sorted(set(candidates)):
        if path.endswith("/"):
            raise PublishError(f"{clean_line(path, 120)} is a nested repository or submodule; refused")
        check_change_path(path)
        old = tree.get(path)
        if old is not None and old[0] == "160000":
            raise PublishError(f"{clean_line(path, 120)} is a submodule (gitlink); refused")
        f = read_ws_file(workspace, path)
        if f.kind == "missing":
            if old is not None:
                changes.append(Change(path, None))
            continue
        same = old is not None and old[1] in (f.blob_sha1, f.blob_sha256)
        if f.kind == "symlink":
            if same and old is not None and old[0] == "120000":
                continue
            raise PublishError(f"{clean_line(path, 120)} is a symlink; refused")
        if old is not None and old[0] == "120000":
            raise PublishError(f"{clean_line(path, 120)} replaces a symlink; refused")
        was_exec = old is not None and old[0] == "100755"
        if old is not None and was_exec != f.executable:
            raise PublishError(f"{clean_line(path, 120)} changes its executable bit; refused")
        if same:
            continue
        if f.executable:
            raise PublishError(f"{clean_line(path, 120)} is executable; refused")
        if f.size > MAX_FILE_BYTES:
            raise PublishError(f"{clean_line(path, 120)} is larger than {MAX_FILE_BYTES} bytes; refused")
        try:
            text = f.data.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise PublishError(f"{clean_line(path, 120)} is not UTF-8 text; refused") from exc
        if "\0" in text:
            raise PublishError(f"{clean_line(path, 120)} holds NUL bytes; refused")
        findings = scan_content(text, path)
        if findings:
            raise PublishError(f"the content scanner flags {clean_line(path, 120)} ({findings[0].severity} "
                               f"{findings[0].category}); refused")
        changes.append(Change(path, f.data))
    return changes


# --------------------------------------------------------------------------------------------------- P6 CI gate
def _strip_comment(line: str) -> str:
    if "#" not in line:
        return line.rstrip()
    if "'" in line or '"' in line:
        raise PublishError("a comment on a line with quotes")
    return re.sub(r"(^|\s)#.*$", "", line).rstrip()


def _unquote(value: str) -> str:
    v = value.strip()
    if len(v) >= 2 and v[0] == v[-1] and v[0] in "'\"":
        v = v[1:-1]
        if "'" in v or '"' in v or "\\" in v:
            raise PublishError("an escaped or nested quote")
        return v
    if not v or v[0] in "&*!|>%@`{[" or v.startswith(("- ", "? ")) or ": " in v:
        raise PublishError(f"an unrecognised value {clean_line(v, 60)!r}")
    return v


def _flow_list(value: str) -> list[str]:
    m = re.match(r"^\[(.*)\]\Z", value.strip())
    if not m:
        raise PublishError(f"not a flow list: {clean_line(value, 60)!r}")
    inner = m.group(1).strip()
    if not inner:
        return []
    if any(c in inner for c in "[]{}"):
        raise PublishError("a nested flow collection")
    return [_unquote(x) for x in inner.split(",")]


def _indent(line: str) -> int:
    return len(line) - len(line.lstrip(" "))


def _block(lines: list[str], i: int, parent: int) -> tuple[list[str], int]:
    """The lines after ``i`` indented deeper than *parent*, and the index after them."""
    out = []
    while i < len(lines) and (not lines[i].strip() or _indent(lines[i]) > parent):
        if lines[i].strip():
            out.append(lines[i])
        i += 1
    return out, i


def _scalar_list(inline: str, sub: list[str]) -> list[str]:
    """A YAML value that is a scalar, a flow list, or a block list in *sub*."""
    if inline:
        if sub:
            raise PublishError("a value with both an inline part and a block")
        return _flow_list(inline) if inline.startswith("[") else [_unquote(inline)]
    if not sub:
        raise PublishError("an empty value")
    ind = _indent(sub[0])
    items = []
    for line in sub:
        m = re.match(r"^- (.*)\Z", line.strip())
        if _indent(line) != ind or not m:
            raise PublishError(f"an unrecognised list item {clean_line(line, 60)!r}")
        items.append(_unquote(m.group(1)))
    return items


def _mapping(sub: list[str]) -> dict[str, tuple[str, list[str]]]:
    """A block mapping one level deep: key -> (inline value, deeper lines)."""
    out: dict[str, tuple[str, list[str]]] = {}
    if not sub:
        return out
    ind = _indent(sub[0])
    i = 0
    while i < len(sub):
        line = sub[i]
        m = re.match(r"^([A-Za-z_][A-Za-z0-9_-]*):(?:\s+(.*))?\Z", line.strip())
        if _indent(line) != ind or not m or m.group(1) in out:
            raise PublishError(f"an unrecognised mapping line {clean_line(line, 60)!r}")
        deeper, i = _block(sub, i + 1, ind)
        out[m.group(1)] = ((m.group(2) or "").strip(), deeper)
    return out


def could_match_branch(pattern: str) -> bool:
    """Whether a GitHub branch filter pattern could match a ``collab-watch/...`` branch (conservative).

    Args:
        pattern: The pattern as written.

    Returns:
        False only when the pattern's literal prefix (before any glob character) diverges from ``collab-watch/``.

    Raises:
        Nothing.
    """
    if pattern.startswith("!"):
        return True
    m = re.search(r"[*?\[\]+!\\]", pattern)
    lit = (pattern[:m.start()] if m else pattern).casefold()
    target = BRANCH_PREFIX.casefold()
    if m is None:
        return lit.startswith(target)
    return lit.startswith(target) or target.startswith(lit)


def _events(text: str) -> dict[str, tuple[str, list[str]]]:
    lines = [_strip_comment(raw) for raw in text.replace("\r\n", "\n").split("\n")]
    if any("\t" in ln for ln in lines):
        raise PublishError("a tab character")
    if any(ln.startswith(("---", "...", "%")) for ln in lines[1:]):
        raise PublishError("more than one YAML document")
    heads = [i for i, ln in enumerate(lines) if re.match(r"""^(?:on|"on"|'on'|true|True)\s*:""", ln)]
    if len(heads) != 1:
        raise PublishError("no single top-level on: key")
    i = heads[0]
    inline = lines[i].split(":", 1)[1].strip()
    sub, _ = _block(lines, i + 1, 0)
    if inline:
        if sub:
            raise PublishError("on: has both an inline value and a block")
        names = _flow_list(inline) if inline.startswith("[") else [_unquote(inline)]
        return {n: ("", []) for n in names}
    if sub and sub[0].strip().startswith("- "):
        return {n: ("", []) for n in _scalar_list("", sub)}
    return _mapping(sub)


def check_workflow(name: str, text: str) -> None:
    """Refuse a workflow that a push of ``collab-watch/<run-id>`` could run, or that can't be read (P6).

    Args:
        name: The workflow's path (for messages).
        text: Its content.

    Raises:
        PublishError: It names a self-hosted runner, its ``on:`` can't be parsed, it names an unknown event, it has a
            ``create`` trigger, or a ``push`` or ``workflow_run`` trigger whose branch filter could match
            ``collab-watch/**`` (or has none).
    """
    try:
        if re.search(r"(?i)self-hosted", text):
            raise PublishError("it mentions a self-hosted runner")
        for event, (inline, sub) in _events(text).items():
            if event not in KNOWN_EVENTS:
                raise PublishError(f"an unknown event {clean_line(event, 40)!r}")
            if event == "create":
                raise PublishError("a create trigger runs on every new branch")
            if event not in _FILTER_KEYS:
                continue
            if inline and inline not in ("null", "~", "{}"):
                raise PublishError(f"{event}: an inline value")
            filters = {k: _scalar_list(v, s) for k, (v, s) in _mapping(sub).items()}
            if set(filters) - _FILTER_KEYS[event]:
                raise PublishError(f"{event}: an unrecognised filter")
            if "branches-ignore" in filters:
                raise PublishError(f"{event}: branches-ignore can match collab-watch/**")
            if "branches" in filters:
                bad = [p for p in filters["branches"] if could_match_branch(p)]
                if bad:
                    raise PublishError(f"{event}: branch pattern {clean_line(bad[0], 60)!r} can match collab-watch/**")
                continue
            if event == "push" and ({"tags", "tags-ignore"} & set(filters)):
                continue   # a push trigger filtered by tags only does not run for a branch push
            raise PublishError(f"{event}: no branch filter, so it runs on collab-watch/**")
    except PublishError as exc:
        raise PublishError(f"workflow {clean_line(name, 120)}: {exc}; the push is refused (CI would run the "
                           "pushed code with the repository's secrets)") from exc


# ------------------------------------------------------------------------------------------------- P4 poster git
def github_url(repo: str) -> str:
    """The literal GitHub URL the poster fetches from and pushes to.

    Args:
        repo: ``owner/name``.

    Returns:
        ``https://github.com/<owner>/<name>.git``.

    Raises:
        PublishError: The slug is invalid.
    """
    if not isinstance(repo, str) or not SLUG_RE.match(repo):
        raise PublishError("invalid repository slug")
    return f"https://github.com/{repo}.git"


class PosterGit:
    """git in the poster's own bare repository: no system or global config, no fsmonitor, no hooks (P4)."""

    def __init__(self, repo_dir: Path, gh_exe: str, gh_env: dict[str, str], *,
                 git_exe: str | None = None, runner: Callable[..., tuple[int, bytes, bytes]] | None = None) -> None:
        """Bind the poster's repository and the pinned gh used as the credential helper.

        Args:
            repo_dir: The bare repository (created when absent).
            gh_exe: The checked, resolved gh path.
            gh_env: gh's own run environment (HOME and its allowlist), which the credential helper inherits.
            git_exe: git's path (default: the custody-checked lookup).
            runner: :func:`agentteams.collab_watch.proc.run_bounded`, or a test double.

        Raises:
            PublishError: git isn't installed, or gh's path can't be quoted safely.
        """
        from agentteams.collab_watch.pins import find_tool
        from agentteams.collab_watch.proc import run_bounded

        exe = git_exe or find_tool("git")
        if exe is None:
            raise PublishError("git was not found")
        if not re.match(r"^/[A-Za-z0-9._/+-]+\Z", gh_exe):
            raise PublishError("gh's path holds characters the credential helper can't carry")
        self.exe, self.dir, self.runner = exe, Path(repo_dir), runner or run_bounded
        self.helper = "!" + shlex.quote(gh_exe) + " auth git-credential"
        self.env = {**gh_env, "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": "/dev/null",
                    "GIT_TERMINAL_PROMPT": "0", "GIT_ASKPASS": "/usr/bin/false", "SSH_ASKPASS": "/usr/bin/false",
                    "GIT_OPTIONAL_LOCKS": "0", "GIT_DIR": str(self.dir)}
        if not (self.dir / "HEAD").exists():
            try:
                private_dir(self.dir, PublishError)
            except OSError as exc:
                raise PublishError(f"the poster's repository can't be made ({type(exc).__name__})") from exc
            self.run(["init", "--bare", "-q", str(self.dir)])

    def run(self, args: list[str], *, url: str | None = None, stdin: bytes | None = None,
            env: dict[str, str] | None = None, timeout: float = 300) -> str:
        """Run one git command in the poster's repository.

        Args:
            args: The arguments after the fixed ``-c`` hardening.
            url: The remote URL this command reaches: its scheme alone is allowed, and the credential helper is set.
            stdin: Bytes for git's stdin.
            env: Extra environment (``GIT_INDEX_FILE``, the author identity).
            timeout: Seconds.

        Returns:
            stdout, decoded.

        Raises:
            PublishError: git fails or times out.
        """
        cfg = ["-c", "core.fsmonitor=", "-c", "core.hooksPath=/dev/null", "-c", "commit.gpgSign=false",
               "-c", "credential.helper="]
        if url is not None:
            scheme = url.split(":", 1)[0]
            cfg += ["-c", "protocol.allow=never", "-c", f"protocol.{scheme}.allow=always",
                    "-c", "http.followRedirects=false", "-c", f"credential.helper={self.helper}"]
        try:
            rc, out, err = self.runner([self.exe, *cfg, *args], {**self.env, **(env or {})}, timeout=timeout,
                                       stdin_data=stdin, cwd=str(self.dir))
        except FetchError as exc:
            raise PublishError(f"git {args[0]}: {exc}") from exc
        if rc != 0:
            from agentteams.collab_watch.proc import scrub_stderr

            raise PublishError(f"git {args[0]} failed (exit {rc}): {scrub_stderr(err)}")
        return out.decode("utf-8", "replace")


def fetch_parent(pg: PosterGit, url: str) -> str:
    """Fetch the remote's default branch tip into the poster's repository (depth 1).

    Args:
        pg: The poster's git.
        url: The literal remote URL.

    Returns:
        The parent commit's sha.

    Raises:
        PublishError: The fetch fails or yields no commit.
    """
    pg.run(["fetch", "-q", "--no-tags", "--depth=1", url, "+HEAD:refs/collab-watch/parent"], url=url)
    sha = pg.run(["rev-parse", "--verify", "refs/collab-watch/parent^{commit}"]).strip()
    if not SHA_RE.match(sha):
        raise PublishError("the fetched parent is not a commit")
    return sha


def check_ci(pg: PosterGit, parent: str) -> None:
    """Check the parent's CI before a push (P6): other CI systems refuse; every workflow passes :func:`check_workflow`.

    Args:
        pg: The poster's git.
        parent: The fetched parent commit.

    Raises:
        PublishError: Another CI system's file exists, a workflow is a symlink or can't be read, or one refuses.
    """
    top = _tree_entries(pg.run(["ls-tree", "-z", parent]))
    other = sorted(p for p in top if p.casefold() in OTHER_CI)
    if other:
        raise PublishError(f"the repository has {other[0]}, a CI system the poster can't check; the push is refused")
    if ".github" not in top:
        return
    wf = _tree_entries(pg.run(["ls-tree", "-r", "-z", parent, ".github/workflows/"]))
    for path, (mode, sha) in sorted(wf.items()):
        if not path.casefold().endswith((".yml", ".yaml")):
            continue
        if mode not in ("100644", "100755"):
            raise PublishError(f"workflow {clean_line(path, 120)} is not a regular file; the push is refused")
        check_workflow(path, pg.run(["cat-file", "blob", sha]))


def build_commit(pg: PosterGit, parent: str, changes: list[Change], run_id: str, author: tuple[str, str]) -> str:
    """Parent tree plus the checked changes, committed with the operator's identity in a temporary index (P4).

    Args:
        pg: The poster's git.
        parent: The fetched parent.
        changes: :func:`collect_changes`.
        run_id: The run id (in the message).
        author: ``(name, email)``.

    Returns:
        The new commit's sha, or ``""`` when the changes leave the parent's tree unchanged.

    Raises:
        PublishError: git fails, or the change exceeds :data:`MAX_PUSH_LINES` lines or holds a binary diff.
    """
    index = pg.dir / f"index-{run_id}"
    env = {"GIT_INDEX_FILE": str(index)}
    try:
        pg.run(["read-tree", parent], env=env)
        for ch in changes:
            if ch.data is None:
                zero = "0" * len(parent)   # mode 0 removes the entry; --force-remove needs a work tree
                pg.run(["update-index", "--index-info"], env=env, stdin=f"0 {zero}\t{ch.path}\n".encode())
                continue
            blob = pg.run(["hash-object", "-w", "--stdin", "--no-filters"], stdin=ch.data).strip()
            pg.run(["update-index", "--add", "--cacheinfo", f"100644,{blob},{ch.path}"], env=env)
        tree = pg.run(["write-tree"], env=env).strip()
    finally:
        with contextlib.suppress(FileNotFoundError):
            index.unlink()
    if tree == pg.run(["rev-parse", f"{parent}^{{tree}}"]).strip():
        return ""
    lines = 0
    for row in pg.run(["diff-tree", "-r", "--numstat", parent, tree]).splitlines():
        added, deleted = row.split("\t")[:2]
        if not (added.isdigit() and deleted.isdigit()):
            raise PublishError("the change holds a binary file; refused")
        lines += int(added) + int(deleted)
    if lines > MAX_PUSH_LINES:
        raise PublishError(f"the change is {lines} lines, more than {MAX_PUSH_LINES}; refused")
    name, email = author
    who = {"GIT_AUTHOR_NAME": name, "GIT_AUTHOR_EMAIL": email, "GIT_COMMITTER_NAME": name,
           "GIT_COMMITTER_EMAIL": email}
    msg = f"collab-watch: proposed changes (run {run_id})\n\n{DISCLOSURE}\n"
    return pg.run(["commit-tree", tree, "-p", parent, "-F", "-"], stdin=msg.encode(), env=who).strip()


def branch_exists(pg: PosterGit, url: str, branch: str) -> bool:
    """Whether the remote already has ``refs/heads/<branch>``.

    Args:
        pg: The poster's git.
        url: The literal remote URL.
        branch: The branch name.

    Returns:
        True when the ref exists.

    Raises:
        PublishError: ``ls-remote`` fails.
    """
    return bool(pg.run(["ls-remote", "--heads", url, f"refs/heads/{branch}"], url=url).strip())


def push_branch(pg: PosterGit, url: str, sha: str, branch: str) -> None:
    """Push *sha* to a new ``refs/heads/<branch>``: never forced, refused when it exists (P4).

    Args:
        pg: The poster's git.
        url: The literal remote URL.
        sha: The commit.
        branch: ``collab-watch/<run-id>``.

    Raises:
        PublishError: The branch is outside :data:`BRANCH_PREFIX`, exists, or the push fails.
    """
    if not branch.startswith(BRANCH_PREFIX) or not RUN_ID_RE.match(branch[len(BRANCH_PREFIX):]):
        raise PublishError(f"refused branch {branch!r}")
    if branch_exists(pg, url, branch):
        raise PublishError(f"{branch} already exists on the remote; refused")
    pg.run(["push", "--no-verify", "--porcelain", url, f"{sha}:refs/heads/{branch}"], url=url)
