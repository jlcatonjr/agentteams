"""collab-watch's unattended poster (``autosend``, design revision 8): each of P1-P10 refuses, and the happy path posts
and pushes. Offline: the remote is a local bare repository reached through an injected ``file://`` URL builder (the
production builder is the literal GitHub URL), and gh is a double behind a real, pinned executable."""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import pytest

from agentteams.collab_watch import publish as pb
from agentteams.collab_watch import publish_git as pg
from agentteams.collab_watch import respond as rs
from agentteams.collab_watch.fetch import GhBackend
from agentteams.collab_watch.state import check_state_dir
from tests._collab_watch_fakes import COAUTHOR, OPERATOR, T0, UP, config, write_exe

PR_ID = f"{UP}:blocker_pr_merged:5"
COMMIT_ID = f"{UP}:commit:{'c' * 40}"
BATCH = [{"id": PR_ID, "repo": UP, "kind": "blocker_pr_merged", "url": f"https://github.com/{UP}/pull/5", "number": 5},
         {"id": COMMIT_ID, "repo": UP, "kind": "commit", "url": f"https://github.com/{UP}/commit/{'c' * 40}"}]
SHA = "a" * 64
SAFE_WORKFLOW = "name: ci\non:\n  push:\n    branches: [main, 'release/**']\n  pull_request:\njobs: {}\n"
#: A credential-shaped line the content scanner flags, assembled at run time so this file holds none.
FAKE_KEY_LINE = "KEY = '" + "AK" + "IA" + "Q3EGRLF7" + "ZK2XPV4M" + "'\n"


def git(cwd: Path, *args: str) -> str:
    env = {"PATH": "/usr/bin:/bin", "HOME": str(cwd), "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_NOSYSTEM": "1"}
    return subprocess.run(["git", "-c", "user.name=Seed", "-c", "user.email=seed@example.com",
                           "-c", "protocol.file.allow=always", *args], cwd=cwd, env=env, check=True,
                          capture_output=True, text=True).stdout


class World:
    """A remote, a clean workspace cloned from it (origin set to the literal GitHub URL), a config and a gh double."""

    def __init__(self, tmp: Path, *, workflow: str | None = SAFE_WORKFLOW, files: dict[str, str] | None = None,
                 **autosend) -> None:
        self.tmp = tmp
        self.remotes = tmp / "remotes"
        self.bare = self.remotes / f"{UP}.git"
        seed = tmp / "seed"
        seed.mkdir()
        git(seed, "init", "-q", "-b", "main")
        tree = {"README.md": "hello\n", "src/app.py": "print('a')\n", ".gitignore": ".agentteams/collab-watch/\n",
                **({".github/workflows/ci.yml": workflow} if workflow is not None else {}), **(files or {})}
        for rel, text in tree.items():
            (seed / rel).parent.mkdir(parents=True, exist_ok=True)
            (seed / rel).write_text(text)
        git(seed, "add", "-A")
        git(seed, "commit", "-q", "-m", "seed")
        self.bare.parent.mkdir(parents=True)
        git(tmp, "init", "-q", "--bare", "-b", "main", str(self.bare))
        git(seed, "push", "-q", str(self.bare), "main")
        self.ws = tmp / "ws"
        git(tmp, "clone", "-q", f"file://{self.bare}", str(self.ws))
        git(self.ws, "remote", "set-url", "origin", f"https://github.com/{UP}.git")
        gh_path = tmp / "bin" / "gh"
        gh_path.parent.mkdir()
        pin = write_exe(gh_path, "import sys\nsys.exit(0)\n")
        self.gov = tmp / "gov"
        self.gov.mkdir()
        block = {"enabled": True, "push": True, "author_name": "Op Erator", "author_email": "op@example.com",
                 **autosend}
        self.cfg = config(repos=[{"slug": UP, "backend": "gh", "activity": True}],
                          backends={"gh": {"path": str(gh_path), "sha256": pin}},
                          respond={"enabled": True, "agent": "codex", "workspace": str(self.ws)},
                          autosend=block, governance_dir=str(self.gov),
                          allowed_targets=[{"repo": UP, "kind": "pull", "number": 5}],
                          allowed_recipients=[COAUTHOR])
        self.sd = check_state_dir(tmp / "state")
        rs.respond_dir(self.sd)
        self.comments: list[tuple[list[str], bytes]] = []
        self.private = {UP: False}
        self.thread: list[dict] = []
        self.thread_truncated = False
        self.comment_rc = 0
        self.authorized: list[str] = []
        self.gh = GhBackend(str(gh_path), sha256=pin, runner=self.fake_gh)
        self.deps = pb.PublishDeps(gh=self.gh, url_for=lambda repo: f"file://{self.remotes}/{repo}.git",
                                   authorize=lambda cfg, repo, sha, now: self.authorized.append(repo))

    def fake_gh(self, argv, env, *, stdin_data=None, **_kw):
        if argv[1] == "api":
            path = argv[-1]
            if path == f"repos/{UP}":
                body = {"private": self.private[UP], "visibility": "private" if self.private[UP] else "public"}
            elif "comments?since=" in path:
                body = (self.thread * 100) if self.thread_truncated else self.thread
            else:
                return 0, b"HTTP/2.0 404 Not Found\n\n{}", b""
            return 0, b"HTTP/2.0 200 OK\ncontent-type: application/json\n\n" + json.dumps(body).encode(), b""
        if argv[2] == "comment":
            self.comments.append((argv, stdin_data))
            return self.comment_rc, b"", b"boom" if self.comment_rc else b""
        raise AssertionError(argv)

    def bind(self, batch=None) -> tuple[str, Path]:
        rs.workspace_dir(self.ws)
        run_id = pb.new_run_id(T0)
        return run_id, pb.record_binding(self.sd, self.ws, run_id, batch or BATCH, rs.run_git)

    @staticmethod
    def reply(run_dir: Path, name: str = "r.json", entry: str = PR_ID, body: str = f"Thanks @{COAUTHOR}, done.",
              recipients=(COAUTHOR,)) -> None:
        (run_dir / name).write_text(json.dumps({"entry": entry, "recipients": list(recipients), "body": body}))

    def edit(self, rel: str, text: str) -> None:
        (self.ws / rel).parent.mkdir(parents=True, exist_ok=True)
        (self.ws / rel).write_text(text)

    def publish(self, run_id: str, now=T0) -> dict:
        return pb.publish_run(self.cfg, self.sd, run_id, manifest_sha256=SHA, now=now, deps=self.deps)

    def remote_branches(self) -> list[str]:
        return git(self.bare, "for-each-ref", "--format=%(refname)", "refs/heads/").split()

    def ledger(self) -> dict:
        p = self.sd / "respond" / "autosend.json"
        return json.loads(p.read_text()) if p.exists() else {}


