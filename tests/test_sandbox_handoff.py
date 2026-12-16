"""Tests for the sandbox operator handoff: agentteams.sandbox_handoff, its reference, and its wiring into
the orchestrator's fenced workflows and @git-operations."""
from __future__ import annotations

from tests import _orchestrator_text as _ot

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from agentteams import operator_script_check as osc
from agentteams import sandbox_handoff as sh

_TEMPLATES = Path(__file__).resolve().parents[1] / "agentteams" / "templates" / "universal"
_BASH = shutil.which("bash")


def _spec(**over: object) -> dict:
    data: dict = {
        "slug": "push-feat-x",
        "purpose": "Push feat/x",
        "blocked_by": "sandbox network allowlist excludes github.com",
        "steps": [{"title": "say hi", "run": "echo hi > out.txt"}],
        "verify": [{"title": "check", "run": "test -s out.txt"}],
        "requires": ["bash"],
        "touches": ["out.txt"],
    }
    data.update(over)
    return data


def _run(command: str, cwd: Path, **env: str) -> subprocess.CompletedProcess:
    base = {"PATH": "/usr/bin:/bin:/usr/sbin:/sbin", "HOME": str(cwd), "AGENTTEAMS_HANDOFF_YES": "1"}
    base.update(env)
    return subprocess.run([_BASH, "-c", command], cwd=cwd, env=base, capture_output=True, text=True,
                          check=False, stdin=subprocess.DEVNULL)


# ---------------------------------------------------------------------------
# detection
# ---------------------------------------------------------------------------

def test_detect_reports_claude_and_codex_markers():
    info = sh.detect_sandbox({"SANDBOX_RUNTIME": "1", "CODEX_SANDBOX": "seatbelt",
                              "CODEX_SANDBOX_NETWORK_DISABLED": "1"})
    assert info.sandboxed
    assert info.kinds == ("claude-code", "codex")
    assert info.network_disabled


def test_detect_without_markers_is_not_a_claim_of_no_sandbox():
    info = sh.detect_sandbox({})
    assert not info.sandboxed and info.kinds == ()


# ---------------------------------------------------------------------------
# spec validation
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("over, needle", [
    ({"slug": "Bad Slug"}, "slug"),
    ({"purpose": ""}, "purpose"),
    ({"blocked_by": ""}, "blocked_by"),
    ({"steps": []}, "steps"),
    ({"destructive": True}, "clearance"),
    ({"cwd": "../elsewhere"}, "cwd"),
    ({"requires": ["gh; rm"]}, "requires"),
    ({"purpose": "two\nlines"}, "single lines"),
])
def test_invalid_specs_are_refused(over, needle):
    with pytest.raises(sh.HandoffError, match=needle):
        sh.spec_from_dict(_spec(**over))


@pytest.mark.parametrize("run", [
    "curl -H 'Authorization: token ghp_" + "a" * 36 + "' https://api.github.com",
    "export API_KEY=abcd1234efgh5678",
    "aws configure set aws_access_key_id AKIA" + "B" * 16,
])
def test_credential_shaped_content_is_refused(run):
    with pytest.raises(sh.HandoffError, match="credential"):
        sh.spec_from_dict(_spec(steps=[{"title": "x", "run": run}]))


def test_environment_variable_references_are_allowed():
    spec = sh.spec_from_dict(_spec(steps=[{"title": "x", "run": 'gh auth login --with-token <<< "$GITHUB_TOKEN"'},
                                          {"title": "y", "run": "export TOKEN=$GITHUB_TOKEN"}]))
    assert len(spec.steps) == 2


@pytest.mark.parametrize("token", [".claude/settings.json", "authorized-managers.txt",
                                   "AGENTTEAMS_MANAGEMENT_SIGNING_KEY", "enforcement-integrity.json"])
