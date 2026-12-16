"""Tests for agentteams.operator_script_check (static checker for operator shell scripts)."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from agentteams import operator_script_check as osc
from agentteams import sandbox_handoff as sh

_HEADER = (
    "#!/usr/bin/env bash\n"
    "set -euo pipefail\n"
    "export GIT_PAGER=cat PAGER=cat GH_PAGER=cat GIT_EDITOR=true EDITOR=true VISUAL=true GH_PROMPT_DISABLED=1\n"
)


def _script(body: str) -> str:
    return _HEADER + body


def test_rules_constant_and_clean_scripts():
    assert osc.RULES == ("PROMPTS", "PAGER", "EDITOR", "VIEWER")
    assert osc.check_text(_script("git status\ngh pr view 123\n")) == []
    assert osc.check_text(_script('read -rp "Proceed? [y/N] " ans < /dev/tty\ngit push\n')) == []


def test_prompts_flags_more_than_one_prompt():
    text = _script(
        'read -rp "First? " a\n'
        'read -p "Second? " b\n'
    )
    findings = osc.check_text(text)
    assert [f.rule for f in findings] == ["PROMPTS"]

    text_helpers = _script(
        'confirm "First?"\n'
        'ask_word "Type YES: "\n'
    )
    assert [f.rule for f in osc.check_text(text_helpers)] == ["PROMPTS"]

    text_select = _script(
        'ask "Continue?"\n'
        'select choice in a b; do break; done\n'
    )
    assert [f.rule for f in osc.check_text(text_select)] == ["PROMPTS"]


def test_prompts_excludes_multiline_helper_function_definitions():
    one_call = _script(
        "confirm() {\n"
        '  read -r -p "${1:-Proceed?} [y/N] " ans\n'
        '  [[ "$ans" =~ ^[yY]$ ]]\n'
        "}\n"
        'function ask_word {\n'
        '  read -rp "$1 " word\n'
        "}\n"
        'confirm "Ready?"\n'
    )
    assert osc.check_text(one_call) == []

    two_calls = one_call + 'ask_word "Confirm?"\n'
    findings = osc.check_text(two_calls)
    assert [f.rule for f in findings] == ["PROMPTS"]


def test_prompts_does_not_flag_while_read_loops():
    text = _script(
        'confirm "Run?"\n'
        'while IFS= read -r line; do\n'
        '  echo "$line"\n'
        "done < input.txt\n"
    )
    assert osc.check_text(text) == []


@pytest.mark.parametrize("cmd", [
    "git commit",
    "git commit --amend",
    "git -C ../repo commit",
    "git commit -c HEAD",
])
def test_prompts_catches_interactive_git_commit(cmd):
    findings = osc.check_text(_script(cmd + "\n"))
    assert [f.rule for f in findings] == ["PROMPTS"]


@pytest.mark.parametrize("cmd", [
    'git commit -m "chore: update"',
    'git commit -am "chore: update"',
    'git commit -m"attached"',
    'git commit --message "chore: update"',
    'git commit --message="chore: update"',
    "git commit -F msg.txt",
    "git commit --file msg.txt",
    "git commit --file=msg.txt",
    "git commit --amend --no-edit",
    "git commit -C HEAD",
    "git commit --reuse-message HEAD",
    "git commit --reuse-message=HEAD",
    'git commit -m "line one\nline two"',
    'git commit \\\n  -m "continued"',
])
def test_prompts_accepts_noninteractive_git_commit_flags(cmd):
    assert osc.check_text(_script(cmd + "\n")) == []


def test_prompts_catches_git_commit_inside_other_quotes_not_confused():
    # Quoted prose mentioning `git commit` must not trigger PROMPTS.
    text = _script('echo "never run bare git commit"\ngh pr create --body "git commit without -m"\n')
    assert osc.check_text(text) == []


def test_pager_requires_all_four_exports_and_tracks_unset_and_overwrite():
    base = "#!/usr/bin/env bash\nset -euo pipefail\nexport GIT_EDITOR=true EDITOR=true VISUAL=true\n"
    # Missing GH_PROMPT_DISABLED
    missing_prompt = base + "export GIT_PAGER=cat PAGER=cat GH_PAGER=cat\n"
    assert [f.rule for f in osc.check_text(missing_prompt)] == ["PAGER"]

    # Missing GH_PAGER
    missing_gh = base + "export GIT_PAGER=cat PAGER=cat GH_PROMPT_DISABLED=1\n"
    assert [f.rule for f in osc.check_text(missing_gh)] == ["PAGER"]

    # Overwritten later
    overwritten = base + "export GIT_PAGER=cat PAGER=cat GH_PAGER=cat GH_PROMPT_DISABLED=1\nexport PAGER=less\n"
    assert [f.rule for f in osc.check_text(overwritten)] == ["PAGER"]

    # Unset later
    unset_var = base + "export GIT_PAGER=cat PAGER=cat GH_PAGER=cat GH_PROMPT_DISABLED=1\nunset GIT_PAGER\n"
    assert [f.rule for f in osc.check_text(unset_var)] == ["PAGER"]

    # Inline per-command assignment is NOT an export
    inline_only = base + "GIT_PAGER=cat PAGER=cat GH_PAGER=cat GH_PROMPT_DISABLED=1 git status\n"
    assert [f.rule for f in osc.check_text(inline_only)] == ["PAGER"]


def test_pager_supports_continuations_and_split_assign_export():
    text = (
        "#!/usr/bin/env bash\n"
        "set -euo pipefail\n"
        "GIT_PAGER=cat; export GIT_PAGER\n"
        'export PAGER="cat" \\\n'
        "  GH_PAGER='cat' \\\n"
        "  GH_PROMPT_DISABLED=1\n"
        "export GIT_EDITOR=true EDITOR=: VISUAL=/usr/bin/true\n"
    )
    assert osc.check_text(text) == []


def test_editor_requires_all_three_vars_with_true_colon_or_usr_bin_true():
    pager = "#!/usr/bin/env bash\nset -euo pipefail\nexport GIT_PAGER=cat PAGER=cat GH_PAGER=cat GH_PROMPT_DISABLED=1\n"
    partial = pager + "export GIT_EDITOR=true EDITOR=true\n"
    assert [f.rule for f in osc.check_text(partial)] == ["EDITOR"]

    interactive = pager + "export GIT_EDITOR=true EDITOR=nano VISUAL=true\n"
    assert [f.rule for f in osc.check_text(interactive)] == ["EDITOR"]

    unset_editor = pager + "export GIT_EDITOR=true EDITOR=true VISUAL=true\nunset VISUAL\n"
    assert [f.rule for f in osc.check_text(unset_editor)] == ["EDITOR"]

    accepted = pager + "export GIT_EDITOR=: EDITOR=/usr/bin/true VISUAL=true\n"
    assert osc.check_text(accepted) == []


@pytest.mark.parametrize("snippet", [
    "less out.log",
    "more out.log",
    "most out.log",
    "nano file.txt",
    "vi file.txt",
    "vim file.txt",
    "view file.txt",
    "nvim file.txt",
    "emacs file.txt",
    "pico file.txt",
    "/usr/bin/less out.log",
    "/bin/more out.log",
    "$EDITOR file.txt",
    "${VISUAL} file.txt",
    "$PAGER out.log",
    "${GIT_PAGER} out.log",
    "if true; then less out.log; fi",
    "for f in a; do nano \"$f\"; done",
    "if false; then true; else vi a; fi",
    "if false; then true; elif true; then more a; fi",
    "echo a; vim b",
    "git status | less",
    "FOO=1 less out.log",
    "command nano file.txt",
    "exec vi file.txt",
    "sudo vim file.txt",
    "git -p log",
    "git --paginate status",
    'echo "$(less out.log)"',
    'echo "`nano file.txt`"',
])
def test_viewer_catches_interactive_viewers_in_command_position(snippet):
    findings = osc.check_text(_script(snippet + "\n"))
    assert "VIEWER" in [f.rule for f in findings], f"expected VIEWER for: {snippet}"


def test_viewer_does_not_false_positive_on_subcommands_heredocs_arith_or_quoted_prose():
    text = _script(
        "# <<EOF must not enter heredoc mode or hide commands\n"
        "gh pr view 42 --json url\n"
        "git log -p -n 1\n"
        "(( x << 1 ))\n"
        'cat <<< "less more nano"\n'
        "show 'less foo'\n"
        'echo "avoid nano and vi"\n'
        'gh pr create --title "docs" --body "never less\nnever vim\nnever $EDITOR"\n'
        "cat <<'END-DOC'\n"
        "less inside heredoc is prose\n"
        "nano inside heredoc\n"
        "END-DOC\n"
        "git status\n"
    )
    assert osc.check_text(text) == []


def test_allow_directive_converts_finding_to_allowed_and_requires_real_comment_and_reason(tmp_path):
    allowed = _script("less out.log # operator-script-check: allow VIEWER intentional inspection\n")
    findings = osc.check_text(allowed)
    assert len(findings) == 1
    assert findings[0].rule == "VIEWER"
    assert findings[0].allowed_reason == "intentional inspection"

    script_file = tmp_path / "allowed.sh"
    script_file.write_text(allowed, encoding="utf-8")
    assert osc.main([str(script_file)]) == 0

    # Inline allow on line 4 must NOT allow a separate VIEWER on line 5.
    partial_allow = _script(
        "less a.log # operator-script-check: allow VIEWER first ok\n"
        "nano b.log\n"
    )
    partial_findings = osc.check_text(partial_allow)
    assert len(partial_findings) == 2
    assert partial_findings[0].allowed_reason == "first ok"
    assert partial_findings[1].allowed_reason == ""

    # Ignored without reason
    no_reason = _script("# operator-script-check: allow VIEWER   \nless out.log\n")
    assert [f.allowed_reason for f in osc.check_text(no_reason)] == [""]

    # Ignored inside heredoc
    in_heredoc = _script("cat <<EOF\n# operator-script-check: allow VIEWER fake\nEOF\nless out.log\n")
    assert [f.allowed_reason for f in osc.check_text(in_heredoc)] == [""]

    # Ignored inside string
    in_string = _script('echo "# operator-script-check: allow VIEWER fake"\nless out.log\n')
    assert [f.allowed_reason for f in osc.check_text(in_string)] == [""]

    # Standalone allow on line L applies ONLY to line L+1, never globally across blank lines.
    blank_gap = _script("# operator-script-check: allow VIEWER gap\n\nless out.log\n")
    assert [f.allowed_reason for f in osc.check_text(blank_gap)] == [""]

    next_line_only = _script("# operator-script-check: allow VIEWER next line\nless a.log\nnano b.log\n")
    next_findings = osc.check_text(next_line_only)
    assert [(f.rule, f.allowed_reason) for f in next_findings] == [
        ("VIEWER", "next line"),
        ("VIEWER", ""),
    ]


def test_double_quoted_command_substitution_and_backtick_parity(tmp_path):
    assert [f.rule for f in osc.check_text(_script('echo "$(date)"\nless out.log\n'))] == ["VIEWER"]
    assert [f.rule for f in osc.check_text(_script('echo "`date`"\nless out.log\n'))] == ["VIEWER"]
    assert [f.rule for f in osc.check_text(_script('echo "a $(echo "$(pwd)") b"\nless out.log\n'))] == ["VIEWER"]

    spec_viewer = sh.spec_from_dict({
        "slug": "parity-viewer",
        "purpose": "Check parity",
        "blocked_by": "sandbox",
        "steps": [
            {"title": "subst", "run": 'echo "$(pwd)"'},
            {"title": "viewer", "run": "less out.log"},
        ],
    })
    script, log = sh.handoff_paths(tmp_path, spec_viewer.slug, "2026-W51")
    rendered_viewer = sh.render_script(spec_viewer, root=tmp_path, log=log, script=script)
    assert [f.rule for f in osc.check_text(rendered_viewer)] == ["VIEWER"]

    spec_prompt = sh.spec_from_dict({
        "slug": "parity-prompt",
        "purpose": "Check prompt parity",
        "blocked_by": "sandbox",
        "confirm": True,
        "steps": [
            {"title": "subst", "run": 'echo "$(pwd)"'},
            {"title": "extra prompt", "run": 'read -r -p "Second? " ans'},
        ],
    })
    script2, log2 = sh.handoff_paths(tmp_path, spec_prompt.slug, "2026-W51")
    rendered_prompt = sh.render_script(spec_prompt, root=tmp_path, log=log2, script=script2)
    assert [f.rule for f in osc.check_text(rendered_prompt)] == ["PROMPTS"]


def test_case_patterns_and_subshell_case_do_not_false_positive_or_desync():
    clean_case = _script('case "$x" in a|view) echo ok ;; esac\n')
    assert osc.check_text(clean_case) == []

    subshell_case = _script('out="$(case "$x" in a|view) echo ok ;; esac)"\nless out.log\n')
    findings = osc.check_text(subshell_case)
    assert [(f.rule, f.line) for f in findings] == [("VIEWER", 5)]

    pipe_in_case_body = _script('case "$x" in a) echo ok | less ;; esac\n')
    assert [f.rule for f in osc.check_text(pipe_in_case_body)] == ["VIEWER"]


def test_exports_after_then_do_else_keywords_are_parsed():
    text = (
        "#!/usr/bin/env bash\n"
        "set -euo pipefail\n"
        "if true; then export GIT_PAGER=cat PAGER=cat GH_PAGER=cat GH_PROMPT_DISABLED=1; fi\n"
        "for _ in 1; do export GIT_EDITOR=true EDITOR=true VISUAL=true; done\n"
        "git status\n"
    )
    assert osc.check_text(text) == []


def test_cli_directory_targets_and_exit_codes(tmp_path, capsys):
    sub = tmp_path / "scripts"
    sub.mkdir()
    ok_sh = sub / "a_ok.sh"
    ok_sh.write_text(_script("echo ok\n"), encoding="utf-8")
    assert osc.main([str(sub)]) == 0
    assert "OK: checked 1 script(s)" in capsys.readouterr().out

    bad_sh = sub / "b_bad.sh"
    bad_sh.write_text(_script("nano foo.txt\n"), encoding="utf-8")
    assert osc.main([str(sub)]) == 1
    assert "FAIL [VIEWER]" in capsys.readouterr().out

    assert osc.main([]) == 2
    assert osc.main([str(tmp_path / "does_not_exist.sh")]) == 2

    empty = tmp_path / "empty"
    empty.mkdir()
    assert osc.main([str(empty)]) == 2

    bad_utf8 = tmp_path / "bad_bytes.sh"
    bad_utf8.write_bytes(b"\xff\xfe\xfd")
    assert osc.main([str(bad_utf8)]) == 2
    if os.name == "posix":
        assert Path(bad_utf8).exists()