@pytest.fixture
def w(tmp_path: Path) -> World:
    return World(tmp_path)


def _refused(w: World, r: dict, match: str) -> None:
    assert r["outcome"] == "refused", r
    assert match in r["reason"], r["reason"]
    assert w.comments == [] and w.remote_branches() == ["refs/heads/main"]


# ------------------------------------------------------------------------------------------------- the happy path
def test_a_checked_run_pushes_a_new_branch_and_posts_a_disclosed_comment(w: World) -> None:
    run_id, run_dir = w.bind()
    w.reply(run_dir)
    w.edit("src/app.py", "print('b')\n")
    w.edit("docs/new.md", "# notes\n")
    r = w.publish(run_id)
    assert r["outcome"] == "ok" and r["comments"] == 1 and r["branch"] == f"collab-watch/{run_id}", r
    assert f"refs/heads/collab-watch/{run_id}" in w.remote_branches()
    log = git(w.bare, "log", "-1", "--format=%an <%ae>|%cn|%B", f"collab-watch/{run_id}")
    assert log.startswith("Op Erator <op@example.com>|Op Erator|") and pb.DISCLOSURE in log
    assert git(w.bare, "rev-parse", f"collab-watch/{run_id}^") == git(w.bare, "rev-parse", "main")
    assert git(w.bare, "show", f"collab-watch/{run_id}:src/app.py") == "print('b')\n"
    argv, body = w.comments[0]
    assert argv[1:4] == ["pr", "comment", "5"] and argv[argv.index("--repo") + 1] == UP
    text = body.decode()
    assert text.endswith(pb.DISCLOSURE_SUFFIX) and f"`collab-watch/{run_id}`" in text
    assert pb.is_automatic(text)
    assert set(w.authorized) == {UP} and len(w.authorized) == 3   # checks, then again before the push and the post
    day = w.ledger()["days"]["2026-11-30"]
    assert day["comments"] == 1 and day["pushes"] == 1
    assert git(w.ws, "status", "--porcelain") != ""   # the workspace's own branch and index are untouched
    assert (w.sd / "respond" / "autosend-audit.jsonl").read_text().count("\n") == 2


def test_nothing_to_publish_is_nothing(w: World) -> None:
    run_id, _ = w.bind()
    assert w.publish(run_id)["outcome"] == "nothing"


def test_autosend_off_publishes_nothing(tmp_path: Path) -> None:
    w = World(tmp_path, enabled=False, push=False)
    run_id, run_dir = w.bind()
    w.reply(run_dir)
    _refused(w, w.publish(run_id), "autosend is off")


def test_changes_with_push_off_refuse_everything(tmp_path: Path) -> None:
    w = World(tmp_path, push=False)
    run_id, run_dir = w.bind()
    w.reply(run_dir)
    w.edit("src/app.py", "print('b')\n")
    _refused(w, w.publish(run_id), "autosend.push is off")


def test_the_production_url_is_the_literal_github_url() -> None:
    assert pb.PublishDeps().url_for(UP) == f"https://github.com/{UP}.git"
    with pytest.raises(pb.PublishError):
        pg.github_url("not a slug")


# ------------------------------------------------------------------------------------------------- P1 run binding
def test_p1_a_dirty_workspace_is_refused_before_the_agent_starts(w: World) -> None:
    w.edit("README.md", "dirty\n")
    with pytest.raises(pb.PublishError, match="uncommitted"):
        w.bind()


def test_p1_a_moved_head_or_ref_refuses(w: World) -> None:
    run_id, run_dir = w.bind()
    w.reply(run_dir)
    git(w.ws, "branch", "sneaky")
    _refused(w, w.publish(run_id), "a ref changed")
    git(w.ws, "branch", "-D", "sneaky")
    w.edit("README.md", "x\n")
    git(w.ws, "commit", "-qam", "agent commit")
    _refused(w, w.publish(run_id), "HEAD moved")


def test_p1_the_binding_and_batch_copy_live_in_the_state_dir(w: World) -> None:
    run_id, run_dir = w.bind()
    binding = json.loads((w.sd / "respond" / "runs" / f"{run_id}.json").read_text())
    assert binding["batch"] == BATCH and binding["head"] == git(w.ws, "rev-parse", "HEAD").strip()
    assert run_dir == w.ws / rs.WORKSPACE_SUBDIR / "replies" / run_id
    with pytest.raises(FileExistsError):   # a replies dir is never reused
        pb.record_binding(w.sd, w.ws, run_id, BATCH, rs.run_git)


class Runner:
    def __init__(self, act=None, rc=0):
        self.act, self.rc, self.calls = act, rc, []

    def __call__(self, argv, env, cwd, log, timeout):
        self.calls.append(argv)
        if self.act:
            self.act(argv)
        return self.rc


def _queue(w: World) -> None:
    rs.queue_triggers(w.cfg, w.sd, [dict(BATCH[0], kind="blocker_pr_merged")], "2026-11-30T115900Z")


def _agent(w: World) -> None:
    from agentteams.collab_watch.proc import file_sha256

    p = w.tmp / "bin" / "codex"
    write_exe(p, "pass\n")
    w.cfg["respond"].update(agent_path=str(p), agent_sha256=file_sha256(p))


