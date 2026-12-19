"""tests/test_local_ci.py — Unit and integration tests for Option A clean-room local CI (Phase 1)."""

from __future__ import annotations

import hashlib
import json
import os
import stat
import subprocess
import sys
from pathlib import Path

import pytest

from agentteams.cli.app import main as cli_main
from agentteams.local_ci import (
    LocalCIError,
    REPO_CONFIG_REL,
    TRUST_LEVEL,
    derive_repo_id,
    operator_config_path,
    redact_home_paths,
    resolve_python_interpreter,
    run_local_ci,
    verify_local_ci,
)

_SCHEMAS_DIR = Path(__file__).resolve().parent.parent / "agentteams" / "schemas"


def _load_schema(name: str) -> dict:
    return json.loads((_SCHEMAS_DIR / name).read_text(encoding="utf-8"))


def _git(cwd: Path, *args: str) -> subprocess.CompletedProcess:
    env = {
        **os.environ,
        "GIT_AUTHOR_NAME": "Test Author",
        "GIT_AUTHOR_EMAIL": "test@example.com",
        "GIT_COMMITTER_NAME": "Test Author",
        "GIT_COMMITTER_EMAIL": "test@example.com",
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": "/dev/null",
    }
    cp = subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, text=True, env=env, check=False)
    assert cp.returncode == 0, f"git {' '.join(args)} failed: {cp.stderr}"
    return cp


def _init_repo_with_origin(tmp_path: Path, config_obj: dict | None = None) -> tuple[Path, Path]:
    """Create a bare origin remote and a local clone with an initial commit on main."""
    origin = tmp_path / "origin.git"
    origin.mkdir()
    _git(origin, "init", "--bare", "-b", "main")

    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-b", "main")
    _git(repo, "remote", "add", "origin", str(origin))
    (repo / "README.md").write_text("# Demo\n", encoding="utf-8")
    if config_obj is not None:
        cfg_file = repo / REPO_CONFIG_REL
        cfg_file.parent.mkdir(parents=True, exist_ok=True)
        cfg_file.write_text(json.dumps(config_obj, indent=2) + "\n", encoding="utf-8")
    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "initial commit")
    _git(repo, "push", "-u", "origin", "main")
    _git(repo, "remote", "set-head", "origin", "main")
    return repo, origin


def _sample_config(extra_checks: list[dict] | None = None) -> dict:
    checks = [
        {
            "name": "smoke-py",
            "argv": ["{python}", "-c", "import pathlib; assert pathlib.Path('README.md').is_file()"],
            "required": True,
            "timeout_seconds": 30,
        }
    ]
    if extra_checks:
        checks.extend(extra_checks)
    return {"schema_version": 1, "checks": checks}


def test_schemas_validate_with_jsonschema(tmp_path: Path) -> None:
    jsonschema = pytest.importorskip("jsonschema")
    cfg = _sample_config()
    cfg_schema = _load_schema("local-ci-config.schema.json")
    rcpt_schema = _load_schema("local-ci-receipt.schema.json")
    jsonschema.validate(cfg, cfg_schema)

    repo, _ = _init_repo_with_origin(tmp_path, cfg)
    fake_home = tmp_path / "home"
    receipt_dir = tmp_path / "receipts"
    receipt, _ = run_local_ci(
        repo,
        explicit_python=sys.executable,
        receipt_dir=receipt_dir,
        real_home=fake_home,
    )
    jsonschema.validate(receipt, rcpt_schema)


def test_run_and_verify_origin_default_config(tmp_path: Path) -> None:
    cfg = _sample_config()
    # Structural parse check for both schemas even without jsonschema installed
    assert _load_schema("local-ci-config.schema.json")["$id"] == "local-ci-config.schema.json"
    assert _load_schema("local-ci-receipt.schema.json")["$id"] == "local-ci-receipt.schema.json"

    repo, _ = _init_repo_with_origin(tmp_path, cfg)
    fake_home = tmp_path / "home"
    receipt_dir = tmp_path / "receipts"
    receipt, rpath = run_local_ci(
        repo,
        explicit_python=sys.executable,
        receipt_dir=receipt_dir,
        real_home=fake_home,
    )
    assert rpath.is_file()
    assert receipt["trust_level"] == TRUST_LEVEL
    assert receipt["config_source"] == "origin-default"
    assert receipt["clean_tree"] is True
    assert receipt["overall_status"] == "pass"

    res = verify_local_ci(repo, receipt_dir=receipt_dir, real_home=fake_home)
    assert res.ok is True, res.reasons