def test_trust_roots_are_refused_in_commands_and_touches(token):
    with pytest.raises(sh.HandoffError, match="trust root"):
        sh.spec_from_dict(_spec(steps=[{"title": "x", "run": f"cp a {token}"}]))
    with pytest.raises(sh.HandoffError, match="trust root"):
        sh.spec_from_dict(_spec(touches=[token]))


def test_destructive_with_clearance_forces_confirmation(tmp_path):
    spec = sh.spec_from_dict(_spec(destructive=True, clearance="security-decisions row 7", confirm=False))
    script, log = sh.handoff_paths(tmp_path, spec.slug, "2026-W43")
    text = sh.render_script(spec, root=tmp_path, log=log, script=script)
    assert "# destructive: YES — clearance: security-decisions row 7" in text
    assert "Proceed? [y/N]" in text


def test_confirmation_is_off_by_default_and_can_be_turned_on(tmp_path):
    # Running a non-destructive handoff is the operator's approval: no prompt unless asked for.
    script, log = sh.handoff_paths(tmp_path, "push-feat-x", "2026-W43")
    default = sh.render_script(sh.spec_from_dict(_spec()), root=tmp_path, log=log, script=script)
    on = sh.render_script(sh.spec_from_dict(_spec(confirm=True)), root=tmp_path, log=log, script=script)
    assert "Proceed? [y/N]" not in default and "Proceed? [y/N]" in on
    assert sh.HandoffSpec(slug="s", purpose="p", blocked_by="b", steps=()).confirm is False


def test_destructive_without_confirm_key_still_prompts_once(tmp_path):
    spec = sh.spec_from_dict(_spec(destructive=True, clearance="security-decisions row 7"))
    script, log = sh.handoff_paths(tmp_path, spec.slug, "2026-W43")
    text = sh.render_script(spec, root=tmp_path, log=log, script=script)
    assert text.count("Proceed? [y/N]") == 1


# ---------------------------------------------------------------------------
# writing and running
# ---------------------------------------------------------------------------

def test_write_places_script_in_week_folder_with_header(tmp_path):
    result = sh.write_handoff(sh.spec_from_dict(_spec()), tmp_path, week="2026-W43")
    assert result.script == (tmp_path / "tmp/by-week/2026-W43/push-feat-x.handoff.sh").resolve()
    assert result.log.name == "push-feat-x.handoff.log"
    text = result.script.read_text()
    assert text.splitlines()[:2] == ["#!/usr/bin/env bash", sh.MARKER]
    for field in ("# purpose:", "# blocked-by:", "# destructive: no", "# touches:", "set -euo pipefail"):
        assert field in text
    assert result.script.stat().st_mode & 0o111
    assert result.sha256 in result.command and str(result.script) in result.command


def test_write_refuses_to_clobber_without_overwrite(tmp_path):
    spec = sh.spec_from_dict(_spec())
    sh.write_handoff(spec, tmp_path, week="2026-W43")
    with pytest.raises(sh.HandoffError, match="already exists"):
        sh.write_handoff(spec, tmp_path, week="2026-W43")
    sh.write_handoff(spec, tmp_path, week="2026-W43", overwrite=True)


@pytest.mark.skipif(_BASH is None, reason="bash not available")
def test_write_rejects_a_script_that_fails_bash_syntax_check(tmp_path):
    spec = sh.spec_from_dict(_spec(steps=[{"title": "broken", "run": "if then fi ("}]))
    with pytest.raises(sh.HandoffError, match="bash -n"):
        sh.write_handoff(spec, tmp_path, week="2026-W43")
    assert not (tmp_path / "tmp/by-week/2026-W43/push-feat-x.handoff.sh").exists()


@pytest.mark.skipif(_BASH is None or not (shutil.which("shasum") or shutil.which("sha256sum")),
                    reason="bash and a sha256 tool are required")