def test_p1_run_respond_binds_prompts_the_run_dir_and_publishes_only_after_exit_0(w: World) -> None:
    _agent(w)
    _queue(w)

    def act(argv):
        rel = argv[-1].split("under ")[1].split("/ named")[0]
        assert rel.startswith(f"{rs.WORKSPACE_SUBDIR}/replies/")
        World.reply(w.ws / rel)
    r = rs.run_respond(w.cfg, w.sd, manifest_sha256=SHA, now=T0, session=lambda: None, runner=Runner(act),
                       publish_deps=w.deps)
    assert r["outcome"] == "ok" and r["publish"]["outcome"] == "ok" and len(w.comments) == 1, r
    _queue(w)
    r = rs.run_respond(w.cfg, w.sd, manifest_sha256=SHA, now=T0, session=lambda: None, runner=Runner(rc=None),
                       publish_deps=w.deps)
    assert r["outcome"] == "timeout" and r["publish"]["outcome"] == "skipped"


def test_p1_run_respond_refuses_a_dirty_workspace_and_never_starts_the_agent(w: World) -> None:
    _agent(w)
    _queue(w)
    w.edit("README.md", "dirty\n")
    runner = Runner()
    r = rs.run_respond(w.cfg, w.sd, manifest_sha256=SHA, now=T0, session=lambda: None, runner=runner,
                       publish_deps=w.deps)
    assert r["outcome"] == "refused" and "uncommitted" in r["reason"] and runner.calls == []


def test_without_autosend_the_responder_keeps_its_old_prompt(w: World) -> None:
    w.cfg["autosend"]["enabled"] = False
    _agent(w)
    _queue(w)
    runner = Runner()
    r = rs.run_respond(w.cfg, w.sd, now=T0, session=lambda: None, runner=runner)
    assert r["outcome"] == "ok" and "publish" not in r and "replies/ naming" in runner.calls[0][-1]


# ---------------------------------------------------------------------------------------------------- P2 targets
def test_p2_a_reply_must_name_an_issue_or_pull_entry_of_this_runs_batch(w: World) -> None:
    run_id, run_dir = w.bind()
    w.reply(run_dir, entry=f"{UP}:blocker_pr_merged:6")
    _refused(w, w.publish(run_id), "not in this run's batch")
    (run_dir / "r.json").unlink()
    w.reply(run_dir, entry=COMMIT_ID)
    _refused(w, w.publish(run_id), "a commit gets no comment")


def test_p2_two_replies_to_one_thread_refuse(w: World) -> None:
    run_id, run_dir = w.bind()
    w.reply(run_dir, "a.json")
    w.reply(run_dir, "b.json", body="Another.")
    _refused(w, w.publish(run_id), "two replies")


# ---------------------------------------------------------------------------------------------------- P3 reading
def test_p3_a_symlinked_reply_or_oversized_reply_refuses(w: World) -> None:
    run_id, run_dir = w.bind()
    outside = w.tmp / "outside.json"
    outside.write_text(json.dumps({"entry": PR_ID, "recipients": [COAUTHOR], "body": "x"}))
    os.symlink(outside, run_dir / "r.json")
    _refused(w, w.publish(run_id), "not a regular file")
    (run_dir / "r.json").unlink()
    w.reply(run_dir, body="x" * 9000)
    _refused(w, w.publish(run_id), "regular file of at most")


def test_p3_a_change_under_a_symlinked_directory_refuses(w: World) -> None:
    run_id, _ = w.bind()
    os.rename(w.ws / "src", w.tmp / "realsrc")
    os.symlink(w.tmp / "realsrc", w.ws / "src")
    (w.tmp / "realsrc" / "app.py").write_text("changed through the link\n")
    _refused(w, w.publish(run_id), "src is a symlink")


def test_p3_read_ws_file_does_not_follow_a_symlinked_component(tmp_path: Path) -> None:
    (tmp_path / "real").mkdir()
    (tmp_path / "real" / "f").write_text("x")
    os.symlink(tmp_path / "real", tmp_path / "link")
    with pytest.raises(pb.PublishError, match="symlink"):
        pg.read_ws_file(tmp_path, "link/f")
    assert pg.read_ws_file(tmp_path, "real/f").data == b"x"
    assert pg.read_ws_file(tmp_path, "real/missing").kind == "missing"


# ------------------------------------------------------------------------------------------------- P4 git isolation
def test_p4_an_existing_branch_is_never_overwritten(w: World) -> None:
    run_id, _ = w.bind()
    w.edit("src/app.py", "print('b')\n")
    git(w.bare, "branch", f"collab-watch/{run_id}", "main")
    r = w.publish(run_id)
    assert r["outcome"] == "refused" and "already exists" in r["reason"]


def test_p4_poster_git_is_isolated_and_carries_the_token_only_through_the_helper(tmp_path: Path) -> None:
    seen: list = []

    def runner(argv, env, **kw):
        seen.append((argv, env))
        return 0, b"", b""
    gh = tmp_path / "gh"
    gh.write_text("")
    p = pg.PosterGit(tmp_path / "repo.git", str(gh), {"HOME": "/h", "PATH": "/usr/bin"}, git_exe="/usr/bin/git",
                     runner=runner)
    p.run(["push", "--no-verify", "https://github.com/o/r.git", "x:refs/heads/collab-watch/y"],
          url="https://github.com/o/r.git")
    argv, env = seen[-1]
    assert env["GIT_CONFIG_GLOBAL"] == "/dev/null" and env["GIT_CONFIG_NOSYSTEM"] == "1"
    assert "core.fsmonitor=" in argv and "core.hooksPath=/dev/null" in argv
    assert argv.index("credential.helper=") < argv.index(f"credential.helper=!{gh} auth git-credential")
    assert "protocol.allow=never" in argv and "protocol.https.allow=always" in argv
    assert not any(a.startswith(("--force", "-f")) for a in argv) and "GH_TOKEN" not in env
    with pytest.raises(pb.PublishError):
        pg.push_branch(p, "https://github.com/o/r.git", "x", "main")