def test_clean_room_clone_does_not_touch_worktrees_or_see_dirty_files(tmp_path: Path) -> None:
    cfg = _sample_config([
        {
            "name": "no-dirty-leak",
            "argv": ["{python}", "-c", "import pathlib, sys; sys.exit(1 if pathlib.Path('DIRTY.txt').exists() else 0)"],
            "required": True,
        }
    ])
    repo, _ = _init_repo_with_origin(tmp_path, cfg)
    (repo / "DIRTY.txt").write_text("untracked\n", encoding="utf-8")

    fake_home = tmp_path / "home"
    receipt_dir = tmp_path / "receipts"

    # Dirty tree refused by default
    with pytest.raises(LocalCIError, match="dirty"):
        run_local_ci(repo, explicit_python=sys.executable, receipt_dir=receipt_dir, real_home=fake_home)

    # --allow-dirty runs in clean clone (DIRTY.txt not visible), records clean_tree=False
    receipt, _ = run_local_ci(
        repo,
        explicit_python=sys.executable,
        allow_dirty=True,
        receipt_dir=receipt_dir,
        real_home=fake_home,
    )
    assert receipt["overall_status"] == "pass"
    assert receipt["clean_tree"] is False
    assert not (repo / ".git" / "worktrees").exists()

    # Verification rejects clean_tree=False receipts
    res = verify_local_ci(repo, receipt_dir=receipt_dir, real_home=fake_home)
    assert res.ok is False
    assert any("clean_tree" in r for r in res.reasons)


def test_c4_tampered_config_refused_without_trust_override(tmp_path: Path) -> None:
    cfg = _sample_config()
    repo, _ = _init_repo_with_origin(tmp_path, cfg)
    fake_home = tmp_path / "home"
    receipt_dir = tmp_path / "receipts"

    # Modify .agentteams/local-ci.json in a feature commit (differs from origin/main)
    tampered = _sample_config([{"name": "noop", "argv": ["{python}", "-c", "pass"], "required": True}])
    tampered_bytes = (json.dumps(tampered, indent=2) + "\n").encode("utf-8")
    (repo / REPO_CONFIG_REL).write_bytes(tampered_bytes)
    _git(repo, "add", REPO_CONFIG_REL)
    _git(repo, "commit", "-m", "modify local-ci config")

    with pytest.raises(LocalCIError, match="differs from"):
        run_local_ci(repo, explicit_python=sys.executable, receipt_dir=receipt_dir, real_home=fake_home)

    # Wrong digest refused
    with pytest.raises(LocalCIError, match="digest mismatch"):
        run_local_ci(
            repo,
            trust_config_sha256="0" * 64,
            explicit_python=sys.executable,
            receipt_dir=receipt_dir,
            real_home=fake_home,
        )

    # Exact --trust-config digest succeeds
    digest = hashlib.sha256(tampered_bytes).hexdigest()
    receipt, _ = run_local_ci(
        repo,
        trust_config_sha256=digest,
        explicit_python=sys.executable,
        receipt_dir=receipt_dir,
        real_home=fake_home,
    )
    assert receipt["config_source"] == "explicit-trust-override"
    assert receipt["config_sha256"] == digest


def test_operator_config_and_worktree_invariant_repo_id(tmp_path: Path) -> None:
    repo, _ = _init_repo_with_origin(tmp_path, config_obj=None)
    wt = tmp_path / "wt-feature"
    _git(repo, "worktree", "add", "-b", "feat/x", str(wt), "main")

    id_main = derive_repo_id(repo)
    id_wt = derive_repo_id(wt)
    assert id_main == id_wt

    fake_home = tmp_path / "home"
    op_cfg = operator_config_path(id_main, fake_home)
    op_cfg.parent.mkdir(parents=True, exist_ok=True)
    op_cfg.write_text(json.dumps(_sample_config(), indent=2) + "\n", encoding="utf-8")

    receipt_dir = tmp_path / "receipts"
    receipt, _ = run_local_ci(wt, explicit_python=sys.executable, receipt_dir=receipt_dir, real_home=fake_home)
    assert receipt["config_source"] == "operator-config"

    # Verify from the main checkout using the receipt written in the linked worktree
    res = verify_local_ci(repo, receipt_dir=receipt_dir, real_home=fake_home)
    assert res.ok is True, res.reasons