def test_complete_command_runs_the_script_and_status_reads_ok(tmp_path):
    result = sh.write_handoff(sh.spec_from_dict(_spec()), tmp_path, week="2026-W43")
    assert sh.handoff_status(result.script).state == "not-run"
    proc = _run(result.command, tmp_path)
    assert proc.returncode == 0, proc.stderr + proc.stdout
    assert (tmp_path / "out.txt").read_text().strip() == "hi"
    status = sh.handoff_status(result.script)
    assert status.state == "ok", status
    assert "$ echo hi > out.txt" in result.log.read_text()


@pytest.mark.skipif(_BASH is None or not (shutil.which("shasum") or shutil.which("sha256sum")),
                    reason="bash and a sha256 tool are required")
def test_failure_reports_step_and_rc(tmp_path):
    spec = sh.spec_from_dict(_spec(steps=[{"title": "ok", "run": "true"}, {"title": "boom", "run": "exit 7"}],
                                   verify=[]))
    result = sh.write_handoff(spec, tmp_path, week="2026-W43")
    proc = _run(result.command, tmp_path)
    assert proc.returncode != 0
    status = sh.handoff_status(result.log)
    assert (status.state, status.rc, status.step) == ("failed", 7, 2)


@pytest.mark.skipif(_BASH is None or not (shutil.which("shasum") or shutil.which("sha256sum")),
                    reason="bash and a sha256 tool are required")
def test_failed_check_inside_and_list_aborts_the_handoff(tmp_path):
    # `set -e` ignores `test -f missing && echo x`; the step must still fail and later steps must not run.
    spec = sh.spec_from_dict(_spec(steps=[{"title": "check", "run": "test -f missing.txt && echo present"},
                                          {"title": "after", "run": "echo ran > after.txt"}], verify=[]))
    result = sh.write_handoff(spec, tmp_path, week="2026-W43")
    proc = _run(result.command, tmp_path)
    assert proc.returncode != 0
    status = sh.handoff_status(result.log)
    assert (status.state, status.rc, status.step) == ("failed", 1, 1)
    assert not (tmp_path / "after.txt").exists()


@pytest.mark.skipif(_BASH is None or not (shutil.which("shasum") or shutil.which("sha256sum")),
                    reason="bash and a sha256 tool are required")
def test_command_refuses_a_script_edited_after_it_was_written(tmp_path):
    result = sh.write_handoff(sh.spec_from_dict(_spec()), tmp_path, week="2026-W43")
    result.script.write_text(result.script.read_text() + "\necho injected\n")
    proc = _run(result.command, tmp_path)
    assert proc.returncode != 0
    assert "changed since it was written" in proc.stderr
    assert not (tmp_path / "out.txt").exists()


@pytest.mark.skipif(_BASH is None or not (shutil.which("shasum") or shutil.which("sha256sum")),
                    reason="bash and a sha256 tool are required")
def test_script_refuses_to_run_inside_a_sandbox(tmp_path):
    result = sh.write_handoff(sh.spec_from_dict(_spec()), tmp_path, week="2026-W43")
    proc = _run(result.command, tmp_path, SANDBOX_RUNTIME="1")
    assert proc.returncode == 64
    assert "outside the agent sandbox" in proc.stderr
    assert not (tmp_path / "out.txt").exists()


def test_status_flags_a_log_from_a_different_script_version(tmp_path):
    result = sh.write_handoff(sh.spec_from_dict(_spec()), tmp_path, week="2026-W43")
    result.log.write_text("HANDOFF-SCRIPT-SHA256: " + "0" * 64 + "\nHANDOFF-RESULT: ok\n")
    assert sh.handoff_status(result.script).state == "stale"


def test_status_without_result_line_is_incomplete(tmp_path):
    result = sh.write_handoff(sh.spec_from_dict(_spec()), tmp_path, week="2026-W43")
    result.log.write_text("partial output\n")
    assert sh.handoff_status(result.script).state == "incomplete"