# ------------------------------------------------------------------------------------------- P5 paths and content
@pytest.mark.parametrize("rel, data, match", [
    (".github/workflows/evil.yml", b"on: push\n", "dot-file"),
    ("sub/.envrc", b"x\n", "dot-file"),
    ("docs/CLAUDE.md", b"x\n", "agent-instruction"),
    ("AGENTS.md", b"x\n", "agent-instruction"),
    ("Jenkinsfile", b"x\n", "agent-instruction"),
    ("CODEOWNERS", b"* @x\n", "agent-instruction"),
    ("references/enforcement-integrity.json", b"{}\n", "agent-instruction"),
    ("src/key.py", FAKE_KEY_LINE.encode(), "content scanner"),
    ("src/bin.dat", b"\xff\xfe\x00", "UTF-8"),
])
def test_p5_refused_paths_and_content(w: World, rel: str, data: bytes, match: str) -> None:
    run_id, _ = w.bind()
    target = w.ws / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)
    _refused(w, w.publish(run_id), match)


def test_p5_symlinks_executables_and_mode_changes_refuse(w: World) -> None:
    run_id, _ = w.bind()
    os.symlink("/etc/passwd", w.ws / "link")
    _refused(w, w.publish(run_id), "symlink")
    (w.ws / "link").unlink()
    w.edit("run.sh", "echo hi\n")
    os.chmod(w.ws / "run.sh", 0o755)
    _refused(w, w.publish(run_id), "executable")
    (w.ws / "run.sh").unlink()
    os.chmod(w.ws / "README.md", 0o755)
    _refused(w, w.publish(run_id), "executable bit")


def test_p5_size_file_count_and_line_caps(w: World) -> None:
    run_id, _ = w.bind()
    w.edit("big.txt", "x" * (pg.MAX_FILE_BYTES + 1))
    _refused(w, w.publish(run_id), "larger than")
    (w.ws / "big.txt").unlink()
    for i in range(pg.MAX_PUSH_FILES + 1):
        w.edit(f"many/f{i}.txt", "x\n")
    _refused(w, w.publish(run_id), "more than 50 files")
    for i in range(pg.MAX_PUSH_FILES + 1):
        (w.ws / f"many/f{i}.txt").unlink()
    w.edit("long.txt", "line\n" * (pg.MAX_PUSH_LINES + 1))
    _refused(w, w.publish(run_id), "more than 2000")


@pytest.mark.parametrize("path", ["a/.git/x", ".agentteams/x.json", "x/.husky/pre-commit", "GEMINI.md"])
def test_p5_check_change_path(path: str) -> None:
    with pytest.raises(pb.PublishError):
        pg.check_change_path(path)
    pg.check_change_path("src/ok.py")


# --------------------------------------------------------------------------------------------------- P6 CI gate
@pytest.mark.parametrize("wf, why", [
    ("on: push\n", "push: no branch filter"),
    ("on: [push, pull_request]\n", "push: no branch filter"),
    ("on:\n  push:\n", "push: no branch filter"),
    ("on:\n  push:\n    branches: ['**']\n", "branch pattern '**' can match"),
    ("on:\n  push:\n    branches:\n      - main\n      - 'collab-*'\n", "branch pattern 'collab-*' can match"),
    ("on:\n  push:\n    branches-ignore: [main]\n", "branches-ignore can match"),
    ("on:\n  create:\n", "a create trigger"),
    ("on:\n  workflow_run:\n    workflows: [ci]\n", "workflow_run: no branch filter"),
    ("on:\n  push:\n    branches: [main]\njobs:\n  a:\n    runs-on: [self-hosted]\n", "self-hosted runner"),
    ("on:\n  push: {branches: [main]}\n", "push: an inline value"),
    ("on:\n  frobnicate:\n", "an unknown event"),
    ("name: x\n", "no single top-level on"),
    ("on:\n\tpush:\n", "a tab character"),
    ("on: &a\n  push:\n", "both an inline value and a block"),
    ("on:\n  push:\n    branches: [\"main\", '!x']\n", "branch pattern '!x' can match"),
])
def test_p6_a_workflow_that_could_run_the_branch_or_cant_be_read_refuses(wf: str, why: str) -> None:
    with pytest.raises(pb.PublishError) as exc:
        pg.check_workflow("ci.yml", wf)
    assert "workflow ci.yml" in str(exc.value) and why in str(exc.value), str(exc.value)


@pytest.mark.parametrize("wf", [
    SAFE_WORKFLOW,
    "on: pull_request\n",
    "on: [pull_request, workflow_dispatch]\n",
    "on:\n  push:\n    tags: ['v*']\n",
    "on:\n  push:\n    branches:\n      - main   # the default\n      - release/**\n  schedule:\n    - cron: 0 0 * * *\n",
    "\"on\":\n  pull_request:\n    branches: [main]\n  workflow_run:\n    workflows: [ci]\n    branches: [main]\n",
])
def test_p6_a_workflow_that_cannot_match_passes(wf: str) -> None:
    pg.check_workflow("ci.yml", wf)


def test_p6_the_gate_reads_the_fetched_parent(tmp_path: Path) -> None:
    w = World(tmp_path, workflow="on: push\njobs: {}\n")
    run_id, _ = w.bind()
    w.edit("src/app.py", "print('b')\n")
    _refused(w, w.publish(run_id), "ci.yml")


def test_p6_another_ci_system_refuses(tmp_path: Path) -> None:
    w = World(tmp_path, files={".circleci/config.yml": "version: 2\n"})
    run_id, _ = w.bind()
    w.edit("src/app.py", "print('b')\n")
    _refused(w, w.publish(run_id), ".circleci")


# ------------------------------------------------------------------------------------------------- P7 visibility
def test_p7_nothing_goes_public_from_a_private_workspace() -> None:
    pb.check_visibility(False, False, UP)
    pb.check_visibility(True, True, UP)
    pb.check_visibility(False, True, UP)
    with pytest.raises(pb.PublishError, match="public"):
        pb.check_visibility(True, False, UP)