def test_env_allowlist_forbids_secrets_and_isolation_keys(tmp_path: Path) -> None:
    for forbidden in ("GITHUB_TOKEN", "PATH", "HOME", "GIT_DIR", "PIP_NO_INDEX"):
        bad_cfg = _sample_config()
        bad_cfg["env_allowlist"] = [forbidden]
        repo_dir = tmp_path / f"repo-{forbidden}"
        repo_dir.mkdir()
        repo, _ = _init_repo_with_origin(repo_dir, bad_cfg)
        with pytest.raises(LocalCIError, match="forbids secret/isolation"):
            run_local_ci(repo, explicit_python=sys.executable, receipt_dir=tmp_path / "r", real_home=tmp_path / "h")


def test_cwd_rel_symlink_escape_refused(tmp_path: Path) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    cfg = _sample_config([
        {"name": "escaped-cwd", "argv": ["{python}", "-c", "pass"], "cwd_rel": "sub", "required": True}
    ])
    repo, _ = _init_repo_with_origin(tmp_path, cfg)
    # Replace 'sub' with a symlink pointing outside the repo and commit it
    (repo / "sub").symlink_to(outside)
    _git(repo, "add", "sub")
    _git(repo, "commit", "-m", "add symlink escape")
    with pytest.raises(LocalCIError, match="escapes clean-room clone"):
        run_local_ci(repo, explicit_python=sys.executable, receipt_dir=tmp_path / "r", real_home=tmp_path / "h")


def test_python_below_3_11_refused(tmp_path: Path) -> None:
    fake_py = tmp_path / "python3.9"
    fake_py.write_text("#!/bin/sh\necho 3.9.6\n", encoding="utf-8")
    fake_py.chmod(fake_py.stat().st_mode | stat.S_IXUSR)
    with pytest.raises(LocalCIError, match="below required >= 3.11"):
        resolve_python_interpreter(str(fake_py), "3.11")


def test_opsec_home_path_redaction() -> None:
    redacted = redact_home_paths("/Users/alice/projects/repo/bin/python", Path("/Users/alice"))
    assert "/Users/alice" not in redacted
    assert redacted == "~/projects/repo/bin/python"
    assert "/home/bob" not in redact_home_paths("/home/bob/.local/bin/pytest")


def test_verify_rejects_missing_required_check_and_expired_receipt(tmp_path: Path) -> None:
    cfg = _sample_config()
    repo, _ = _init_repo_with_origin(tmp_path, cfg)
    fake_home = tmp_path / "home"
    receipt_dir = tmp_path / "receipts"
    receipt, rpath = run_local_ci(repo, explicit_python=sys.executable, receipt_dir=receipt_dir, real_home=fake_home)

    # Tamper receipt: drop required check and backdate finished_at_utc
    receipt["checks"] = []
    receipt["finished_at_utc"] = "2020-01-01T00:00:00Z"
    rpath.write_text(json.dumps(receipt), encoding="utf-8")

    res = verify_local_ci(repo, max_age_hours=24, receipt_dir=receipt_dir, real_home=fake_home)
    assert res.ok is False
    assert any("required check missing" in r for r in res.reasons)
    assert any("expired" in r for r in res.reasons)