def test_cli_write_and_status(tmp_path, capsys):
    spec_file = tmp_path / "spec.json"
    spec_file.write_text(json.dumps(_spec()))
    assert sh.main(["write", str(spec_file), "--root", str(tmp_path), "--week", "2026-W43", "--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["command"].endswith(f"bash {out['script']}")
    assert sh.main(["status", out["script"]]) == 1  # not-run
    assert "not-run" in capsys.readouterr().out
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps(_spec(destructive=True)))
    assert sh.main(["write", str(bad), "--root", str(tmp_path)]) == 1


def test_rendered_script_exports_non_interactive_env_right_after_set_e_and_passes_check(tmp_path):
    expected_export = (
        "export GIT_PAGER=cat PAGER=cat GH_PAGER=cat "
        "GIT_EDITOR=true EDITOR=true VISUAL=true GH_PROMPT_DISABLED=1"
    )
    steps = [
        {"title": "echo quoted viewer", "run": "echo 'avoid nano'"},
        {"title": "create pr", "run": 'gh pr create --title "x" --body "never less\nnever vim"'},
    ]
    for over in ({}, {"confirm": True}, {"destructive": True, "clearance": "row 9"}):
        spec = sh.spec_from_dict(_spec(steps=steps, **over))
        script, log = sh.handoff_paths(tmp_path, spec.slug, "2026-W51")
        text = sh.render_script(spec, root=tmp_path, log=log, script=script)
        lines = text.splitlines()
        idx = lines.index("set -euo pipefail")
        assert lines[idx + 1] == expected_export
        assert text.count("Proceed? [y/N]") <= 1
        assert osc.check_text(text) == []


def test_cli_check_subcommand_exit_codes(tmp_path, capsys):
    res = sh.write_handoff(sh.spec_from_dict(_spec()), tmp_path, week="2026-W51")
    assert sh.main(["check", str(res.script)]) == 0
    assert "OK:" in capsys.readouterr().out

    bad_sh = tmp_path / "bad.sh"
    bad_sh.write_text("#!/usr/bin/env bash\nset -euo pipefail\nless foo.txt\n", encoding="utf-8")
    assert sh.main(["check", str(bad_sh)]) == 1
    out = capsys.readouterr().out
    assert "VIEWER" in out and "PAGER" in out and "EDITOR" in out

    assert sh.main(["check"]) == 2
    assert sh.main(["check", str(tmp_path / "missing.sh")]) == 2
    empty_dir = tmp_path / "empty_dir"
    empty_dir.mkdir()
    assert sh.main(["check", str(empty_dir)]) == 2
    capsys.readouterr()


# ---------------------------------------------------------------------------
# template wiring
# ---------------------------------------------------------------------------

def _between(text: str, start: str, end: str) -> str:
    return text[text.index(start):text.index(end)]


def test_reference_template_is_fenced_and_names_the_contract():
    text = (_TEMPLATES / "sandbox-handoff.reference.template.md").read_text()
    body = _between(text, "<!-- AGENTTEAMS:BEGIN sandbox_handoff", "<!-- AGENTTEAMS:END sandbox_handoff")
    for needle in ("python -m agentteams.sandbox_handoff write", "complete command", "proposal runner",
                   "is a stop", "C-5", "C-4", "needs_user_review=yes", "`operator`"):
        assert needle in body, needle


def test_orchestrator_sub_protocol_and_augmentations_are_inside_the_workflows_fence():
    orch = _ot.template()
    fenced = _between(orch, "<!-- AGENTTEAMS:BEGIN available_workflows", "<!-- AGENTTEAMS:END available_workflows")
    assert "### Sandbox Operator Handoff" in fenced
    assert "**Sandbox augmentations of the numbered workflows.**" in fenced
    assert "**Sandbox branch:**" in _between(fenced, "### Workflow 0: Request Intake", "### Workflow 0A:")
    assert "7c. **Pending handoffs (closeout gate).**" in fenced
    assert "references/sandbox-handoff.reference.md" in fenced
    # A named sub-protocol, not a numbered workflow that could collide with a project's own numbering.
    assert "Workflow 15" not in orch


def test_git_operations_hands_off_refused_operations():
    text = (_TEMPLATES / "git-operations.template.md").read_text()
    assert "10. **Sandbox refusals become operator handoffs.**" in text
    assert "## Sandbox Augmentation" in text
    assert "references/sandbox-handoff.reference.md" in text


# ---------------------------------------------------------------------------
# audit-driven hardening (2026-10-21 code-hygiene + conflict-auditor pass)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("over, needle", [
    ({"destructive": "true"}, "boolean"),
    ({"confirm": "no"}, "boolean"),
    ({"destrucitve": True}, "unknown spec key"),
])
def test_mistyped_or_misspelled_keys_are_refused(over, needle):
    with pytest.raises(sh.HandoffError, match=needle):
        sh.spec_from_dict(_spec(**over))