def test_p7_visibility_is_read_from_the_repository_and_unreadable_refuses(w: World) -> None:
    assert pb.repo_private(w.gh, UP) is False
    w.private[UP] = True
    assert pb.repo_private(w.gh, UP) is True
    with pytest.raises(pb.PublishError, match="visibility"):
        pb.repo_private(w.gh, "octo-org/unknown")


# ---------------------------------------------------------------------------------------------------- P8 threads
def _second_run(w: World) -> str:
    run_id, run_dir = w.bind()
    w.reply(run_dir, body="Following up.")
    return run_id


def test_p8_one_automatic_reply_per_thread_until_someone_else_replies(w: World) -> None:
    run_id, run_dir = w.bind()
    w.reply(run_dir)
    assert w.publish(run_id)["outcome"] == "ok"
    later = T0.replace(hour=13)
    issue_url = f"https://api.github.com/repos/{UP}/issues/5"
    w.thread += [{"issue_url": issue_url, "user": {"login": OPERATOR}, "created_at": "2026-11-30T12:30:00Z",
                  "body": "me"},
                 {"issue_url": issue_url, "user": {"login": COAUTHOR}, "created_at": "2026-11-30T12:31:00Z",
                  "body": "x" + pb.DISCLOSURE_SUFFIX},
                 {"issue_url": f"https://api.github.com/repos/{UP}/issues/6", "user": {"login": COAUTHOR},
                  "created_at": "2026-11-30T12:32:00Z", "body": "elsewhere"}]
    before = len(w.comments)
    r = w.publish(_second_run(w), now=later)
    assert r["outcome"] == "refused" and "no one has replied" in r["reason"] and len(w.comments) == before
    w.thread_truncated = True
    r = w.publish(_second_run(w), now=later)
    assert r["outcome"] == "refused" and "page cap" in r["reason"]
    w.thread_truncated = False
    w.thread.append({"issue_url": issue_url, "user": {"login": COAUTHOR}, "created_at": "2026-11-30T12:40:00Z",
                     "body": "a human answer"})
    assert w.publish(_second_run(w), now=later)["outcome"] == "ok"


# -------------------------------------------------------------------------------------------------------- P9 caps
def test_p9_daily_caps_refuse_before_anything_is_sent(tmp_path: Path) -> None:
    w = World(tmp_path, max_per_day=1, max_per_target_per_day=1)
    run_id, run_dir = w.bind()
    w.reply(run_dir)
    assert w.publish(run_id)["outcome"] == "ok"
    w.thread.append({"issue_url": f"https://api.github.com/repos/{UP}/issues/5", "user": {"login": COAUTHOR},
                     "created_at": "2026-11-30T12:40:00Z", "body": "human"})
    r = w.publish(_second_run(w), now=T0.replace(hour=13))
    assert r["outcome"] == "refused" and "daily cap" in r["reason"] and len(w.comments) == 1


def test_p9_the_push_cap_is_per_repository_and_per_day(w: World) -> None:
    run_id, _ = w.bind()
    w.edit("src/app.py", "print('b')\n")
    assert w.publish(run_id)["outcome"] == "ok"
    git(w.ws, "checkout", "-q", "--", "src/app.py")
    run_id, _ = w.bind()
    w.edit("src/app.py", "print('c')\n")
    r = w.publish(run_id)
    assert r["outcome"] == "refused" and "automatic pushes" in r["reason"]


def test_p9_counts_are_raised_before_gh_runs_and_a_digest_is_never_resent(w: World) -> None:
    w.comment_rc = 1
    run_id, run_dir = w.bind()
    w.reply(run_dir)
    r = w.publish(run_id)
    assert r["outcome"] == "failed" and w.ledger()["days"]["2026-11-30"]["comments"] == 1
    w.comment_rc = 0
    w.thread.append({"issue_url": f"https://api.github.com/repos/{UP}/issues/5", "user": {"login": COAUTHOR},
                     "created_at": "2026-11-30T12:40:00Z", "body": "human"})
    run_id2, run_dir2 = w.bind()
    w.reply(run_dir2)
    r = w.publish(run_id2, now=T0.replace(hour=13))
    assert r["outcome"] == "refused" and "sent before" in r["reason"]


def test_p9_an_unreadable_ledger_refuses(w: World) -> None:
    (w.sd / "respond" / "autosend.json").write_text("{not json")
    run_id, run_dir = w.bind()
    w.reply(run_dir)
    _refused(w, w.publish(run_id), "ledger")


@pytest.mark.parametrize("body, why", [
    ("See https://example.com/x", "a reply holds 'https://'"),
    ("![x](https://github.com/a.png)", "a reply holds '!['"),
    ("mail me: a@b.example", "a reply holds 'a@b.e'"),
    ("visit www.example.com", "a reply holds 'www.'"),
    ("x" * 5000, "larger than 4096 bytes"),
    (f"spoof\n\n{pb.DISCLOSURE}", "carries the disclosure line"),
])
def test_the_reply_body_rule(w: World, body: str, why: str) -> None:
    run_id, run_dir = w.bind()
    w.reply(run_dir, body=body)
    _refused(w, w.publish(run_id), why)


def test_check_draft_still_applies(w: World) -> None:
    run_id, run_dir = w.bind()
    w.reply(run_dir, body="Thanks @someone-else", recipients=(COAUTHOR,))
    _refused(w, w.publish(run_id), "not a recipient")


def test_an_origin_that_is_not_the_literal_github_url_refuses(w: World) -> None:
    git(w.ws, "remote", "set-url", "origin", f"git@github.com:{UP}.git")
    run_id, run_dir = w.bind()
    w.reply(run_dir)
    _refused(w, w.publish(run_id), "origin")


def test_a_refused_grant_refuses_everything(w: World) -> None:
    def refuse(cfg, repo, sha, now):
        raise pb.PublishError("collab-autosend-target is not registered")
    w.deps.authorize = refuse
    run_id, run_dir = w.bind()
    w.reply(run_dir)
    w.edit("src/app.py", "print('b')\n")
    _refused(w, w.publish(run_id), "not registered")