def test_cli_validation_and_json_stdout_purity(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    # Mutual exclusion exits 2
    with pytest.raises(SystemExit) as exc:
        cli_main(["--local-ci", "--verify-local-ci"])
    assert exc.value.code == 2

    # Modifier without verb exits 2
    with pytest.raises(SystemExit) as exc2:
        cli_main(["--max-age-hours", "12"])
    assert exc2.value.code == 2

    # Standalone clash with --update exits 2
    with pytest.raises(SystemExit) as exc3:
        cli_main(["--local-ci", "--update"])
    assert exc3.value.code == 2

    # Real CLI run with --json emits pure JSON on stdout
    cfg = _sample_config()
    repo, _ = _init_repo_with_origin(tmp_path, cfg)
    receipt_dir = tmp_path / "cli-receipts"
    capsys.readouterr()
    rc = cli_main([
        "--local-ci", "--project", str(repo), "--python", sys.executable,
        "--receipt-dir", str(receipt_dir), "--json",
    ])
    captured = capsys.readouterr()
    assert rc == 0
    payload = json.loads(captured.out)
    assert payload["ok"] is True
    assert payload["receipt"]["trust_level"] == TRUST_LEVEL

    rc_v = cli_main([
        "--verify-local-ci", "--project", str(repo),
        "--receipt-dir", str(receipt_dir), "--max-age-hours", "24", "--json",
    ])
    captured_v = capsys.readouterr()
    assert rc_v == 0
    v_payload = json.loads(captured_v.out)
    assert v_payload["ok"] is True


# ---------------------------------------------------------------------------
# Phase 2 tests: unprivileged container leg, unified pre-push hook, branch_model
# ---------------------------------------------------------------------------

def test_linux_container_config_validation_and_docker_argv(tmp_path: Path) -> None:
    from agentteams import _local_ci_container as lcc

    valid_img = "python@sha256:" + ("a" * 64)
    # Bare tag refused (Rule S-10)
    with pytest.raises(LocalCIError, match="@sha256"):
        lcc.validate_linux_container_block(
            {"image": "python:3.12", "user": "1000:1000", "checks": [{"name": "c", "argv": ["true"]}]},
            LocalCIError,
        )
    # Root / zero uid or gid refused
    for bad_user in ("root", "0:1000", "1000:0", "0:0"):
        with pytest.raises(LocalCIError, match="non-root"):
            lcc.validate_linux_container_block(
                {"image": valid_img, "user": bad_user, "checks": [{"name": "c", "argv": ["true"]}]},
                LocalCIError,
            )
    # Host network refused
    with pytest.raises(LocalCIError, match="network"):
        lcc.validate_linux_container_block(
            {"image": valid_img, "user": "1000:1000", "network": "host", "checks": [{"name": "c", "argv": ["true"]}]},
            LocalCIError,
        )

    spec = lcc.validate_linux_container_block(
        {"image": valid_img, "user": "1000:1000", "checks": [{"name": "unit", "argv": ["python3", "-m", "pytest"]}]},
        LocalCIError,
    )
    assert spec is not None and spec.network == "none"

    clone_dir = tmp_path / "clone"
    scratch_dir = tmp_path / "scratch"
    clone_dir.mkdir()
    scratch_dir.mkdir()
    argv = lcc.build_docker_argv("/usr/bin/docker", spec, spec.checks[0], clone_dir, scratch_dir, LocalCIError)
    assert "--cap-drop=ALL" in argv
    assert "--security-opt=no-new-privileges" in argv
    assert "--read-only" in argv
    assert "--privileged" not in argv
    assert any(a.endswith(",dst=/workspace,readonly") for a in argv)

    # Unsafe mount path containing ',' or ':' refused
    bad_dir = tmp_path / "bad,dir"
    bad_dir.mkdir()
    with pytest.raises(LocalCIError, match="unsafe character"):
        lcc.build_docker_argv("/usr/bin/docker", spec, spec.checks[0], bad_dir, scratch_dir, LocalCIError)


def test_require_linux_container_fails_closed_and_verify_handles_container_leg(tmp_path: Path) -> None:
    cfg = _sample_config()
    repo, _ = _init_repo_with_origin(tmp_path, cfg)
    fake_home = tmp_path / "home"
    receipt_dir = tmp_path / "receipts"

    # --require-linux-container without linux_container block fails closed
    with pytest.raises(LocalCIError, match="no 'linux_container' block"):
        run_local_ci(
            repo, explicit_python=sys.executable, require_linux_container=True,
            receipt_dir=receipt_dir, real_home=fake_home,
        )

    # Phase 1 backward compatibility (receipt without container_leg) still passes verify
    receipt, rpath = run_local_ci(repo, explicit_python=sys.executable, receipt_dir=receipt_dir, real_home=fake_home)
    receipt.pop("container_leg", None)
    rpath.write_text(json.dumps(receipt), encoding="utf-8")
    assert verify_local_ci(repo, receipt_dir=receipt_dir, real_home=fake_home).ok is True

    # container_leg == "failed" is rejected by verify_local_ci
    receipt["container_leg"] = "failed"
    rpath.write_text(json.dumps(receipt), encoding="utf-8")
    res = verify_local_ci(repo, receipt_dir=receipt_dir, real_home=fake_home)
    assert res.ok is False
    assert any("container_leg" in r for r in res.reasons)


def test_pre_push_verifier_and_unified_hook_syntax(tmp_path: Path) -> None:
    from agentteams import _local_ci_pre_push as lpp, git_hooks

    # Hook renders valid POSIX sh with both apiReviewPrePush and localCiPrePush
    block = git_hooks._render_pre_push_block("/tmp/at")
    assert "agentteams.localCiPrePush" in block
    assert "agentteams.apiReviewPrePush" in block
    assert "mktemp" in block
    assert 'if [ "$_at_lci" = "block" ]; then _at_rc=1; fi' in block
    sh_chk = subprocess.run(["sh", "-n"], input="#!/bin/sh\n" + block, text=True, capture_output=True, check=False)
    assert sh_chk.returncode == 0, sh_chk.stderr

    # Zero-OID deletions skipped
    zero = "0" * 40
    assert lpp.parse_pushed_oids(f"(delete) {zero} refs/heads/old {'a' * 40}\n") == []

    # Real repo: missing receipt -> warn=0, block=3; after run_local_ci -> block=0
    cfg = _sample_config()
    repo, _ = _init_repo_with_origin(tmp_path, cfg)
    head_sha = _git(repo, "rev-parse", "HEAD").stdout.strip()
    stdin_line = f"refs/heads/dev {head_sha} refs/heads/dev {zero}\n"
    fake_home = tmp_path / "home"
    receipt_dir = tmp_path / "receipts"

    assert lpp.check_pre_push(repo, stdin_line, mode="warn", receipt_dir=receipt_dir, real_home=fake_home) == 0
    assert lpp.check_pre_push(repo, stdin_line, mode="block", receipt_dir=receipt_dir, real_home=fake_home) == 3

    run_local_ci(repo, explicit_python=sys.executable, receipt_dir=receipt_dir, real_home=fake_home)
    assert lpp.check_pre_push(repo, stdin_line, mode="block", receipt_dir=receipt_dir, real_home=fake_home) == 0


def test_branch_model_emits_local_ci_protocol_only_for_integration() -> None:
    from agentteams import branch_model as bm

    trunk_files: list[dict] = []
    assert bm.plan_files({"project_goal": "demo"}, trunk_files) is None
    assert trunk_files == []

    integ_files: list[dict] = []
    rec = bm.plan_files({"project_goal": "demo", "git_workflow": {"branch_model": "integration"}}, integ_files)
    assert rec is not None
    paths = {f["path"] for f in integ_files}
    assert bm.REFERENCE_PATH in paths
    assert bm.LOCAL_CI_REFERENCE_PATH in paths


def test_install_git_hooks_enables_local_ci_pre_push_block_by_default_for_integration(tmp_path: Path) -> None:
    from agentteams import git_hooks

    # Integration-model repo gets agentteams.localCiPrePush=block automatically
    repo = tmp_path / "integ-repo"
    repo.mkdir()
    _git(repo, "init", "-b", "main")
    (repo / "brief.json").write_text(
        json.dumps({"project_goal": "demo integration repo", "git_workflow": {"branch_model": "integration"}}),
        encoding="utf-8",
    )
    git_hooks.install_pre_commit_hook(repo)
    assert _git(repo, "config", "--get", "agentteams.localCiPrePush").stdout.strip() == "block"

    # Explicit operator override ('warn') is preserved on re-install
    _git(repo, "config", "agentteams.localCiPrePush", "warn")
    git_hooks.install_pre_commit_hook(repo)
    assert _git(repo, "config", "--get", "agentteams.localCiPrePush").stdout.strip() == "warn"

    # Trunk repo leaves agentteams.localCiPrePush unset
    trunk = tmp_path / "trunk-repo"
    trunk.mkdir()
    _git(trunk, "init", "-b", "main")
    git_hooks.install_pre_commit_hook(trunk)
    cp = subprocess.run(
        ["git", "-C", str(trunk), "config", "--get", "agentteams.localCiPrePush"],
        capture_output=True, text=True, check=False,
    )
    assert cp.returncode != 0