@pytest.mark.parametrize("target", ["CLAUDE.md", ".Claude/Settings.json", "references/instruction-authority.reference.md",
                                    "AGENTS.md", ".github/copilot-instructions.md"])
def test_constitution_and_case_variants_are_trust_roots(target):
    with pytest.raises(sh.HandoffError, match="trust root"):
        sh.spec_from_dict(_spec(steps=[{"title": "x", "run": f"echo hi > {target}"}]))


def test_clearance_may_cite_the_security_decision_log():
    spec = sh.spec_from_dict(_spec(destructive=True, clearance="references/security-decisions.log.csv row 12"))
    assert spec.destructive


def test_status_refuses_a_path_that_is_not_a_handoff(tmp_path):
    with pytest.raises(sh.HandoffError):
        sh.handoff_status(tmp_path / "notes.txt")


@pytest.mark.skipif(_BASH is None or not (shutil.which("shasum") or shutil.which("sha256sum")),
                    reason="bash and a sha256 tool are required")
def test_result_line_survives_output_without_trailing_newline_and_odd_purpose(tmp_path):
    spec = sh.spec_from_dict(_spec(purpose='ends with a backslash \\ and a "quote" and $HOME',
                                   steps=[{"title": "no newline", "run": "printf 'partial'"}], verify=[]))
    result = sh.write_handoff(spec, tmp_path, week="2026-W43")
    proc = _run(result.command, tmp_path)
    assert proc.returncode == 0, proc.stderr + proc.stdout
    assert 'ends with a backslash \\ and a "quote" and $HOME' in proc.stdout
    assert sh.handoff_status(result.script).state == "ok"


def test_parallel_plan_isolates_operator_steps():
    from agentteams.parallel_plan import PlanStep, compute_waves

    steps = [PlanStep(step="1", agent="primary-producer", action="edit", inputs="", outputs="docs/a.md"),
             PlanStep(step="2", agent="operator", action="Run handoff push", inputs="", outputs="docs/b.md")]
    schedule = compute_waves(steps)
    assert "operator handoff" in schedule.reasons["2"]
    assert all(len(w) == 1 for w in schedule.waves if "2" in w)


def test_reference_template_limits_scripts_to_refused_work_and_running_as_approval():
    ref = (Path(__file__).parent.parent / "agentteams" / "templates" / "universal"
           / "sandbox-handoff.reference.template.md").read_text(encoding="utf-8")
    assert "**only** the operations the sandbox refused" in ref
    assert "**Running the script is the operator's approval**" in ref
    assert "`confirm` (default `false`" in ref


def test_mass_update_templates_default_to_single_upfront_approval_and_preserve_guardrails():
    handoff_ref = (_TEMPLATES / "sandbox-handoff.reference.template.md").read_text(encoding="utf-8")
    handoff_body = _between(
        handoff_ref,
        "<!-- AGENTTEAMS:BEGIN sandbox_handoff",
        "<!-- AGENTTEAMS:END sandbox_handoff",
    )
    updater = (_TEMPLATES / "agent-updater.template.md").read_text(encoding="utf-8")
    for text in (handoff_body, updater):
        normalized = " ".join(text.split())
        assert "single upfront operator confirmation" in normalized
        assert "interactive TTY" in normalized
        assert ("agent sessions" in normalized or "agent-session" in normalized)
        assert "SHA-256" in normalized
        assert "CLI version" in normalized
        assert "`main`" in normalized and "`release/*`" in normalized