# ------------------------------------------------------------------------------------------- P10 grant and anchor
@pytest.fixture
def anchored(tmp_path: Path, monkeypatch, stub_ed25519):
    """A governed team dir with the operator's autosend and send-target grants, and a user verify-key store."""
    from agentteams import mcp_direct_grants
    from agentteams.cli import collab_send_gate as gate
    from agentteams.cli import decision_log as dl
    from tests._sandbox_gate_helpers import _log, _row, _stub_sig, _team

    store = tmp_path / "home" / "vk"
    monkeypatch.setattr(mcp_direct_grants, "VERIFY_KEYS_DIR", str(store))
    from agentteams.cli.exception_registry import write_registry

    gov = _team(tmp_path)
    write_registry(gov, {"version": 1, "cap": {"max_active_relaxing": 4}, "exceptions": []})   # two grants
    today = T0.date().isoformat()
    for action in (gate.autosend_action(UP, SHA), gate.target_action(UP)):
        row = _row(action, relaxes="", scheme="ed25519", stamp=today) | {"effect_cross_repo": "yes"}
        row["signature"] = _stub_sig(dl._decision_signature_values(row))
        _log(gov, row)
    cfg = config(repos=[{"slug": UP, "backend": "gh"}], governance_dir=str(gov))
    return cfg, gov, store


def test_p10_activation_is_operator_only(anchored) -> None:
    cfg, _gov, _store = anchored
    with pytest.raises(pb.PublishError, match="agent session"):
        pb.activate(cfg, UP, SHA, session=lambda: "claude-code", isatty=lambda: True, now=T0)
    with pytest.raises(pb.PublishError, match="terminal"):
        pb.activate(cfg, UP, SHA, session=lambda: None, isatty=lambda: False, now=T0)
    with pytest.raises(pb.PublishError, match="snapshot"):
        pb.activate(cfg, UP, None, session=lambda: None, isatty=lambda: True, now=T0)


def test_p10_activation_registers_the_grants_and_anchors_them(anchored) -> None:
    from agentteams.cli import collab_send_gate as gate

    cfg, gov, store = anchored
    with pytest.raises(pb.PublishError, match="no autosend anchor"):
        pb.authorize_repo(cfg, UP, SHA, T0)
    with pytest.raises(gate.CollabGateError, match="not registered"):   # a fresh, unspent row never counts
        gate.check_autosend(gov, UP, SHA, now=T0)
    assert "activated" in pb.activate(cfg, UP, SHA, session=lambda: None, isatty=lambda: True, now=T0)
    anchor = json.loads((store / pb.ANCHOR_NAME).read_text())
    assert anchor["governance_dir"] == os.path.realpath(gov) and anchor["key_id"] == "op-2026"
    pb.authorize_repo(cfg, UP, SHA, T0)
    with pytest.raises(pb.PublishError, match="not registered"):   # another snapshot needs its own grant
        pb.authorize_repo(cfg, UP, "b" * 64, T0)
    with pytest.raises(pb.PublishError, match="snapshot"):
        pb.authorize_repo(cfg, UP, None, T0)
    (gov / "references" / "authorized-verify-keys" / "op-2026.pub.pem").write_text("another key")
    with pytest.raises(pb.PublishError, match="verify key changed"):
        pb.authorize_repo(cfg, UP, SHA, T0)


def test_p10_the_anchor_binds_the_governance_dir_and_its_custody(anchored, tmp_path: Path) -> None:
    cfg, _gov, store = anchored
    pb.activate(cfg, UP, SHA, session=lambda: None, isatty=lambda: True, now=T0)
    other = dict(cfg, governance_dir=str(tmp_path / "elsewhere"))
    with pytest.raises(pb.PublishError, match="governance_dir"):
        pb.authorize_repo(other, UP, SHA, T0)
    doc = json.loads((store / pb.ANCHOR_NAME).read_text())
    (store / pb.ANCHOR_NAME).write_text(json.dumps(dict(doc, key_id="someone-else")))
    with pytest.raises(pb.PublishError, match="key other than"):
        pb.authorize_repo(cfg, UP, SHA, T0)
    os.chmod(store / pb.ANCHOR_NAME, 0o666)
    with pytest.raises(pb.PublishError, match="custody"):
        pb.authorize_repo(cfg, UP, SHA, T0)


@pytest.mark.parametrize("halted", ["collab-autosend-target", f"collab-autosend-target:{UP}",
                                    f"collab-autosend-target:{UP}:{SHA}", "collab-send", "collab-send-target",
                                    f"collab-send-target:{UP}"])
def test_p10_each_halt_in_the_set_stops_autosend(anchored, halted: str) -> None:
    from agentteams.cli import collab_send_gate as gate
    from tests._sandbox_gate_helpers import _log, _row

    cfg, gov, _store = anchored
    pb.activate(cfg, UP, SHA, session=lambda: None, isatty=lambda: True, now=T0)
    gate.check_autosend_halts(gov, UP, SHA)   # negative control
    _log(gov, _row(halted, verdict="HALT", relaxes=""))
    with pytest.raises(gate.CollabGateError, match="halted"):
        gate.check_autosend_halts(gov, UP, SHA)
    with pytest.raises(pb.PublishError):
        pb.authorize_repo(cfg, UP, SHA, T0)


def test_p10_an_ungoverned_dir_refuses(tmp_path: Path) -> None:
    from agentteams.cli import collab_send_gate as gate
    from tests._sandbox_gate_helpers import _team

    ungoverned = _team(tmp_path / "u", governed=False)
    with pytest.raises(gate.CollabGateError, match="not governed"):
        gate.check_autosend(ungoverned, UP, SHA, now=T0)