@pytest.mark.parametrize("cmd", [
    "rm -rf build", "git push --force origin x", "git push origin --delete feat/x", "git push origin :feat/x",
    "git reset --hard origin/main", "git clean -fdx", "git branch -D feat/x", "git worktree remove ../wt",
    "git checkout -- .", "git rebase main", "gh repo delete me/x --yes", "find . -name '*.pyc' -delete",
    "agentteams --update --overwrite --yes", "agentteams --branch-post-merge feat/x --apply",
    "cd x && rm out.txt", "git -C ../wt push --force origin x", "git -C ../wt reset --hard HEAD~1",
    "git push -fu origin x", "git push --mirror backup", "bash -c \"rm -rf build\"", "/bin/rm x",
    "gh pr merge 5 --squash --delete-branch", "gh api -X DELETE repos/me/x/git/refs/heads/y",
    "git switch main --discard-changes", "git checkout -f main", "python -m agentteams --project . --bridge-refresh",
])
def test_destructive_command_without_destructive_flag_is_refused(cmd):
    # Running a non-destructive script is unprompted, so destructiveness is derived from the commands.
    with pytest.raises(sh.HandoffError, match="destructive"):
        sh.spec_from_dict(_spec(steps=[{"title": "x", "run": cmd}]))
    spec = sh.spec_from_dict(_spec(steps=[{"title": "x", "run": cmd}], destructive=True, clearance="row 9"))
    assert sh.destructive_commands(spec)


def test_a_self_overwrite_is_destructive_and_a_trust_root_write():
    cmd = "agentteams --self --update --overwrite --yes"
    with pytest.raises(sh.HandoffError, match="destructive"):
        sh.spec_from_dict(_spec(steps=[{"title": "x", "run": cmd}]))
    with pytest.raises(sh.HandoffError, match="self-update render"):
        sh.spec_from_dict(_spec(steps=[{"title": "x", "run": cmd}], destructive=True, clearance="row 9"))
    assert sh.destructive_commands(_unvalidated(cmd))


@pytest.mark.parametrize("cmd", [
    "git push -u origin feat/x", "gh pr create --fill --base main", "git worktree add ../wt feat/x",
    "agentteams --update --merge --yes", "python -m pip install pkg==1.2.3", "git branch -vv",
    "echo format > out.txt", "git fetch --prune origin", "git -C ../wt push -u origin feat/x",
    "gh pr view feat/x --json mergeable,mergeStateStatus", "git checkout -b feat/y",
    "agentteams --branch-inventory", "git branch -vv --list",
])
def test_ordinary_handoff_commands_are_not_flagged(cmd):
    assert sh.destructive_commands(sh.spec_from_dict(_spec(steps=[{"title": "x", "run": cmd}]))) == []


# ---------------------------------------------------------------------------
# trust roots: other surfaces' constitutions, self-update renders, message prose

def _unvalidated(*runs: str) -> sh.HandoffSpec:
    return sh.HandoffSpec(slug="x", purpose="p", blocked_by="b", steps=tuple(sh.HandoffStep("x", r) for r in runs))


@pytest.mark.parametrize("target", [
    pytest.param(".goosehints", id="goosehints"), pytest.param("AGENTS.override.md", id="agents-override"),
    pytest.param("CLAUDE.local.md", id="claude-local"),
    pytest.param(".github/instructions/a.instructions.md", id="github-instructions"),
    pytest.param("AGENTS.md", id="agents-md"), pytest.param("sub/agents.md", id="nested-agents-md"),
])
def test_elevated_constitution_files_are_trust_roots(target):
    for over in ({"steps": [{"title": "x", "run": f"cp a {target}"}]}, {"touches": [target]}):
        with pytest.raises(sh.HandoffError, match="another surface's constitution"):
            sh.spec_from_dict(_spec(**over))


@pytest.mark.parametrize("path", [
    pytest.param("agentteams/frameworks/agents_md.py", id="adapter-module"),
    pytest.param("docs/custom-agents.md", id="custom-agents-md"),
])
def test_a_name_that_only_contains_agents_md_is_not_a_trust_root(path):
    # Negative control: the shared predicate matches whole names only.
    assert sh.spec_from_dict(_spec(steps=[{"title": "x", "run": f"cp a {path}"}], touches=[path]))


@pytest.mark.parametrize("cmd", [
    pytest.param("agentteams --self --update --merge --yes", id="self-update"),
    pytest.param("agentteams --self --check", id="self-check"),
    pytest.param("agentteams --sel --update", id="abbreviated"),
    pytest.param("python build_team.py --self", id="build-team-script"),
    pytest.param("python -m build_team --self", id="build-team-module"),
    pytest.param("python -m agentteams '--self' --update", id="quoted"),
    pytest.param('agentteams --"self" --check', id="concatenated-quote"),
    pytest.param("/opt/tools/venv/bin/agentteams --self --update", id="console-script-path"),
    pytest.param("bash -c 'agentteams --self --update --yes'", id="bash-c"),
    pytest.param("agentteams --check && agentteams --self", id="second-command"),
    pytest.param("agentteams --description ';' --self --update --merge --yes", id="quoted-semicolon-argument"),
    pytest.param("agentteams --description '&&' --self", id="quoted-and-argument"),
    pytest.param("agentteams --description '|' --self", id="quoted-pipe-argument"),
    pytest.param("agentteams --self=1 --update", id="self-with-value"),
    pytest.param("agentteams --update --merge --yes --self", id="flag-after-other-options"),
    pytest.param("python3 -magentteams --sel", id="attached-module"),
    pytest.param("bash -c \"bash -c 'agentteams --self'\"", id="nested-bash-c"),
])
def test_self_update_render_is_refused(cmd):
    with pytest.raises(sh.HandoffError, match="self-update render"):
        sh.spec_from_dict(_spec(steps=[{"title": "x", "run": cmd}]))


@pytest.mark.parametrize("cmd", [
    pytest.param("agentteams --update --merge --yes", id="consumer-update"),
    pytest.param("agentteams --update --description brief.json --merge --yes", id="consumer-update-brief"),
    pytest.param("agentteams --check", id="check"),
    pytest.param("agentteams --sync --scan-security --security-offline", id="other-s-flags"),
    pytest.param("echo --self", id="self-word-without-the-tool"),
    pytest.param("grep -n -- --self docs/cli.md", id="self-word-in-a-search"),
])
def test_a_consumer_update_render_is_an_ordinary_handoff(cmd):
    # Negative control: only --self is a self-update render.
    assert sh.spec_from_dict(_spec(steps=[{"title": "x", "run": cmd}]))


@pytest.mark.parametrize("cmd", [
    pytest.param("git commit -m 'update CLAUDE.md wording'", id="commit-message"),
    pytest.param("git commit -m 'record the security decisions log fix'", id="commit-message-decisions-log"),
    pytest.param("gh pr create --title 'CLAUDE.md wording'", id="pr-title"),
    pytest.param("git commit -F CLAUDE.md", id="message-file"),
    pytest.param("gh pr create --body-file CLAUDE.md", id="body-file"),
    pytest.param("bash -c 'echo > CLAUDE.md'", id="bash-c"),
    pytest.param("git commit -m x; cp a CLAUDE.md", id="after-semicolon"),
    pytest.param("echo x>CLAUDE.md", id="attached-redirection"),
    pytest.param("cp evil x#; cp evil CLAUDE.md", id="hash-inside-a-word"),
    pytest.param("git commit -m {x,CLAUDE.md}", id="brace-expansion-message"),
])
def test_message_text_and_hidden_commands_are_still_trust_roots(cmd):
    with pytest.raises(sh.HandoffError, match="trust root"):
        sh.spec_from_dict(_spec(steps=[{"title": "x", "run": cmd}]))