def test_the_autosend_grant_has_a_30_day_sunset_and_activates_under_the_cap() -> None:
    from agentteams.cli import collab_send_gate as gate
    from agentteams.cli.action_ids import GATE_ACTIONS
    from agentteams.cli.exception_registry import ACTIVATING_FAMILIES

    assert gate.GRANT_TTL_DAYS[gate.AUTOSEND_KIND] == 30 and gate.AUTOSEND_KIND in gate.GRANT_KINDS
    assert gate.AUTOSEND_KIND in ACTIVATING_FAMILIES and gate.AUTOSEND_KIND in GATE_ACTIONS
    assert gate.autosend_action("O/R", SHA) == f"collab-autosend-target:o/r:{SHA}"
    with pytest.raises(gate.CollabGateError):
        gate.autosend_action("O/R", "short")


def test_the_cli_verb_refuses_an_agent_session(tmp_path: Path) -> None:
    from agentteams.collab_watch import cli as cwcli
    from tests._collab_watch_fakes import raw_config

    path = tmp_path / "c.json"
    path.write_text(json.dumps(raw_config()))
    os.chmod(path, 0o600)
    assert cwcli.main(["--config", str(path), "autosend-activate", "--repo", UP], session=lambda: "codex") == 2


# ------------------------------------------------------------------------------------- review round 1 (S1-S4, H1)
def test_replies_dir_symlink_too_many_and_misnamed_or_malformed_replies_refuse(w: World) -> None:
    run_id, run_dir = w.bind()
    os.rmdir(run_dir)
    (w.tmp / "elsewhere").mkdir()
    os.symlink(w.tmp / "elsewhere", run_dir)
    _refused(w, w.publish(run_id), "replies directory is a symlink")
    run_dir.unlink()
    run_dir.mkdir()
    for i in range(pb.MAX_REPLIES + 1):
        (run_dir / f"r{i}.json").write_text("{}")
    _refused(w, w.publish(run_id), f"more than {pb.MAX_REPLIES} reply files")
    for p in run_dir.iterdir():
        p.unlink()
    (run_dir / "bad name.json").write_text("{}")
    _refused(w, w.publish(run_id), "names are <word>.json")
    (run_dir / "bad name.json").unlink()
    (run_dir / "r.json").write_text('{"entry": "x"}')
    _refused(w, w.publish(run_id), 'must be {"entry", "recipients", "body"}')
    (run_dir / "r.json").write_text("not json")
    _refused(w, w.publish(run_id), "not UTF-8 JSON")


def test_a_nested_repository_refuses(w: World) -> None:
    run_id, _ = w.bind()
    git(w.tmp, "init", "-q", str(w.ws / "vendor"))
    (w.ws / "vendor" / "x.txt").write_text("x\n")
    git(w.ws / "vendor", "add", "x.txt")
    git(w.ws / "vendor", "commit", "-qm", "x")
    _refused(w, w.publish(run_id), "nested repository")


def test_a_deletion_is_pushed(w: World) -> None:
    run_id, _ = w.bind()
    (w.ws / "src" / "app.py").unlink()
    r = w.publish(run_id)
    assert r["outcome"] == "ok", r
    files = git(w.bare, "ls-tree", "-r", "--name-only", f"collab-watch/{run_id}").split()
    assert "src/app.py" not in files and "README.md" in files


OTHER = "octo-org/example-public"


def test_p7_publish_run_refuses_a_public_target_from_a_private_workspace(w: World) -> None:
    w.cfg = config(repos=[{"slug": UP, "backend": "gh", "activity": True}, {"slug": OTHER, "backend": "gh"}],
                   backends=w.cfg["backends"] | {"gh": {"path": w.gh.path, "sha256": w.gh.sha256}},
                   respond={"enabled": True, "agent": "codex", "workspace": str(w.ws)},
                   autosend={"enabled": True}, governance_dir=str(w.gov),
                   allowed_targets=[{"repo": OTHER, "kind": "issue", "number": 3}], allowed_recipients=[COAUTHOR])
    w.private[UP] = True
    inner = w.fake_gh

    def gh(argv, env, **kw):
        if argv[1] == "api" and argv[-1] == f"repos/{OTHER}":
            return 0, b"HTTP/2.0 200 OK\n\n" + json.dumps({"private": False}).encode(), b""
        return inner(argv, env, **kw)
    w.gh.runner = gh
    entry = {"id": f"{OTHER}:blocker_issue_closed:3", "repo": OTHER, "kind": "blocker_issue_closed",
             "url": f"https://github.com/{OTHER}/issues/3", "number": 3}
    run_id, run_dir = w.bind([entry])
    w.reply(run_dir, entry=entry["id"])
    _refused(w, w.publish(run_id), f"{OTHER} is public and the workspace's repository is private")


def test_p9_the_per_day_cap_counts_every_target(tmp_path: Path) -> None:
    w = World(tmp_path, max_per_day=1)
    w.ledger_path = w.sd / "respond" / "autosend.json"
    w.ledger_path.write_text(json.dumps({"days": {"2026-11-30": {"comments": 1, "pushes": 0, "targets": {},
                                                                 "push_targets": {}}}, "sent": [], "threads": {}}))
    run_id, run_dir = w.bind()
    w.reply(run_dir)
    _refused(w, w.publish(run_id), "daily cap of 1 automatic comments would")


def test_p9_the_per_target_cap_is_separate(tmp_path: Path) -> None:
    w = World(tmp_path, max_per_day=5, max_per_target_per_day=1)
    (w.sd / "respond" / "autosend.json").write_text(json.dumps(
        {"days": {"2026-11-30": {"comments": 1, "pushes": 0, "targets": {f"{UP}#5": 1}, "push_targets": {}}},
         "sent": [], "threads": {}}))
    run_id, run_dir = w.bind()
    w.reply(run_dir)
    _refused(w, w.publish(run_id), f"automatic comments on {UP}#5")


def test_s1_run_logged_kills_the_agents_group_after_a_normal_exit(tmp_path: Path) -> None:
    import sys
    import time

    pidfile = tmp_path / "child.pid"
    script = ("import subprocess, sys\n"
              f"p = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)\n"
              f"open({str(pidfile)!r}, 'w').write(str(p.pid))\n")
    assert rs.run_logged([sys.executable, "-c", script], {}, str(tmp_path), tmp_path / "a.log", 30) == 0
    pid = int(pidfile.read_text())
    for _ in range(50):
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            break
        time.sleep(0.1)
    else:
        try:
            done, _status = os.waitpid(pid, os.WNOHANG)
        except ChildProcessError:
            done = pid
        assert done == pid, "the agent's child outlived it"


def test_s1_a_git_config_change_during_the_run_refuses(w: World) -> None:
    run_id, run_dir = w.bind()
    w.reply(run_dir)
    git(w.ws, "config", "filter.x.clean", "cat")
    _refused(w, w.publish(run_id), "git config sets filter.x.clean")


def test_s1_every_workspace_git_call_carries_the_hardening(monkeypatch, tmp_path: Path) -> None:
    from agentteams.collab_watch import proc, workspace

    seen = []
    monkeypatch.setattr(proc, "run_bounded", lambda argv, env, **kw: seen.append((argv, env)) or (0, b"", b""))
    workspace.run_git(["status"], tmp_path)
    argv, env = seen[0]
    assert tuple(argv[1:5]) == workspace.WS_HARDEN and env["GIT_CONFIG_GLOBAL"] == "/dev/null"
    assert env["GIT_CONFIG_NOSYSTEM"] == "1"


def test_s1_checked_git_rechecks_the_config_before_each_call(tmp_path: Path) -> None:
    from agentteams.collab_watch import workspace

    calls = []

    def fake(args, cwd):
        calls.append(args)
        if args[:2] == ["config", "--local"] and "--name-only" in args:
            return 0, "core.fsmonitor\n"
        return 1, ""
    run = workspace.checked_git(tmp_path, fake)
    with pytest.raises(workspace.RespondError, match="core.fsmonitor"):
        run(["status"], tmp_path)
    assert ["status"] not in calls


def test_s2_snapshot_config_is_parsed_from_the_verified_bytes(tmp_path: Path) -> None:
    import hashlib

    from agentteams.collab_watch import cli as cwcli
    from agentteams.collab_watch.config import ConfigError
    from tests._collab_watch_fakes import raw_config

    snap = tmp_path / "snap"
    snap.mkdir()
    data = json.dumps(raw_config()).encode()
    (snap / "config.json").write_bytes(data)
    manifest = {"files": {"config.json": hashlib.sha256(data).hexdigest()}}
    assert cwcli.snapshot_config(snap, manifest, snap / "config.json")["team_repo"]
    assert cwcli.snapshot_config(snap, manifest, tmp_path / "other.json") is None
    assert cwcli.snapshot_config(None, None, snap / "config.json") is None
    with pytest.raises(ConfigError, match="does not match"):
        cwcli.snapshot_config(snap, {"files": {"config.json": "0" * 64}}, snap / "config.json")


def test_s2_autosend_refuses_respond_without_the_snapshot_config(tmp_path: Path) -> None:
    from agentteams.collab_watch import cli as cwcli
    from tests._collab_watch_fakes import raw_config

    ws = tmp_path / "ws"
    ws.mkdir()
    path = tmp_path / "c.json"
    path.write_text(json.dumps(raw_config(respond={"enabled": True, "agent": "codex", "workspace": str(ws)},
                                          autosend={"enabled": True}, governance_dir=str(tmp_path))))
    os.chmod(path, 0o600)
    assert cwcli.main(["--config", str(path), "respond"], session=lambda: None) == 2


def test_s3_the_parent_must_be_the_recorded_head(w: World) -> None:
    run_id, _ = w.bind()
    seed = w.tmp / "seed"
    (seed / "README.md").write_text("moved on\n")
    git(seed, "commit", "-qam", "upstream moved")
    git(seed, "push", "-q", str(w.bare), "main")
    w.edit("src/app.py", "print('b')\n")
    r = w.publish(run_id)
    assert r["outcome"] == "refused" and "not the commit the agent started from" in r["reason"]
    assert w.remote_branches() == ["refs/heads/main"]


def test_s3_an_index_change_refuses(w: World) -> None:
    run_id, _ = w.bind()
    w.edit("src/app.py", "print('b')\n")
    git(w.ws, "add", "src/app.py")
    _refused(w, w.publish(run_id), "the index changed")


@pytest.mark.parametrize("name", ["appveyor.yml", "bitbucket-pipelines.yml", "cloudbuild.yaml", "cloudbuild.yml",
                                  "buildkite.yml", "sub/Appveyor.YML"])
def test_s4_more_ci_files_are_refused(name: str) -> None:
    with pytest.raises(pb.PublishError, match="agent-instruction, CI"):
        pg.check_change_path(name)


def test_a_halt_landing_before_the_push_stops_it(w: World) -> None:
    calls = []

    def authorize(cfg, repo, sha, now):
        calls.append(repo)
        if len(calls) > 1:
            raise pb.PublishError("autosend to x is halted")
    w.deps.authorize = authorize
    run_id, run_dir = w.bind()
    w.reply(run_dir)
    w.edit("src/app.py", "print('b')\n")
    r = w.publish(run_id)
    assert r["outcome"] == "failed" and "halted" in r["reason"]
    assert w.comments == [] and w.remote_branches() == ["refs/heads/main"]


def test_an_upper_case_workflow_suffix_is_checked(tmp_path: Path) -> None:
    w = World(tmp_path, workflow=None, files={".github/workflows/CI.YML": "on: push\n"})
    run_id, _ = w.bind()
    w.edit("src/app.py", "print('b')\n")
    _refused(w, w.publish(run_id), "CI.YML")


def test_respond_and_publish_do_not_import_each_other_in_functions() -> None:
    import inspect

    from agentteams.collab_watch import publish, respond

    assert "from agentteams.collab_watch.respond" not in inspect.getsource(publish)
    assert "from agentteams.collab_watch.publish import" not in inspect.getsource(respond)