@pytest.mark.parametrize("run, lines", [
    ("test -f a && echo ok\ngit push", [1]),
    ("false && x; echo done", [1]),
    ("echo start\ntest -f a && \\\n  echo ok\necho end", [2]),
    ("test -x app || make app && ./app\ngit push", [1]),
    ("a && { b; c; }\nd", [1]),
    ("a && b &>/dev/null\nc", [1]),
    ("a && b &&\n  c\nd", [1]),
    ("a &&\n# explain\nb\nc", [1]),
])
def test_and_list_followed_by_another_command_is_refused(run, lines):
    assert sh.ignored_checks(run) == lines
    with pytest.raises(sh.HandoffError, match="can fail without stopping"):
        sh.spec_from_dict(_spec(steps=[{"title": "x", "run": run}]))


@pytest.mark.parametrize("run", [
    "test -f a && echo ok",
    "echo first\ntest -f a && echo ok\n# trailing comment\n",
    "test -f a && echo ok || exit 1\ngit push",
    "if test -f a && test -f b; then echo ok; fi\necho done",
    "while test -f a && test -f b; do sleep 1; done; echo done",
    "[[ a == b && c == c ]]; echo hi",
    "(test -f a && echo ok); echo hi",
    "x=$(test -f a && echo ok); echo $x",
    "test -f x && { echo a; echo b; }",
    "a &&\n# explain\n\nb",
    "cat > f <<'E' &&\nbody\nE\necho ok",
    "a && b |& cat",
    "a && { b; c; } || exit 1\nd",
    "if [ -d x ]; then cd x && make; fi",
    "case $x in a) p && q ;; esac",
    "case $x in a) if p && q; then r; fi ;; esac\necho hi",
    "f() { a && b; }\nf\necho hi",
    "for ((i=0; i<3 && i<9; i++)); do a; done\necho hi",
    "a && b &>/dev/null",
    "a && b &>log || exit 1\nc",
    "echo 'a && b'; echo hi",
    "cat <<'E'\na && b\nc\nE\necho hi",
])
def test_and_lists_whose_failure_is_handled_are_allowed(run):
    assert sh.ignored_checks(run) == []
    sh.spec_from_dict(_spec(steps=[{"title": "x", "run": run}]))


@pytest.mark.skipif(_BASH is None or not (shutil.which("shasum") or shutil.which("sha256sum")),
                    reason="bash and a sha256 tool are required")
def test_early_exit_zero_is_reported_as_a_failure(tmp_path):
    spec = sh.spec_from_dict(_spec(steps=[{"title": "early", "run": "exit 0"},
                                          {"title": "after", "run": "echo ran > after.txt"}]))
    result = sh.write_handoff(spec, tmp_path, week="2026-W43")
    assert _run(result.command, tmp_path).returncode != 0
    status = sh.handoff_status(result.log)
    assert (status.state, status.rc, status.step) == ("failed", 66, 1)
    assert not (tmp_path / "after.txt").exists()


@pytest.mark.skipif(_BASH is None, reason="bash not available")
@pytest.mark.parametrize("run", [
    "false && true\necho REACHED", "true || false && true\necho REACHED", "false || false && true\necho REACHED",
    "false && true || exit 1\necho REACHED", "false && { true; true; }\necho REACHED",
    "(false && true)\necho REACHED", "x=$(false && true)\necho REACHED", "false && true | cat\necho REACHED",
])
def test_ignored_checks_agrees_with_bash(run):
    proc = subprocess.run([_BASH, "-c", f"set -euo pipefail\n{run}"], capture_output=True, text=True, check=False)
    assert bool(sh.ignored_checks(run)) == ("REACHED" in proc.stdout)
